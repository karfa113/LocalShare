import { useEffect, useState } from 'react';

export interface Route { name: 'home' | 'library' | 'folder' | 'view' | 'shares' | 'devices' | 'settings'; id?: string }

export function parse(hash: string): Route {
  const p = hash.replace(/^#\/?/, '').split('?')[0].split('/');
  switch (p[0]) {
    case '': return { name: 'home' };
    case 'library': return { name: 'library' };
    case 'f': return p[1] ? { name: 'folder', id: p[1] } : { name: 'library' };
    case 'v': return p[1] ? { name: 'view', id: p[1] } : { name: 'library' };
    case 'shares': return { name: 'shares' };
    case 'devices': return { name: 'devices' };
    case 'settings': return { name: 'settings' };
    default: return { name: 'home' };
  }
}
export const go = (path: string) => { location.hash = path; };
export function useRoute(): Route {
  const [r, setR] = useState(() => parse(location.hash));
  useEffect(() => { const f = () => setR(parse(location.hash)); window.addEventListener('hashchange', f); return () => window.removeEventListener('hashchange', f); }, []);
  return r;
}
