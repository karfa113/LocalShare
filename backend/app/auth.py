"""Optional password protection, random tokens, brute-force throttling."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass

PBKDF2_ITERS = 200_000
LOGIN_WINDOW = 60.0
LOGIN_MAX_FAILS = 5


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERS)
    return f"pbkdf2${PBKDF2_ITERS}${salt.hex()}${dk.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt, dk = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters))
        return hmac.compare_digest(calc.hex(), dk)
    except Exception:
        return False


@dataclass
class Token:
    kind: str  # "session" | "invite"
    created: float
    expires: float | None
    ip: str | None = None


class AuthManager:
    def __init__(self) -> None:
        self.tokens: dict[str, Token] = {}
        self.invite: str | None = None
        self._fails: dict[str, list[float]] = {}

    # ---- tokens ------------------------------------------------------------
    def new_session(self, ip: str | None, timeout_minutes: int) -> tuple[str, int]:
        tok = secrets.token_urlsafe(32)
        now = time.time()
        self.tokens[tok] = Token("session", now, now + timeout_minutes * 60, ip)
        return tok, timeout_minutes * 60

    def regenerate_invite(self) -> str:
        if self.invite:
            self.tokens.pop(self.invite, None)
        self.invite = secrets.token_urlsafe(24)
        self.tokens[self.invite] = Token("invite", time.time(), None)
        return self.invite

    def valid(self, token: str | None) -> bool:
        if not token:
            return False
        t = self.tokens.get(token)
        if t is None:
            return False
        if t.expires is not None and time.time() > t.expires:
            self.tokens.pop(token, None)
            return False
        return True

    def revoke(self, token: str | None) -> None:
        if token:
            self.tokens.pop(token, None)

    def revoke_all(self) -> None:
        self.tokens.clear()
        self.invite = None

    def purge_expired(self) -> None:
        now = time.time()
        for k, t in list(self.tokens.items()):
            if t.expires is not None and now > t.expires:
                del self.tokens[k]

    # ---- brute-force protection --------------------------------------------------
    def login_blocked(self, ip: str) -> int:
        """Seconds the caller must wait (0 = allowed)."""
        now = time.time()
        fails = [t for t in self._fails.get(ip, []) if now - t < LOGIN_WINDOW]
        self._fails[ip] = fails
        if len(fails) >= LOGIN_MAX_FAILS:
            return int(LOGIN_WINDOW - (now - fails[0])) + 1
        return 0

    def record_fail(self, ip: str) -> None:
        self._fails.setdefault(ip, []).append(time.time())

    def clear_fails(self, ip: str) -> None:
        self._fails.pop(ip, None)
