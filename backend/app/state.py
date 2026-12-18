"""Application state and server lifecycle.

Two listeners share one ASGI app:
  * the *control* listener (loopback only, started by the CLI) always serves the host UI;
  * the *sharing* listener binds the LAN address(es) only while sharing is on.
Stopping sharing closes the LAN sockets, revokes every token and aborts every stream.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import platform
import socket
import time
from pathlib import Path

import uvicorn

from .auth import AuthManager
from .events import Hub
from .network import Mdns, bind_sockets, list_interfaces, plan_bind
from .registry import Registry, ShareError
from .store import Store
from .tracking import Tracker

log = logging.getLogger("localshare")
LOOPBACK = {"127.0.0.1", "::1", "localhost"}


class _Server(uvicorn.Server):
    """uvicorn.Server that never touches process signal handlers (the control server owns them)."""

    @contextlib.contextmanager
    def capture_signals(self):  # uvicorn >= 0.29
        yield

    def install_signal_handlers(self) -> None:  # older uvicorn
        pass


class AppState:
    def __init__(self, app, data_dir: Path | str | None = None, control_port: int | None = None):
        self.app = app
        self.store = Store(data_dir)
        self.registry = Registry(self.store)
        self.auth = AuthManager()
        self.hub = Hub()
        self.tracker = Tracker(self.emit)
        self.mdns = Mdns()
        self.registry.emit = lambda t, d: self.emit(t, d)
        self.control_port = control_port
        self.loop: asyncio.AbstractEventLoop | None = None
        self.sharing = False
        self.port: int | None = None
        self.bound: list[str] = []
        self.lan_ip: str | None = None
        self.iface: str | None = None
        self.warnings: list[str] = []
        self.started_at: float | None = None
        self._server: _Server | None = None
        self._task: asyncio.Task | None = None
        self._bg: set[asyncio.Task] = set()
        self._own_ips: set[str] = set()
        self._ip_signature: tuple = ()
        self._lock: asyncio.Lock | None = None  # created in startup() on the running loop
        self._sweeper: asyncio.Task | None = None
        self.mdns_active = False

    # ---- events ------------------------------------------------------------------
    def emit(self, type_: str, data: dict | None = None, host_only: bool = False) -> None:
        loop = self.loop
        if loop is None or loop.is_closed():
            return

        def go() -> None:
            t = loop.create_task(self.hub.broadcast(type_, data, host_only))
            self._bg.add(t)
            t.add_done_callback(self._bg.discard)

        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            go()
        else:
            loop.call_soon_threadsafe(go)

    # ---- lifecycle ---------------------------------------------------------------------
    async def startup(self) -> None:
        self.loop = asyncio.get_running_loop()
        self._lock = asyncio.Lock()
        self.refresh_own_ips()
        await self.registry.load_from_store()
        self._sweeper = asyncio.create_task(self._sweep_loop())
        if self.store.get("auto_start_sharing"):
            try:
                await self.start_sharing()
            except ShareError as e:
                log.warning("auto-start failed: %s", e.message)

    async def shutdown(self) -> None:
        if self._sweeper:
            self._sweeper.cancel()
        with contextlib.suppress(Exception):
            await self.stop_sharing(emit=False)
        self.mdns.stop()
        self.store.close()

    def refresh_own_ips(self) -> list:
        ifaces = list_interfaces()
        self._own_ips = {f.ip for f in ifaces}
        return ifaces

    def is_host_ip(self, ip: str | None) -> bool:
        return bool(ip) and (ip in LOOPBACK or ip in self._own_ips)

    def host_header_allowed(self, host: str) -> bool:
        """Blocks DNS-rebinding: only IP literals, localhost, *.local and this machine's name are accepted."""
        h = host.strip().lower()
        if h.startswith("["):
            h = h[1:].split("]")[0]
        else:
            h = h.rsplit(":", 1)[0] if h.count(":") == 1 else h
        if not h or h == "localhost" or h.endswith(".local"):
            return True
        try:
            socket.inet_pton(socket.AF_INET, h)
            return True
        except OSError:
            pass
        try:
            socket.inet_pton(socket.AF_INET6, h)
            return True
        except OSError:
            pass
        return h == socket.gethostname().lower()

    # ---- URLs ----------------------------------------------------------------------------
    def base_url(self) -> str | None:
        if not self.sharing or not self.port:
            return None
        host = self.lan_ip if self.lan_ip and any(a != "127.0.0.1" for a in self.bound) else "127.0.0.1"
        return f"http://{host}:{self.port}"

    def share_url(self, with_token: bool = True, suffix: str = "") -> str | None:
        base = self.base_url()
        if not base:
            return None
        q = ""
        if with_token and self.store.get("auth_enabled") and self.auth.invite:
            q = f"/?t={self.auth.invite}"
        else:
            q = "/"
        return f"{base}{q}{suffix}"

    # ---- start / stop ----------------------------------------------------------------------
    async def start_sharing(self, port: int | None = None) -> dict:
        assert self._lock is not None
        async with self._lock:
            if self.sharing:
                raise ShareError(409, "already_sharing", "Sharing is already running")
            return await self._start_locked(port)

    async def _start_locked(self, port: int | None) -> dict:
        port = self.store.get("port") if port is None else port
        if not isinstance(port, int) or not (0 <= port <= 65535):
            raise ShareError(400, "bad_port", "Port must be between 0 and 65535")
        ifaces = await asyncio.to_thread(list_interfaces)
        self._own_ips = {f.ip for f in ifaces}
        plan = plan_bind(self.store.get("bind_mode"), self.store.get("interface"), bool(self.store.get("allow_public_bind")), True, ifaces)
        mode = self.store.get("bind_mode")
        if mode != "local" and plan.addresses == ["127.0.0.1"]:
            raise ShareError(400, "no_lan_interface", " ".join(plan.warnings) or "No usable LAN interface found")
        addrs = list(plan.addresses)
        if self.control_port and port == self.control_port and "127.0.0.1" in addrs:
            addrs.remove("127.0.0.1")  # the control listener already owns loopback:port
        socks: list[socket.socket] = []
        if addrs:
            try:
                socks, port = bind_sockets(addrs, port)
            except OSError as e:
                raise ShareError(409, "port_unavailable", f"Cannot listen on port {port}: {e.strerror or e}. Choose another port in Settings.")
        else:
            port = self.control_port or port
        self._server = None
        if socks:
            config = uvicorn.Config(self.app, log_level="warning", lifespan="off", access_log=False, timeout_keep_alive=15, server_header=False)
            self._server = _Server(config)
            self._task = asyncio.create_task(self._server.serve(sockets=socks))
            ok = await self._wait_started()
            if not ok:
                await self._teardown_server()
                raise ShareError(500, "start_failed", "The listener did not start")
        self.sharing, self.port, self.bound = True, port, addrs or ["127.0.0.1"]
        self.lan_ip, self.iface, self.warnings = plan.lan_ip, plan.iface, list(plan.warnings)
        self._ip_signature = self._signature(ifaces)
        self.started_at = time.time()
        if self.store.get("auth_enabled"):
            self.auth.regenerate_invite()
        verified = await self._verify(addrs[-1] if addrs else "127.0.0.1", port)
        if not verified:
            self.warnings.append("Self-check failed: the server did not answer on its own address. A firewall or VPN may be interfering.")
        if plan.lan_ip and mode != "local":
            self.mdns_active = await asyncio.to_thread(self.mdns.start, plan.lan_ip, port)
        self.emit("server_started", self.status())
        return self.status()

    async def _wait_started(self, timeout: float = 5.0) -> bool:
        assert self._server and self._task
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self._server.started:
                return True
            if self._task.done():
                return False
            await asyncio.sleep(0.02)
        return False

    async def _verify(self, host: str, port: int) -> bool:
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 3)
            writer.write(f"GET /api/health HTTP/1.1\r\nHost: {host}:{port}\r\nConnection: close\r\n\r\n".encode())
            await writer.drain()
            data = await asyncio.wait_for(reader.read(512), 3)
            writer.close()
            return b" 200 " in data.split(b"\r\n", 1)[0]
        except Exception:
            return False

    async def _teardown_server(self) -> None:
        server, task = self._server, self._task
        self._server = self._task = None
        if server is None or task is None:
            return
        server.should_exit = True
        try:
            await asyncio.wait_for(asyncio.shield(task), 3)
        except asyncio.TimeoutError:
            server.force_exit = True
            with contextlib.suppress(Exception):
                await asyncio.wait_for(task, 5)
        except Exception:
            pass

    async def stop_sharing(self, emit: bool = True) -> dict:
        lock = self._lock or asyncio.Lock()
        async with lock:
            if not self.sharing and self._server is None:
                return self.status()
            # revoke first so every in-flight stream and token dies immediately
            self.tracker.revoke_all()
            self.auth.revoke_all()
            self.sharing = False
            if emit:
                self.emit("server_stopped", {})
                await asyncio.sleep(0)  # let the broadcast go out before sockets close
            await self.hub.close_clients()
            await self._teardown_server()
            await asyncio.to_thread(self.mdns.stop)
            self.mdns_active = False
            self.bound, self.port, self.started_at = [], None, None
            self.tracker.sweep()
            return self.status()

    async def restart_sharing(self, port: int | None = None) -> dict:
        assert self._lock is not None
        await self.stop_sharing()
        return await self.start_sharing(port)

    # ---- background ----------------------------------------------------------------------------
    @staticmethod
    def _signature(ifaces) -> tuple:
        return tuple(sorted((f.name, f.ip) for f in ifaces))

    async def _sweep_loop(self) -> None:
        tick = 0
        while True:
            try:
                await asyncio.sleep(2)
                tick += 1
                self.tracker.sweep()
                if tick % 30 == 0:
                    self.auth.purge_expired()
                if tick % 3 == 0:
                    await self._check_network()
            except asyncio.CancelledError:
                raise
            except Exception:  # never let the janitor die
                log.exception("sweeper error")

    async def _check_network(self) -> None:
        ifaces = await asyncio.to_thread(list_interfaces)
        self._own_ips = {f.ip for f in ifaces}
        sig = self._signature(ifaces)
        if not self.sharing or sig == self._ip_signature:
            return
        plan = plan_bind(self.store.get("bind_mode"), self.store.get("interface"), bool(self.store.get("allow_public_bind")), True, ifaces)
        self._ip_signature = sig
        if plan.lan_ip != self.lan_ip and self.store.get("bind_mode") != "local":
            old = self.lan_ip
            self.emit("network_changed", {"old_ip": old, "new_ip": plan.lan_ip})
            log.info("LAN address changed %s -> %s; restarting listener", old, plan.lan_ip)
            try:
                await self.restart_sharing(self.port if self.port else None)
            except ShareError as e:
                self.warnings = [f"Network changed and sharing could not restart: {e.message}"]
                self.emit("server_stopped", {"reason": e.message})

    # ---- views ------------------------------------------------------------------------------------------
    def status(self) -> dict:
        s = self.store
        return {
            "sharing": self.sharing,
            "port": self.port,
            "configured_port": s.get("port"),
            "control_port": self.control_port,
            "bind_mode": s.get("bind_mode"),
            "bound_addresses": self.bound,
            "interface": self.iface,
            "lan_ip": self.lan_ip,
            "url": self.base_url(),
            "share_url": self.share_url(True),
            "auth_enabled": bool(s.get("auth_enabled")),
            "started_at": self.started_at,
            "uptime": int(time.time() - self.started_at) if self.started_at else 0,
            "warnings": self.warnings,
            "mdns": self.mdns_active,
            "counts": {
                **self.registry.counts(),
                "devices": len([d for d in self.tracker.device_views() if d["status"] == "online"]),
                "active_sessions": len(self.tracker.active_sessions()),
            },
            "platform": platform.system(),
        }
