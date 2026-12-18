"""Interface selection, bind planning, IP changes, QR correctness, WebSocket events."""
import asyncio
import json

import pytest

from app import state as state_mod
from app.network import Iface, choose_interface, plan_bind
from conftest import H, LAN_IP, make_file, share_file, start_local_sharing


def wsc(client):
    """TestClient always sends 'Host: testserver' on websocket upgrades; send a realistic one
    (our DNS-rebinding guard correctly refuses 'testserver')."""
    host = str(client.base_url.netloc.decode() if hasattr(client.base_url.netloc, "decode") else client.base_url.netloc)
    return client.websocket_connect("/api/ws", headers={"host": host})


def I(name, ip, private=True, virtual=False, default=False):
    f = Iface(name, ip, "255.255.255.0", private, virtual, default)
    f.score = (50 if private else 0) + (30 if default else 0) - (40 if virtual else 0)
    return f


# ---- interface selection -------------------------------------------------------------------------
def test_prefers_default_route_private_physical_interface():
    ifs = sorted([I("docker0", "172.17.0.1", virtual=True), I("wlan0", "192.168.1.105", default=True), I("eth1", "10.0.0.4")], key=lambda f: -f.score)
    chosen, ambiguous = choose_interface(ifs)
    assert chosen.ip == "192.168.1.105" and not ambiguous


def test_two_comparable_lans_are_flagged_ambiguous_and_user_choice_wins():
    ifs = [I("eth0", "192.168.1.5", default=True), I("wlan0", "192.168.1.9", default=True)]
    chosen, ambiguous = choose_interface(ifs)
    assert ambiguous
    picked, amb = choose_interface(ifs, preferred="wlan0")
    assert picked.ip == "192.168.1.9" and not amb
    assert choose_interface(ifs, preferred="192.168.1.5")[0].name == "eth0"


def test_stopped_server_binds_loopback_only():
    plan = plan_bind("lan", "", False, sharing_active=False, ifaces=[I("wlan0", "192.168.1.5", default=True)])
    assert plan.addresses == ["127.0.0.1"]


def test_lan_mode_binds_loopback_plus_chosen_lan_ip_not_all_interfaces():
    plan = plan_bind("lan", "", False, True, [I("wlan0", "192.168.1.5", default=True), I("tun0", "10.8.0.2", virtual=True)])
    assert plan.addresses == ["127.0.0.1", "192.168.1.5"] and "0.0.0.0" not in plan.addresses


def test_public_address_is_refused_by_default_and_warns_when_allowed():
    pub = [I("eth0", "203.0.113.7", private=False, default=True)]
    plan = plan_bind("lan", "", False, True, pub)
    assert plan.addresses == ["127.0.0.1"] and plan.lan_ip is None and "public address" in plan.warnings[0]
    allowed = plan_bind("lan", "", True, True, pub)
    assert "203.0.113.7" in allowed.addresses and any("EXPOSED" in w for w in allowed.warnings)


def test_all_mode_warns_and_skips_public_interfaces():
    ifs = [I("eth0", "192.168.1.5", default=True), I("ppp0", "203.0.113.7", private=False)]
    plan = plan_bind("all", "", False, True, ifs)
    assert plan.addresses == ["127.0.0.1", "192.168.1.5"] and any("EVERY" in w for w in plan.warnings)


def test_no_lan_interface_gives_actionable_error(env, monkeypatch):
    monkeypatch.setattr(state_mod, "list_interfaces", lambda: [])
    r = env.host.post("/api/server/start", json={"port": 0}, headers=H)
    assert r.status_code == 400 and r.json()["error"]["code"] == "no_lan_interface"
    assert "Wi-Fi" in r.json()["error"]["message"] or "LAN" in r.json()["error"]["message"]


# ---- IP change handling ----------------------------------------------------------------------------
def test_ip_change_while_sharing_triggers_rebind_to_new_address(env, monkeypatch):
    st = env.state
    old = [I("wlan0", "192.168.1.5", default=True)]
    new = [I("wlan0", "192.168.1.77", default=True)]
    current = {"v": old}
    monkeypatch.setattr(state_mod, "list_interfaces", lambda: current["v"])
    st.refresh_own_ips()

    starts: list = []

    async def fake_start_locked(port):
        starts.append(port)
        ifs = current["v"]
        st.sharing, st.port, st.lan_ip, st.bound = True, 8000, ifs[0].ip, ["127.0.0.1", ifs[0].ip]
        st._ip_signature = st._signature(ifs)
        return st.status()

    monkeypatch.setattr(st, "_start_locked", fake_start_locked)
    events: list = []
    st.emit = lambda t, d=None, h=False: events.append((t, d))

    async def scenario():
        st._lock = asyncio.Lock()
        await fake_start_locked(8000)
        assert st.lan_ip == "192.168.1.5" and st.share_url() == "http://192.168.1.5:8000/"
        await st._check_network()  # nothing changed -> nothing happens
        assert len(starts) == 1
        current["v"] = new  # DHCP hands out a new lease
        await st._check_network()
        assert len(starts) == 2 and st.lan_ip == "192.168.1.77"
        assert st.share_url() == "http://192.168.1.77:8000/"
        assert ("network_changed", {"old_ip": "192.168.1.5", "new_ip": "192.168.1.77"}) in events

    asyncio.run(scenario())


def test_wifi_lost_stops_sharing_with_reason_instead_of_crashing(env, monkeypatch):
    st = env.state
    current = {"v": [I("wlan0", "192.168.1.5", default=True)]}
    monkeypatch.setattr(state_mod, "list_interfaces", lambda: current["v"])
    events: list = []
    st.emit = lambda t, d=None, h=False: events.append(t)

    async def scenario():
        st._lock = asyncio.Lock()
        st.sharing, st.port, st.lan_ip, st.bound = True, 8000, "192.168.1.5", ["127.0.0.1", "192.168.1.5"]
        st._ip_signature = st._signature(current["v"])
        current["v"] = []
        await st._check_network()

    asyncio.run(scenario())
    assert not st.sharing and "server_stopped" in events and st.warnings


# ---- QR codes ------------------------------------------------------------------------------------------
def decode_qr(png: bytes) -> str:
    cv2 = pytest.importorskip("cv2")
    import numpy as np

    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
    img = cv2.copyMakeBorder(img, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    return text


def test_qr_requires_active_sharing(env):
    r = env.host.get("/api/network/qr")
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_sharing"


def test_qr_encodes_exact_host_url_and_regenerates_when_port_changes(env):
    port = start_local_sharing(env)
    r = env.host.get("/api/network/qr")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert decode_qr(r.content) == f"http://127.0.0.1:{port}/"
    port2 = env.host.post("/api/server/restart", json={"port": 0}, headers=H).json()["port"]
    assert decode_qr(env.host.get("/api/network/qr").content) == f"http://127.0.0.1:{port2}/"


def test_qr_for_file_and_folder_links_and_svg_and_download(env):
    fid = share_file(env, make_file(env.media / "a.mp4"))
    sub = env.media / "lib"
    make_file(sub / "x.txt")
    folder = env.host.post("/api/shares/folders", json={"paths": [str(sub)]}, headers=H).json()["added"][0]["folder_id"]
    port = start_local_sharing(env)
    assert decode_qr(env.host.get("/api/network/qr", params={"file": fid}).content) == f"http://127.0.0.1:{port}/#/v/{fid}"
    assert decode_qr(env.host.get("/api/network/qr", params={"folder": folder}).content) == f"http://127.0.0.1:{port}/#/f/{folder}"
    svg = env.host.get("/api/network/qr", params={"format": "svg"})
    assert svg.headers["content-type"] == "image/svg+xml" and b"<svg" in svg.content
    dl = env.host.get("/api/network/qr", params={"download": "true"})
    assert 'attachment; filename="localshare-qr.png"' == dl.headers["content-disposition"]
    assert env.host.get("/api/network/qr", params={"file": "../../etc"}).status_code in (404, 422)


def test_qr_includes_invite_token_when_password_protection_enabled(env):
    env.host.put("/api/settings", json={"auth_enabled": True, "password": "hunter22"}, headers=H)
    port = start_local_sharing(env)
    inv = env.state.auth.invite
    assert decode_qr(env.host.get("/api/network/qr").content) == f"http://127.0.0.1:{port}/?t={inv}"
    assert env.host.get("/api/server/status").json()["share_url"] == f"http://127.0.0.1:{port}/?t={inv}"
    # the displayed/plain URL never contains the token
    assert env.host.get("/api/server/status").json()["url"] == f"http://127.0.0.1:{port}"


def test_qr_is_generated_locally_no_network_calls(env, monkeypatch):
    import socket

    start_local_sharing(env)

    def boom(*a, **k):
        raise AssertionError("QR generation must not touch the network")

    monkeypatch.setattr(socket, "getaddrinfo", boom)
    assert env.host.get("/api/network/qr").status_code == 200


# ---- sharing lifecycle ------------------------------------------------------------------------------------
def test_stop_revokes_tokens_and_clients_are_refused(env):
    fid = share_file(env, make_file(env.media / "a.txt", b"x"))
    env.host.put("/api/settings", json={"auth_enabled": True, "password": "hunter22"}, headers=H)
    start_local_sharing(env)
    c = env.lan()
    c.post("/api/auth/login", json={"password": "hunter22"}, headers=H)
    assert c.get(f"/api/files/{fid}/download").status_code == 200
    env.host.post("/api/server/stop", headers=H)
    assert not env.state.auth.tokens and env.state.auth.invite is None
    r = c.get(f"/api/files/{fid}/download")
    assert r.status_code == 503 and r.json()["error"]["code"] == "sharing_stopped"
    start_local_sharing(env)
    assert c.get(f"/api/files/{fid}/download").status_code == 401  # old session did not survive


def test_double_start_is_a_conflict_and_stop_is_idempotent(env):
    start_local_sharing(env)
    assert env.host.post("/api/server/start", json={"port": 0}, headers=H).status_code == 409
    assert env.host.post("/api/server/stop", headers=H).status_code == 200
    assert env.host.post("/api/server/stop", headers=H).status_code == 200


def test_status_reports_everything_the_dashboard_needs(env):
    share_file(env, make_file(env.media / "a.txt"))
    port = start_local_sharing(env)
    s = env.host.get("/api/server/status").json()
    for k in ("sharing", "port", "url", "lan_ip", "interface", "bind_mode", "warnings", "counts", "uptime", "auth_enabled"):
        assert k in s
    assert s["sharing"] and s["port"] == port and s["counts"]["files"] == 1
    net = env.host.get("/api/server/network").json()
    assert "interfaces" in net and "firewall" in net and "command" in net["firewall"]


# ---- device tracking & websocket -----------------------------------------------------------------------------
def test_device_dashboard_tracks_lan_clients_but_not_the_host(env):
    fid = share_file(env, make_file(env.media / "a.txt", b"abc"))
    start_local_sharing(env)
    env.host.get(f"/api/files/{fid}/download")
    c1, c2 = env.lan("192.0.2.10"), env.lan("192.0.2.11")
    c1.get("/api/folders/root/contents")
    c2.get(f"/api/files/{fid}/download")
    devs = {d["ip"]: d for d in env.host.get("/api/devices").json()["devices"]}
    assert set(devs) == {"192.0.2.10", "192.0.2.11"}
    d = devs["192.0.2.11"]
    assert d["status"] == "online" and d["first_seen"] <= d["last_seen"] and d["bytes_sent"] == 3
    assert c1.get("/api/devices").status_code == 403  # clients cannot enumerate other devices


def test_websocket_pushes_library_events_without_reload(env):
    start_local_sharing(env)
    with wsc(env.host) as ws:
        assert ws.receive_json()["type"] == "hello"
        p = make_file(env.media / "n.txt")
        env.host.post("/api/shares/files", json={"paths": [str(p)]}, headers=H)
        assert ws.receive_json()["type"] == "file_added"
        sub = env.media / "d"
        make_file(sub / "f.txt")
        sid = env.host.post("/api/shares/folders", json={"paths": [str(sub)]}, headers=H).json()["added"][0]["id"]
        assert ws.receive_json()["type"] == "folder_added"
        env.host.post("/api/shares/refresh", json={"share_id": sid}, headers=H)
        assert ws.receive_json()["type"] == "folder_refreshed"
        env.host.delete(f"/api/shares/{sid}", headers=H)
        assert ws.receive_json()["type"] == "folder_removed"


def test_websocket_file_unavailable_event(env):
    p = make_file(env.media / "v.txt")
    fid = share_file(env, p)
    with wsc(env.host) as ws:
        ws.receive_json()
        p.unlink()
        env.host.get(f"/api/files/{fid}/download")
        msg = ws.receive_json()
        assert msg["type"] == "file_unavailable" and msg["file_id"] == fid


def test_device_events_and_session_events_reach_host_only(env):
    fid = share_file(env, make_file(env.media / "a.bin", b"x" * 1000))
    start_local_sharing(env)
    lan = env.lan("192.0.2.30")
    with wsc(env.host) as hws, wsc(lan) as cws:
        assert hws.receive_json()["type"] == "hello" and cws.receive_json()["role"] == "client"
        # host sees the client's websocket connect as a device event
        ev = hws.receive_json()
        assert ev["type"] == "device_connected" and ev["ip"] == "192.0.2.30"
        lan.get(f"/api/files/{fid}/download")
        assert hws.receive_json()["type"] == "session_started"
        p = make_file(env.media / "later.txt")
        env.host.post("/api/shares/files", json={"paths": [str(p)]}, headers=H)
        # the client's very next message is the library event, never the host-only ones before it
        assert cws.receive_json()["type"] == "file_added"


def test_websocket_ping_pong_and_server_stop_event(env):
    start_local_sharing(env)
    with wsc(env.host) as ws:
        ws.receive_json()
        ws.send_text("ping")
        assert ws.receive_json()["type"] == "pong"
        env.host.post("/api/server/stop", headers=H)
        assert ws.receive_json()["type"] == "server_stopped"


def test_subtitles_srt_converted_to_vtt_and_attached_to_video(env):
    make_file(env.media / "film" / "movie.mp4", b"v")
    make_file(env.media / "film" / "movie.en.srt", "1\n00:00:01,500 --> 00:00:03,000\nHéllo\n".encode())
    sh = env.host.post("/api/shares/folders", json={"paths": [str(env.media / "film")]}, headers=H).json()["added"][0]
    items = env.host.get(f"/api/folders/{sh['folder_id']}/contents").json()["items"]
    vid = next(i for i in items if i["name"] == "movie.mp4")
    subs = env.host.get(f"/api/files/{vid['id']}/metadata").json()["subtitles"]
    assert len(subs) == 1 and subs[0]["label"] == "en"
    vtt = env.host.get(f"/api/files/{subs[0]['id']}/subtitle.vtt")
    assert vtt.text.startswith("WEBVTT") and "00:00:01.500 --> 00:00:03.000" in vtt.text and "Héllo" in vtt.text


def test_image_thumbnail(env):
    from PIL import Image

    p = env.media / "pic.png"
    Image.new("RGB", (1200, 800), (200, 30, 30)).save(p)
    fid = share_file(env, p)
    r = env.host.get(f"/api/files/{fid}/thumbnail?size=200")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    im = Image.open(__import__("io").BytesIO(r.content))
    assert max(im.size) == 200
    txt = share_file(env, make_file(env.media / "t.txt"))
    assert env.host.get(f"/api/files/{txt}/thumbnail").status_code == 404
