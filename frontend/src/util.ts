export function bytes(n: number): string {
  if (!isFinite(n) || n < 0) return '–';
  const u = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n >= 100 || i === 0 ? Math.round(n) : n.toFixed(1)} ${u[i]}`;
}
export const when = (t: number) => t ? new Date(t * 1000).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '–';
export const clock = (t: number) => new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
export function ago(sec: number): string {
  if (sec < 5) return 'just now';
  if (sec < 60) return `${Math.floor(sec)}s ago`;
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
  return `${Math.floor(sec / 3600)}h ago`;
}
export function dur(sec: number): string {
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = Math.floor(sec % 60);
  return h ? `${h}h ${m}m` : m ? `${m}m ${s}s` : `${s}s`;
}
export async function copy(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* insecure context (http://LAN-ip) has no clipboard API */ }
  const ta = document.createElement('textarea');
  ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
  document.body.appendChild(ta); ta.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch { ok = false; }
  document.body.removeChild(ta);
  return ok;
}
export const ERRORS: Record<string, string> = {
  file_missing: 'File was moved, renamed or deleted on the host',
  permission_denied: 'The host no longer allows access',
  file_inaccessible: 'Storage is not reachable (drive unplugged?)',
  folder_missing: 'Folder no longer exists on the host',
  outside_share: 'File resolves outside the shared folder',
};
export const reason = (code: string | null) => (code && (ERRORS[code] || code.replace(/_/g, ' '))) || '';
export const CAT_COLOR: Record<string, string> = { video: 'var(--orange)', audio: 'var(--yellow)', image: 'var(--lime)', document: 'var(--cream)', archive: '#9ad0b0', other: '#8fb3a0' };
export const CAT_LABEL: Record<string, string> = { video: 'Video', audio: 'Audio', image: 'Images', document: 'Docs', archive: 'Archives', other: 'Other' };
