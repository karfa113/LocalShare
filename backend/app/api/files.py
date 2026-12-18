"""File metadata, streaming, download, thumbnails and subtitles."""
from __future__ import annotations

import asyncio
import io
import re
from collections import OrderedDict
from email.utils import formatdate

from fastapi import APIRouter, Request
from fastapi.responses import Response

from ..mime import category_of, is_inline_safe
from ..registry import ShareError
from ..streaming import RangeFileResponse, content_disposition, if_range_ok, make_etag, parse_range
from .deps import Host, State, client_ip, is_host

router = APIRouter(prefix="/api/files", tags=["files"])

SVG_CSP = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
THUMB_MAX_SOURCE = 60 * 1024 * 1024
_thumbs: "OrderedDict[tuple, bytes]" = OrderedDict()
_THUMB_CACHE_MAX = 300


async def _serve(request: Request, file_id: str, kind: str, disposition: str) -> Response:
    st = request.app.state.ls
    reg = st.registry
    f = reg.lookup(file_id)
    stat = await asyncio.to_thread(reg.check_readable, f)
    size = stat.st_size
    etag = make_etag(size, stat.st_mtime)
    range_header = request.headers.get("range")
    if range_header and not if_range_ok(request.headers.get("if-range"), etag, stat.st_mtime):
        range_header = None
    plan = parse_range(range_header, size)
    headers = {
        "Accept-Ranges": "bytes",
        "ETag": etag,
        "Last-Modified": formatdate(stat.st_mtime, usegmt=True),
        "Content-Disposition": content_disposition(disposition, f.name),
        "Cache-Control": "private, no-cache",
    }
    if f.mime == "image/svg+xml":
        headers["Content-Security-Policy"] = SVG_CSP
    if plan.status == 416:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"})
    if plan.status == 206:
        headers["Content-Range"] = f"bytes {plan.start}-{plan.end}/{size}"
    if request.headers.get("if-none-match") == etag and plan.status == 200:
        return Response(status_code=304, headers={"ETag": etag})
    media = f.mime + ("; charset=utf-8" if f.mime.startswith("text/") else "")
    handle = st.tracker.open_stream(client_ip(request), is_host(request), f.id, f.name, kind, size)
    return RangeFileResponse(f.path, plan, headers, handle, media, head_only=request.method == "HEAD")


@router.get("/{file_id}/metadata")
async def metadata(file_id: str, st=State):
    f = st.registry.lookup(file_id)
    await asyncio.to_thread(st.registry.check_readable, f)
    return st.registry.metadata(f)


@router.head("/{file_id}/stream", include_in_schema=False)
@router.get("/{file_id}/stream", summary="Stream a file (HTTP Range supported)")
async def stream(file_id: str, request: Request):
    f = request.app.state.ls.registry.lookup(file_id)
    disposition = "inline" if is_inline_safe(f.mime) else "attachment"
    return await _serve(request, file_id, "stream", disposition)


@router.head("/{file_id}/download", include_in_schema=False)
@router.get("/{file_id}/download", summary="Download a file as an attachment (HTTP Range supported)")
async def download(file_id: str, request: Request):
    return await _serve(request, file_id, "download", "attachment")


@router.delete("/{file_id}")
async def unshare(file_id: str, st=Host):
    st.registry.unshare_file(file_id)
    return {"ok": True}


# ---- thumbnails ----------------------------------------------------------------------------
def _make_thumb(path: str, size: int) -> bytes:
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = 120_000_000
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        im.thumbnail((size, size))
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (245, 236, 215))
            bg.paste(im, mask=im.split()[3])
            im = bg
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=78)
        return buf.getvalue()


@router.get("/{file_id}/thumbnail")
async def thumbnail(file_id: str, request: Request, size: int = 320):
    st = request.app.state.ls
    f = st.registry.lookup(file_id)
    if category_of(f.mime, f.ext) != "image" or f.mime in ("image/svg+xml", "image/heic", "image/avif"):
        raise ShareError(404, "no_thumbnail", "No thumbnail for this file type")
    stat = await asyncio.to_thread(st.registry.check_readable, f)
    if stat.st_size > THUMB_MAX_SOURCE:
        raise ShareError(404, "no_thumbnail", "File too large for a thumbnail")
    size = max(64, min(size, 800))
    key = (f.id, stat.st_mtime, stat.st_size, size)
    data = _thumbs.get(key)
    if data is None:
        try:
            data = await asyncio.to_thread(_make_thumb, f.path, size)
        except Exception:
            raise ShareError(404, "no_thumbnail", "Could not decode this image")
        _thumbs[key] = data
        while len(_thumbs) > _THUMB_CACHE_MAX:
            _thumbs.popitem(last=False)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


# ---- subtitles (SRT -> WebVTT so <track> works everywhere) --------------------------------------
_TS = re.compile(r"(\d{2}:\d{2}:\d{2}),(\d{3})")


@router.get("/{file_id}/subtitle.vtt")
async def subtitle(file_id: str, request: Request):
    st = request.app.state.ls
    f = st.registry.lookup(file_id)
    if f.ext not in ("srt", "vtt"):
        raise ShareError(404, "not_subtitle", "Not a subtitle file")
    stat = await asyncio.to_thread(st.registry.check_readable, f)
    if stat.st_size > 2 * 1024 * 1024:
        raise ShareError(413, "too_large", "Subtitle file is too large")

    def read() -> str:
        raw = open(f.path, "rb").read()
        for enc in ("utf-8-sig", "utf-16", "cp1252"):
            try:
                return raw.decode(enc)
            except UnicodeError:
                continue
        return raw.decode("utf-8", "replace")

    text = await asyncio.to_thread(read)
    if f.ext == "srt":
        text = "WEBVTT\n\n" + _TS.sub(r"\1.\2", text.replace("\r\n", "\n"))
    return Response(text, media_type="text/vtt; charset=utf-8")
