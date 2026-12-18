package app.localshare

import java.security.MessageDigest
import java.security.SecureRandom
import java.util.concurrent.ConcurrentHashMap
import javax.crypto.Mac
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec
import javax.crypto.spec.SecretKeySpec

/** HTTP Range parsing (RFC 9110). Pure Kotlin so it is unit-testable on a plain JVM. Mirrors backend/app/streaming.py. */
object RangeParser {
    data class Plan(val status: Int, val start: Long, val end: Long, val size: Long) {
        val length: Long get() = if (status == 416 || size == 0L) 0L else end - start + 1
    }
    private val RE = Regex("^\\s*bytes\\s*=\\s*(\\d*)\\s*-\\s*(\\d*)\\s*$", RegexOption.IGNORE_CASE)

    fun parse(header: String?, size: Long): Plan {
        val full = Plan(200, 0, maxOf(size - 1, 0), size)
        if (header.isNullOrBlank()) return full
        val h = header.trim()
        if (!h.lowercase().startsWith("bytes")) return full
        if (h.contains(",")) return full // multi-range: a full 200 response is permitted
        val m = RE.matchEntire(h) ?: return Plan(416, 0, 0, size)
        val a = m.groupValues[1]; val b = m.groupValues[2]
        if (a.isEmpty() && b.isEmpty()) return Plan(416, 0, 0, size)
        if (size == 0L) return Plan(416, 0, 0, size)
        val na = a.toLongOrNull(); val nb = b.toLongOrNull()
        if (a.isEmpty()) { // suffix range
            val n = nb ?: return Plan(416, 0, 0, size)
            if (n == 0L) return Plan(416, 0, 0, size)
            return Plan(206, maxOf(size - n, 0), size - 1, size)
        }
        val start = na ?: return Plan(416, 0, 0, size)
        if (start >= size) return Plan(416, 0, 0, size)
        val end = if (b.isEmpty()) size - 1 else minOf(nb ?: return Plan(416, 0, 0, size), size - 1)
        if (end < start) return Plan(416, 0, 0, size)
        return Plan(206, start, end, size)
    }
}

object Crypto {
    private val rnd = SecureRandom()
    fun token(bytes: Int = 32): String {
        val b = ByteArray(bytes); rnd.nextBytes(b)
        return android.util.Base64.encodeToString(b, android.util.Base64.URL_SAFE or android.util.Base64.NO_PADDING or android.util.Base64.NO_WRAP)
    }
    fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it) }
    fun hmacId(secret: ByteArray, vararg parts: String): String {
        val mac = Mac.getInstance("HmacSHA256"); mac.init(SecretKeySpec(secret, "HmacSHA256"))
        return hex(mac.doFinal(parts.joinToString("\u0000").toByteArray())).substring(0, 20)
    }
    fun hashPassword(pw: String): String {
        val salt = ByteArray(16); rnd.nextBytes(salt)
        return "pbkdf2$200000$${hex(salt)}$${hex(pbkdf2(pw, salt, 200000))}"
    }
    fun checkPassword(pw: String, stored: String): Boolean = try {
        val p = stored.split("$"); val calc = hex(pbkdf2(pw, p[2].chunked(2).map { it.toInt(16).toByte() }.toByteArray(), p[1].toInt()))
        MessageDigest.isEqual(calc.toByteArray(), p[3].toByteArray())
    } catch (e: Exception) { false }
    private fun pbkdf2(pw: String, salt: ByteArray, iters: Int): ByteArray =
        SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(PBEKeySpec(pw.toCharArray(), salt, iters, 256)).encoded
}

class AuthManager {
    private class Tok(val kind: String, val expires: Long?)
    private val tokens = ConcurrentHashMap<String, Tok>()
    @Volatile var invite: String? = null
    private val fails = ConcurrentHashMap<String, MutableList<Long>>()

    fun newSession(timeoutMinutes: Int): Pair<String, Int> {
        val t = Crypto.token(); tokens[t] = Tok("session", System.currentTimeMillis() + timeoutMinutes * 60_000L); return t to timeoutMinutes * 60
    }
    fun regenerateInvite(): String { invite?.let { tokens.remove(it) }; val t = Crypto.token(24); invite = t; tokens[t] = Tok("invite", null); return t }
    fun valid(t: String?): Boolean { if (t == null) return false; val k = tokens[t] ?: return false
        if (k.expires != null && System.currentTimeMillis() > k.expires) { tokens.remove(t); return false }; return true }
    fun revoke(t: String?) { if (t != null) tokens.remove(t) }
    fun revokeAll() { tokens.clear(); invite = null }
    fun blockedFor(ip: String): Int {
        val now = System.currentTimeMillis(); val l = fails.getOrPut(ip) { mutableListOf() }
        synchronized(l) { l.removeAll { now - it > 60_000 }; return if (l.size >= 5) ((60_000 - (now - l.first())) / 1000).toInt() + 1 else 0 }
    }
    fun fail(ip: String) { val l = fails.getOrPut(ip) { mutableListOf() }; synchronized(l) { l.add(System.currentTimeMillis()) } }
    fun clear(ip: String) { fails.remove(ip) }
}

/** Connected devices (IP only – no fingerprinting) and streaming sessions. */
class Tracker(private val emit: (String, Map<String, Any?>, Boolean) -> Unit) {
    class Device(val ip: String, val isHost: Boolean, val first: Long) { @Volatile var last = first; @Volatile var bytes = 0L; @Volatile var ws = 0; @Volatile var online = true }
    class Session(val id: String, val ip: String, val fileId: String, val file: String, val kind: String, val total: Long, val started: Long) {
        @Volatile var bytes = 0L; @Volatile var conns = 0; @Volatile var idleSince: Long? = null; @Volatile var ended: Long? = null; @Volatile var revoked = false; @Volatile var lastProgress = started
    }
    val devices = ConcurrentHashMap<String, Device>()
    val sessions = ConcurrentHashMap<String, Session>()
    private val live = ConcurrentHashMap<String, Session>()
    private var counter = 0

    fun touch(ip: String, host: Boolean): Device {
        val now = System.currentTimeMillis(); var created = false
        val d = devices.getOrPut(ip) { created = true; Device(ip, host, now) }
        if (created && !host) emit("device_connected", mapOf("ip" to ip), true)
        else if (!d.online && !host) { d.online = true; emit("device_connected", mapOf("ip" to ip), true) }
        d.last = now; d.online = true; return d
    }
    @Synchronized fun open(ip: String, host: Boolean, fileId: String, name: String, kind: String, total: Long): Session {
        touch(ip, host); val key = "$ip|$fileId|$kind"; val now = System.currentTimeMillis()
        var s = live[key]
        if (s == null || s.ended != null) {
            s = Session("s${++counter}", ip, fileId, name, kind, total, now); sessions[s.id] = s; live[key] = s
            emit("session_started", mapOf("id" to s.id, "ip" to ip, "file" to name, "kind" to kind), true)
        }
        s.conns++; s.idleSince = null; return s
    }
    fun close(s: Session) { synchronized(this) { s.conns = maxOf(0, s.conns - 1); if (s.conns == 0) s.idleSince = System.currentTimeMillis() } }
    fun add(s: Session, n: Int) { s.bytes += n; s.lastProgress = System.currentTimeMillis(); devices[s.ip]?.let { it.bytes += n; it.last = s.lastProgress } }
    fun revokeAll() { sessions.values.forEach { if (it.ended == null) it.revoked = true } }
    @Synchronized fun sweep() {
        val now = System.currentTimeMillis()
        for ((k, s) in live) if (s.ended == null && s.conns == 0 && s.idleSince != null && now - s.idleSince!! >= 5_000) {
            s.ended = now; live.remove(k); emit("session_ended", mapOf("id" to s.id, "ip" to s.ip, "file" to s.file, "kind" to s.kind), true)
        }
        for (d in devices.values) {
            val busy = d.ws > 0 || sessions.values.any { it.ip == d.ip && it.ended == null }
            if (d.online && !busy && now - d.last > 30_000) { d.online = false; if (!d.isHost) emit("device_disconnected", mapOf("ip" to d.ip), true) } else if (busy) d.online = true
        }
        sessions.values.removeAll { it.ended != null && now - it.ended!! > 300_000 }
    }
    fun active() = sessions.values.filter { it.ended == null }
}
