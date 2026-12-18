import { useState } from 'react';
import { api } from '../api';
import { Mascot } from '../components/Bits';

export function Login({ onDone }: { onDone: () => void }) {
  const [pw, setPw] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr('');
    try { await api.login(pw); onDone(); } catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <div className="center-screen"><div>
      <h1 className="display">Password<br />please</h1>
      <p>The host protected this library. Enter the password, or scan the host's QR code again.</p>
      <form className="login-box" onSubmit={submit}>
        <label className="sr" htmlFor="lp">Password</label>
        <input id="lp" className="input" type="password" autoFocus autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="Password" />
        {err && <div className="notice bad" role="alert"><span /><div>{err}</div></div>}
        <button className="btn lime" disabled={busy || !pw}>{busy ? 'Checking…' : 'Unlock library'}</button>
      </form>
    </div></div>
  );
}

export function Stopped({ onRetry, message }: { onRetry: () => void; message?: string }) {
  return (
    <div className="center-screen"><div>
      <h1 className="display">Sharing<br />paused</h1>
      <p>{message || "The host stopped sharing, or can't be reached right now. Make sure you're on the same Wi‑Fi as the host."} This page reconnects on its own.</p>
      <button className="btn lime" onClick={onRetry}>Try again</button>
      <div style={{ marginTop: 20 }}><Mascot /></div>
    </div></div>
  );
}
