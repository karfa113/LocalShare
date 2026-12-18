package app.localshare

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.net.wifi.WifiManager
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat

/**
 * Foreground service that keeps the embedded server alive while the app is in the background.
 * Shows a persistent notification (with a Stop action) for as long as the LAN listener is up, holds a Wi-Fi lock and
 * a partial wake lock so streaming survives the screen turning off, and reacts to Wi-Fi loss / IP changes.
 */
class HostService : Service() {
    companion object {
        const val ACTION_START = "app.localshare.START"; const val ACTION_STOP = "app.localshare.STOP"
        private const val CH = "sharing"; private const val ID = 7
        @Volatile var core: HostCore? = null
        fun begin(ctx: Context) = androidx.core.content.ContextCompat.startForegroundService(ctx, Intent(ctx, HostService::class.java).setAction(ACTION_START))
        fun end(ctx: Context) { ctx.startService(Intent(ctx, HostService::class.java).setAction(ACTION_STOP)) }
        fun get(ctx: Context): HostCore = core ?: synchronized(this) { core ?: HostCore(ctx.applicationContext).also { core = it } }
    }
    private var wifiLock: WifiManager.WifiLock? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private var cb: ConnectivityManager.NetworkCallback? = null
    private var wantSharing = false

    override fun onBind(i: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val c = get(this)
        when (intent?.action) {
            ACTION_STOP -> { wantSharing = false; c.stopSharing(); release(); stopForegroundCompat(); stopSelf(); return START_NOT_STICKY }
            else -> {
                wantSharing = true
                goForeground("Starting…")
                try { c.startControl(); if (!c.sharing) c.startSharing(); notifyState(c); acquire(); watchNetwork(c) }
                catch (e: ShareException) { goForeground(e.message); wantSharing = false }
            }
        }
        return START_NOT_STICKY   // closing the host stops sharing (spec constraint #2); the user restarts it explicitly
    }

    private fun watchNetwork(c: HostCore) {
        if (cb != null) return
        val cm = getSystemService(ConnectivityManager::class.java)
        cb = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(n: Network) { // Wi-Fi came back or changed address: rebind to the new IP
                if (!wantSharing) return
                try { val ip = c.findLanIp()?.second; if (c.sharing && ip != c.lanIp) c.stopSharing(); if (!c.sharing && ip != null) c.startSharing() } catch (_: ShareException) {}
                notifyState(c)
            }
            override fun onLost(n: Network) { if (wantSharing && c.findLanIp() == null) { c.stopSharing(); notifyState(c, "Wi-Fi disconnected – waiting for a network…") } }
        }
        cm.registerNetworkCallback(NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI).addTransportType(NetworkCapabilities.TRANSPORT_ETHERNET).build(), cb!!)
    }

    private fun acquire() {
        if (wifiLock == null) wifiLock = (applicationContext.getSystemService(WIFI_SERVICE) as WifiManager).createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "localshare").apply { setReferenceCounted(false); acquire() }
        if (wakeLock == null) wakeLock = (getSystemService(POWER_SERVICE) as PowerManager).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "localshare:host").apply { setReferenceCounted(false); acquire() }
    }
    private fun release() {
        wifiLock?.let { if (it.isHeld) it.release() }; wakeLock?.let { if (it.isHeld) it.release() }; wifiLock = null; wakeLock = null
        cb?.let { try { getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(it) } catch (_: Exception) {} }; cb = null
    }

    private fun notifyState(c: HostCore, override: String? = null) {
        val text = override ?: if (c.sharing) "Sharing ${c.registry.files.size} files at ${c.baseUrl()} · ${c.tracker.active().size} streaming" else "Not sharing"
        getSystemService(NotificationManager::class.java).notify(ID, build(text))
    }
    private fun build(text: String): Notification {
        val nm = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= 26 && nm.getNotificationChannel(CH) == null) nm.createNotificationChannel(NotificationChannel(CH, getString(R.string.channel_name), NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 1, Intent(this, HostService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_IMMUTABLE)
        return NotificationCompat.Builder(this, CH).setSmallIcon(android.R.drawable.ic_menu_share).setContentTitle("LocalShare is sharing").setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text)).setOngoing(true).setContentIntent(open).addAction(android.R.drawable.ic_media_pause, "Stop sharing", stop).build()
    }
    private fun goForeground(text: String) {
        ServiceCompat.startForeground(this, ID, build(text), if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0)
    }
    private fun stopForegroundCompat() = ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)

    override fun onTaskRemoved(rootIntent: Intent?) { /* swiping the app away keeps sharing running until "Stop sharing" is pressed */ }
    override fun onDestroy() { release(); get(this).stopSharing(); super.onDestroy() }
}
