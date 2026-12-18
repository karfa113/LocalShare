"""File/folder registration, duplicates, availability changes, path privacy."""
import json
import os
import stat
import sys

import pytest

from conftest import H, make_file, share_file, share_folder


def test_register_file_maps_id_without_exposing_path(env):
    p = make_file(env.media / "song.mp3", b"abc")
    fid = share_file(env, p)
    meta = env.host.get(f"/api/files/{fid}/metadata").json()
    assert meta["name"] == "song.mp3" and meta["ext"] == "mp3" and meta["mime"] == "audio/mpeg"
    assert meta["size"] == 3 and meta["category"] == "audio" and meta["status"] == "available"
    assert str(env.media) not in json.dumps(meta)


def test_no_endpoint_ever_leaks_absolute_paths(env):
    root = env.media / "pics"
    make_file(root / "a.png", b"x")
    make_file(root / "sub" / "b.txt", b"y")
    share_folder(env, root)
    fid = share_file(env, make_file(env.media / "single.pdf", b"%PDF"))
    bodies = [
        env.host.get("/api/shares").text,
        env.host.get("/api/folders/root/contents?recursive=true").text,
        env.host.get(f"/api/files/{fid}/metadata").text,
        env.host.get("/api/server/status").text,
    ]
    for b in bodies:
        assert str(env.tmp) not in b and "/media" not in b


def test_duplicate_file_is_not_registered_twice(env):
    p = make_file(env.media / "dup.txt")
    r1 = env.host.post("/api/shares/files", json={"paths": [str(p)]}, headers=H).json()
    r2 = env.host.post("/api/shares/files", json={"paths": [str(p), str(p)]}, headers=H).json()
    assert len(r1["added"]) == 1 and not r1["duplicates"]
    assert not r2["added"] and len(r2["duplicates"]) == 2
    assert env.host.get("/api/shares").json()["counts"]["files"] == 1


def test_add_multiple_files_from_different_directories_and_keep_previous(env):
    a = make_file(env.media / "d1" / "a.txt")
    b = make_file(env.media / "d2" / "b.txt")
    share_file(env, a)
    share_file(env, b)
    assert env.host.get("/api/shares").json()["counts"]["files"] == 2


def test_folder_registration_nested_hierarchy_and_listing(env):
    root = env.media / "lib"
    make_file(root / "top.txt", b"1")
    make_file(root / "movies" / "m.mp4", b"22")
    make_file(root / "movies" / "hd" / "n.mkv", b"333")
    sh = share_folder(env, root)
    assert sh["file_count"] == 3
    top = env.host.get(f"/api/folders/{sh['folder_id']}/contents").json()
    names = [i["name"] for i in top["items"]]
    assert names == ["movies", "top.txt"]  # folders first
    movies = next(i for i in top["items"] if i["name"] == "movies")
    sub = env.host.get(f"/api/folders/{movies['id']}/contents").json()
    assert [b["name"] for b in sub["breadcrumbs"]] == ["Shared", "lib", "movies"]
    deep = env.host.get(f"/api/folders/{sh['folder_id']}/contents?recursive=true&type=video").json()
    assert sorted(i["name"] for i in deep["items"]) == ["m.mp4", "n.mkv"]


def test_search_sort_filter_pagination(env):
    root = env.media / "mix"
    for i in range(25):
        make_file(root / f"file{i:02d}.txt", b"x" * i)
    make_file(root / "clip.mp4", b"v" * 100)
    sh = share_folder(env, root)
    fid = sh["folder_id"]
    r = env.host.get(f"/api/folders/{fid}/contents?page_size=10&page=3").json()
    assert r["total"] == 26 and r["pages"] == 3 and len(r["items"]) == 6
    assert env.host.get(f"/api/folders/{fid}/contents?q=CLIP").json()["total"] == 1
    big = env.host.get(f"/api/folders/{fid}/contents?sort=size&order=desc&page_size=1").json()
    assert big["items"][0]["name"] == "clip.mp4"
    assert env.host.get(f"/api/folders/{fid}/contents?type=video").json()["total"] == 1
    assert env.host.get(f"/api/folders/{fid}/contents?sort=bogus").status_code == 422


def test_remove_single_file_from_folder_share_survives_refresh(env):
    root = env.media / "f"
    make_file(root / "keep.txt")
    make_file(root / "drop.txt")
    sh = share_folder(env, root)
    items = env.host.get(f"/api/folders/{sh['folder_id']}/contents").json()["items"]
    drop = next(i for i in items if i["name"] == "drop.txt")
    assert env.host.delete(f"/api/files/{drop['id']}", headers=H).status_code == 200
    env.host.post("/api/shares/refresh", json={}, headers=H)
    names = [i["name"] for i in env.host.get(f"/api/folders/{sh['folder_id']}/contents").json()["items"]]
    assert names == ["keep.txt"]
    env.host.post("/api/shares/refresh", json={"reset_exclusions": True}, headers=H)
    names = [i["name"] for i in env.host.get(f"/api/folders/{sh['folder_id']}/contents").json()["items"]]
    assert sorted(names) == ["drop.txt", "keep.txt"]


def test_remove_share_and_clear_all(env):
    a = share_file(env, make_file(env.media / "a.txt"))
    sh = share_folder(env, make_file(env.media / "dir" / "x.txt").parent)
    shares = env.host.get("/api/shares").json()["shares"]
    assert len(shares) == 2
    assert env.host.delete(f"/api/shares/{shares[0]['id']}", headers=H).status_code == 200
    assert env.host.get(f"/api/files/{a}/metadata").status_code == 404
    assert env.host.delete("/api/shares", headers=H).status_code == 200
    assert env.host.get("/api/shares").json()["counts"]["shares"] == 0


def test_new_files_appear_after_refresh_only(env):
    root = env.media / "live"
    make_file(root / "one.txt")
    sh = share_folder(env, root)
    make_file(root / "two.txt")
    assert env.host.get(f"/api/folders/{sh['folder_id']}/contents").json()["total"] == 1  # no rescan per request
    env.host.post("/api/shares/refresh", json={"share_id": sh["id"]}, headers=H)
    assert env.host.get(f"/api/folders/{sh['folder_id']}/contents").json()["total"] == 2


def test_registration_errors_are_reported_not_raised(env):
    r = env.host.post("/api/shares/files", json={"paths": [str(env.media / "nope.txt"), str(env.media)]}, headers=H).json()
    assert [e["code"] for e in r["errors"]] == ["not_found", "not_a_file"]
    r = env.host.post("/api/shares/folders", json={"paths": [str(env.media / "x.txt"), "/"]}, headers=H).json()
    assert {e["code"] for e in r["errors"]} <= {"not_found", "refused_root"}
    assert env.host.post("/api/shares/files", json={"paths": []}, headers=H).status_code == 422


# ---- availability ---------------------------------------------------------------------------
def test_file_deleted_after_sharing_returns_clear_error_and_server_survives(env):
    p = make_file(env.media / "gone.txt")
    fid = share_file(env, p)
    p.unlink()
    r = env.host.get(f"/api/files/{fid}/stream")
    assert r.status_code == 404 and r.json()["error"]["code"] == "file_missing"
    assert env.host.get("/api/health").status_code == 200
    listing = env.host.get("/api/folders/root/contents").json()["items"]
    assert listing[0]["status"] == "unavailable" and listing[0]["error"] == "file_missing"


def test_file_moved_or_renamed_is_unavailable_then_recovers_when_restored(env):
    p = make_file(env.media / "m.txt", b"data")
    fid = share_file(env, p)
    moved = p.rename(env.media / "renamed.txt")
    assert env.host.get(f"/api/files/{fid}/download").status_code == 404
    moved.rename(p)
    r = env.host.get(f"/api/files/{fid}/download")
    assert r.status_code == 200 and r.content == b"data"
    assert env.host.get(f"/api/files/{fid}/metadata").json()["status"] == "available"


@pytest.mark.skipif(sys.platform.startswith("win") or os.geteuid() == 0, reason="needs POSIX permissions and a non-root user")
def test_permission_revoked_returns_403(env):
    p = make_file(env.media / "secret.txt")
    fid = share_file(env, p)
    p.chmod(0)
    try:
        r = env.host.get(f"/api/files/{fid}/stream")
        assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
    finally:
        p.chmod(stat.S_IRUSR | stat.S_IWUSR)


def test_storage_disconnected_folder_marks_share_unavailable(env):
    import shutil

    root = env.media / "usb"
    make_file(root / "a.txt")
    sh = share_folder(env, root)
    shutil.rmtree(root)  # drive unplugged
    env.host.post("/api/shares/refresh", json={"share_id": sh["id"]}, headers=H)
    share = env.host.get(f"/api/shares/{sh['id']}").json()
    assert share["status"] == "unavailable"
    root.mkdir()
    make_file(root / "a.txt")
    env.host.post("/api/shares/refresh", json={"share_id": sh["id"]}, headers=H)
    assert env.host.get(f"/api/shares/{sh['id']}").json()["status"] == "available"


@pytest.mark.skipif(sys.platform.startswith("win"), reason="symlinks need privileges on Windows")
def test_symlink_escaping_shared_folder_is_not_followed_by_default(env):
    outside = make_file(env.tmp / "outside" / "private.txt", b"TOP SECRET")
    root = env.media / "shared"
    make_file(root / "ok.txt")
    (root / "link.txt").symlink_to(outside)
    (root / "linkdir").symlink_to(outside.parent, target_is_directory=True)
    sh = share_folder(env, root)
    names = [i["name"] for i in env.host.get(f"/api/folders/{sh['folder_id']}/contents?recursive=true").json()["items"]]
    assert names == ["ok.txt"]
    # explicitly permitted -> followed
    env.host.put("/api/settings", json={"allow_symlinks": True}, headers=H)
    names = [i["name"] for i in env.host.get(f"/api/folders/{sh['folder_id']}/contents?recursive=true").json()["items"]]
    assert "link.txt" in names


@pytest.mark.skipif(sys.platform.startswith("win"), reason="symlinks need privileges on Windows")
def test_symlink_swapped_in_after_indexing_is_blocked_at_request_time(env):
    outside = make_file(env.tmp / "outside" / "private.txt", b"TOP SECRET")
    root = env.media / "shared"
    target = make_file(root / "doc.txt", b"fine")
    sh = share_folder(env, root)
    fid = env.host.get(f"/api/folders/{sh['folder_id']}/contents").json()["items"][0]["id"]
    target.unlink()
    target.symlink_to(outside)
    r = env.host.get(f"/api/files/{fid}/download")
    assert r.status_code == 403 and r.json()["error"]["code"] == "outside_share"
    assert b"TOP SECRET" not in r.content


def test_hidden_files_excluded_unless_enabled(env):
    root = env.media / "h"
    make_file(root / ".hidden")
    make_file(root / "visible.txt")
    sh = share_folder(env, root)
    assert env.host.get(f"/api/folders/{sh['folder_id']}/contents").json()["total"] == 1
    env.host.put("/api/settings", json={"include_hidden": True}, headers=H)
    assert env.host.get(f"/api/folders/{sh['folder_id']}/contents").json()["total"] == 2


def test_shares_persist_across_restart(tmp_path):
    from starlette.testclient import TestClient

    from app.main import create_app

    f = make_file(tmp_path / "keep.txt", b"persist")
    kw = dict(base_url="http://127.0.0.1:8000", client=("127.0.0.1", 1))
    with TestClient(create_app(data_dir=tmp_path / "d"), **kw) as c:
        fid = c.post("/api/shares/files", json={"paths": [str(f)]}, headers=H).json()["added"][0]["file_id"]
    with TestClient(create_app(data_dir=tmp_path / "d"), **kw) as c:
        assert c.get(f"/api/files/{fid}/download").content == b"persist"  # same HMAC id after restart


def test_mime_and_playback_hints(env):
    ids = {n: share_file(env, make_file(env.media / n)) for n in ("v.mp4", "v.mkv", "v.avi", "a.flac", "i.webp", "d.pdf")}
    meta = {n: env.host.get(f"/api/files/{i}/metadata").json() for n, i in ids.items()}
    assert meta["v.mp4"]["category"] == "video" and meta["v.mp4"]["playback"]["playable"] is True
    assert meta["v.mkv"]["playback"]["playable"] is None  # container may work, codecs decide
    assert meta["v.avi"]["playback"]["playable"] is False
    assert meta["a.flac"]["category"] == "audio" and meta["i.webp"]["mime"] == "image/webp"
    assert meta["d.pdf"]["mime"] == "application/pdf"
