import { useState } from 'react';
import type { Me, Status } from '../api';
import type { Route } from '../router';
import { ArrowTab, Folder, Gear, HomeI, Link, Menu, Out, Play, Stop, Users } from './Icons';
import { Dots } from './Bits';

const HOST_LINKS: [string, string, Route['name'][]][] = [
  ['#/', 'Home', ['home']], ['#/library', 'Library', ['library', 'folder', 'view']], ['#/shares', 'Shares', ['shares']], ['#/devices', 'Devices', ['devices']], ['#/settings', 'Settings', ['settings']],
];
const TAB_ICONS: Record<string, JSX.Element> = { Home: <HomeI />, Library: <Folder />, Shares: <Link />, Devices: <Users />, Settings: <Gear /> };
const CLIENT_LINKS: [string, string, Route['name'][]][] = [['#/library', 'Library', ['library', 'folder', 'view', 'home']]];

export function Nav({ me, route, status, busy, onToggle, onLogout }: { me: Me; route: Route; status: Status | null; busy: boolean; onToggle: () => void; onLogout: () => void }) {
  const [open, setOpen] = useState(false);
  const host = me.role === 'host';
  const links = host ? HOST_LINKS : CLIENT_LINKS;
  return (
    <>
    <header className="nav">
      <div className="wrap">
        <div className="nav-left">
          <button className="icon-btn burger" aria-label="Menu" aria-expanded={open} onClick={() => setOpen(!open)}><Menu /></button>
          <a href={host ? '#/' : '#/library'} aria-label="LocalShare home" style={{ display: 'flex' }}><Dots /></a>
          <span className="nav-div" />
          <nav className={'nav-links' + (open ? ' open' : '')} aria-label="Main">
            {links.map(([h, label, names]) => <a key={h} href={h} className={names.includes(route.name) ? 'on' : ''} onClick={() => setOpen(false)}>{label}</a>)}
          </nav>
        </div>
        <a className="logo" href={host ? '#/' : '#/library'}>L<b>o</b>calShare</a>
        <div className="nav-right">
          {host ? (
            <button className={'tabbtn' + (status?.sharing ? ' stop' : '')} onClick={onToggle} disabled={busy || !status} aria-label={status?.sharing ? 'Stop sharing' : 'Start sharing'}>
              <span>{busy ? 'Working…' : status?.sharing ? 'Stop sharing' : 'Start sharing'}</span>
              <em>{status?.sharing ? <Stop /> : <Play />}</em>
            </button>
          ) : me.authenticated && me.auth_required ? (
            <button className="tabbtn" onClick={onLogout}><span>Sign out</span><em><Out /></em></button>
          ) : <span className="badge ok" title={`Your address: ${me.ip}`}><ArrowTab width={14} /> Connected</span>}
        </div>
      </div>
    </header>
    {host && (
      <nav className="tabbar" aria-label="Sections">
        {links.map(([h, label, names]) => <a key={h} href={h} className={names.includes(route.name) ? 'on' : ''} aria-current={names.includes(route.name) ? 'page' : undefined}>{TAB_ICONS[label]}<span>{label}</span></a>)}
      </nav>
    )}
    </>
  );
}
