"""SQLite persistence: settings, registered share roots and per-file exclusions.

Only *references* are stored (absolute path of a shared file/folder on the host).
File contents are never copied.  Clients never see these paths.
"""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

DEFAULT_SETTINGS: dict[str, Any] = {
    "port": 8000,
    "bind_mode": "lan",  # lan = loopback + selected LAN IP | all = 0.0.0.0 | local = loopback only
    "interface": "",  # preferred interface name, "" = automatic
    "auth_enabled": False,
    "password_hash": "",
    "session_timeout_minutes": 480,
    "auto_start_sharing": False,
    "allow_symlinks": False,  # follow symlinks that point outside a shared folder
    "include_hidden": False,
    "default_download": "inline",  # inline | download (what a click on a file does)
    "allow_public_bind": False,  # allow binding to a non-private (public) address
}


def default_data_dir() -> Path:
    env = os.environ.get("LOCALSHARE_DATA")
    if env:
        return Path(env)
    return Path.home() / ".localshare"


class Store:
    def __init__(self, data_dir: Path | str | None = None):
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.data_dir / "localshare.db", check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS shares (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, path TEXT NOT NULL, added REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS exclusions (file_id TEXT PRIMARY KEY);
            """
        )
        self._db.commit()
        self._cache: dict[str, Any] = {}
        for k, v in self._db.execute("SELECT key, value FROM settings"):
            self._cache[k] = json.loads(v)
        if "_secret" not in self._cache:
            self._put("_secret", secrets.token_hex(32))

    # ---- settings -----------------------------------------------------
    def _put(self, key: str, value: Any) -> None:
        with self._lock:
            self._cache[key] = value
            self._db.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)),
            )
            self._db.commit()

    def get(self, key: str) -> Any:
        with self._lock:
            if key in self._cache:
                return self._cache[key]
            return DEFAULT_SETTINGS.get(key)

    def set(self, key: str, value: Any) -> None:
        if key not in DEFAULT_SETTINGS:
            raise KeyError(key)
        self._put(key, value)

    def all_settings(self) -> dict[str, Any]:
        return {k: self.get(k) for k in DEFAULT_SETTINGS}

    @property
    def secret(self) -> bytes:
        return bytes.fromhex(self._cache["_secret"])

    # ---- shares -------------------------------------------------------
    def add_share(self, share_id: str, kind: str, path: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR IGNORE INTO shares(id,kind,path,added) VALUES(?,?,?,?)",
                (share_id, kind, path, time.time()),
            )
            self._db.commit()

    def remove_share(self, share_id: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM shares WHERE id=?", (share_id,))
            self._db.commit()

    def clear_shares(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM shares")
            self._db.execute("DELETE FROM exclusions")
            self._db.commit()

    def list_shares(self) -> list[tuple[str, str, str, float]]:
        with self._lock:
            return list(self._db.execute("SELECT id,kind,path,added FROM shares ORDER BY added, rowid"))

    # ---- exclusions (files removed from a folder share) -----------------
    def exclusions(self) -> set[str]:
        with self._lock:
            return {r[0] for r in self._db.execute("SELECT file_id FROM exclusions")}

    def add_exclusion(self, file_id: str) -> None:
        with self._lock:
            self._db.execute("INSERT OR IGNORE INTO exclusions(file_id) VALUES(?)", (file_id,))
            self._db.commit()

    def clear_exclusions(self, ids: set[str] | None = None) -> None:
        with self._lock:
            if ids is None:
                self._db.execute("DELETE FROM exclusions")
            else:
                self._db.executemany("DELETE FROM exclusions WHERE file_id=?", [(i,) for i in ids])
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()
