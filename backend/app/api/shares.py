"""Share registration (host only) and library browsing."""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from ..registry import ROOT_ID, ShareError
from .deps import Host, State, is_host

router = APIRouter(prefix="/api", tags=["shares"])


class PathsBody(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=5000)


class RefreshBody(BaseModel):
    share_id: str | None = None
    reset_exclusions: bool = False


class PickBody(BaseModel):
    kind: Literal["files", "folder"]


async def _add_many(st, paths: list[str], folder: bool) -> dict:
    added, duplicates, errors = [], [], []
    for p in paths:
        try:
            res = await (st.registry.add_folder(p) if folder else st.registry.add_file(p))
            (duplicates if res["duplicate"] else added).append(res["share"])
        except ShareError as e:
            errors.append({"path_hint": Path(p).name or "path", "code": e.code, "message": e.message})
    return {"added": added, "duplicates": duplicates, "errors": errors}


@router.post("/shares/files")
async def add_files(body: PathsBody, st=Host):
    return await _add_many(st, body.paths, False)


@router.post("/shares/folders")
async def add_folders(body: PathsBody, st=Host):
    return await _add_many(st, body.paths, True)


@router.get("/shares")
async def list_shares(st=State):
    reg = st.registry
    return {"shares": [reg.public_share(s) for s in reg.shares.values()], "counts": reg.counts()}


@router.get("/shares/{share_id}")
async def get_share(share_id: str, st=State):
    s = st.registry.shares.get(share_id)
    if not s:
        raise ShareError(404, "not_found", "Unknown share")
    return st.registry.public_share(s)


@router.delete("/shares/{share_id}")
async def remove_share(share_id: str, st=Host):
    st.registry.remove_share(share_id)
    return {"ok": True}


@router.delete("/shares")
async def clear_shares(st=Host):
    st.registry.clear()
    return {"ok": True}


@router.post("/shares/refresh")
async def refresh(body: RefreshBody | None = None, st=Host):
    body = body or RefreshBody()
    n = await st.registry.refresh(body.share_id, body.reset_exclusions)
    return {"refreshed": n, "counts": st.registry.counts()}


@router.get("/folders/{folder_id}/contents")
async def folder_contents(
    folder_id: str,
    st=State,
    q: str = Query("", max_length=200),
    type: Literal["all", "video", "audio", "image", "document", "archive", "other", "folder"] = "all",
    sort: Literal["name", "size", "modified", "type"] = "name",
    order: Literal["asc", "desc"] = "asc",
    page: int = Query(1, ge=1),
    page_size: int = Query(60, ge=1, le=500),
    recursive: bool = False,
):
    if folder_id != ROOT_ID and not (len(folder_id) == 20 and all(c in "0123456789abcdef" for c in folder_id)):
        raise ShareError(404, "not_found", "Folder not found")
    return st.registry.list_contents(folder_id, q, type, sort, order, page, page_size, recursive)


# ---- host-side file picking ---------------------------------------------------------------
@router.get("/host/browse")
async def browse(request: Request, path: str = Query("", max_length=4096), st=Host):
    """Directory browser for the *host's own* UI (clients are refused by require_host)."""
    if not path:
        path = str(Path.home())
    p = Path(path).expanduser()

    def work():
        try:
            real = p.resolve(strict=True)
        except OSError:
            raise ShareError(404, "not_found", "Folder not found")
        if not real.is_dir():
            raise ShareError(400, "not_a_folder", "Not a folder")
        items = []
        try:
            with os.scandir(real) as it:
                for e in it:
                    try:
                        is_dir = e.is_dir()
                        size = 0 if is_dir else e.stat().st_size
                    except OSError:
                        continue
                    if e.name.startswith(".") and not st.store.get("include_hidden"):
                        continue
                    items.append({"name": e.name, "is_dir": is_dir, "size": size, "path": str(Path(real) / e.name)})
                    if len(items) >= 5000:
                        break
        except PermissionError:
            raise ShareError(403, "permission_denied", "Permission denied")
        items.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))
        roots = []
        if sys.platform.startswith("win"):
            import string

            roots = [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
        else:
            roots = ["/"]
        parent = str(real.parent) if real.parent != real else None
        return {"path": str(real), "parent": parent, "home": str(Path.home()), "roots": roots, "items": items}

    return await asyncio.to_thread(work)


@router.post("/host/pick")
async def native_pick(body: PickBody, st=Host):
    """Open the OS-native file/folder dialog on the host (needs a desktop session + tkinter)."""

    def work() -> list[str]:
        try:
            import tkinter
            from tkinter import filedialog
        except Exception:
            raise ShareError(501, "no_native_dialog", "Native dialogs are unavailable here. Use the built-in file browser.")
        try:
            root = tkinter.Tk()
        except Exception:
            raise ShareError(501, "no_display", "No desktop display available. Use the built-in file browser.")
        try:
            root.withdraw()
            root.attributes("-topmost", True)
            if body.kind == "files":
                return [str(x) for x in filedialog.askopenfilenames(title="Choose files to share")]
            d = filedialog.askdirectory(title="Choose a folder to share")
            return [d] if d else []
        finally:
            root.destroy()

    paths = await asyncio.to_thread(work)
    return {"paths": paths}
