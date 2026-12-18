"""Server management, settings and authentication."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from .. import __version__
from ..auth import check_password, hash_password
from ..network import list_interfaces, plan_bind
from ..registry import ShareError
from ..security import COOKIE
from .deps import Host, State, client_ip, is_host

router = APIRouter(prefix="/api", tags=["server"])


class StartBody(BaseModel):
    port: int | None = Field(default=None, ge=0, le=65535)


class SettingsBody(BaseModel):
    port: int | None = Field(default=None, ge=1, le=65535)
    bind_mode: Literal["lan", "all", "local"] | None = None
    interface: str | None = Field(default=None, max_length=64)
    auth_enabled: bool | None = None
    password: str | None = Field(default=None, min_length=4, max_length=128)
    clear_password: bool = False
    session_timeout_minutes: int | None = Field(default=None, ge=1, le=60 * 24 * 30)
    auto_start_sharing: bool | None = None
    allow_symlinks: bool | None = None
    include_hidden: bool | None = None
    default_download: Literal["inline", "download"] | None = None
    allow_public_bind: bool | None = None


class LoginBody(BaseModel):
    password: str = Field(max_length=256)


class RedeemBody(BaseModel):
    invite: str = Field(max_length=200)


@router.get("/health")
async def health():
    return {"ok": True, "app": "localshare", "version": __version__}


@router.get("/me")
async def me(request: Request, st=State):
    host = is_host(request)
    auth_on = bool(st.store.get("auth_enabled"))
    return {
        "role": "host" if host else "client",
        "ip": client_ip(request),
        "sharing": st.sharing,
        "auth_required": auth_on and not host,
        "authenticated": bool(request.scope["state"].get("authed")),
        "prefs": {"default_download": st.store.get("default_download")},
        "version": __version__,
    }


# ---- authentication ------------------------------------------------------------------
def _set_cookie(response: Response, token: str, max_age: int) -> None:
    response.set_cookie(COOKIE, token, max_age=max_age, httponly=True, samesite="lax", path="/")


@router.post("/auth/login")
async def login(body: LoginBody, request: Request, response: Response, st=State):
    ip = client_ip(request)
    if not st.store.get("auth_enabled"):
        return {"ok": True, "auth_required": False}
    wait = st.auth.login_blocked(ip)
    if wait:
        raise ShareError(429, "too_many_attempts", f"Too many failed attempts. Try again in {wait}s.")
    if not check_password(body.password, st.store.get("password_hash") or ""):
        st.auth.record_fail(ip)
        raise ShareError(401, "bad_password", "Incorrect password")
    st.auth.clear_fails(ip)
    tok, ttl = st.auth.new_session(ip, int(st.store.get("session_timeout_minutes")))
    _set_cookie(response, tok, ttl)
    return {"ok": True, "token": tok, "expires_in": ttl}


@router.post("/auth/redeem")
async def redeem(body: RedeemBody, request: Request, response: Response, st=State):
    """Swap the QR-code invite token for a normal expiring session."""
    ip = client_ip(request)
    wait = st.auth.login_blocked(ip)
    if wait:
        raise ShareError(429, "too_many_attempts", f"Too many failed attempts. Try again in {wait}s.")
    if not st.auth.invite or body.invite != st.auth.invite:
        st.auth.record_fail(ip)
        raise ShareError(401, "bad_invite", "This link is no longer valid. Ask the host for a new QR code.")
    tok, ttl = st.auth.new_session(ip, int(st.store.get("session_timeout_minutes")))
    _set_cookie(response, tok, ttl)
    return {"ok": True, "token": tok, "expires_in": ttl}


@router.post("/auth/logout")
async def logout(request: Request, response: Response, st=State):
    st.auth.revoke(request.scope["state"].get("token"))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/auth/invite/regenerate")
async def regenerate_invite(st=Host):
    if not st.sharing or not st.store.get("auth_enabled"):
        raise ShareError(409, "no_invite", "Start sharing with authentication enabled first.")
    st.auth.regenerate_invite()
    st.emit("server_updated", st.status(), True)
    return st.status()


# ---- server -----------------------------------------------------------------------------
@router.get("/server/status")
async def status(st=Host):
    return st.status()


@router.get("/server/network")
async def network(st=Host):
    import asyncio

    ifaces = await asyncio.to_thread(list_interfaces)
    plan = plan_bind(st.store.get("bind_mode"), st.store.get("interface"), bool(st.store.get("allow_public_bind")), st.sharing, ifaces)
    return {
        "interfaces": [i.as_dict() for i in ifaces],
        "selected": plan.iface,
        "lan_ip": plan.lan_ip,
        "ambiguous": plan.ambiguous,
        "warnings": plan.warnings if not st.sharing else st.warnings,
        "firewall": firewall_help(st.port or st.store.get("port")),
    }


@router.post("/server/start")
async def start(body: StartBody | None = None, st=Host):
    return await st.start_sharing(body.port if body else None)


@router.post("/server/stop")
async def stop(st=Host):
    return await st.stop_sharing()


@router.post("/server/restart")
async def restart(body: StartBody | None = None, st=Host):
    return await st.restart_sharing(body.port if body else None)


# ---- settings -------------------------------------------------------------------------------
@router.get("/settings")
async def get_settings(st=Host):
    s = st.store.all_settings()
    s["password_set"] = bool(s.pop("password_hash"))
    return s


@router.put("/settings")
async def put_settings(body: SettingsBody, st=Host):
    data = body.model_dump(exclude_none=True)
    password = data.pop("password", None)
    clear = data.pop("clear_password", False)
    if data.get("auth_enabled") and not password and not st.store.get("password_hash"):
        raise ShareError(400, "password_required", "Set a password before enabling authentication.")
    if password:
        st.store.set("password_hash", hash_password(password))
    if clear:
        st.store.set("password_hash", "")
        data["auth_enabled"] = False
    for k, v in data.items():
        st.store.set(k, v)
    needs_restart = any(k in data for k in ("port", "bind_mode", "interface", "allow_public_bind")) and st.sharing
    if "auth_enabled" in data and st.sharing:
        if data["auth_enabled"]:
            st.auth.regenerate_invite()
        else:
            st.auth.revoke_all()
        st.emit("server_updated", st.status(), True)
    if password and st.sharing:
        st.auth.revoke_all()  # a new password invalidates existing sessions
        if st.store.get("auth_enabled"):
            st.auth.regenerate_invite()
    if any(k in data for k in ("allow_symlinks", "include_hidden")):
        await st.registry.refresh()
    s = st.store.all_settings()
    s["password_set"] = bool(s.pop("password_hash"))
    return {"settings": s, "restart_required": needs_restart}


def firewall_help(port: int | None) -> dict:
    import platform

    p = port or 8000
    system = platform.system()
    if system == "Windows":
        cmd = f'netsh advfirewall firewall add rule name="LocalShare" dir=in action=allow protocol=TCP localport={p} profile=private'
        note = "Run this once in an Administrator terminal, or click 'Allow access' on the Windows Defender Firewall prompt (Private networks)."
    elif system == "Darwin":
        cmd = "System Settings → Network → Firewall → allow incoming connections for Python/LocalShare"
        note = "macOS asks the first time the server accepts a connection."
    else:
        cmd = f"sudo ufw allow {p}/tcp   # ufw\nsudo firewall-cmd --add-port={p}/tcp   # firewalld (add --permanent to keep)"
        note = "Only needed if a firewall is active. Restrict the rule to your LAN subnet where possible."
    return {"platform": system, "command": cmd, "note": note}
