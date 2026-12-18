"""Command line launcher:  python -m app  (or the PyInstaller binary)."""
from __future__ import annotations

import argparse
import asyncio
import socket
import sys
import threading
import webbrowser

import uvicorn

from .main import create_app


def free_port(preferred: int) -> int:
    for p in [preferred] + list(range(preferred + 1, preferred + 50)):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise SystemExit(f"No free port near {preferred}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="localshare", description="Share local files over your LAN without uploading them anywhere.")
    ap.add_argument("--port", type=int, default=8000, help="host-UI (loopback) port and default sharing port")
    ap.add_argument("--data-dir", help="where settings are stored (default ~/.localshare, or $LOCALSHARE_DATA)")
    ap.add_argument("--no-browser", action="store_true", help="do not open the host UI in a browser")
    ap.add_argument("--share", action="append", default=[], metavar="PATH", help="share a file or folder at startup (repeatable)")
    ap.add_argument("--start-sharing", action="store_true", help="start the LAN listener immediately")
    ap.add_argument("--static", help="path to the built frontend (dist)")
    ap.add_argument("--log-level", default="warning")
    args = ap.parse_args(argv)

    if sys.platform.startswith("win"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    port = free_port(args.port)
    from pathlib import Path

    app = create_app(args.data_dir, control_port=port, static_dir=Path(args.static) if args.static else None)
    st = app.state.ls

    original_startup = st.startup

    async def startup() -> None:
        await original_startup()
        for p in args.share:
            try:
                real = Path(p).expanduser()
                await (st.registry.add_folder(str(real)) if real.is_dir() else st.registry.add_file(str(real)))
            except Exception as e:  # noqa: BLE001
                print(f"! could not share {p}: {getattr(e, 'message', e)}", file=sys.stderr)
        if args.start_sharing and not st.sharing:
            try:
                await st.start_sharing()
            except Exception as e:  # noqa: BLE001
                print(f"! could not start sharing: {getattr(e, 'message', e)}", file=sys.stderr)
        if st.sharing:
            print(f"  Sharing on  {st.share_url()}", flush=True)

    st.startup = startup  # type: ignore[method-assign]

    url = f"http://127.0.0.1:{port}"
    print(f"LocalShare host UI: {url}  (Ctrl+C stops the app and all sharing)", flush=True)
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level=args.log_level, access_log=False, lifespan="on", server_header=False)


if __name__ == "__main__":
    main()
