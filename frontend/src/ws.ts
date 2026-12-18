import { useEffect, useRef } from 'react';

export interface LiveEvent { type: string; [k: string]: any }
type Fn = (e: LiveEvent) => void;

// One shared, auto-reconnecting WebSocket for the whole app.
let socket: WebSocket | null = null;
let retry = 0;
let timer: number | undefined;
let wanted = 0;
const subs = new Set<Fn>();

function emit(e: LiveEvent) { subs.forEach((f) => { try { f(e); } catch { /* subscriber bug must not kill the socket */ } }); }

function connect() {
  if (socket || !wanted) return;
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  const ws = new WebSocket(`${proto}://${location.host}/api/ws`);
  socket = ws;
  let ping: number | undefined;
  ws.onopen = () => { retry = 0; emit({ type: '__open' }); ping = window.setInterval(() => ws.readyState === 1 && ws.send('ping'), 15000); };
  ws.onmessage = (m) => { try { emit(JSON.parse(m.data)); } catch { /* ignore */ } };
  ws.onclose = (ev) => {
    window.clearInterval(ping);
    socket = null;
    emit({ type: '__close', code: ev.code });
    if (ev.code === 4401) return; // password needed: the app reconnects after login
    if (wanted) { retry = Math.min(retry + 1, 8); timer = window.setTimeout(connect, Math.min(1000 * 2 ** retry, 10000)); }
  };
  ws.onerror = () => ws.close();
}

export function reconnectNow() { window.clearTimeout(timer); retry = 0; if (!socket) connect(); }

export function useLive(fn: Fn, enabled = true) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    if (!enabled) return;
    const h: Fn = (e) => ref.current(e);
    subs.add(h); wanted++; connect();
    return () => { subs.delete(h); wanted--; if (!wanted) { window.clearTimeout(timer); socket?.close(); socket = null; } };
  }, [enabled]);
}
