"""Share registry: maps opaque IDs to original files (never copies them).

Clients only ever see IDs, display names and relative folder structure.
Absolute paths live only in this module and in the SQLite store.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import re
import stat as statmod
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .mime import category_of, guess_mime, playback_hint
from .store import Store

MAX_FILES_PER_SCAN = 200_000
ID_RE = re.compile(r"^[0-9a-f]{20}$")
ROOT_ID = "root"


class ShareError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


@dataclass
class SharedFile:
    id: str
    share_id: str
    name: str
    ext: str
    mime: str
    size: int
    mtime: float
    rel_dir: str  # "" for share root; "a/b" for nested (display only)
    folder_id: str | None  # parent folder node (None for individually shared files)
    path: str  # INTERNAL: absolute path. Never serialised.
    status: str = "available"
    error: str | None = None


@dataclass
class FolderNode:
    id: str
    share_id: str
    name: str
    rel_path: str
    parent_id: str  # ROOT_ID for share roots


@dataclass
class Share:
    id: str
    kind: str  # "file" | "folder"
    name: str
    path: str  # INTERNAL
    added: float
    folder_id: str | None = None
    file_id: str | None = None
    status: str = "available"
    error: str | None = None
    file_count: int = 0
    truncated: bool = False


@dataclass
class ScanResult:
    dirs: list[tuple[str, str]] = field(default_factory=list)  # (rel_path, name)
    files: list[tuple[str, str, str, int, float, str | None]] = field(default_factory=list)  # rel_dir,name,abs,size,mtime,err
    truncated: bool = False
    root_error: str | None = None


def is_within(child: str, parent: str) -> bool:
    try:
        c = os.path.normcase(os.path.realpath(child))
        p = os.path.normcase(os.path.realpath(parent))
        return os.path.commonpath([c, p]) == p
    except (ValueError, OSError):
        return False


def scan_folder(root: str, allow_symlinks: bool, include_hidden: bool) -> ScanResult:
    """Blocking directory walk – always call through asyncio.to_thread."""
    res = ScanResult()
    try:
        root_real = os.path.realpath(root)
        if not os.path.isdir(root_real):
            res.root_error = "folder_missing"
            return res
    except OSError as e:
        res.root_error = f"folder_inaccessible: {e.strerror or e}"
        return res
    visited = {os.path.normcase(root_real)}
    stack: list[tuple[str, str]] = [(root_real, "")]
    while stack:
        cur, rel = stack.pop()
        try:
            it = os.scandir(cur)
        except OSError:
            continue
        with it:
            for entry in it:
                name = entry.name
                if not include_hidden and name.startswith("."):
                    continue
                try:
                    is_link = entry.is_symlink()
                    real = os.path.realpath(entry.path) if is_link else entry.path
                    if is_link and not allow_symlinks and not is_within(real, root_real):
                        continue  # symlink escaping the shared folder
                    if entry.is_dir(follow_symlinks=allow_symlinks or is_link and is_within(real, root_real)):
                        if is_link:
                            key = os.path.normcase(real)
                            if key in visited:
                                continue  # loop protection
                            visited.add(key)
                        child_rel = f"{rel}/{name}" if rel else name
                        res.dirs.append((child_rel, name))
                        stack.append((entry.path, child_rel))
                        continue
                    st = entry.stat(follow_symlinks=True)
                    if not statmod.S_ISREG(st.st_mode):
                        continue
                    if len(res.files) >= MAX_FILES_PER_SCAN:
                        res.truncated = True
                        return res
                    res.files.append((rel, name, entry.path, st.st_size, st.st_mtime, None))
                except PermissionError:
                    if not entry.is_dir(follow_symlinks=False):
                        res.files.append((rel, name, entry.path, 0, 0.0, "permission_denied"))
                except OSError:
                    continue
    return res


class Registry:
    def __init__(self, store: Store):
        self.store = store
        self.shares: dict[str, Share] = {}
        self.files: dict[str, SharedFile] = {}
        self.folders: dict[str, FolderNode] = {}
        self.folder_dirs: dict[str, list[str]] = {}
        self.folder_files: dict[str, list[str]] = {}
        self.emit: Callable[[str, dict], None] = lambda t, d: None

    # ---- ids -----------------------------------------------------------
    def _id(self, *parts: str) -> str:
        return hmac.new(self.store.secret, "\x00".join(parts).encode("utf-8", "surrogatepass"), hashlib.sha256).hexdigest()[:20]

    # ---- registration ----------------------------------------------------
    @staticmethod
    def _validate_path(raw: str, want_dir: bool) -> str:
        if not raw or "\x00" in raw:
            raise ShareError(400, "bad_path", "Empty or invalid path")
        p = Path(raw).expanduser()
        try:
            real = p.resolve(strict=True)
        except (FileNotFoundError, NotADirectoryError):
            raise ShareError(404, "not_found", "Path does not exist")
        except PermissionError:
            raise ShareError(403, "permission_denied", "Permission denied")
        except OSError as e:
            raise ShareError(400, "bad_path", str(e))
        if want_dir and not real.is_dir():
            raise ShareError(400, "not_a_folder", "Path is not a folder")
        if not want_dir and not real.is_file():
            raise ShareError(400, "not_a_file", "Path is not a regular file")
        if want_dir and real == Path(real.anchor):
            raise ShareError(400, "refused_root", "Refusing to share a whole filesystem root. Choose a specific folder.")
        return str(real)

    async def add_file(self, raw_path: str) -> dict:
        real = await asyncio.to_thread(self._validate_path, raw_path, False)
        share_id = self._id("share", "file", os.path.normcase(real))
        if share_id in self.shares:
            return {"share": self.public_share(self.shares[share_id]), "duplicate": True}
        self.store.add_share(share_id, "file", real)
        share = await self._index_file_share(share_id, real, time.time())
        self.emit("file_added", {"share_id": share.id, "name": share.name})
        return {"share": self.public_share(share), "duplicate": False}

    async def add_folder(self, raw_path: str) -> dict:
        real = await asyncio.to_thread(self._validate_path, raw_path, True)
        share_id = self._id("share", "folder", os.path.normcase(real))
        if share_id in self.shares:
            return {"share": self.public_share(self.shares[share_id]), "duplicate": True}
        self.store.add_share(share_id, "folder", real)
        share = Share(share_id, "folder", Path(real).name or real, real, time.time())
        self.shares[share_id] = share
        await self._index_folder_share(share)
        self.emit("folder_added", {"share_id": share.id, "name": share.name})
        return {"share": self.public_share(share), "duplicate": False}

    async def _index_file_share(self, share_id: str, real: str, added: float) -> Share:
        name = Path(real).name
        share = Share(share_id, "file", name, real, added)
        file_id = self._id("file", share_id)
        share.file_id = file_id
        try:
            st = await asyncio.to_thread(os.stat, real)
            size, mtime, err = st.st_size, st.st_mtime, None
        except OSError as e:
            size, mtime, err = 0, 0.0, _os_error_code(e)
        ext = Path(name).suffix.lstrip(".").lower()
        self.files[file_id] = SharedFile(
            file_id, share_id, name, ext, guess_mime(name), size, mtime, "", None, real,
            "available" if not err else "unavailable", err,
        )
        share.file_count = 1
        share.status = "available" if not err else "unavailable"
        share.error = err
        self.shares[share_id] = share
        return share

    async def _index_folder_share(self, share: Share) -> None:
        allow_links = bool(self.store.get("allow_symlinks"))
        hidden = bool(self.store.get("include_hidden"))
        res = await asyncio.to_thread(scan_folder, share.path, allow_links, hidden)
        self._apply_scan(share, res)

    def _drop_share_index(self, share_id: str) -> None:
        for fid in [f for f, v in self.files.items() if v.share_id == share_id]:
            del self.files[fid]
        for nid in [n for n, v in self.folders.items() if v.share_id == share_id]:
            del self.folders[nid]
            self.folder_dirs.pop(nid, None)
            self.folder_files.pop(nid, None)

    def _apply_scan(self, share: Share, res: ScanResult) -> None:
        excluded = self.store.exclusions()
        old = {fid: f for fid, f in self.files.items() if f.share_id == share.id}
        self._drop_share_index(share.id)
        root_fid = self._id("folder", share.id, "")
        share.folder_id = root_fid
        self.folders[root_fid] = FolderNode(root_fid, share.id, share.name, "", ROOT_ID)
        self.folder_dirs[root_fid] = []
        self.folder_files[root_fid] = []
        if res.root_error:
            share.status, share.error = "unavailable", res.root_error
            for f in old.values():  # keep known files but flag them unavailable
                f.status, f.error = "unavailable", res.root_error
                self.files[f.id] = f
                self.folder_files.setdefault(f.folder_id or root_fid, []).append(f.id)
            return
        share.status, share.error = "available", None
        for rel, name in sorted(res.dirs):
            nid = self._id("folder", share.id, rel)
            parent_rel = rel.rsplit("/", 1)[0] if "/" in rel else ""
            pid = self._id("folder", share.id, parent_rel)
            self.folders[nid] = FolderNode(nid, share.id, name, rel, pid)
            self.folder_dirs.setdefault(nid, [])
            self.folder_files.setdefault(nid, [])
        for rel, nid in [(f.rel_path, f.id) for f in self.folders.values() if f.share_id == share.id and f.rel_path]:
            self.folder_dirs[self.folders[nid].parent_id].append(nid)
        count = 0
        for rel_dir, name, abs_path, size, mtime, err in res.files:
            rel_file = f"{rel_dir}/{name}" if rel_dir else name
            fid = self._id("file", share.id, rel_file)
            if fid in excluded:
                continue
            folder_id = self._id("folder", share.id, rel_dir)
            ext = Path(name).suffix.lstrip(".").lower()
            self.files[fid] = SharedFile(
                fid, share.id, name, ext, guess_mime(name), size, mtime, rel_dir, folder_id, abs_path,
                "available" if not err else "unavailable", err,
            )
            self.folder_files.setdefault(folder_id, []).append(fid)
            count += 1
        share.file_count, share.truncated = count, res.truncated

    async def load_from_store(self) -> None:
        for sid, kind, path, added in self.store.list_shares():
            if sid in self.shares:
                continue
            if kind == "file":
                await self._index_file_share(sid, path, added)
            else:
                share = Share(sid, "folder", Path(path).name or path, path, added)
                self.shares[sid] = share
                await self._index_folder_share(share)

    async def refresh(self, share_id: str | None = None, reset_exclusions: bool = False) -> int:
        targets = [self.shares[share_id]] if share_id else list(self.shares.values())
        if share_id and share_id not in self.shares:
            raise ShareError(404, "not_found", "Unknown share")
        if reset_exclusions:
            self.store.clear_exclusions()
        for sh in targets:
            if sh.kind == "folder":
                await self._index_folder_share(sh)
                self.emit("folder_refreshed", {"share_id": sh.id, "name": sh.name})
            else:
                fresh = await self._index_file_share(sh.id, sh.path, sh.added)
                if fresh.status != "available":
                    self.emit("file_unavailable", {"file_id": fresh.file_id, "name": fresh.name})
        return len(targets)

    # ---- removal ---------------------------------------------------------
    def remove_share(self, share_id: str) -> None:
        sh = self.shares.pop(share_id, None)
        if not sh:
            raise ShareError(404, "not_found", "Unknown share")
        self._drop_share_index(share_id)
        self.store.remove_share(share_id)
        self.emit("folder_removed" if sh.kind == "folder" else "file_removed", {"share_id": share_id, "name": sh.name})

    def clear(self) -> None:
        self.shares.clear()
        self.files.clear()
        self.folders.clear()
        self.folder_dirs.clear()
        self.folder_files.clear()
        self.store.clear_shares()
        self.emit("folder_removed", {"share_id": None, "name": "all"})

    def unshare_file(self, file_id: str) -> None:
        f = self.files.get(file_id)
        if not f:
            raise ShareError(404, "not_found", "Unknown file")
        share = self.shares.get(f.share_id)
        if share and share.kind == "file":
            self.remove_share(share.id)
            return
        self.store.add_exclusion(file_id)
        del self.files[file_id]
        if f.folder_id in self.folder_files and file_id in self.folder_files[f.folder_id]:
            self.folder_files[f.folder_id].remove(file_id)
        if share:
            share.file_count = max(0, share.file_count - 1)
        self.emit("file_removed", {"file_id": file_id, "name": f.name})

    # ---- request-time access --------------------------------------------
    def lookup(self, file_id: str) -> SharedFile:
        if not ID_RE.match(file_id or ""):
            raise ShareError(404, "not_found", "File not found")
        f = self.files.get(file_id)
        if not f:
            raise ShareError(404, "not_found", "File not found")
        return f

    def check_readable(self, f: SharedFile) -> os.stat_result:
        """Blocking: re-validate the original file right before opening it."""
        share = self.shares.get(f.share_id)
        try:
            st = os.stat(f.path)
            if not statmod.S_ISREG(st.st_mode):
                raise FileNotFoundError
            if share and share.kind == "folder" and not self.store.get("allow_symlinks") and not is_within(f.path, share.path):
                raise ShareError(403, "outside_share", "File resolves outside the shared folder")
            with open(f.path, "rb"):
                pass  # verifies read permission
        except ShareError:
            raise
        except FileNotFoundError:
            self._mark(f, "unavailable", "file_missing")
            raise ShareError(404, "file_missing", "The original file was moved, renamed or deleted on the host.")
        except PermissionError:
            self._mark(f, "unavailable", "permission_denied")
            raise ShareError(403, "permission_denied", "The host no longer allows access to this file.")
        except OSError as e:
            self._mark(f, "unavailable", "file_inaccessible")
            raise ShareError(503, "file_inaccessible", f"The file is temporarily inaccessible ({e.strerror or 'I/O error'}). The storage may be disconnected.")
        if f.status != "available" or st.st_size != f.size or st.st_mtime != f.mtime:
            f.size, f.mtime = st.st_size, st.st_mtime
            self._mark(f, "available", None)
        return st

    def _mark(self, f: SharedFile, status: str, err: str | None) -> None:
        changed = f.status != status or f.error != err
        f.status, f.error = status, err
        if changed and status != "available":
            try:
                self.emit("file_unavailable", {"file_id": f.id, "name": f.name, "reason": err})
            except RuntimeError:
                pass  # called from a worker thread without a loop; the next request re-emits

    # ---- serialisation (NEVER include .path) -------------------------------
    @staticmethod
    def public_file(f: SharedFile) -> dict:
        return {
            "type": "file", "id": f.id, "name": f.name, "ext": f.ext, "mime": f.mime, "size": f.size,
            "mtime": f.mtime, "category": category_of(f.mime, f.ext), "status": f.status, "error": f.error,
            "rel_dir": f.rel_dir,
        }

    def public_folder(self, n: FolderNode) -> dict:
        share = self.shares.get(n.share_id)
        return {
            "type": "folder", "id": n.id, "name": n.name, "share_id": n.share_id,
            "item_count": len(self.folder_dirs.get(n.id, [])) + len(self.folder_files.get(n.id, [])),
            "status": share.status if share else "unavailable",
            "error": share.error if share else None,
            "is_share_root": n.parent_id == ROOT_ID,
        }

    def public_share(self, s: Share) -> dict:
        return {
            "id": s.id, "kind": s.kind, "name": s.name, "added": s.added, "status": s.status, "error": s.error,
            "file_count": s.file_count, "folder_id": s.folder_id, "file_id": s.file_id, "truncated": s.truncated,
        }

    def metadata(self, f: SharedFile) -> dict:
        d = self.public_file(f)
        d["playback"] = playback_hint(f.mime, f.ext)
        d["parent_folder_id"] = f.folder_id or ROOT_ID
        d["subtitles"] = self.subtitles_for(f)
        return d

    def subtitles_for(self, f: SharedFile) -> list[dict]:
        if category_of(f.mime, f.ext) != "video" or not f.folder_id:
            return []
        stem = Path(f.name).stem.lower()
        out = []
        for fid in self.folder_files.get(f.folder_id, []):
            s = self.files.get(fid)
            if s and s.ext in ("srt", "vtt") and s.name.lower().startswith(stem):
                label = Path(s.name).stem[len(stem):].strip(" ._-") or "Subtitles"
                out.append({"id": s.id, "label": label, "format": s.ext})
        return out

    def breadcrumbs(self, folder_id: str) -> list[dict]:
        crumbs: list[dict] = [{"id": ROOT_ID, "name": "Shared"}]
        chain = []
        cur = self.folders.get(folder_id)
        while cur:
            chain.append({"id": cur.id, "name": cur.name})
            cur = self.folders.get(cur.parent_id) if cur.parent_id != ROOT_ID else None
        return crumbs + list(reversed(chain))

    # ---- listing -----------------------------------------------------------
    def _subtree_files(self, folder_id: str) -> list[SharedFile]:
        out, stack = [], [folder_id]
        while stack:
            fid = stack.pop()
            out.extend(self.files[i] for i in self.folder_files.get(fid, []) if i in self.files)
            stack.extend(self.folder_dirs.get(fid, []))
        return out

    def _subtree_folders(self, folder_id: str) -> list[FolderNode]:
        out, stack = [], list(self.folder_dirs.get(folder_id, []))
        while stack:
            nid = stack.pop()
            if nid in self.folders:
                out.append(self.folders[nid])
                stack.extend(self.folder_dirs.get(nid, []))
        return out

    def list_contents(self, folder_id: str, q: str, kind: str, sort: str, order: str, page: int, page_size: int, recursive: bool) -> dict:
        if folder_id == ROOT_ID:
            folders = [self.folders[s.folder_id] for s in self.shares.values() if s.kind == "folder" and s.folder_id in self.folders]
            files = [self.files[s.file_id] for s in self.shares.values() if s.kind == "file" and s.file_id in self.files]
            if recursive:
                for fo in list(folders):
                    folders += self._subtree_folders(fo.id)
                    files += self._subtree_files(fo.id)
            info = {"id": ROOT_ID, "name": "Shared", "parent_id": None}
        else:
            node = self.folders.get(folder_id)
            if not node:
                raise ShareError(404, "not_found", "Folder not found")
            if recursive:
                folders, files = self._subtree_folders(folder_id), self._subtree_files(folder_id)
            else:
                folders = [self.folders[i] for i in self.folder_dirs.get(folder_id, []) if i in self.folders]
                files = [self.files[i] for i in self.folder_files.get(folder_id, []) if i in self.files]
            info = {"id": node.id, "name": node.name, "parent_id": node.parent_id}
        ql = q.strip().lower()
        if ql:
            folders = [f for f in folders if ql in f.name.lower()]
            files = [f for f in files if ql in f.name.lower()]
        if kind and kind != "all":
            if kind == "folder":
                files = []
            else:
                folders = []
                files = [f for f in files if category_of(f.mime, f.ext) == kind]
        rev = order == "desc"
        if sort == "size":
            files.sort(key=lambda f: f.size, reverse=rev)
        elif sort == "modified":
            files.sort(key=lambda f: f.mtime, reverse=rev)
        elif sort == "type":
            files.sort(key=lambda f: (f.ext, f.name.lower()), reverse=rev)
        else:
            files.sort(key=lambda f: f.name.lower(), reverse=rev)
        folders.sort(key=lambda f: f.name.lower(), reverse=rev if sort == "name" else False)
        items = [self.public_folder(f) for f in folders] + [self.public_file(f) for f in files]
        total = len(items)
        pages = max(1, -(-total // page_size))
        page = min(max(1, page), pages)
        start = (page - 1) * page_size
        return {
            "folder": info,
            "breadcrumbs": self.breadcrumbs(folder_id) if folder_id != ROOT_ID else [{"id": ROOT_ID, "name": "Shared"}],
            "items": items[start:start + page_size],
            "total": total, "total_folders": len(folders), "total_files": len(files),
            "page": page, "page_size": page_size, "pages": pages,
        }

    def counts(self) -> dict:
        return {
            "shares": len(self.shares),
            "files": len(self.files),
            "folders": len([s for s in self.shares.values() if s.kind == "folder"]),
            "unavailable": len([f for f in self.files.values() if f.status != "available"]),
        }


def _os_error_code(e: OSError) -> str:
    if isinstance(e, FileNotFoundError):
        return "file_missing"
    if isinstance(e, PermissionError):
        return "permission_denied"
    return "file_inaccessible"
