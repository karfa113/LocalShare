"""End-to-end tests against a REAL server process over real TCP sockets.

These cover what in-process ASGI tests cannot: server memory under large transfers,
concurrent streams, client disconnects (RST mid-stream), and shutdown behaviour.
"""
import hashlib
import http.client
import json
import os
import random
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil
import pytest

from conftest import H, make_file, sparse_file

BACKEND = Path(__file__).resolve().parent.parent


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Live:
    def __init__(self, tmp: Path):
        self.port = free_port()
        self.tmp = tmp
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "app", "--port", str(self.port), "--no-browser", "--data-dir", str(tmp / "data")],
            cwd=BACKEND, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        self.ps = psutil.Process(self.proc.pid)
        for _ in range(100):
            try:
                if self.req("GET", "/api/health")[0] == 200:
                    return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("server did not start: " + self.proc.stdout.read().decode(errors="replace"))

    def req(self, method, path, body=None, port=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", port or self.port, timeout=30)
        hdrs = {"x-localshare": "1", **(headers or {})}
        data = None
        if body is not None:
            data = json.dumps(body)
            hdrs["content-type"] = "application/json"
        c.request(method, path, data, hdrs)
        r = c.getresponse()
        raw = r.read()
        c.close()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw

    def share(self, path: Path) -> str:
        st, body = self.req("POST", "/api/shares/files", {"paths": [str(path)]})
        assert st == 200, body
        return (body["added"] or body["duplicates"])[0]["file_id"]

    def rss(self) -> int:
        return self.ps.memory_info().rss

    def open_handles(self, path: Path) -> int:
        real = os.path.realpath(path)
        return sum(1 for f in self.ps.open_files() if os.path.realpath(f.path) == real)

    def close(self):
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


@pytest.fixture
def live(tmp_path):
    srv = Live(tmp_path)
    yield srv
    srv.close()


def raw_get(port: int, path: str, extra: str = "") -> socket.socket:
    s = socket.create_connection(("127.0.0.1", port), timeout=15)
    s.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n{extra}\r\n".encode())
    return s


def test_memory_stays_bounded_while_streaming_1gib(live, tmp_path):
    fid = live.share(sparse_file(tmp_path / "huge.bin", 1024**3))
    base = live.rss()
    peak, total = base, 0
    c = http.client.HTTPConnection("127.0.0.1", live.port, timeout=60)
    c.request("GET", f"/api/files/{fid}/download")
    r = c.getresponse()
    assert r.status == 200 and int(r.getheader("content-length")) == 1024**3
    n = 0
    while True:
        chunk = r.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        n += 1
        if n % 32 == 0:
            peak = max(peak, live.rss())
    c.close()
    assert total == 1024**3
    growth = (peak - base) / 1e6
    assert growth < 80, f"server RSS grew {growth:.0f} MB while streaming 1 GiB"


def test_many_simultaneous_streams_of_different_files_are_independent_and_correct(live, tmp_path):
    rng = random.Random(7)
    blobs, ids = {}, {}
    for i in range(4):
        data = rng.randbytes(3 * 1024 * 1024 + i * 77)
        p = make_file(tmp_path / f"f{i}.mp4", data)
        blobs[i], ids[i] = data, live.share(p)
    errors: list[str] = []

    def worker(wid: int):
        r = random.Random(wid)
        try:
            for _ in range(6):
                i = r.randrange(4)
                data = blobs[i]
                a = r.randrange(len(data))
                b = min(len(data) - 1, a + r.randrange(1, 1_500_000))
                c = http.client.HTTPConnection("127.0.0.1", live.port, timeout=30)
                c.request("GET", f"/api/files/{ids[i]}/stream", headers={"Range": f"bytes={a}-{b}"})
                resp = c.getresponse()
                body = resp.read()
                c.close()
                if resp.status != 206 or body != data[a:b + 1]:
                    errors.append(f"w{wid} file{i} {a}-{b} status={resp.status} len={len(body)}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"w{wid}: {e!r}")

    threads = [threading.Thread(target=worker, args=(w,)) for w in range(16)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    assert not errors, errors[:5]
    st, sessions = live.req("GET", "/api/sessions")
    assert st == 200 and len(sessions["sessions"]) >= 1
    assert live.req("GET", "/api/health")[0] == 200


def test_client_reset_mid_stream_releases_file_handle_and_ends_session(live, tmp_path):
    p = sparse_file(tmp_path / "movie.mkv", 4 * 1024**3)
    fid = live.share(p)
    s = raw_get(live.port, f"/api/files/{fid}/stream")
    got = b""
    while len(got) < 300_000:
        got += s.recv(65536)
    assert got.startswith(b"HTTP/1.1 200")
    assert live.open_handles(p) == 1  # held open while streaming
    s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # close() => TCP RST (device lost Wi-Fi)
    s.close()
    deadline = time.time() + 5
    while time.time() < deadline and live.open_handles(p):
        time.sleep(0.1)
    assert live.open_handles(p) == 0, "file handle leaked after client disconnect"
    # session is reported ended after the grace period (seeks reopen connections)
    deadline = time.time() + 20
    while time.time() < deadline:
        _, act = live.req("GET", "/api/sessions?active=true")
        if not act["sessions"]:
            break
        time.sleep(0.5)
    assert not act["sessions"], "streaming session never ended"
    assert live.req("GET", "/api/health")[0] == 200


def test_many_abandoned_connections_do_not_leak_descriptors(live, tmp_path):
    p = sparse_file(tmp_path / "v.mp4", 2 * 1024**3)
    fid = live.share(p)
    before = live.ps.num_fds()
    for _ in range(40):
        s = raw_get(live.port, f"/api/files/{fid}/stream", "Range: bytes=0-\r\n")
        s.recv(4096)
        s.close()
    time.sleep(2)
    assert live.open_handles(p) == 0
    assert live.ps.num_fds() <= before + 3


def test_seek_pattern_like_a_video_player(live, tmp_path):
    data = random.Random(1).randbytes(2_000_000)
    fid = live.share(make_file(tmp_path / "v.mp4", data))
    for a in (0, 1_500_000, 400_000, 1_999_990, 12):
        st, body = live.req("GET", f"/api/files/{fid}/stream", headers={"Range": f"bytes={a}-"})
        assert st == 206 and body == data[a:]


def test_stopping_sharing_aborts_streams_and_closes_the_listener(live, tmp_path):
    assert live.req("PUT", "/api/settings", {"bind_mode": "local"})[0] == 200
    p = sparse_file(tmp_path / "long.mkv", 8 * 1024**3)
    fid = live.share(p)
    st, status = live.req("POST", "/api/server/start", {"port": 0})
    assert st == 200 and status["sharing"], status
    sport = status["port"]
    assert sport != live.port
    assert live.req("GET", "/api/health", port=sport)[0] == 200
    s = raw_get(sport, f"/api/files/{fid}/stream")
    got = b""
    while len(got) < 200_000:
        got += s.recv(65536)
    t0 = time.time()
    assert live.req("POST", "/api/server/stop")[0] == 200
    assert time.time() - t0 < 10
    s.settimeout(10)
    try:
        while s.recv(1 << 20):
            pass
    except OSError:
        pass
    s.close()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", sport), timeout=2)  # port is closed again
    assert live.open_handles(p) == 0
    assert live.req("GET", "/api/server/status")[1]["sharing"] is False
    assert live.req("GET", "/api/health")[0] == 200  # the host UI itself keeps running


def test_port_in_use_is_reported_cleanly_and_state_stays_consistent(live):
    live.req("PUT", "/api/settings", {"bind_mode": "local"})
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen()
    busy = blocker.getsockname()[1]
    st, body = live.req("POST", "/api/server/start", {"port": busy})
    assert st == 409 and body["error"]["code"] == "port_unavailable" and str(busy) in body["error"]["message"]
    assert live.req("GET", "/api/server/status")[1]["sharing"] is False
    blocker.close()
    st, body = live.req("POST", "/api/server/start", {"port": busy})
    assert st == 200 and body["port"] == busy
    live.req("POST", "/api/server/stop")


def test_change_port_via_restart(live):
    live.req("PUT", "/api/settings", {"bind_mode": "local"})
    _, a = live.req("POST", "/api/server/start", {"port": 0})
    _, b = live.req("POST", "/api/server/restart", {"port": 0})
    assert b["sharing"] and b["url"] and b["port"] != 0
    assert live.req("GET", "/api/health", port=b["port"])[0] == 200
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", a["port"]), timeout=1) if a["port"] != b["port"] else (_ for _ in ()).throw(OSError())
    live.req("POST", "/api/server/stop")


def test_closing_the_host_process_stops_sharing(live):
    live.req("PUT", "/api/settings", {"bind_mode": "local"})
    _, s = live.req("POST", "/api/server/start", {"port": 0})
    sport = s["port"]
    live.proc.terminate()
    live.proc.wait(15)
    for p in (sport, live.port):
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", p), timeout=1)


@pytest.mark.skipif(not (BACKEND.parent / "frontend" / "dist" / "index.html").exists(), reason="web UI not built")
@pytest.mark.parametrize("target", [
    "/../../../../../../etc/passwd", "/%2e%2e/%2e%2e/%2e%2e/etc/passwd", "/assets/../../../../../etc/passwd",
    "/assets/%2e%2e/%2e%2e/%2e%2e/%2e%2e/etc/passwd", "//etc/passwd", "/..%2f..%2f..%2fetc%2fpasswd", "/assets/..%5c..%5cetc/passwd",
    "/api/files/..%2f..%2fetc%2fpasswd/stream", "/api/files/%2e%2e%2f%2e%2e%2fetc%2fpasswd/download",
])
def test_raw_path_traversal_against_static_and_api_routes(live, target):
    """Sent over a raw socket so NOTHING normalises the path on the way in."""
    s = socket.create_connection(("127.0.0.1", live.port), timeout=10)
    s.sendall(f"GET {target} HTTP/1.1\r\nHost: 127.0.0.1:{live.port}\r\nConnection: close\r\n\r\n".encode())
    data = b""
    while chunk := s.recv(65536):
        data += chunk
    s.close()
    assert b"root:" not in data and b"/bin/bash" not in data, target
    status = int(data.split(b" ", 2)[1])
    assert status in (200, 400, 404, 422), (target, status)
    if status == 200:
        assert b"<title>LocalShare" in data  # only ever the SPA shell, never a file from disk
