"""Network info, QR codes, device/session dashboards and the WebSocket endpoint."""
from __future__ import annotations

import asyncio
import json
from typing import Literal

from fastapi import APIRouter, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

from ..network import list_interfaces
from ..qr import qr_png, qr_svg
from ..registry import ROOT_ID, ShareError
from .deps import Host

router = APIRouter(prefix="/api", tags=["network"])


@router.get("/network/addresses")
async def addresses(st=Host):
    ifaces = await asyncio.to_thread(list_interfaces)
    return {
        "interfaces": [i.as_dict() for i in ifaces],
        "active": {"lan_ip": st.lan_ip, "interface": st.iface, "port": st.port, "url": st.base_url()},
    }


def build_link(st, file_id: str | None, folder_id: str | None) -> str:
    base = st.base_url()
    if not base:
        raise ShareError(409, "not_sharing", "Start sharing first.")
    token = f"?t={st.auth.invite}" if st.store.get("auth_enabled") and st.auth.invite else ""
    if file_id:
        st.registry.lookup(file_id)
        frag = f"#/v/{file_id}"
    elif folder_id and folder_id != ROOT_ID:
        if folder_id not in st.registry.folders:
            raise ShareError(404, "not_found", "Folder not found")
        frag = f"#/f/{folder_id}"
    else:
        frag = ""
    return f"{base}/{token}{frag}"


@router.get("/network/link")
async def link(file: str | None = None, folder: str | None = None, st=Host):
    return {"url": build_link(st, file, folder)}


@router.get("/network/qr")
async def qr(
    file: str | None = Query(None, max_length=40),
    folder: str | None = Query(None, max_length=40),
    format: Literal["png", "svg"] = "png",
    download: bool = False,
    st=Host,
):
    """QR for the host URL (incl. invite token when auth is on), or a specific file/folder link.
    The encoded URL is always built server-side from current state – never from client input."""
    url = build_link(st, file, folder)
    data = await asyncio.to_thread(qr_png if format == "png" else qr_svg, url)
    headers = {"X-LocalShare-URL": url.split("?t=")[0].split("#")[0], "Cache-Control": "no-store"}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="localshare-qr.{format}"'
    return Response(data, media_type="image/png" if format == "png" else "image/svg+xml", headers=headers)


@router.get("/devices")
async def devices(st=Host):
    return {"devices": st.tracker.device_views()}


@router.get("/sessions")
async def sessions(active: bool = False, st=Host):
    return {"sessions": st.tracker.session_views(only_active=active)}


@router.websocket("/ws")
async def ws(websocket: WebSocket):
    st = websocket.app.state.ls
    ip = websocket.scope["state"].get("ip", "")
    host = bool(websocket.scope["state"].get("is_host"))
    await websocket.accept()
    st.hub.add(websocket, host)
    st.tracker.ws_open(ip, host)
    try:
        await websocket.send_text(json.dumps({"type": "hello", "role": "host" if host else "client", "sharing": st.sharing}))
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text('{"type":"pong"}')
                st.tracker.touch(ip, host)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        st.hub.remove(websocket)
        st.tracker.ws_close(ip)
