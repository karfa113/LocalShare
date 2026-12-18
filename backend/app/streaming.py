"""Streaming engine: RFC 9110 Range handling and a disconnect-safe file response.

* Reads the original file in bounded chunks (never the whole file).
* Blocking file I/O runs in worker threads so the event loop is never blocked.
* Detects client disconnects (uvicorn silently discards writes after one) so the
  file handle is released immediately instead of reading to EOF.
* Applies back-pressure (send() awaits the transport) and aborts stalled clients.
"""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from email.utils import formatdate
from urllib.parse import quote

from starlette.responses import Response

CHUNK_SIZE = 256 * 1024
WRITE_STALL_TIMEOUT = 120.0

_RANGE_RE = re.compile(r"^\s*bytes\s*=\s*(\d*)\s*-\s*(\d*)\s*$", re.I)


@dataclass
class RangePlan:
    status: int  # 200, 206 or 416
    start: int
    end: int  # inclusive
    size: int

    @property
    def length(self) -> int:
        if self.status == 416 or self.size == 0:
            return 0
        return self.end - self.start + 1


def make_etag(size: int, mtime: float) -> str:
    return f'"{size:x}-{int(mtime * 1000):x}"'


def parse_range(header: str | None, size: int) -> RangePlan:
    """Single-range support (what browsers use).  Multi-range -> full 200, which RFC 9110 permits."""
    full = RangePlan(200, 0, max(size - 1, 0), size)
    if not header:
        return full
    h = header.strip()
    if not h.lower().startswith("bytes"):
        return full  # unknown range unit: ignore
    if "," in h:
        return full
    m = _RANGE_RE.match(h)
    if not m:
        return RangePlan(416, 0, 0, size)
    a, b = m.group(1), m.group(2)
    if a == "" and b == "":
        return RangePlan(416, 0, 0, size)
    if size == 0:
        return RangePlan(416, 0, 0, size)
    if a == "":  # suffix: last N bytes
        n = int(b)
        if n == 0:
            return RangePlan(416, 0, 0, size)
        return RangePlan(206, max(size - n, 0), size - 1, size)
    start = int(a)
    if start >= size:
        return RangePlan(416, 0, 0, size)
    end = size - 1 if b == "" else min(int(b), size - 1)
    if end < start:
        return RangePlan(416, 0, 0, size)
    return RangePlan(206, start, end, size)


def if_range_ok(if_range: str | None, etag: str, mtime: float) -> bool:
    """If-Range: honour Range only when the validator still matches."""
    if not if_range:
        return True
    v = if_range.strip()
    if v.startswith('"') or v.startswith("W/"):
        return v == etag
    return v == formatdate(mtime, usegmt=True)


def content_disposition(kind: str, filename: str) -> str:
    safe = filename.replace("\r", " ").replace("\n", " ").replace("\x00", "")
    ascii_name = re.sub(r'[^\x20-\x7e]', "_", safe).replace('"', "'").replace("\\", "_") or "file"
    return f"{kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(safe, safe='')}"


class RangeFileResponse(Response):
    """Streams [start, end] of a file.  `handle` is a tracking.StreamHandle."""

    def __init__(self, path: str, plan: RangePlan, headers: dict[str, str], handle, media_type: str, head_only: bool = False):
        super().__init__(content=None, status_code=plan.status, headers=headers, media_type=media_type)
        self.path, self.plan, self.handle, self.head_only = path, plan, handle, head_only
        self.headers["content-length"] = str(plan.length)

    async def __call__(self, scope, receive, send) -> None:
        handle, plan = self.handle, self.plan
        disconnected = asyncio.Event()

        async def watch_disconnect() -> None:
            try:
                while True:
                    msg = await receive()
                    if msg["type"] == "http.disconnect":
                        disconnected.set()
                        return
            except asyncio.CancelledError:
                raise
            except Exception:
                disconnected.set()

        watcher = asyncio.create_task(watch_disconnect())
        f = None
        try:
            await send({"type": "http.response.start", "status": self.status_code, "headers": self.raw_headers})
            if self.head_only or plan.length == 0:
                await send({"type": "http.response.body", "body": b"", "more_body": False})
                return
            f = await asyncio.to_thread(open, self.path, "rb")
            if plan.start:
                await asyncio.to_thread(f.seek, plan.start)
            remaining = plan.length
            while remaining > 0:
                if disconnected.is_set() or handle.revoked:
                    return  # abort: client went away or sharing stopped
                chunk = await asyncio.to_thread(f.read, min(CHUNK_SIZE, remaining))
                if not chunk:
                    return  # file shrank underneath us; closing the connection signals the truncation
                remaining -= len(chunk)
                await asyncio.wait_for(
                    send({"type": "http.response.body", "body": chunk, "more_body": remaining > 0}),
                    timeout=WRITE_STALL_TIMEOUT,
                )
                handle.add_bytes(len(chunk))
        except (asyncio.TimeoutError, OSError):
            pass  # stalled/reset client or I/O error mid-stream: just release resources
        finally:
            watcher.cancel()
            if f is not None:
                try:
                    f.close()
                except OSError:
                    pass
            handle.close()
