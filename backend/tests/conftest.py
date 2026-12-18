import os
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.main import create_app  # noqa: E402

H = {"x-localshare": "1"}  # CSRF header every mutating request must carry
LAN_IP = "192.0.2.50"  # TEST-NET-1: never one of this machine's own addresses


@pytest.fixture
def env(tmp_path):
    """A running app. `host` is a loopback caller; `lan()` makes a LAN-device caller."""
    app = create_app(data_dir=tmp_path / "data")
    host = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 40000))
    host.__enter__()

    def lan(ip: str = LAN_IP) -> TestClient:
        return TestClient(app, base_url="http://192.0.2.1:8000", client=(ip, 51000))

    class Env:
        pass

    e = Env()
    e.app, e.host, e.lan, e.state, e.tmp = app, host, lan, app.state.ls, tmp_path
    e.media = tmp_path / "media"
    e.media.mkdir()
    yield e
    host.__exit__(None, None, None)


def make_file(path: Path, data: bytes = b"hello world") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def share_file(env, path: Path) -> str:
    r = env.host.post("/api/shares/files", json={"paths": [str(path)]}, headers=H)
    assert r.status_code == 200, r.text
    return (r.json()["added"] or r.json()["duplicates"])[0]["file_id"]


def share_folder(env, path: Path) -> dict:
    r = env.host.post("/api/shares/folders", json={"paths": [str(path)]}, headers=H)
    assert r.status_code == 200, r.text
    return (r.json()["added"] or r.json()["duplicates"])[0]


def start_local_sharing(env) -> int:
    """Start a real listener on loopback with an OS-chosen port; returns the port."""
    assert env.host.put("/api/settings", json={"bind_mode": "local"}, headers=H).status_code == 200
    r = env.host.post("/api/server/start", json={"port": 0}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()["port"]


def sparse_file(path: Path, size: int, marker_at: int | None = None, marker: bytes = b"") -> Path:
    with open(path, "wb") as f:
        f.truncate(size)
        if marker_at is not None:
            f.seek(marker_at)
            f.write(marker)
    return path


def open_fds_for(path: Path) -> int:
    import psutil

    target = os.path.realpath(path)
    return sum(1 for f in psutil.Process().open_files() if os.path.realpath(f.path) == target)
