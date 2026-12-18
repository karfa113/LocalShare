# -*- mode: python ; coding: utf-8 -*-
# Build:  python desktop/build.py      (builds the web UI first, then runs PyInstaller with this spec)
from pathlib import Path

root = Path(SPECPATH).parent
a = Analysis(
    [str(root / "desktop" / "entry.py")],
    pathex=[str(root / "backend")],
    datas=[(str(root / "frontend" / "dist"), "static")],   # the web UI is bundled: no internet needed at run time
    hiddenimports=[
        "uvicorn.logging", "uvicorn.loops.auto", "uvicorn.loops.asyncio", "uvicorn.protocols.http.auto", "uvicorn.protocols.http.h11_impl",
        "uvicorn.protocols.websockets.auto", "uvicorn.protocols.websockets.websockets_impl", "uvicorn.lifespan.on", "uvicorn.lifespan.off",
        "zeroconf", "zeroconf._utils.ipaddress", "zeroconf._handlers.answers",
    ],
    excludes=["tkinter.test", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="LocalShare", console=True, upx=False)
