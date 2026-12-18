"""Pure-ASGI security middleware (pure ASGI so streaming responses are never buffered).

Responsibilities
  * classify every caller as *host* (loopback / this machine) or *client* (LAN device)
  * reject unexpected Host headers (DNS-rebinding) and cross-origin mutating requests (CSRF)
  * enforce token auth for clients when password protection is enabled
  * refuse client traffic while sharing is stopped
  * attach defensive response headers and record device activity
"""
from __future__ import annotations

import json
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

COOKIE = "ls_session"
PUBLIC_API = {"/api/health", "/api/me", "/api/auth/login", "/api/auth/redeem", "/api/auth/logout"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _err(status: int, code: str, message: str, extra: list | None = None):
    body = json.dumps({"error": {"code": code, "message": message}}).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"cache-control", b"no-store")]
    return status, headers + (extra or []), body


def extract_token(scope) -> str | None:
    headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
    auth = headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    if "cookie" in headers:
        c = SimpleCookie()
        try:
            c.load(headers["cookie"])
            if COOKIE in c:
                return c[COOKIE].value
        except Exception:
            pass
    q = parse_qs(scope.get("query_string", b"").decode("latin-1"))
    if "token" in q:
        return q["token"][0]
    return None


class SecurityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        st = scope["app"].state.ls
        client = scope.get("client") or ("", 0)
        ip = client[0]
        is_host = st.is_host_ip(ip)
        scope.setdefault("state", {})
        scope["state"].update({"ip": ip, "is_host": is_host})
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        path = scope["path"]
        method = scope.get("method", "GET")
        is_ws = scope["type"] == "websocket"

        async def reject(status, code, msg, extra=None):
            if is_ws:
                await receive()
                await send({"type": "websocket.close", "code": 4401 if status == 401 else 4403})
                return
            status, hdrs, body = _err(status, code, msg, extra)
            await send({"type": "http.response.start", "status": status, "headers": hdrs})
            await send({"type": "http.response.body", "body": body})

        host_header = headers.get("host", "")
        if not st.host_header_allowed(host_header):
            return await reject(421, "bad_host", "Unexpected Host header")

        if not is_host and not st.sharing:
            return await reject(503, "sharing_stopped", "Sharing is currently stopped on the host device.")

        if method not in SAFE_METHODS and not is_ws:
            origin = headers.get("origin")
            if origin and origin != "null":
                o_host = origin.split("://", 1)[-1]
                if o_host.lower() != host_header.lower():
                    return await reject(403, "bad_origin", "Cross-origin request refused")
            elif origin == "null":
                return await reject(403, "bad_origin", "Cross-origin request refused")
            if headers.get("x-localshare") != "1":
                return await reject(403, "csrf", "Missing X-LocalShare header")

        token = extract_token(scope) if not is_host else None
        authed = is_host or not st.store.get("auth_enabled") or st.auth.valid(token)
        if path.startswith("/api/") and not is_host and path not in PUBLIC_API and not authed:
            return await reject(401, "auth_required", "Authentication required")

        scope["state"]["authed"] = authed
        scope["state"]["token"] = token
        if path.startswith("/api/") and path != "/api/health" and not is_ws:
            st.tracker.touch(ip, is_host)

        async def send_wrapped(message):
            if message["type"] == "http.response.start":
                hdrs = list(message.get("headers", []))
                names = {k.lower() for k, _ in hdrs}
                for k, v in (
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"cross-origin-resource-policy", b"same-origin"),
                    (b"x-frame-options", b"SAMEORIGIN"),
                ):
                    if k not in names:
                        hdrs.append((k, v))
                if path.startswith("/api/") and b"cache-control" not in names:
                    hdrs.append((b"cache-control", b"no-store"))
                message = {**message, "headers": hdrs}
            await send(message)

        await self.app(scope, receive, send_wrapped)
