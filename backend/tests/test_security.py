"""Authentication, path traversal, host/client separation, CSRF, DNS-rebinding."""
import time

import pytest
from starlette.testclient import TestClient

from conftest import H, LAN_IP, make_file, share_file, start_local_sharing


def enable_auth(env, password="hunter22"):
    r = env.host.put("/api/settings", json={"auth_enabled": True, "password": password}, headers=H)
    assert r.status_code == 200, r.text


# ---- traversal / id validation -------------------------------------------------------------------
TRAVERSAL = [
    "../../etc/passwd", "..%2f..%2fetc%2fpasswd", "%2e%2e/%2e%2e/etc/passwd", "....//....//etc/passwd",
    "/etc/passwd", "C:\\Windows\\win.ini", "..\\..\\secret", "%00", "a" * 5000, "root", "e4dc1b1b8fd127f0c87", "E4DC1B1B8FD127F0C870",
]


def assert_not_file_disclosure(r, fid, what):
    """The HTTP client normalises '../' before sending, so such a request may land outside /api and get the web UI's
    index.html (SPA fallback). That is fine; what must never happen is file content or a successful API answer."""
    assert "root:" not in r.text and "[fonts]" not in r.text
    if r.status_code == 200:
        assert r.headers["content-type"].startswith("text/html") and "<title>LocalShare" in r.text, (fid, what)
    else:
        assert r.status_code in (404, 400, 422), (fid, what, r.status_code)


@pytest.mark.parametrize("fid", TRAVERSAL)
def test_traversal_and_malformed_file_ids_never_touch_the_filesystem(env, fid):
    for suffix in ("metadata", "stream", "download", "thumbnail", "subtitle.vtt"):
        r = env.host.get(f"/api/files/{fid}/{suffix}")
        assert_not_file_disclosure(r, fid, suffix)


@pytest.mark.parametrize("fid", [t for t in TRAVERSAL if t != "root"])  # "root" is the valid virtual root
def test_traversal_in_folder_id(env, fid):
    r = env.host.get(f"/api/folders/{fid}/contents")
    assert_not_file_disclosure(r, fid, "contents")


def test_unshared_file_next_to_shared_one_is_unreachable(env):
    shared = make_file(env.media / "shared.txt", b"ok")
    make_file(env.media / "private.txt", b"nope")
    fid = share_file(env, shared)
    for guess in ("private.txt", "../private.txt", fid[:-1] + "0"):
        assert env.host.get(f"/api/files/{guess}/download").status_code in (404, 422)


def test_client_cannot_submit_filesystem_paths(env):
    start_local_sharing(env)
    p = make_file(env.media / "x.txt")
    c = env.lan()
    for url, body in (("/api/shares/files", {"paths": [str(p)]}), ("/api/shares/folders", {"paths": [str(env.media)]})):
        r = c.post(url, json=body, headers=H)
        assert r.status_code == 403 and r.json()["error"]["code"] == "host_only"
    assert c.get("/api/host/browse", params={"path": "/"}).status_code == 403


def test_client_cannot_modify_or_delete_anything(env):
    start_local_sharing(env)
    fid = share_file(env, make_file(env.media / "a.txt"))
    c = env.lan()
    assert c.delete(f"/api/files/{fid}", headers=H).status_code == 403
    assert c.delete("/api/shares", headers=H).status_code == 403
    assert c.post("/api/server/stop", headers=H).status_code == 403
    assert c.put("/api/settings", json={"port": 9}, headers=H).status_code == 403
    for host_only in ("/api/server/status", "/api/devices", "/api/sessions", "/api/network/qr", "/api/settings"):
        assert c.get(host_only).status_code == 403, host_only
    assert (env.media / "a.txt").exists()
    assert c.get(f"/api/files/{fid}/download").status_code == 200  # but may read


def test_no_upload_or_write_routes_exist(env):
    fid = share_file(env, make_file(env.media / "a.txt"))
    for method in ("put", "patch", "post"):
        r = getattr(env.host, method)(f"/api/files/{fid}/stream", headers=H)
        assert r.status_code in (404, 405)


# ---- CSRF / DNS rebinding ------------------------------------------------------------------------------
def test_mutation_without_custom_header_is_refused(env):
    p = make_file(env.media / "x.txt")
    r = env.host.post("/api/shares/files", json={"paths": [str(p)]})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf"


def test_cross_origin_mutation_is_refused_even_with_header(env):
    p = make_file(env.media / "x.txt")
    for origin in ("http://evil.example", "null", "http://127.0.0.1:9999"):
        r = env.host.post("/api/shares/files", json={"paths": [str(p)]}, headers={**H, "Origin": origin})
        assert r.status_code == 403 and r.json()["error"]["code"] == "bad_origin", origin
    ok = env.host.post("/api/shares/files", json={"paths": [str(p)]}, headers={**H, "Origin": "http://127.0.0.1:8000"})
    assert ok.status_code == 200


def test_dns_rebinding_host_header_is_refused(env):
    for bad in ("evil.example.com:8000", "attacker.net"):
        r = env.host.get("/api/server/status", headers={"Host": bad})
        assert r.status_code == 421
    for good in ("localhost:8000", "127.0.0.1:8000", "[::1]:8000", "laptop.local:8000", "192.168.4.4:8000"):
        assert env.host.get("/api/health", headers={"Host": good}).status_code == 200, good


def test_security_headers_present(env):
    r = env.host.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["cache-control"] == "no-store"


def test_active_content_is_never_rendered_inline(env):
    html = share_file(env, make_file(env.media / "page.html", b"<script>alert(1)</script>"))
    js = share_file(env, make_file(env.media / "a.js", b"alert(1)"))
    for fid in (html, js):
        r = env.host.get(f"/api/files/{fid}/stream")
        assert r.headers["content-disposition"].startswith("attachment")
        assert r.headers["x-content-type-options"] == "nosniff"
    svg = share_file(env, make_file(env.media / "i.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>"))
    r = env.host.get(f"/api/files/{svg}/stream")
    assert "sandbox" in r.headers["content-security-policy"] and "default-src 'none'" in r.headers["content-security-policy"]


# ---- passwords & tokens ---------------------------------------------------------------------------------------
def test_auth_disabled_by_default_lan_can_browse(env):
    start_local_sharing(env)
    fid = share_file(env, make_file(env.media / "a.txt", b"hi"))
    assert env.lan().get(f"/api/files/{fid}/download").content == b"hi"


def test_auth_requires_password_to_enable(env):
    assert env.host.put("/api/settings", json={"auth_enabled": True}, headers=H).status_code == 400


def test_password_protected_sharing_flow(env):
    fid = share_file(env, make_file(env.media / "a.txt", b"secret-content"))
    enable_auth(env)
    start_local_sharing(env)
    c = env.lan()
    assert c.get(f"/api/files/{fid}/download").status_code == 401
    assert c.get("/api/folders/root/contents").status_code == 401
    assert c.get("/api/me").json()["auth_required"] is True and c.get("/api/me").json()["authenticated"] is False
    assert c.post("/api/auth/login", json={"password": "wrong"}, headers=H).status_code == 401
    r = c.post("/api/auth/login", json={"password": "hunter22"}, headers=H)
    assert r.status_code == 200 and len(r.json()["token"]) >= 40
    assert "httponly" in r.headers["set-cookie"].lower()
    assert c.get(f"/api/files/{fid}/download").content == b"secret-content"  # cookie jar
    # bearer works too and a fresh client has no access
    fresh = env.lan()
    assert fresh.get(f"/api/files/{fid}/download", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200
    assert env.lan().get(f"/api/files/{fid}/download").status_code == 401


def test_host_never_needs_a_password(env):
    fid = share_file(env, make_file(env.media / "a.txt", b"x"))
    enable_auth(env)
    assert env.host.get(f"/api/files/{fid}/download").status_code == 200


@pytest.mark.parametrize("tok", ["", "garbage", "A" * 43, "null", "../../x", "Bearer"])
def test_invalid_tokens_rejected_on_all_channels(env, tok):
    fid = share_file(env, make_file(env.media / "a.txt"))
    enable_auth(env)
    start_local_sharing(env)
    c = env.lan()
    assert c.get(f"/api/files/{fid}/download", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    assert c.get(f"/api/files/{fid}/download", params={"token": tok}).status_code == 401
    c.cookies.set("ls_session", tok)
    assert c.get(f"/api/files/{fid}/download").status_code == 401
    with pytest.raises(Exception):
        with c.websocket_connect("/api/ws", headers={"Authorization": f"Bearer {tok}", "host": "192.0.2.1:8000"}):
            pass


def test_brute_force_login_is_throttled(env):
    enable_auth(env)
    start_local_sharing(env)
    c = env.lan()
    codes = [c.post("/api/auth/login", json={"password": f"bad{i}"}, headers=H).status_code for i in range(7)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429, 429]
    assert c.post("/api/auth/login", json={"password": "hunter22"}, headers=H).status_code == 429  # even the right one waits
    other = env.lan("192.0.2.99")
    assert other.post("/api/auth/login", json={"password": "hunter22"}, headers=H).status_code == 200


def test_session_expires_after_configured_timeout(env):
    fid = share_file(env, make_file(env.media / "a.txt"))
    enable_auth(env)
    env.host.put("/api/settings", json={"session_timeout_minutes": 1}, headers=H)
    start_local_sharing(env)
    c = env.lan()
    tok = c.post("/api/auth/login", json={"password": "hunter22"}, headers=H).json()["token"]
    assert c.get(f"/api/files/{fid}/download").status_code == 200
    env.state.auth.tokens[tok].expires = time.time() - 1
    assert c.get(f"/api/files/{fid}/download").status_code == 401


def test_qr_invite_token_is_redeemed_for_a_session(env):
    fid = share_file(env, make_file(env.media / "a.txt", b"q"))
    enable_auth(env)
    start_local_sharing(env)
    invite = env.state.auth.invite
    assert invite
    c = env.lan()
    assert c.post("/api/auth/redeem", json={"invite": "nope"}, headers=H).status_code == 401
    r = c.post("/api/auth/redeem", json={"invite": invite}, headers=H)
    assert r.status_code == 200 and r.json()["token"] != invite  # long-lived invite is never used directly
    assert c.get(f"/api/files/{fid}/download").content == b"q"
    # regenerate -> old invite dead, existing sessions stay
    env.host.post("/api/auth/invite/regenerate", headers=H)
    assert env.lan().post("/api/auth/redeem", json={"invite": invite}, headers=H).status_code == 401
    assert c.get(f"/api/files/{fid}/download").status_code == 200


def test_changing_password_invalidates_existing_sessions(env):
    fid = share_file(env, make_file(env.media / "a.txt"))
    enable_auth(env)
    start_local_sharing(env)
    c = env.lan()
    c.post("/api/auth/login", json={"password": "hunter22"}, headers=H)
    assert c.get(f"/api/files/{fid}/download").status_code == 200
    env.host.put("/api/settings", json={"password": "another-pass"}, headers=H)
    assert c.get(f"/api/files/{fid}/download").status_code == 401
    assert env.lan().post("/api/auth/login", json={"password": "another-pass"}, headers=H).status_code == 200


def test_password_is_hashed_at_rest_and_never_returned(env):
    enable_auth(env, "plaintext-pw")
    s = env.host.get("/api/settings").json()
    assert s["password_set"] is True and "password_hash" not in s and "plaintext-pw" not in str(s)
    row = env.state.store.get("password_hash")
    assert row.startswith("pbkdf2$") and "plaintext-pw" not in row


def test_settings_validation(env):
    for bad in ({"port": 0}, {"port": 70000}, {"bind_mode": "internet"}, {"session_timeout_minutes": 0}, {"password": "abc"}):
        assert env.host.put("/api/settings", json=bad, headers=H).status_code == 422, bad
