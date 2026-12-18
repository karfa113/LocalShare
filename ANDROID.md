# Android host

> **Status: builds and launches.** Debug and signed release APKs compile and run on an Android 16 (API 36) emulator; the embedded web UI is served over loopback and the Settings toggles persist. The **real-device checklist below has still not been performed**, so treat Android hosting as beta until it has.

## What it is

A native app (Kotlin) that **does not need Termux or Python**:

| Piece | File | Role |
|---|---|---|
| Storage Access Framework | `MainActivity.kt` | `OpenMultipleDocuments` / `OpenDocumentTree` pickers; takes **persistable** read permission for every result |
| Registry | `Registry.kt` | Keeps `content://` URIs (never paths), HMAC ids, folder tree via `DocumentsContract` child queries, availability states (`permission_denied`, `file_missing`, `folder_missing`) |
| Server | `Server.kt` | NanoHTTPD + NanoWSD implementing the **same REST/WebSocket contract**; Range streaming straight from `ContentResolver.openFileDescriptor` |
| Core | `Host.kt`, `Core.kt` | Two listeners (loopback for the WebView, Wi‑Fi IPv4 only while sharing), auth, tracker, hub |
| Foreground service | `HostService.kt` | Persistent notification with *Stop sharing*, Wi‑Fi + wake locks, reacts to Wi‑Fi loss / IP change |
| UI | `assets/www` | The **same React app**, copied from `frontend/dist` by Gradle; `window.LocalShareHost.pick()` swaps the desktop file browser for the system picker |

Differences from desktop: no thumbnails, no mDNS, simplified Settings (port, password, timeout, default click action), single-interface bind (Wi‑Fi/Ethernet/hotspot), no symlink options.

## Build

```bash
cd frontend && npm install && npm run build      # produces frontend/dist
cd ../android && ./gradlew assembleDebug         # needs Android SDK 35, JDK 17+
adb install app/build/outputs/apk/debug/app-debug.apk
```

For a signed release APK use `./gradlew assembleRelease`. Signing is read from `android/keystore.properties` (gitignored, with the keystore under `android/keystore/`); back that keystore up, because Android only accepts updates signed with the same key. On Windows use `gradlew.bat` and set `JAVA_HOME` to a JDK 17+ (for example Android Studio's bundled JDK).
`minSdk 24`, `targetSdk 35`. Android 13+ asks for notification permission (needed to show the persistent notification).

## Unit test (JVM, no device)

`./gradlew test` runs `RangeParserTest`, the same table as the Python `test_parse_range`.

## Real-device checklist (not yet performed)

Mark each with date + device.

- [ ] **SAF files**: pick 3 files from different providers (Downloads, SD card, Google Drive if offered) → all appear; kill the app, reopen → still listed (persistable grants).
- [ ] **SAF folder**: pick a nested folder → hierarchy matches; add a file in Files app → *Refresh* shows it.
- [ ] **Revocation**: Settings → Apps → LocalShare → remove a URI grant (or clear storage permission) → item turns *Unavailable: permission_denied*, server keeps running.
- [ ] **Removable storage**: eject SD card while a stream is running → stream ends, item shows *file_missing/inaccessible*; reinsert + Refresh → recovers.
- [ ] **Stream**: Chrome on a PC plays an MP4 from the phone, seeks (check the Devices page shows 206s), pause/resume.
- [ ] **Concurrency**: phone A plays video 1, phone B downloads a PDF, a TV browser plays video 2, tablet browses — all at once.
- [ ] **Background**: start sharing, switch to another app, turn screen off 10 min → streams continue; notification stays; *Stop sharing* in the notification stops everything and removes it.
- [ ] **Wi‑Fi loss**: toggle Wi‑Fi off → notification says waiting; on again (new IP) → sharing resumes, new QR works.
- [ ] **Hotspot**: host the phone's own hotspot, client joins it → works (address is `192.168.43.1`-style).
- [ ] **Password + QR**: QR logs a client in without typing; wrong password throttled after 5 tries.
- [ ] **Doze/OEM battery savers** (Xiaomi, Samsung, Huawei): see https://dontkillmyapp.com — exclude LocalShare from battery optimisation if streams die after screen-off.
- [ ] **Large file**: stream a >4 GB video from the phone.
