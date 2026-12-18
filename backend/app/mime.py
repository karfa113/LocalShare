"""MIME detection and file categories."""
from __future__ import annotations

import mimetypes

_EXTRA = {
    ".mkv": "video/x-matroska",
    ".mka": "audio/x-matroska",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".m4v": "video/x-m4v",
    ".mp4": "video/mp4",
    ".avi": "video/x-msvideo",
    ".ts": "video/mp2t",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".opus": "audio/ogg",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".heic": "image/heic",
    ".svg": "image/svg+xml",
    ".vtt": "text/vtt",
    ".srt": "application/x-subrip",
    ".pdf": "application/pdf",
    ".md": "text/markdown",
    ".epub": "application/epub+zip",
    ".7z": "application/x-7z-compressed",
    ".apk": "application/vnd.android.package-archive",
}
for _ext, _mime in _EXTRA.items():
    mimetypes.add_type(_mime, _ext)

DOC_MIMES = {
    "application/pdf",
    "application/msword",
    "application/rtf",
    "application/epub+zip",
}
ARCHIVE_EXT = {"zip", "rar", "7z", "tar", "gz", "bz2", "xz", "tgz", "iso"}

# What the /stream endpoint may serve *inline* to a browser.  Everything else
# (notably text/html, scripts, xml) is forced to download so a shared file can
# never run script in the LocalShare origin.
INLINE_SAFE_PREFIXES = ("video/", "audio/", "image/")
INLINE_SAFE_EXACT = {"application/pdf", "text/plain", "text/vtt", "text/markdown"}

CATEGORIES = ("video", "audio", "image", "document", "archive", "other")


def guess_mime(filename: str) -> str:
    mime, _ = mimetypes.guess_type(filename, strict=False)
    return mime or "application/octet-stream"


def category_of(mime: str, ext: str) -> str:
    ext = ext.lower().lstrip(".")
    if mime.startswith("video/"):
        return "video"
    if mime.startswith("audio/"):
        return "audio"
    if mime.startswith("image/"):
        return "image"
    if mime in DOC_MIMES or mime.startswith("text/") or "officedocument" in mime or ext in {"doc", "docx", "xls", "xlsx", "ppt", "pptx", "odt", "ods", "txt", "md", "csv"}:
        return "document"
    if ext in ARCHIVE_EXT or "zip" in mime or "compressed" in mime:
        return "archive"
    return "other"


def is_inline_safe(mime: str) -> bool:
    return mime in INLINE_SAFE_EXACT or mime.startswith(INLINE_SAFE_PREFIXES)


def playback_hint(mime: str, ext: str) -> dict:
    """Server-side *hint* about browser support.  The browser has the final say
    (the frontend checks canPlayType and distinguishes container vs codec)."""
    ext = ext.lower().lstrip(".")
    cat = category_of(mime, ext)
    if cat not in ("video", "audio"):
        return {"playable": cat in ("image", "document"), "note": None}
    widely = {"mp4", "m4v", "webm", "mp3", "m4a", "aac", "wav", "ogg", "opus"}
    maybe = {"mkv", "mov", "flac", "mka"}
    if ext in widely:
        return {"playable": True, "note": "Container is widely supported; codec support still depends on the browser."}
    if ext in maybe:
        return {"playable": None, "note": f".{ext} support varies by browser and by the codecs inside the file."}
    return {"playable": False, "note": f".{ext} is not a container browsers normally play. Download it instead."}
