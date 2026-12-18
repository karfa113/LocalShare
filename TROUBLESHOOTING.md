# Troubleshooting

**Other devices can't open the link.**
1. Same network? Phone on mobile data or a different Wi‑Fi (guest vs main) won't reach it. Guest networks often enable *client isolation* — devices can't talk to each other; use the main network or a hotspot from the host.
2. Firewall. Windows: allow *Private networks* when prompted, or run `desktop/windows_firewall.bat` as Administrator. Linux: `sudo ufw allow 8000/tcp`. Settings → Firewall shows the command for your OS.
3. Is sharing on? The nav button must say *Stop sharing*. Closing the app stops sharing.
4. Wrong adapter. With VPNs/virtual machines several addresses exist. Settings → Network interface → pick the Wi‑Fi/Ethernet one. The dashboard warns when it's ambiguous.
5. Port busy: *"Cannot listen on port …"* → change the port in Settings.

**Link worked, then stopped.** The host's IP changed (DHCP) or Wi‑Fi dropped. LocalShare rebinds automatically and shows a new QR code; rescan it. Clients show *Sharing paused* and reconnect by themselves.

**"This browser can't play this video."** The *Browser check* strip shows which part fails. Container problems (AVI, WMV, FLV, TS) and codec problems (H.265/HEVC, Dolby/DTS audio) need a different browser/device or a desktop player; there is deliberately no transcoding. Safari lacks MKV/WebM-VP9 on older versions; Chrome/Edge/Firefox on Android play most H.264/AAC MP4.

**Video starts but seeking is slow.** MP4s with the index (`moov`) at the end must be fully fetched before playback; re-mux once: `ffmpeg -i in.mp4 -c copy -movflags +faststart out.mp4`. Wi‑Fi bandwidth matters more than LocalShare — 5 GHz beats 2.4 GHz.

**A file shows "Unavailable".** It was moved/renamed/deleted, the drive is unplugged, or permission changed. Restore it (or reconnect the drive) and press *Refresh*; or remove it from sharing.

**Password page keeps appearing.** Sessions expire (Settings → timeout), and stopping sharing or changing the password ends them. Scan a fresh QR code.

**PDF doesn't preview on a phone.** Many mobile browsers have no inline PDF viewer; the viewer offers *Open in new tab* / *Download* instead.

**QR scan fails.** Increase screen brightness, or use *Download PNG*. The code has the standard 4-module quiet zone.

**"Host header" / `421`.** You opened it via a hostname that isn't an IP address, `localhost`, or `*.local`. Use the IP URL shown on the dashboard.

**Copy button does nothing on a client.** Browsers only expose the clipboard on HTTPS/localhost; LocalShare falls back to a legacy copy, and failing that shows the link to select.

**Windows: `python` not found.** Install Python 3.12+ from python.org and tick *Add to PATH*, or use `py -3`.
