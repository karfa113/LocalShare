# LocalShare

Share files and stream media from your PC or Android phone to any browser on the same Wi‑Fi — **no cloud, no uploads, no copies**.
LocalShare keeps a *reference* to each original file and streams it straight from disk over HTTP (with Range support, so video seeking works).
Other devices just scan a QR code or open a link; they install nothing.

```
┌─ Host (PC / phone) ──────────────┐        Wi‑Fi         ┌─ Any browser ─────────────┐
│ FastAPI + uvicorn (Python)       │  ◄── http://ip:8000 ─│ phone · tablet · TV · PC  │
│ or Kotlin + NanoHTTPD (Android)  │                      │ same React web app        │
│ original files stay where they are                      │ stream · download · browse │
└──────────────────────────────────┘                      └───────────────────────────┘
```

## Status — what is verified and what is not

| Part | State |
|---|---|
| Python backend (shares, Range streaming, auth, WebSocket, QR, device tracking) | **Done. 142 automated tests pass** (in-process + a real server process over TCP) |
| Web UI (React + Vite + TypeScript) | **Done.** Type-checks, builds, screenshot-checked at desktop and phone sizes in Chromium |
| Linux standalone binary (PyInstaller) | **Built and smoke-tested** (UI, API, Range response) |
| Windows `.exe` | **Built and smoke-tested on Windows**: single-file `dist/LocalShare.exe`, no Python needed by end users. Rebuild with `python desktop/build.py` |
| Android host (Kotlin, SAF, foreground service) | **Builds and launches**: debug and signed release APKs, verified on an Android 16 (API 36) emulator. Still **not tested on physical devices**. See [docs/ANDROID.md](docs/ANDROID.md) |
| Product website (`docs/`) | Static site kept in sync with the project; deployable with GitHub Pages from `/docs` |
| Real-device matrix (Windows host, Android host/client, smart TV) | **Not performed** — needs hardware. A checklist is in docs/ANDROID.md |
| Video transcoding | Intentionally absent (MVP spec). Unsupported containers/codecs are *explained*, not converted |

## Quick start (desktop)

Requirements: Python 3.12+, Node 18+ (only to build the UI once).

```bash
./run.sh                       # Linux/macOS      (run.bat on Windows)
./run.sh --share ~/Videos --start-sharing
```

The host UI opens at `http://127.0.0.1:8000` (loopback only). Press **Start sharing**; the page shows the LAN URL and a QR code.

CLI flags: `--port N` · `--share PATH` (repeatable) · `--start-sharing` · `--data-dir DIR` · `--no-browser` · `--static DIR` · `--log-level`.
Environment: `LOCALSHARE_DATA` (settings directory, default `~/.localshare`), `LOCALSHARE_STATIC` (web UI directory).

### Standalone app (no Python needed by end users)

```bash
python desktop/build.py        # builds the web UI, then PyInstaller → dist/LocalShare(.exe)
```
PyInstaller cannot cross-compile; build on each target OS. Tauri is a fine alternative shell if you want a native window — the app is just a local web server plus a browser tab, so it would wrap the same binary as a sidecar.

**Firewall.** The first time Windows sees the server listen it asks for permission — choose *Private networks*. Or run `desktop/windows_firewall.bat` once as Administrator. On Linux: `sudo ufw allow 8000/tcp`. The Settings page shows the right command for your OS.

### Android app (APK)

The Android host is native Kotlin (NanoHTTPD + Storage Access Framework) and needs **no Python or Termux**. It serves the same React UI from APK assets.

Requirements: Android SDK 35, JDK 17+ (Android Studio's bundled JDK works), Node 18+ only to build the web UI.

```powershell
cd frontend; npm run build
cd ..\android
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"   # any JDK 17+ works
.\gradlew.bat assembleDebug      # android\app\build\outputs\apk\debug\app-debug.apk
.\gradlew.bat assembleRelease    # android\app\build\outputs\apk\release\app-release.apk
```

Install on a phone with USB debugging enabled: `adb install -r android\app\build\outputs\apk\release\app-release.apk`.
The debug APK is signed with the debug key. The release APK is signed with the local keystore configured in `android/keystore.properties` (gitignored, together with `android/keystore/`). **Back that keystore up** - Android only accepts updates signed with the same key. Without `keystore.properties`, build `assembleDebug` or add your own signing config.

On first launch, Android 13+ asks for notification permission (needed for the persistent sharing notification). Files are added through the system picker and keep persisted read permission.

### Product website

`docs/` contains the static product site (`index.html`, `app.js`, `styles.css`, bundled fonts). It is ready for GitHub Pages: **Settings → Pages → Deploy from a branch → `main` → `/docs`**. Set `REPO` at the top of `docs/app.js` to your GitHub repo so the download/source/issues links resolve to your releases. Details in [docs/README.md](docs/README.md).

## How it works

* **Two listeners.** A loopback listener (host UI, always on while the app runs) and a LAN listener that exists **only while sharing**. Stopping sharing closes the LAN sockets, aborts every stream, closes WebSockets and revokes every token immediately. Closing the app stops sharing.
* **Roles.** Requests from this machine are *host*; everyone else is *client*. Clients can browse, stream and download shared items — nothing else.
* **IDs, not paths.** Files get opaque HMAC ids. Clients never send or receive a filesystem path, and absolute paths never appear in any response (a test asserts this across all endpoints).
* **Streaming.** `206/200/416`, `Accept-Ranges`, `Content-Range`, `If-Range`, `ETag`; 256 KiB chunks read in worker threads; the response notices client disconnects (which uvicorn otherwise hides) and closes the file handle at once. Verified: 1 GiB streamed with <80 MB server RSS growth; 5 GiB sparse file ranged beyond 4 GiB; 40 abandoned connections leak no descriptors.
* **Playback honesty.** The viewer sniffs the first 128 KB to report *container* and *codecs* separately (“MKV container fine, but H.265 video isn't supported by this browser”).

## Security model

* Read-only by design. There is no upload, write, delete or execute route.
* Optional password (PBKDF2‑SHA256, 200k iterations). The QR code carries a one-time **invite** that is exchanged for a normal expiring session cookie and stripped from the URL. Login attempts are throttled (5 / minute / IP). Changing the password or stopping sharing ends all sessions.
* Host-only API (adding paths, settings, devices, QR) is refused for LAN clients. Mutations require an `X-LocalShare` header and a matching `Origin`, and `Host` must be an IP literal / `localhost` / `*.local` (blocks CSRF and DNS rebinding against `localhost`).
* Binds the chosen private LAN address only (never `0.0.0.0` unless you pick “All private networks”). Public addresses are refused unless explicitly allowed, with a warning.
* Symlinks that leave a shared folder are skipped and re-checked at request time (a link swapped in later is refused).
* HTML/JS/XML are always served as attachments; SVG gets a `sandbox` CSP; `nosniff` everywhere.

**Limits to know:** traffic is plain HTTP (anyone on the same Wi‑Fi could sniff a password or file) — use a network you trust or leave the password on and understand that it protects access, not confidentiality. A reverse proxy or SSH tunnel makes remote traffic look like loopback and therefore *host* — don't put LocalShare behind one. Screen-reader and TV D‑pad support is basic (focus rings, labelled controls); older smart-TV browsers (Chromium < 84) may lay out flex gaps imperfectly.

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && pytest
```
Covers registration, folders, duplicates, delete/move/rename, permission errors, Range + invalid ranges, multi-GB files, bounded memory, simultaneous streams, client reset, server shutdown, IP changes, Wi‑Fi loss, auth, invalid tokens, brute-force throttling, traversal (HTTP and raw socket), CSRF, DNS rebinding, QR round-trip decoding (needs `opencv-python-headless`; skipped otherwise), WebSocket events. The permission test needs a non-root user.

Android: `cd android && .\gradlew.bat test` runs `RangeParserTest` (JVM). SAF behaviour needs a device or emulator — see docs/ANDROID.md.

## Layout

```
backend/   FastAPI app: registry.py (ids, scanning, safety)  streaming.py (Range)  network.py  state.py (lifecycle)
           security.py  auth.py  tracking.py  events.py  qr.py  api/{server,shares,files,network}.py  tests/
frontend/  React + Vite + TS; fonts bundled locally (works offline); src/{pages,components,probe.ts,api.ts,ws.ts}
android/   Kotlin host: SAF registry, NanoHTTPD server (same API), foreground service, WebView shell,
           Gradle build + signing config (keystore.properties is local and gitignored)
desktop/   PyInstaller spec/build, Windows firewall script, .desktop file
docs/      API.md · ANDROID.md · TROUBLESHOOTING.md · product site (index.html, app.js, styles.css) deployable via GitHub Pages
dist/      Build output (LocalShare.exe) - gitignored, attach it to a GitHub release
```
Development: `cd backend && python -m app --no-browser` and `cd frontend && npm run dev` (proxies `/api` to :8000).
Everything user-generated (`dist/`, `build/`, `android/app/build/`, `frontend/dist/`, keystores, `.env`) is listed in `.gitignore`; the source, the docs site and its fonts are committed.
# LocalShare
