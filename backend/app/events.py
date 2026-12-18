"""WebSocket hub for real-time updates."""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import WebSocket

log = logging.getLogger("localshare.events")

# Events that only the host UI should receive (they contain client IP addresses).
HOST_ONLY = {"device_connected", "device_disconnected", "session_started", "session_ended"}


class Hub:
    def __init__(self) -> None:
        self.conns: dict[WebSocket, bool] = {}  # ws -> is_host

    def add(self, ws: WebSocket, is_host: bool) -> None:
        self.conns[ws] = is_host

    def remove(self, ws: WebSocket) -> None:
        self.conns.pop(ws, None)

    async def _send(self, ws: WebSocket, text: str) -> None:
        try:
            await asyncio.wait_for(ws.send_text(text), timeout=5)
        except Exception:
            self.conns.pop(ws, None)

    async def broadcast(self, type_: str, data: dict | None = None, host_only: bool = False) -> None:
        text = json.dumps({"type": type_, **(data or {})})
        targets = [ws for ws, host in list(self.conns.items()) if host or not (host_only or type_ in HOST_ONLY)]
        if targets:
            await asyncio.gather(*(self._send(ws, text) for ws in targets))

    async def close_clients(self, code: int = 4403, reason: str = "sharing stopped") -> None:
        for ws, host in list(self.conns.items()):
            if not host:
                self.conns.pop(ws, None)
                try:
                    await ws.close(code=code, reason=reason)
                except Exception:
                    pass
