"""Connected-device and streaming-session tracking (IP address only – no fingerprinting)."""
from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from typing import Callable

ONLINE_WINDOW = 30.0  # seconds without any request/WS/stream before a device counts as offline
SESSION_GRACE = 5.0  # a seek closes one HTTP connection and opens another; don't flap
STALL_AFTER = 120.0
DEVICE_PRUNE = 3600.0
SESSION_PRUNE = 300.0


@dataclass
class Device:
    ip: str
    is_host: bool
    first_seen: float
    last_seen: float
    requests: int = 0
    bytes_sent: int = 0
    ws_count: int = 0
    online: bool = True


@dataclass
class Session:
    id: str
    ip: str
    file_id: str
    file_name: str
    kind: str  # "stream" | "download"
    total: int
    started: float
    last_progress: float
    bytes_sent: int = 0
    active_conns: int = 0
    idle_since: float | None = None
    ended_at: float | None = None
    revoked: bool = False


class StreamHandle:
    """Per-HTTP-connection handle; the session aggregates all connections of one (ip,file,kind)."""

    def __init__(self, tracker: "Tracker", session: Session):
        self._t, self.session, self._closed = tracker, session, False

    @property
    def revoked(self) -> bool:
        return self.session.revoked

    def add_bytes(self, n: int) -> None:
        self.session.bytes_sent += n
        self.session.last_progress = time.time()
        d = self._t.devices.get(self.session.ip)
        if d:
            d.bytes_sent += n
            d.last_seen = self.session.last_progress

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        s = self.session
        s.active_conns = max(0, s.active_conns - 1)
        if s.active_conns == 0:
            s.idle_since = time.time()


class Tracker:
    def __init__(self, emit: Callable[[str, dict, bool], None]):
        self._emit = emit  # (type, data, host_only)
        self.devices: dict[str, Device] = {}
        self.sessions: dict[str, Session] = {}
        self._live: dict[tuple[str, str, str], Session] = {}
        self._ids = itertools.count(1)

    # ---- devices -----------------------------------------------------
    def touch(self, ip: str, is_host: bool) -> Device:
        now = time.time()
        d = self.devices.get(ip)
        if d is None:
            d = Device(ip, is_host, now, now)
            self.devices[ip] = d
            if not is_host:
                self._emit("device_connected", {"ip": ip}, True)
        else:
            if not d.online and not is_host:
                d.online = True
                self._emit("device_connected", {"ip": ip}, True)
            d.last_seen = now
            d.is_host = d.is_host or is_host
        d.online = True
        d.requests += 1
        return d

    def ws_open(self, ip: str, is_host: bool) -> None:
        self.touch(ip, is_host).ws_count += 1

    def ws_close(self, ip: str) -> None:
        d = self.devices.get(ip)
        if d:
            d.ws_count = max(0, d.ws_count - 1)
            d.last_seen = time.time()

    # ---- sessions -----------------------------------------------------
    def open_stream(self, ip: str, is_host: bool, file_id: str, name: str, kind: str, total: int) -> StreamHandle:
        self.touch(ip, is_host)
        key = (ip, file_id, kind)
        s = self._live.get(key)
        now = time.time()
        if s is None or s.ended_at is not None:
            s = Session(f"s{next(self._ids)}", ip, file_id, name, kind, total, now, now)
            self.sessions[s.id] = s
            self._live[key] = s
            self._emit("session_started", {"id": s.id, "ip": ip, "file": name, "kind": kind}, True)
        s.active_conns += 1
        s.idle_since = None
        return StreamHandle(self, s)

    def revoke_all(self) -> None:
        for s in self.sessions.values():
            if s.ended_at is None:
                s.revoked = True

    def sweep(self) -> None:
        """Called periodically: end idle sessions, flag offline devices, prune history."""
        now = time.time()
        for key, s in list(self._live.items()):
            if s.ended_at is None and s.active_conns == 0 and s.idle_since and now - s.idle_since >= SESSION_GRACE:
                s.ended_at = now
                self._live.pop(key, None)
                self._emit("session_ended", {"id": s.id, "ip": s.ip, "file": s.file_name, "kind": s.kind, "bytes": s.bytes_sent}, True)
        for ip, d in list(self.devices.items()):
            busy = d.ws_count > 0 or any(s.ip == ip and s.ended_at is None for s in self.sessions.values())
            if d.online and not busy and now - d.last_seen > ONLINE_WINDOW:
                d.online = False
                if not d.is_host:
                    self._emit("device_disconnected", {"ip": ip}, True)
            elif busy:
                d.online = True
            if not d.online and now - d.last_seen > DEVICE_PRUNE:
                del self.devices[ip]
        for sid, s in list(self.sessions.items()):
            if s.ended_at and now - s.ended_at > SESSION_PRUNE:
                del self.sessions[sid]

    # ---- views ---------------------------------------------------------
    def active_sessions(self) -> list[Session]:
        return [s for s in self.sessions.values() if s.ended_at is None]

    def device_views(self, include_host: bool = False) -> list[dict]:
        now = time.time()
        out = []
        for d in sorted(self.devices.values(), key=lambda x: x.first_seen):
            if d.is_host and not include_host:
                continue
            act = [s for s in self.active_sessions() if s.ip == d.ip]
            cur = max(act, key=lambda s: s.last_progress) if act else None
            out.append({
                "ip": d.ip, "is_host": d.is_host, "status": "online" if d.online else "offline",
                "first_seen": d.first_seen, "last_seen": d.last_seen, "idle_seconds": int(now - d.last_seen),
                "requests": d.requests, "bytes_sent": d.bytes_sent,
                "current_file": cur.file_name if cur else None,
                "activity": cur.kind if cur else ("connected" if d.ws_count else None),
                "active_sessions": len(act),
            })
        return out

    def session_views(self, only_active: bool = False) -> list[dict]:
        now = time.time()
        rows = self.active_sessions() if only_active else list(self.sessions.values())
        return [{
            "id": s.id, "ip": s.ip, "file_id": s.file_id, "file": s.file_name, "kind": s.kind,
            "status": "active" if s.ended_at is None else "ended",
            "stalled": s.ended_at is None and now - s.last_progress > STALL_AFTER,
            "started": s.started, "ended_at": s.ended_at, "bytes_sent": s.bytes_sent, "total": s.total,
            "connections": s.active_conns,
        } for s in sorted(rows, key=lambda x: -x.started)]
