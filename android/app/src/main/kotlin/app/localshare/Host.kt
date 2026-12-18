package app.localshare

import android.content.Context
import fi.iki.elonen.NanoHTTPD
import fi.iki.elonen.NanoWSD
import org.json.JSONArray
import org.json.JSONObject
import java.net.Inet4Address
import java.net.NetworkInterface
import java.util.concurrent.CopyOnWriteArrayList

class Hub {
    private class C(val ws: NanoWSD.WebSocket, val host: Boolean)
    private val conns = CopyOnWriteArrayList<C>()
    fun add(ws: NanoWSD.WebSocket, host: Boolean) { conns.add(C(ws, host)) }
    fun remove(ws: NanoWSD.WebSocket) { conns.removeAll { it.ws === ws } }
    fun broadcast(type: String, data: Map<String, Any?>, hostOnly: Boolean) {
        val o = JSONObject().put("type", type); data.forEach { (k, v) -> o.put(k, v ?: JSONObject.NULL) }
        val text = o.toString()
        for (c in conns) if (c.host || !hostOnly) try { c.ws.send(text) } catch (_: Exception) { conns.remove(c) }
    }
    fun closeClients() { for (c in conns) if (!c.host) { try { c.ws.close(NanoWSD.WebSocketFrame.CloseCode.GoingAway, "sharing stopped", false) } catch (_: Exception) {}; conns.remove(c) } }
}

/**
 * Owns registry, auth, tracking and the two listeners:
 *  - loopback server  -> the in-app WebView (host role), runs as long as the process lives
 *  - LAN server       -> bound to the Wi-Fi IPv4 address only while sharing (never 0.0.0.0)
 */
class HostCore(val ctx: Context) {
    val prefs = ctx.getSharedPreferences("localshare", Context.MODE_PRIVATE)
    val hub = Hub()
    val auth = AuthManager()
    val tracker = Tracker { t, d, hostOnly -> hub.broadcast(t, d, hostOnly) }
    val registry = Registry(ctx, prefs) { t, d, hostOnly -> hub.broadcast(t, d, hostOnly) }
    private var control: LocalShareServer? = null
    private var lan: LocalShareServer? = null
    @Volatile var sharing = false; private set
    @Volatile var lanIp: String? = null; private set
    @Volatile var port = 0; private set
    @Volatile var controlPort = 0; private set
    private var startedAt = 0L
    private var warnings = mutableListOf<String>()

    fun authEnabled() = prefs.getBoolean("auth_enabled", false) && !prefs.getString("password_hash", "").isNullOrEmpty()

    @Synchronized fun startControl(): Int {
        if (control == null) {
            registry.load()
            val s = LocalShareServer("127.0.0.1", 0, this); s.start(NanoHTTPD.SOCKET_READ_TIMEOUT, false)
            control = s; controlPort = s.listeningPort
            Thread { while (true) { try { Thread.sleep(2000); tracker.sweep() } catch (_: InterruptedException) { return@Thread } } }.also { it.isDaemon = true }.start()
        }
        return controlPort
    }

    /** First private IPv4 on a Wi-Fi/Ethernet/hotspot interface (skips mobile data, VPN and loopback). */
    fun findLanIp(): Pair<String, String>? {
        val nets = try { NetworkInterface.getNetworkInterfaces()?.toList() ?: emptyList() } catch (_: Exception) { emptyList() }
        val ranked = nets.filter { it.isUp && !it.isLoopback && !it.isVirtual }.flatMap { n ->
            n.inetAddresses.toList().filterIsInstance<Inet4Address>().filter { it.isSiteLocalAddress }.map { n.name to it.hostAddress!! }
        }
        return ranked.firstOrNull { it.first.startsWith("wlan") || it.first.startsWith("eth") || it.first.startsWith("ap") || it.first.startsWith("swlan") } ?: ranked.firstOrNull { !it.first.startsWith("tun") && !it.first.startsWith("rmnet") }
    }

    @Synchronized fun startSharing(): JSONObject {
        if (sharing) throw ShareException(409, "already_sharing", "Sharing is already running")
        val (iface, ip) = findLanIp() ?: throw ShareException(400, "no_lan_interface", "Not connected to Wi-Fi. Connect to your network (or turn on the hotspot) and try again.")
        val wanted = prefs.getInt("port", 8000)
        val server = LocalShareServer(ip, wanted, this)
        try { server.start(NanoHTTPD.SOCKET_READ_TIMEOUT, false) }
        catch (e: java.io.IOException) { throw ShareException(409, "port_unavailable", "Cannot listen on port $wanted: ${e.message}. Choose another port in Settings.") }
        lan = server; lanIp = ip; port = server.listeningPort; sharing = true; startedAt = System.currentTimeMillis()
        warnings = mutableListOf(); this.iface = iface
        if (authEnabled()) auth.regenerateInvite()
        hub.broadcast("server_started", emptyMap(), false)
        return status()
    }
    private var iface: String? = null

    @Synchronized fun stopSharing(): JSONObject {
        if (sharing) {
            tracker.revokeAll(); auth.revokeAll(); sharing = false
            hub.broadcast("server_stopped", emptyMap(), false)
            hub.closeClients()
            lan?.stop(); lan = null; lanIp = null; port = 0     // stop() also closes every open connection => streams end now
            tracker.sweep()
        }
        return status()
    }

    fun shutdown() { stopSharing(); control?.stop(); control = null }

    fun baseUrl() = if (sharing) "http://$lanIp:$port" else null
    fun link(file: String?, folder: String?): String {
        val base = baseUrl() ?: throw ShareException(409, "not_sharing", "Start sharing first.")
        val token = if (authEnabled() && auth.invite != null) "?t=${auth.invite}" else ""
        val frag = when { file != null -> { registry.lookup(file); "#/v/$file" }; folder != null && folder != "root" -> "#/f/$folder"; else -> "" }
        return "$base/$token$frag"
    }

    fun status(): JSONObject = JSONObject().put("sharing", sharing).put("port", if (sharing) port else JSONObject.NULL).put("configured_port", prefs.getInt("port", 8000))
        .put("control_port", controlPort).put("bind_mode", "lan").put("bound_addresses", JSONArray().also { if (sharing) it.put(lanIp) })
        .put("interface", iface ?: JSONObject.NULL).put("lan_ip", lanIp ?: JSONObject.NULL).put("url", baseUrl() ?: JSONObject.NULL)
        .put("share_url", baseUrl()?.let { it + if (authEnabled() && auth.invite != null) "/?t=${auth.invite}" else "/" } ?: JSONObject.NULL)
        .put("auth_enabled", authEnabled()).put("started_at", if (sharing) startedAt / 1000 else JSONObject.NULL).put("uptime", if (sharing) (System.currentTimeMillis() - startedAt) / 1000 else 0)
        .put("warnings", JSONArray(warnings)).put("mdns", false).put("platform", "Android")
        .put("counts", registry.counts().put("devices", tracker.devices.values.count { it.online && !it.isHost }).put("active_sessions", tracker.active().size))

    fun network(): JSONObject {
        val ifs = JSONArray(); findLanIp()?.let { ifs.put(JSONObject().put("name", it.first).put("ip", it.second).put("netmask", "").put("private", true).put("virtual", false).put("default_route", true).put("score", 100)) }
        return JSONObject().put("interfaces", ifs).put("selected", iface ?: JSONObject.NULL).put("lan_ip", findLanIp()?.second ?: JSONObject.NULL).put("ambiguous", false).put("warnings", JSONArray())
            .put("firewall", JSONObject().put("platform", "Android").put("command", "No firewall changes needed on Android.")
                .put("note", "If other devices cannot connect, make sure both are on the same Wi-Fi and that 'AP / client isolation' is off in the router (guest networks often have it on)."))
    }

    fun settings(): JSONObject = JSONObject().put("port", prefs.getInt("port", 8000)).put("bind_mode", "lan").put("interface", "").put("auth_enabled", authEnabled())
        .put("password_set", !prefs.getString("password_hash", "").isNullOrEmpty()).put("session_timeout_minutes", prefs.getInt("session_timeout_minutes", 480))
        .put("auto_start_sharing", prefs.getBoolean("auto_start_sharing", false)).put("allow_symlinks", false).put("include_hidden", prefs.getBoolean("include_hidden", false))
        .put("default_download", prefs.getString("default_download", "inline")).put("allow_public_bind", false)

    fun saveSettings(b: JSONObject): JSONObject {
        val e = prefs.edit(); var restart = false; var reindex = false
        if (b.has("port")) { val p = b.getInt("port"); if (p !in 1..65535) throw ShareException(422, "invalid_request", "port: must be 1-65535"); e.putInt("port", p); restart = sharing }
        if (b.has("session_timeout_minutes")) e.putInt("session_timeout_minutes", b.getInt("session_timeout_minutes").coerceIn(1, 60 * 24 * 30))
        if (b.has("auto_start_sharing")) e.putBoolean("auto_start_sharing", b.getBoolean("auto_start_sharing"))
        if (b.has("include_hidden")) { e.putBoolean("include_hidden", b.getBoolean("include_hidden")); reindex = true }
        if (b.has("default_download")) e.putString("default_download", b.getString("default_download"))
        if (b.optBoolean("clear_password")) { e.putString("password_hash", ""); e.putBoolean("auth_enabled", false) }
        if (b.has("password")) { val pw = b.getString("password"); if (pw.length < 4) throw ShareException(422, "invalid_request", "password: at least 4 characters"); e.putString("password_hash", Crypto.hashPassword(pw)); if (sharing) auth.revokeAll() }
        if (b.has("auth_enabled")) {
            if (b.getBoolean("auth_enabled") && prefs.getString("password_hash", "").isNullOrEmpty() && !b.has("password")) throw ShareException(400, "password_required", "Set a password before enabling authentication.")
            e.putBoolean("auth_enabled", b.getBoolean("auth_enabled"))
        }
        e.apply()
        if (reindex) registry.refresh(null, false)
        if (sharing) { if (authEnabled()) auth.regenerateInvite() else auth.revokeAll() }
        return JSONObject().put("settings", settings()).put("restart_required", restart)
    }

    fun deviceViews(): JSONArray {
        val now = System.currentTimeMillis(); val a = JSONArray()
        for (d in tracker.devices.values.filter { !it.isHost }.sortedBy { it.first }) {
            val cur = tracker.active().filter { it.ip == d.ip }.maxByOrNull { it.lastProgress }
            a.put(JSONObject().put("ip", d.ip).put("is_host", false).put("status", if (d.online) "online" else "offline").put("first_seen", d.first / 1000).put("last_seen", d.last / 1000)
                .put("idle_seconds", (now - d.last) / 1000).put("requests", 0).put("bytes_sent", d.bytes).put("current_file", cur?.file ?: JSONObject.NULL)
                .put("activity", cur?.kind ?: if (d.ws > 0) "connected" else JSONObject.NULL).put("active_sessions", tracker.active().count { it.ip == d.ip }))
        }
        return a
    }
    fun sessionViews(onlyActive: Boolean): JSONArray {
        val a = JSONArray(); val now = System.currentTimeMillis()
        for (s in tracker.sessions.values.filter { !onlyActive || it.ended == null }.sortedByDescending { it.started })
            a.put(JSONObject().put("id", s.id).put("ip", s.ip).put("file_id", s.fileId).put("file", s.file).put("kind", s.kind).put("status", if (s.ended == null) "active" else "ended")
                .put("stalled", s.ended == null && now - s.lastProgress > 120_000).put("started", s.started / 1000).put("ended_at", s.ended?.let { it / 1000 } ?: JSONObject.NULL)
                .put("bytes_sent", s.bytes).put("total", s.total).put("connections", s.conns))
        return a
    }
}
