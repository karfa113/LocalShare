"""HTTP Range semantics, large files and bounded memory."""
import hashlib
import os

import pytest

from app.streaming import make_etag, parse_range
from conftest import make_file, share_file, sparse_file

# ---- pure parser ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "header,size,expect",
    [
        (None, 100, (200, 0, 99)),
        ("bytes=0-9", 100, (206, 0, 9)),
        ("bytes=10-", 100, (206, 10, 99)),
        ("bytes=-5", 100, (206, 95, 99)),
        ("bytes=-500", 100, (206, 0, 99)),  # suffix longer than file -> whole file
        ("bytes=90-500", 100, (206, 90, 99)),  # end clamped
        ("bytes=0-0", 100, (206, 0, 0)),
        ("bytes=100-", 100, (416, 0, 0)),
        ("bytes=500-600", 100, (416, 0, 0)),
        ("bytes=50-10", 100, (416, 0, 0)),
        ("bytes=-0", 100, (416, 0, 0)),
        ("bytes=-", 100, (416, 0, 0)),
        ("bytes=abc", 100, (416, 0, 0)),
        ("bytes=0-1,5-6", 100, (200, 0, 99)),  # multi-range: ignored, full body is legal
        ("items=0-5", 100, (200, 0, 99)),  # unknown unit ignored
        ("bytes=0-", 0, (416, 0, 0)),
        (None, 0, (200, 0, 0)),
        ("bytes=4294967296-4294967299", 10**10, (206, 4294967296, 4294967299)),
    ],
)
def test_parse_range(header, size, expect):
    p = parse_range(header, size)
    assert (p.status, p.start, p.end) == expect


# ---- over HTTP ---------------------------------------------------------------------------------
@pytest.fixture
def media(env):
    data = bytes(range(256)) * 40  # 10 240 bytes, every byte position distinguishable
    p = make_file(env.media / "clip.mp4", data)
    return env, share_file(env, p), data


def test_full_request_is_200_with_accept_ranges(media):
    env, fid, data = media
    r = env.host.get(f"/api/files/{fid}/stream")
    assert r.status_code == 200 and r.content == data
    assert r.headers["accept-ranges"] == "bytes"
    assert r.headers["content-length"] == str(len(data))
    assert r.headers["content-type"].startswith("video/mp4")
    assert r.headers["content-disposition"].startswith("inline")
    assert "content-range" not in r.headers


def test_partial_content_206_headers_and_body(media):
    env, fid, data = media
    r = env.host.get(f"/api/files/{fid}/stream", headers={"Range": "bytes=100-199"})
    assert r.status_code == 206
    assert r.headers["content-range"] == f"bytes 100-199/{len(data)}"
    assert r.headers["content-length"] == "100"
    assert r.content == data[100:200]


def test_open_ended_and_suffix_ranges(media):
    env, fid, data = media
    r = env.host.get(f"/api/files/{fid}/stream", headers={"Range": "bytes=10000-"})
    assert r.status_code == 206 and r.content == data[10000:]
    r = env.host.get(f"/api/files/{fid}/stream", headers={"Range": "bytes=-16"})
    assert r.status_code == 206 and r.content == data[-16:]
    assert r.headers["content-range"] == f"bytes {len(data) - 16}-{len(data) - 1}/{len(data)}"


@pytest.mark.parametrize("rng", ["bytes=20000-", "bytes=10240-10250", "bytes=9-3", "bytes=-0", "bytes=x-y"])
def test_invalid_ranges_return_416_with_content_range(media, rng):
    env, fid, data = media
    r = env.host.get(f"/api/files/{fid}/stream", headers={"Range": rng})
    assert r.status_code == 416
    assert r.headers["content-range"] == f"bytes */{len(data)}"


def test_head_returns_headers_without_body(media):
    env, fid, data = media
    r = env.host.head(f"/api/files/{fid}/stream")
    assert r.status_code == 200 and r.content == b""
    assert r.headers["content-length"] == str(len(data))
    r = env.host.head(f"/api/files/{fid}/stream", headers={"Range": "bytes=0-9"})
    assert r.status_code == 206 and r.headers["content-length"] == "10"


def test_if_range_with_stale_validator_falls_back_to_full_200(media):
    env, fid, data = media
    etag = env.host.head(f"/api/files/{fid}/stream").headers["etag"]
    ok = env.host.get(f"/api/files/{fid}/stream", headers={"Range": "bytes=0-9", "If-Range": etag})
    assert ok.status_code == 206
    stale = env.host.get(f"/api/files/{fid}/stream", headers={"Range": "bytes=0-9", "If-Range": '"stale"'})
    assert stale.status_code == 200 and len(stale.content) == len(data)


def test_etag_conditional_request(media):
    env, fid, _ = media
    etag = env.host.head(f"/api/files/{fid}/stream").headers["etag"]
    assert env.host.get(f"/api/files/{fid}/stream", headers={"If-None-Match": etag}).status_code == 304


def test_empty_file(env):
    fid = share_file(env, make_file(env.media / "empty.bin", b""))
    r = env.host.get(f"/api/files/{fid}/stream")
    assert r.status_code == 200 and r.content == b"" and r.headers["content-length"] == "0"
    assert env.host.get(f"/api/files/{fid}/stream", headers={"Range": "bytes=0-"}).status_code == 416


def test_download_is_attachment_with_utf8_filename(env):
    fid = share_file(env, make_file(env.media / "café \"quoted\".mp4", b"zz"))
    r = env.host.get(f"/api/files/{fid}/download")
    cd = r.headers["content-disposition"]
    assert cd.startswith("attachment;") and "filename*=UTF-8''caf%C3%A9%20%22quoted%22.mp4" in cd
    assert '"quoted"' not in cd.split("filename*")[0]  # raw quote would break the ASCII fallback
    assert r.content == b"zz"


def test_range_works_on_download_endpoint_too(media):
    env, fid, data = media
    r = env.host.get(f"/api/files/{fid}/download", headers={"Range": "bytes=5-9"})
    assert r.status_code == 206 and r.content == data[5:10]


# ---- large files -----------------------------------------------------------------------------------
def test_multi_gigabyte_file_range_beyond_4gib(env):
    size = 5 * 1024**3 + 123
    marker = b"LOCALSHARE-MARKER"
    p = sparse_file(env.media / "huge.mkv", size, marker_at=size - 1000, marker=marker)
    fid = share_file(env, p)
    meta = env.host.get(f"/api/files/{fid}/metadata").json()
    assert meta["size"] == size
    r = env.host.get(f"/api/files/{fid}/stream", headers={"Range": f"bytes={size - 1000}-{size - 1000 + len(marker) - 1}"})
    assert r.status_code == 206 and r.content == marker
    assert r.headers["content-range"] == f"bytes {size - 1000}-{size - 1000 + len(marker) - 1}/{size}"
    r = env.host.get(f"/api/files/{fid}/stream", headers={"Range": f"bytes={size}-"})
    assert r.status_code == 416
    r = env.host.get(f"/api/files/{fid}/stream", headers={"Range": "bytes=-4"})
    assert r.content == b"\x00" * 4
