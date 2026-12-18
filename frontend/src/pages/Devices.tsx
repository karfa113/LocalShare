import { useCallback, useEffect, useState } from 'react';
import { api, type Device, type Session } from '../api';
import { useLive } from '../ws';
import { ago, bytes, clock, when } from '../util';

export function Devices({ sharing }: { sharing: boolean }) {
  const [devices, setDevices] = useState<Device[]>([]);
  const [sessions, setSessions] = useState<Session[]>([]);
  const load = useCallback(() => {
    api.devices().then((d) => setDevices(d.devices)).catch(() => {});
    api.sessions().then((d) => setSessions(d.sessions)).catch(() => {});
  }, []);
  useEffect(() => { load(); const t = window.setInterval(load, 2000); return () => window.clearInterval(t); }, [load]);
  useLive((e) => { if (/^(device_|session_)/.test(e.type)) load(); });
  const active = sessions.filter((s) => s.status === 'active');
  const recent = sessions.filter((s) => s.status === 'ended').slice(0, 12);

  return (
    <div className="wrap">
      <div className="page-head">
        <h1 className="page-title">Who's <em>watching</em></h1>
        <p className="muted" style={{ margin: '10px 0 0' }}>Devices are identified by IP address only — no fingerprinting, no cookies beyond the optional password session.</p>
      </div>
      <div className="panel" style={{ marginBottom: 22 }}>
        <h3>Devices ({devices.filter((d) => d.status === 'online').length} online)</h3>
        {devices.length === 0 ? <div className="empty">{sharing ? 'No devices have connected yet.' : 'Sharing is off.'}</div> : (
          <div className="scroll-x"><table className="tbl">
            <thead><tr><th>IP address</th><th>Connection</th><th>First connected</th><th>Last seen</th><th>Activity</th><th className="r">Data sent</th></tr></thead>
            <tbody>{devices.map((d) => (
              <tr key={d.ip}>
                <td><b>{d.ip}</b></td>
                <td><span className={'badge ' + (d.status === 'online' ? 'ok' : 'off')}>{d.status === 'online' ? 'Online' : 'Disconnected'}</span></td>
                <td className="muted">{when(d.first_seen)}</td>
                <td className="muted">{ago(d.idle_seconds)}</td>
                <td>{d.current_file ? <>{d.activity === 'download' ? '⬇ Downloading ' : '▶ Streaming '}<b>{d.current_file}</b></> : d.activity === 'connected' ? 'Browsing' : <span className="muted">Idle</span>}</td>
                <td className="r mono">{bytes(d.bytes_sent)}</td>
              </tr>))}</tbody></table></div>
        )}
      </div>

      <div className="panel" style={{ marginBottom: 22 }}>
        <h3>Active streams &amp; downloads ({active.length})</h3>
        {active.length === 0 ? <div className="empty" style={{ padding: 24 }}>Nothing is being transferred right now.</div> : (
          <div className="scroll-x"><table className="tbl">
            <thead><tr><th>Device</th><th>File</th><th>Type</th><th style={{ width: '24%' }}>Progress</th><th className="r">Sent</th></tr></thead>
            <tbody>{active.map((s) => {
              const pct = s.total ? Math.min(100, (s.bytes_sent / s.total) * 100) : 0;
              return <tr key={s.id}>
                <td><b>{s.ip}</b></td><td>{s.file}</td>
                <td><span className={'badge ' + (s.kind === 'stream' ? 'warn' : '')}>{s.kind === 'stream' ? 'Stream' : 'Download'}</span>{s.stalled && <span className="badge bad" style={{ marginLeft: 6 }}>Stalled</span>}</td>
                <td><div className="bar" title={`${pct.toFixed(0)}% of file sent (seeking can exceed 100% of unique data)`}><i style={{ width: pct + '%' }} /></div></td>
                <td className="r mono">{bytes(s.bytes_sent)}</td></tr>;
            })}</tbody></table></div>
        )}
      </div>

      <div className="panel">
        <h3>Recent</h3>
        {recent.length === 0 ? <div className="empty" style={{ padding: 24 }}>Finished transfers show up here.</div> : (
          <div className="scroll-x"><table className="tbl"><thead><tr><th>Device</th><th>File</th><th>Type</th><th>Started</th><th>Ended</th><th className="r">Sent</th></tr></thead>
            <tbody>{recent.map((s) => <tr key={s.id}><td>{s.ip}</td><td>{s.file}</td><td>{s.kind}</td><td className="muted">{clock(s.started)}</td><td className="muted">{s.ended_at ? clock(s.ended_at) : ''}</td><td className="r mono">{bytes(s.bytes_sent)}</td></tr>)}</tbody></table></div>
        )}
      </div>
    </div>
  );
}
