import { useEffect, useState } from 'react';
import { api, type NetworkInfo, type Settings as S, type Status } from '../api';
import { copy } from '../util';
import { Notice, Switch, useToast } from '../components/Bits';
import { Warn } from '../components/Icons';

export function Settings({ status, reload }: { status: Status | null; reload: () => void }) {
  const toast = useToast();
  const [s, setS] = useState<S | null>(null);
  const [net, setNet] = useState<NetworkInfo | null>(null);
  const [pw, setPw] = useState('');
  const [needsRestart, setNeedsRestart] = useState(false);
  const [saving, setSaving] = useState(false);
  const [port, setPort] = useState('');
  const [timeout, setTimeoutMin] = useState('');

  useEffect(() => { api.settings().then(setS).catch((e) => toast(e.message, true)); api.network().then(setNet).catch(() => {}); }, [toast, status?.sharing]);
  useEffect(() => { if (s) { setPort(String(s.port)); setTimeoutMin(String(s.session_timeout_minutes)); } }, [s?.port, s?.session_timeout_minutes]); // eslint-disable-line
  if (!s) return <div className="wrap"><div className="spinner" /></div>;
  // The Android host binds Wi-Fi only and reaches files through SAF, so some desktop controls do not apply there.
  const android = status?.platform === 'Android';

  const save = async (patch: Partial<S> & { password?: string; clear_password?: boolean }, msg = 'Saved') => {
    setSaving(true);
    try {
      const r = await api.saveSettings(patch);
      setS(r.settings);
      if (r.restart_required) setNeedsRestart(true);
      toast(msg); reload();
    } catch (e: any) { toast(e.message, true); } finally { setSaving(false); }
  };

  return (
    <div className="wrap">
      <div className="page-head"><h1 className="page-title">Your <em>settings</em></h1></div>
      {needsRestart && status?.sharing && (
        <Notice icon={<Warn />}>Network settings changed. <button className="btn sm lime" style={{ marginLeft: 8 }} onClick={() => api.restart().then(() => { setNeedsRestart(false); reload(); toast('Restarted with new settings'); }).catch((e) => toast(e.message, true))}>Restart sharing now</button></Notice>
      )}
      <div className="grid2" style={{ alignItems: 'start' }}>
        <div style={{ display: 'grid', gap: 22 }}>
          <div className="panel">
            <h3>Network</h3>
            <div className="field">
              <label htmlFor="port">Port</label>
              <div style={{ display: 'flex', gap: 10 }}><input id="port" className="input" inputMode="numeric" value={port} onChange={(e) => setPort(e.target.value.replace(/\D/g, ''))} style={{ maxWidth: 160 }} /><button className="btn sm lime" disabled={saving || Number(port) < 1 || Number(port) > 65535 || Number(port) === s.port} onClick={() => save({ port: Number(port) }, 'Port saved')}>Save</button></div>
              <span className="hint">Default 8000. Ports below 1024 usually need administrator rights.</span>
            </div>
            {!android && (
              <>
                <div className="field"><span className="lbl">Who can connect</span>
                  <div className="seg">
                    {([['lan', 'Wi‑Fi / LAN', 'Only the chosen network (recommended)'], ['all', 'All private networks', 'Every private adapter incl. VPN/hotspot'], ['local', 'This device only', 'Nobody else can connect']] as const).map(([v, t, d]) => (
                      <button key={v} aria-pressed={s.bind_mode === v} onClick={() => save({ bind_mode: v })}><b>{t}</b><span>{d}</span></button>))}
                  </div>
                </div>
                <div className="field">
                  <label htmlFor="iface">Network interface</label>
                  <select id="iface" className="select" value={s.interface} onChange={(e) => save({ interface: e.target.value })}>
                    <option value="">Automatic{net?.selected ? ` (${net.selected})` : ''}</option>
                    {net?.interfaces.map((i) => <option key={i.name + i.ip} value={i.name}>{i.name} — {i.ip}{i.virtual ? ' (virtual)' : ''}{i.private ? '' : ' (public!)'}</option>)}
                  </select>
                  {net?.ambiguous && !s.interface && <Notice icon={<Warn />}>More than one network looks like your LAN. Pick the one your phone or TV is connected to.</Notice>}
                </div>
                <Switch on={s.allow_public_bind} onChange={(v) => save({ allow_public_bind: v })} title="Allow listening on a public address" desc="Off by default. Only for hosts that truly have a public IP – turn on a password first." />
              </>
            )}
            {android && net?.warnings.map((w, i) => <Notice key={i} icon={<Warn />} bad={/public|EXPOSED/i.test(w)}>{w}</Notice>)}
          </div>

          <div className="panel">
            <h3>Firewall</h3>
            <p className="muted" style={{ marginTop: 0 }}>{net?.firewall.note}</p>
            <pre className="code" style={{ margin: 0 }}>{net?.firewall.command}</pre>
            <button className="btn sm" style={{ marginTop: 12 }} onClick={async () => toast((await copy(net?.firewall.command ?? '')) ? 'Copied' : 'Copy failed')}>Copy command</button>
          </div>
        </div>

        <div style={{ display: 'grid', gap: 22 }}>
          <div className="panel">
            <h3>Security</h3>
            <Switch on={s.auth_enabled} onChange={(v) => (v && !s.password_set && pw.length < 4 ? toast('Type a password below first (4+ characters)', true) : save({ auth_enabled: v, ...(v && pw ? { password: pw } : {}) }, v ? 'Password protection on' : 'Password protection off'))} title="Require a password" desc="Devices must enter it, or scan the QR code which carries a one‑time invite." />
            <div className="field" style={{ marginTop: 14 }}>
              <label htmlFor="pw">{s.password_set ? 'Change password' : 'Set password'}</label>
              <div style={{ display: 'flex', gap: 10 }}><input id="pw" className="input" type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder={s.password_set ? '••••••••' : 'At least 4 characters'} /><button className="btn sm lime" disabled={pw.length < 4 || saving} onClick={() => save({ password: pw }, 'Password saved – existing sessions signed out').then(() => setPw(''))}>Save</button></div>
              {s.password_set && <button className="btn sm" style={{ justifySelf: 'start' }} onClick={() => save({ clear_password: true }, 'Password removed')}>Remove password</button>}
            </div>
            <div className="field"><label htmlFor="to">Session timeout (minutes)</label>
              <div style={{ display: 'flex', gap: 10 }}><input id="to" className="input" inputMode="numeric" value={timeout} onChange={(e) => setTimeoutMin(e.target.value.replace(/\D/g, ''))} style={{ maxWidth: 160 }} /><button className="btn sm lime" disabled={!timeout || Number(timeout) < 1 || Number(timeout) === s.session_timeout_minutes} onClick={() => save({ session_timeout_minutes: Number(timeout) })}>Save</button></div>
              <span className="hint">Signed‑in devices must log in again after this long. Stopping sharing ends every session immediately.</span></div>
          </div>

          <div className="panel">
            <h3>Permissions</h3>
            <Notice icon={<Warn />}>Read‑only by design: connected devices can browse, stream and download. They can never upload, change, delete or run your files, or see anything you haven't shared.</Notice>
            <Switch on={s.include_hidden} onChange={(v) => save({ include_hidden: v })} title="Include hidden files in shared folders" desc="Files starting with a dot." />
            {!android && <Switch on={s.allow_symlinks} onChange={(v) => save({ allow_symlinks: v })} title="Follow symbolic links outside a shared folder" desc="Off keeps a shortcut from leaking files you didn't pick." />}
          </div>

          <div className="panel">
            <h3>Behaviour</h3>
            <Switch on={s.auto_start_sharing} onChange={(v) => save({ auto_start_sharing: v })} title="Start sharing when LocalShare opens" />
            <div className="field" style={{ marginTop: 14 }}><span className="lbl">Clicking a file</span>
              <div className="seg">
                <button aria-pressed={s.default_download === 'inline'} onClick={() => save({ default_download: 'inline' })}><b>Open / play</b><span>Preview in the browser</span></button>
                <button aria-pressed={s.default_download === 'download'} onClick={() => save({ default_download: 'download' })}><b>Download</b><span>Save straight away</span></button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
