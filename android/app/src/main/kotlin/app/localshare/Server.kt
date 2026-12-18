package app.localshare

import fi.iki.elonen.NanoHTTPD
import fi.iki.elonen.NanoHTTPD.Response.IStatus
import fi.iki.elonen.NanoWSD
import org.json.JSONArray
import org.json.JSONObject
import java.io.FileInputStream
import java.io.InputStream
import java.net.InetAddress
import java.util.Locale

private class St(private val c: Int, private val d: String) : IStatus {
    override fun getRequestStatus() = c
    override fun getDescription() = "$c $d"
}

/** Streams exactly [remaining] bytes of an original document, counting progress and releasing everything on close. */
private class DocStream(
    private val pfd: android.os.ParcelFileDescriptor, private val fis: FileInputStream, private var remaining: Long,
    private val tracker: Tracker, private val session: Tracker.Session,
) : InputStream() {
    @Volatile private var closed = false
    override fun read(): Int { val b = ByteArray(1); return if (read(b, 0, 1) == -1) -1 else b[0].toInt() and 0xff }
    override fun read(b: ByteArray, off: Int, len: Int): Int {
        if (closed || remaining <= 0 || session.revoked) return -1   // revoked => sharing stopped: cut the stream
        val n = fis.read(b, off, minOf(len.toLong(), remaining, 64 * 1024L).toInt())
        if (n > 0) { remaining -= n; tracker.add(session, n) }
        return n
    }
    override fun available(): Int = minOf(remaining, 64 * 1024L).toInt()
    override fun close() { // NanoHTTPD calls this on completion AND when the client disconnects mid-stream
        if (closed) return; closed = true
        try { fis.close() } catch (_: Exception) {}
        try { pfd.close() } catch (_: Exception) {}
        tracker.close(session)
    }
}

/**
 * Same REST contract as the Python backend, so the identical web UI runs unchanged.
 * Two instances run: a loopback one for the in-app WebView (host role) and, while sharing, a LAN one.
 */
class LocalShareServer(hostname: String?, port: Int, private val core: HostCore) : NanoWSD(hostname, port) {

    private fun json(status: Int, o: Any, desc: String = ""): Response {
        val r = newFixedLengthResponse(St(status, desc.ifEmpty { if (status < 300) "OK" else "Error" }), "application/json; charset=utf-8", o.toString())
        r.addHeader("Cache-Control", "no-store"); return r
    }
    private fun err(status: Int, code: String, msg: String) = json(status, JSONObject().put("error", JSONObject().put("code", code).put("message", msg)))
    private fun harden(r: Response): Response {
        r.addHeader("X-Content-Type-Options", "nosniff"); r.addHeader("Referrer-Policy", "no-referrer"); r.addHeader("Cross-Origin-Resource-Policy", "same-origin"); return r
    }

    private fun hostAllowed(h: String?): Boolean {
        val v = (h ?: return false).trim().lowercase(Locale.ROOT).let { if (it.startsWith("[")) it.drop(1).substringBefore("]") else it.substringBeforeLast(':', it) }
        if (v == "localhost" || v.endsWith(".local")) return true
        return Regex("^\\d{1,3}(\\.\\d{1,3}){3}$").matches(v) || v.contains(':')   // IP literals only: blocks DNS rebinding
    }
    private fun isHost(ip: String?) = ip == "127.0.0.1" || ip == "0:0:0:0:0:0:0:1" || ip == "::1" || ip == core.lanIp

    override fun openWebSocket(handshake: IHTTPSession): WebSocket {
        val ip = handshake.remoteIpAddress ?: ""; val host = isHost(ip)
        val ok = hostAllowed(handshake.headers["host"]) && (host || core.sharing && (!core.authEnabled() || core.auth.valid(token(handshake))))
        return object : WebSocket(handshake) {
            override fun onOpen() {
                if (!ok) { try { close(WebSocketFrame.CloseCode.PolicyViolation, "denied", false) } catch (_: Exception) {}; return }
                core.hub.add(this, host); core.tracker.touch(ip, host).ws++
                try { send(JSONObject().put("type", "hello").put("role", if (host) "host" else "client").put("sharing", core.sharing).toString()) } catch (_: Exception) {}
            }
            override fun onClose(c: WebSocketFrame.CloseCode?, r: String?, remote: Boolean) { core.hub.remove(this); core.tracker.devices[ip]?.let { it.ws = maxOf(0, it.ws - 1) } }
            override fun onMessage(m: WebSocketFrame) { if (m.textPayload == "ping") { try { send("{\"type\":\"pong\"}") } catch (_: Exception) {}; core.tracker.touch(ip, host) } }
            override fun onPong(p: WebSocketFrame?) {}
            override fun onException(e: java.io.IOException?) { core.hub.remove(this) }
        }
    }

    private fun token(s: IHTTPSession): String? {
        s.headers["authorization"]?.let { if (it.startsWith("Bearer ", true)) return it.substring(7).trim() }
        s.cookies.let { c -> for (n in c) if (n == "ls_session") return c.read(n) }
        return s.parms["token"]
    }

    override fun serveHttp(session: IHTTPSession): Response = try { harden(route(session)) }
        catch (e: ShareException) { err(e.status, e.code, e.message) }
        catch (e: Throwable) { err(500, "internal", "Unexpected error: ${e.javaClass.simpleName}") }

    private fun route(s: IHTTPSession): Response {
        val ip = s.remoteIpAddress ?: ""; val host = isHost(ip); val path = s.uri.substringBefore('?'); val m = s.method
        if (!hostAllowed(s.headers["host"])) return err(421, "bad_host", "Unexpected Host header")
        if (!host && !core.sharing) return err(503, "sharing_stopped", "Sharing is currently stopped on the host device.")
        val mutating = m != Method.GET && m != Method.HEAD && m != Method.OPTIONS
        if (mutating) {
            val origin = s.headers["origin"]
            if (origin != null && (origin == "null" || !origin.substringAfter("://").equals(s.headers["host"], true))) return err(403, "bad_origin", "Cross-origin request refused")
            if (s.headers["x-localshare"] != "1") return err(403, "csrf", "Missing X-LocalShare header")
        }
        val tok = if (host) null else token(s)
        val authed = host || !core.authEnabled() || core.auth.valid(tok)
        if (!path.startsWith("/api/")) return staticFile(path)
        val publicApi = path in setOf("/api/health", "/api/me", "/api/auth/login", "/api/auth/redeem", "/api/auth/logout")
        if (!host && !publicApi && !authed) return err(401, "auth_required", "Authentication required")
        if (path != "/api/health") core.tracker.touch(ip, host)
        val body: JSONObject = if (mutating) parseBody(s) else JSONObject()
        val parts = path.removePrefix("/api/").split('/')
        fun need() { if (!host) throw ShareException(403, "host_only", "This action is only available on the host device.") }

        return when {
            path == "/api/health" -> json(200, JSONObject().put("ok", true).put("app", "localshare").put("version", "1.0.0"))
            path == "/api/me" -> json(200, JSONObject().put("role", if (host) "host" else "client").put("ip", ip).put("sharing", core.sharing)
                .put("auth_required", core.authEnabled() && !host).put("authenticated", authed).put("version", "1.0.0")
                .put("prefs", JSONObject().put("default_download", core.prefs.getString("default_download", "inline"))))
            path == "/api/auth/login" && m == Method.POST -> login(body, ip)
            path == "/api/auth/redeem" && m == Method.POST -> redeem(body, ip)
            path == "/api/auth/logout" -> { core.auth.revoke(tok); json(200, JSONObject().put("ok", true)) }
            path == "/api/auth/invite/regenerate" -> { need(); core.auth.regenerateInvite(); json(200, core.status()) }
            path == "/api/server/status" -> { need(); json(200, core.status()) }
            path == "/api/server/network" -> { need(); json(200, core.network()) }
            path == "/api/server/start" && m == Method.POST -> { need(); val st = core.startSharing(); HostService.begin(core.ctx); json(200, st) }   // foreground service keeps us alive in the background
            path == "/api/server/stop" && m == Method.POST -> { need(); val st = core.stopSharing(); HostService.end(core.ctx); json(200, st) }
            path == "/api/server/restart" && m == Method.POST -> { need(); core.stopSharing(); val st = core.startSharing(); HostService.begin(core.ctx); json(200, st) }
            path == "/api/settings" -> { need(); json(200, if (m == Method.PUT) core.saveSettings(body) else core.settings()) }
            path == "/api/shares/files" && m == Method.POST -> { need(); json(200, core.registry.add(strings(body, "paths"), false)) }
            path == "/api/shares/folders" && m == Method.POST -> { need(); json(200, core.registry.add(strings(body, "paths"), true)) }
            path == "/api/shares/refresh" && m == Method.POST -> { need(); core.registry.refresh(body.optString("share_id").ifEmpty { null }, body.optBoolean("reset_exclusions")); json(200, JSONObject().put("counts", core.registry.counts())) }
            path == "/api/shares" && m == Method.GET -> json(200, JSONObject().put("shares", JSONArray().also { a -> core.registry.shares.values.forEach { a.put(core.registry.pub(it)) } }).put("counts", core.registry.counts()))
            path == "/api/shares" && m == Method.DELETE -> { need(); core.registry.clear(); json(200, JSONObject().put("ok", true)) }
            parts[0] == "shares" && parts.size == 2 && m == Method.GET -> json(200, core.registry.pub(core.registry.shares[parts[1]] ?: throw ShareException(404, "not_found", "Unknown share")))
            parts[0] == "shares" && parts.size == 2 && m == Method.DELETE -> { need(); core.registry.remove(parts[1]); json(200, JSONObject().put("ok", true)) }
            parts[0] == "folders" && parts.size == 3 && parts[2] == "contents" -> {
                val p = s.parms
                json(200, core.registry.list(parts[1], p["q"] ?: "", p["type"] ?: "all", p["sort"] ?: "name", p["order"] ?: "asc", p["page"]?.toIntOrNull() ?: 1, (p["page_size"]?.toIntOrNull() ?: 60).coerceIn(1, 500), p["recursive"] == "true"))
            }
            parts[0] == "files" && parts.size == 3 -> file(s, parts[1], parts[2], host, ip, need = ::need)
            parts[0] == "files" && parts.size == 2 && m == Method.DELETE -> { need(); core.registry.unshareFile(parts[1]); json(200, JSONObject().put("ok", true)) }
            path == "/api/devices" -> { need(); json(200, JSONObject().put("devices", core.deviceViews())) }
            path == "/api/sessions" -> { need(); json(200, JSONObject().put("sessions", core.sessionViews(s.parms["active"] == "true"))) }
            path == "/api/network/qr" -> { need(); qr(s) }
            path == "/api/network/link" -> { need(); json(200, JSONObject().put("url", core.link(s.parms["file"], s.parms["folder"]))) }
            else -> err(404, "not_found", "Unknown API route")
        }
    }

    private fun parseBody(s: IHTTPSession): JSONObject {
        val files = HashMap<String, String>()
        return try {
            s.parseBody(files)
            // NanoHTTPD exposes POST bodies as "postData" but writes PUT bodies to a temp file named "content".
            val raw = files["postData"] ?: files["content"]?.let { java.io.File(it).readText() } ?: "{}"
            JSONObject(raw)
        } catch (e: Exception) { JSONObject() }
    }
    private fun strings(o: JSONObject, k: String): List<String> { val a = o.optJSONArray(k) ?: return emptyList(); return (0 until a.length()).map { a.getString(it) } }

    private fun login(b: JSONObject, ip: String): Response {
        if (!core.authEnabled()) return json(200, JSONObject().put("ok", true))
        val wait = core.auth.blockedFor(ip); if (wait > 0) throw ShareException(429, "too_many_attempts", "Too many failed attempts. Try again in ${wait}s.")
        if (!Crypto.checkPassword(b.optString("password"), core.prefs.getString("password_hash", "") ?: "")) { core.auth.fail(ip); throw ShareException(401, "bad_password", "Incorrect password") }
        core.auth.clear(ip); return session(ip)
    }
    private fun redeem(b: JSONObject, ip: String): Response {
        val wait = core.auth.blockedFor(ip); if (wait > 0) throw ShareException(429, "too_many_attempts", "Too many failed attempts. Try again in ${wait}s.")
        if (core.auth.invite == null || b.optString("invite") != core.auth.invite) { core.auth.fail(ip); throw ShareException(401, "bad_invite", "This link is no longer valid. Ask the host for a new QR code.") }
        return session(ip)
    }
    private fun session(ip: String): Response {
        val (t, ttl) = core.auth.newSession(core.prefs.getInt("session_timeout_minutes", 480))
        val r = json(200, JSONObject().put("ok", true).put("token", t).put("expires_in", ttl))
        r.addHeader("Set-Cookie", "ls_session=$t; Path=/; Max-Age=$ttl; HttpOnly; SameSite=Lax"); return r
    }

    private fun qr(s: IHTTPSession): Response {
        val url = core.link(s.parms["file"], s.parms["folder"])
        val png = Qr.png(url)
        val r = newFixedLengthResponse(St(200, "OK"), "image/png", java.io.ByteArrayInputStream(png), png.size.toLong())
        r.addHeader("Cache-Control", "no-store")
        if (s.parms["download"] == "true") r.addHeader("Content-Disposition", "attachment; filename=\"localshare-qr.png\"")
        return r
    }

    private fun file(s: IHTTPSession, id: String, action: String, host: Boolean, ip: String, need: () -> Unit): Response {
        val reg = core.registry; val f = reg.lookup(id)
        when (action) {
            "metadata" -> { reg.open(f).close(); return json(200, reg.metadata(f)) }
            "thumbnail" -> throw ShareException(404, "no_thumbnail", "No thumbnail on Android host")
            "subtitle.vtt" -> return subtitle(f)
            "stream", "download" -> {}
            else -> throw ShareException(404, "not_found", "Unknown route")
        }
        val pfd = reg.open(f)
        val size = pfd.statSize.takeIf { it >= 0 } ?: f.size
        val etag = "\"${size.toString(16)}-${(f.mtime * 1000).toString(16)}\""
        var rangeHeader = s.headers["range"]
        s.headers["if-range"]?.let { if (it != etag) rangeHeader = null }
        val plan = RangeParser.parse(rangeHeader, size)
        if (plan.status == 416) { pfd.close(); return newFixedLengthResponse(St(416, "Range Not Satisfiable"), "text/plain", "").also { it.addHeader("Content-Range", "bytes */$size"); it.addHeader("Accept-Ranges", "bytes") } }
        val kind = if (action == "stream") "stream" else "download"
        val inline = action == "stream" && Registry.inlineSafe(f.mime)
        val sess = core.tracker.open(ip, host, f.id, f.name, kind, size)
        val fis = FileInputStream(pfd.fileDescriptor)
        try { fis.channel.position(plan.start) } catch (e: Exception) { var left = plan.start; while (left > 0) { val n = fis.skip(left); if (n <= 0) break; left -= n } }
        val body = DocStream(pfd, fis, plan.length, core.tracker, sess)
        val status = if (plan.status == 206) St(206, "Partial Content") else St(200, "OK")
        val mime = f.mime + if (f.mime.startsWith("text/")) "; charset=utf-8" else ""
        val r = if (s.method == Method.HEAD) { body.close(); newFixedLengthResponse(status, mime, "").also { it.addHeader("Content-Length", plan.length.toString()) } }
                else newFixedLengthResponse(status, mime, body, plan.length)
        r.setGzipEncoding(false)
        r.addHeader("Accept-Ranges", "bytes"); r.addHeader("ETag", etag); r.addHeader("Cache-Control", "private, no-cache")
        if (plan.status == 206) r.addHeader("Content-Range", "bytes ${plan.start}-${plan.end}/$size")
        val safe = f.name.replace(Regex("[\\r\\n\"\\\\]"), "_")
        r.addHeader("Content-Disposition", "${if (inline) "inline" else "attachment"}; filename=\"${safe.replace(Regex("[^\\x20-\\x7e]"), "_")}\"; filename*=UTF-8''${java.net.URLEncoder.encode(f.name, "UTF-8").replace("+", "%20")}")
        if (f.mime == "image/svg+xml") r.addHeader("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
        return r
    }

    private fun subtitle(f: SharedFile): Response {
        if (f.ext != "srt" && f.ext != "vtt") throw ShareException(404, "not_subtitle", "Not a subtitle file")
        val pfd = core.registry.open(f)
        val text = pfd.use { FileInputStream(it.fileDescriptor).readBytes().take(2 * 1024 * 1024).toByteArray().toString(Charsets.UTF_8) }
        val vtt = if (f.ext == "srt") "WEBVTT\n\n" + text.replace("\r\n", "\n").replace(Regex("(\\d{2}:\\d{2}:\\d{2}),(\\d{3})"), "$1.$2") else text
        return newFixedLengthResponse(St(200, "OK"), "text/vtt; charset=utf-8", vtt)
    }

    private fun staticFile(path: String): Response {
        var p = path.trimStart('/').ifEmpty { "index.html" }
        if (p.contains("..")) return err(404, "not_found", "Not found")
        val assets = core.ctx.assets
        val stream = try { assets.open("www/$p") } catch (_: Exception) { p = "index.html"; assets.open("www/index.html") }   // SPA fallback
        val mime = when (p.substringAfterLast('.').lowercase()) { "html" -> "text/html"; "js" -> "text/javascript"; "css" -> "text/css"; "svg" -> "image/svg+xml"; "woff2" -> "font/woff2"; "woff" -> "font/woff"; "png" -> "image/png"; else -> "application/octet-stream" }
        val r = newChunkedResponse(St(200, "OK"), mime, stream)
        r.addHeader("Cache-Control", if (p == "index.html") "no-cache" else "public, max-age=31536000, immutable")
        return r
    }
}
