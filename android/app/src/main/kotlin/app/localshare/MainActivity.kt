package app.localshare

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.View
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import org.json.JSONArray

/**
 * Hosts the shared web UI in a WebView (pointing at the loopback server) and bridges the Storage Access Framework pickers.
 * The page calls window.LocalShareHost.pick('files'|'folder'); we take PERSISTABLE read permission on every result and hand
 * the content:// URIs back through window.__lsPicked(json). Android content URIs are never treated as file paths.
 */
class MainActivity : AppCompatActivity() {
    private lateinit var web: WebView
    private var pendingKind = "files"

    private val pickFiles = registerForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris -> deliver(uris, false) }
    private val pickTree = registerForActivityResult(ActivityResultContracts.OpenDocumentTree()) { uri -> deliver(listOfNotNull(uri), true) }
    private val notifPerm = registerForActivityResult(ActivityResultContracts.RequestPermission()) { startHost() }

    private fun deliver(uris: List<Uri>, folder: Boolean) {
        val out = JSONArray()
        for (u in uris) {
            try { contentResolver.takePersistableUriPermission(u, Intent.FLAG_GRANT_READ_URI_PERMISSION); out.put(u.toString()) }
            catch (e: SecurityException) { /* provider does not offer persistable grants: skip rather than share something we will lose */ }
        }
        val js = "window.__lsPicked && window.__lsPicked(${org.json.JSONObject.quote(out.toString())}, ${org.json.JSONObject.quote(if (folder) "folder" else "files")})"
        runOnUiThread { web.evaluateJavascript(js, null) }
    }

    inner class Bridge {
        @JavascriptInterface fun pick(kind: String) { pendingKind = kind; runOnUiThread { if (kind == "folder") pickTree.launch(null) else pickFiles.launch(arrayOf("*/*")) } }
        @JavascriptInterface fun isAndroid(): Boolean = true
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE != 0) WebView.setWebContentsDebuggingEnabled(true)
        web = WebView(this).apply {
            // Native feel: no browser chrome/gestures, no tap highlight, no overscroll glow.
            setBackgroundColor(Color.parseColor("#1e4a37"))
            overScrollMode = View.OVER_SCROLL_NEVER
            isVerticalScrollBarEnabled = false; isHorizontalScrollBarEnabled = false
            settings.javaScriptEnabled = true; settings.domStorageEnabled = true; settings.mediaPlaybackRequiresUserGesture = false
            settings.allowFileAccess = false; settings.allowContentAccess = false
            settings.setSupportZoom(false); settings.builtInZoomControls = false; settings.displayZoomControls = false
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(v: WebView, r: android.webkit.WebResourceRequest) = !(r.url.host == "127.0.0.1")
            }
            webChromeClient = WebChromeClient()
            addJavascriptInterface(Bridge(), "LocalShareHost")
        }
        setContentView(web)
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) notifPerm.launch(Manifest.permission.POST_NOTIFICATIONS)
        else startHost()
    }

    /** Starts the loopback server (host UI) immediately; LAN sharing starts only when the user taps "Start sharing". */
    private fun startHost() {
        val core = HostHolderBridge.core(this)
        val port = core.startControl()
        web.loadUrl("http://127.0.0.1:$port/")
        if (core.prefs.getBoolean("auto_start_sharing", false)) ContextCompat.startForegroundService(this, Intent(this, HostService::class.java).setAction(HostService.ACTION_START))
    }

    override fun onBackPressed() { if (web.canGoBack()) web.goBack() else super.onBackPressed() }
}

object HostHolderBridge { fun core(ctx: android.content.Context) = HostService.get(ctx) }
