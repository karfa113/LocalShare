"""Local QR code generation (pure Python via segno – no external API)."""
from __future__ import annotations

import io

import segno


def qr_png(text: str, scale: int = 8, border: int = 4) -> bytes:
    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="png", scale=scale, border=border, dark="#0f2a1e", light="#f5ecd7")
    return buf.getvalue()


def qr_svg(text: str, scale: int = 8, border: int = 4) -> bytes:
    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=scale, border=border, dark="#0f2a1e", light="#f5ecd7", xmldecl=False)
    return buf.getvalue()
