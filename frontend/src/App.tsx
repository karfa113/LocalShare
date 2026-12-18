import { useCallback, useEffect, useState } from 'react';
import { api, bus, type Me, type Status } from './api';
import { go, useRoute } from './router';
import { reconnectNow, useLive } from './ws';
import { Nav } from './components/Nav';
import { ToastHost, useToast } from './components/Bits';
import { Home } from './pages/Home';
import { Library } from './pages/Library';
import { Shares } from './pages/Shares';
import { Devices } from './pages/Devices';
import { Settings } from './pages/Settings';
import { Login, Stopped } from './pages/Gate';

function Shell() {
  const toast = useToast();
  const route = useRoute();
  const [me, setMe] = useState<Me | null>(null);
  const [status, setStatus] = useState<Status | null>(null);
  const [busy, setBusy] = useState(false);
  const [down, setDown] = useState<string | null>(null);
  const [booted, setBooted] = useState(false);

  const loadMe = useCallback(async () => {
    try { const m = await api.me(); setMe(m); setDown(null); return m; }
    catch (e: any) { if (e.code === 'sharing_stopped') setDown('stopped'); else setDown(e.message); return null; }
  }, []);
  const loadStatus = useCallback(() => { api.status().then(setStatus).catch(() => {}); }, []);

  // boot: redeem QR invite (?t=...) once, strip it from the address bar, then load identity
  useEffect(() => {
    (async () => {
      const t = new URLSearchParams(location.search).get('t');
      if (t) {
        try { await api.redeem(t); } catch (e: any) { toast(e.message, true); }
        const u = new URL(location.href); u.searchParams.delete('t'); history.replaceState(null, '', u.pathname + u.search + u.hash);
      }
      const m = await loadMe();
      if (m?.role === 'host') loadStatus();
      setBooted(true);
    })();
  }, []); // eslint-disable-line

  useEffect(() => {
    const a = () => setMe((m) => (m ? { ...m, authenticated: false } : m));
    const s = () => setDown('stopped');
    const u = () => setDown('The host cannot be reached.');
    bus.addEventListener('auth-required', a); bus.addEventListener('sharing-stopped', s); bus.addEventListener('unreachable', u);
    return () => { bus.removeEventListener('auth-required', a); bus.removeEventListener('sharing-stopped', s); bus.removeEventListener('unreachable', u); };
  }, []);

  const host = me?.role === 'host';
  const ready = !!me && (host || !me.auth_required || me.authenticated);
  useLive((e) => {
    if (e.type === 'server_stopped' && !host) setDown('stopped');
    if (e.type === 'server_started' || e.type === '__open') { if (down) { setDown(null); loadMe(); } }
    if (host && /^server_/.test(e.type)) loadStatus();
  }, !!me && ready);

  // clients that lost the host keep retrying quietly
  useEffect(() => {
    if (!down) return;
    const t = window.setInterval(async () => { const m = await loadMe(); if (m) { reconnectNow(); } }, 4000);
    return () => window.clearInterval(t);
  }, [down, loadMe]);

  const toggle = async () => {
    setBusy(true);
    try {
      const s = status?.sharing ? await api.stop() : await api.start();
      setStatus(s); toast(s.sharing ? 'Sharing started' : 'Sharing stopped');
    } catch (e: any) { toast(e.message, true); loadStatus(); } finally { setBusy(false); }
  };
  const logout = async () => { await api.logout().catch(() => {}); loadMe(); };

  if (!booted) return <div className="spinner" />;
  if (down && !host) return <><Nav me={me ?? { role: 'client', ip: '', sharing: false, auth_required: false, authenticated: false, prefs: { default_download: 'inline' }, version: '' }} route={route} status={null} busy={false} onToggle={() => {}} onLogout={logout} /><Stopped onRetry={() => loadMe()} message={down === 'stopped' ? undefined : down} /></>;
  if (!me) return <Stopped onRetry={() => loadMe()} message={down ?? undefined} />;

  // clients never see host-only pages
  let r = route;
  if (!host && ['home', 'shares', 'devices', 'settings'].includes(route.name)) { r = { name: 'library' }; if (route.name !== 'home') go('#/library'); }

  return (
    <>
      <Nav me={me} route={r} status={status} busy={busy} onToggle={toggle} onLogout={logout} />
      {host && status && !status.sharing && <div className="banner" style={{ background: 'var(--bg-ink)', borderBottom: '1px solid var(--line)' }}>Sharing is off – other devices can't connect. <a href="#/" onClick={(e) => { e.preventDefault(); toggle(); }} style={{ color: 'var(--lime)' }}>Start sharing</a></div>}
      {!ready ? <Login onDone={() => { loadMe(); reconnectNow(); }} /> : (
        <main>
          {host && r.name === 'home' && <Home status={status} busy={busy} onToggle={toggle} reload={loadStatus} />}
          {(r.name === 'library' || r.name === 'folder' || r.name === 'view' || (!host && r.name === 'home')) && <Library me={me} route={r} />}
          {host && r.name === 'shares' && <Shares sharing={!!status?.sharing} />}
          {host && r.name === 'devices' && <Devices sharing={!!status?.sharing} />}
          {host && r.name === 'settings' && <Settings status={status} reload={loadStatus} />}
        </main>
      )}
      <footer className="footer wrap">LocalShare v{me.version} · files stream directly from the host · nothing is uploaded</footer>
    </>
  );
}

export default function App() { return <ToastHost><Shell /></ToastHost>; }
