import { useEffect, useRef, useState } from 'react';
import { api, type Device, type Session, type Status } from '../api';
import { useLive } from '../ws';
import { ago, bytes, copy, dur } from '../util';
import { Copy, Download, QrI, Refresh, Warn, Wifi } from '../components/Icons';
import { Cursor, Mascot, Notice, useToast } from '../components/Bits';

export function Home({ status, busy, onToggle, reload }: { status: Status | null; busy: boolean; onToggle: () => void; reload: () => void }) {
  const toast = useToast();
  const [devices, setDevices] = useState<Device[]>([]);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [bust, setBust] = useState(0);
  const sharing = !!status?.sharing;

  // Uptime ticks live: the server value is only a snapshot, so count from it locally and resync on each reload.
  const [now, setNow] = useState(() => Date.now());
  const upBase = useRef({ uptime: 0, at: Date.now() });
  useEffect(() => { if (status) upBase.current = { uptime: status.uptime, at: Date.now() }; }, [status]);
  useEffect(() => {
    if (!sharing) return;
    setNow(Date.now());
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [sharing]);
  const uptime = sharing ? Math.max(0, Math.round(upBase.current.uptime + (now - upBase.current.at) / 1000)) : 0;

  const poll = () => { if (!sharing) { setDevices([]); setSessions([]); return; } api.devices().then((d) => setDevices(d.devices)).catch(() => {}); api.sessions(true).then((d) => setSessions(d.sessions)).catch(() => {}); };
  useEffect(() => { poll(); const t = window.setInterval(poll, 3000); return () => window.clearInterval(t); }, [sharing]); // eslint-disable-line
  useEffect(() => setBust(Date.now()), [status?.share_url]);
  useLive((e) => { if (/^(device_|session_|server_|network_)/.test(e.type)) { poll(); reload(); } });

  const url = status?.url;
  const doCopy = async () => { if (!status?.share_url) return; toast((await copy(status.share_url)) ? 'Link copied' : 'Copy failed – select the link manually', false); };
  const c = status?.counts;

  return (
    <>
      <section className="hero">
        <div className="wrap">
          <div className="eyebrow"><b>(LAN)</b> Local-first file sharing &amp; streaming</div>
          <div className="stage">
            <h1 className="display"><span>Your files</span><span>stay home.</span><span>Everyone</span><span>tunes in.</span></h1>
            <span className="sticker yellow s1 float"><Cursor />Video streaming</span>
            <span className="sticker orange s2 float" style={{ animationDelay: '-2s' }}><Cursor />No cloud · No copies</span>
          </div>
          <div className="hero-row">
            <p>We don't upload, we stream — straight from your device to every screen on your Wi‑Fi.</p>
            {sharing && url ? (
              <button className="cta-card" onClick={doCopy} aria-label="Copy share link">
                <span><small><span className="live-dot" />Sharing live · tap to copy</small><strong>{url.replace('http://', '')}</strong></span>
                <span className="tile"><img src={api.qrUrl({ bust })} alt="" /></span>
              </button>
            ) : (
              <button className="cta-card" onClick={onToggle} disabled={busy || !status}>
                <span><small>{busy ? 'Starting…' : 'Ready when you are'}</small><strong>Start sharing</strong></span>
                <span className="tile"><Wifi /></span>
              </button>
            )}
            <Mascot />
          </div>
        </div>
      </section>

      <section className="section">
        <div className="wrap">
          {status?.warnings.map((w, i) => <Notice key={i} icon={<Warn />} bad={/EXPOSED|refuses|failed/i.test(w)}>{w}</Notice>)}
          <div className="stats">
            <div className="stat c1"><b>{c?.files ?? 0}</b><span>Shared files</span></div>
            <div className="stat c2"><b>{c?.devices ?? 0}</b><span>Devices online</span></div>
            <div className="stat c3"><b>{c?.active_sessions ?? 0}</b><span>Active streams</span></div>
            <div className="stat c4"><b>{sharing ? dur(uptime) : '—'}</b><span>Uptime</span></div>
          </div>
          {(c?.unavailable ?? 0) > 0 && <Notice bad icon={<Warn />}>{c!.unavailable} shared file{c!.unavailable === 1 ? ' is' : 's are'} currently unavailable (moved, deleted or on a disconnected drive). Open <a href="#/shares">Shares</a> to review.</Notice>}

          <div className="grid2">
            <div className="panel">
              <h3>Server</h3>
              {sharing && url ? (
                <>
                  <div className="urlbox"><code>{url}</code><button className="btn lime sm" onClick={doCopy}><Copy /> Copy</button></div>
                  <dl className="kv">
                    <dt>Status</dt><dd><span className="badge ok"><span className="live-dot" style={{ margin: 0, width: 8, height: 8, background: 'var(--bg-ink)' }} /> Live</span></dd>
                    <dt>Local IP</dt><dd>{status?.lan_ip ?? '127.0.0.1'}</dd>
                    <dt>Port</dt><dd>{status?.port}</dd>
                    <dt>Interface</dt><dd>{status?.interface ?? '—'}</dd>
                    <dt>Listening on</dt><dd>{status?.bound_addresses.join(', ')}</dd>
                    <dt>Password</dt><dd>{status?.auth_enabled ? 'Required' : 'Off'}</dd>
                    <dt>Discovery</dt><dd>{status?.mdns ? 'mDNS / Bonjour on' : 'Link or QR only'}</dd>
                  </dl>
                  <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 20 }}>
                    <button className="btn orange" onClick={onToggle} disabled={busy}>Stop sharing</button>
                    <button className="btn" onClick={() => api.restart().then(reload).then(() => toast('Restarted')).catch((e) => toast(e.message, true))}><Refresh /> Restart</button>
                    {status?.auth_enabled && <button className="btn" onClick={() => api.regenInvite().then(() => { reload(); toast('New QR code issued – the old one stopped working'); })}>New invite</button>}
                  </div>
                </>
              ) : (
                <>
                  <p className="muted" style={{ marginTop: 0 }}>Sharing is <b style={{ color: 'var(--cream)' }}>off</b>. Nothing on this computer is reachable from other devices until you start it. Closing LocalShare stops sharing too.</p>
                  <dl className="kv">
                    <dt>Port</dt><dd>{status?.configured_port ?? '—'}</dd>
                    <dt>Network mode</dt><dd>{status?.bind_mode === 'lan' ? 'Wi‑Fi / LAN only' : status?.bind_mode === 'all' ? 'All private networks' : 'This device only'}</dd>
                    <dt>Shared files</dt><dd>{c?.files ?? 0}</dd>
                  </dl>
                  <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 20 }}>
                    <button className="btn lime" onClick={onToggle} disabled={busy || !status}>Start sharing</button>
                    <a className="btn" href="#/shares">Add files</a>
                  </div>
                </>
              )}
            </div>

            <div className="panel cream qr">
              <h3 style={{ justifySelf: 'start' }}>Scan to connect</h3>
              {sharing ? (
                <>
                  <img src={api.qrUrl({ bust })} alt={`QR code for ${url}`} />
                  <p style={{ margin: 0, fontWeight: 500 }}>Point a phone camera here — it opens LocalShare in the browser. No app needed.</p>
                  <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'center' }}>
                    <a className="btn sm" href={api.qrUrl({ download: true, bust })} download="localshare-qr.png"><Download /> Download PNG</a>
                    <button className="btn sm lime" onClick={doCopy}><Copy /> Copy link</button>
                  </div>
                </>
              ) : <div className="qr-empty"><div><QrI width={46} /><br />The QR code appears when sharing starts.</div></div>}
            </div>
          </div>

          <div className="panel" style={{ marginTop: 22 }}>
            <h3>Connected devices</h3>
            {devices.length === 0 ? <div className="empty" style={{ padding: 24 }}>{sharing ? 'Nobody has connected yet. Scan the QR code from a phone, tablet or TV.' : 'Start sharing to see who connects.'}</div> : (
              <div className="scroll-x"><table className="tbl">
                <thead><tr><th>Device</th><th>Status</th><th>Now</th><th className="r">Sent</th></tr></thead>
                <tbody>{devices.map((d) => {
                  const s = sessions.find((x) => x.ip === d.ip);
                  return <tr key={d.ip}>
                    <td><b>{d.ip}</b></td>
                    <td><span className={'badge ' + (d.status === 'online' ? 'ok' : 'off')}>{d.status === 'online' ? 'Online' : `Left ${ago(d.idle_seconds)}`}</span></td>
                    <td>{s ? <>{s.kind === 'stream' ? '▶ Streaming' : '⬇ Downloading'} <span className="muted">{s.file}</span></> : <span className="muted">Browsing</span>}</td>
                    <td className="r mono">{bytes(d.bytes_sent)}</td></tr>;
                })}</tbody></table></div>
            )}
            {devices.length > 0 && <p style={{ margin: '14px 0 0' }}><a href="#/devices">Full device &amp; session view →</a></p>}
          </div>
        </div>
      </section>
    </>
  );
}
