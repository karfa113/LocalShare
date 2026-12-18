// Typed client for the LocalShare REST API. Paths are never sent by clients – only opaque ids.
export type Category = 'video' | 'audio' | 'image' | 'document' | 'archive' | 'other';

export interface FileItem {
  type: 'file'; id: string; name: string; ext: string; mime: string; size: number; mtime: number;
  category: Category; status: 'available' | 'unavailable'; error: string | null; rel_dir: string;
}
export interface FolderItem {
  type: 'folder'; id: string; name: string; share_id: string; item_count: number;
  status: 'available' | 'unavailable'; error: string | null; is_share_root: boolean;
}
export type Item = FileItem | FolderItem;
export interface Crumb { id: string; name: string }
export interface Listing {
  folder: { id: string; name: string; parent_id: string | null }; breadcrumbs: Crumb[]; items: Item[];
  total: number; total_folders: number; total_files: number; page: number; page_size: number; pages: number;
}
export interface FileMeta extends FileItem {
  playback: { playable: boolean | null; note: string | null };
  parent_folder_id: string;
  subtitles: { id: string; label: string; format: string }[];
}
export interface Me {
  role: 'host' | 'client'; ip: string; sharing: boolean; auth_required: boolean; authenticated: boolean;
  prefs: { default_download: 'inline' | 'download' }; version: string;
}
export interface Share {
  id: string; kind: 'file' | 'folder'; name: string; added: number; status: string; error: string | null;
  file_count: number; folder_id: string | null; file_id: string | null; truncated: boolean;
}
export interface Status {
  sharing: boolean; port: number | null; configured_port: number; control_port: number | null; bind_mode: string;
  bound_addresses: string[]; interface: string | null; lan_ip: string | null; url: string | null; share_url: string | null;
  auth_enabled: boolean; started_at: number | null; uptime: number; warnings: string[]; mdns: boolean; platform: string;
  counts: { shares: number; files: number; folders: number; unavailable: number; devices: number; active_sessions: number };
}
export interface Device {
  ip: string; is_host: boolean; status: 'online' | 'offline'; first_seen: number; last_seen: number; idle_seconds: number;
  requests: number; bytes_sent: number; current_file: string | null; activity: string | null; active_sessions: number;
}
export interface Session {
  id: string; ip: string; file_id: string; file: string; kind: 'stream' | 'download'; status: 'active' | 'ended';
  stalled: boolean; started: number; ended_at: number | null; bytes_sent: number; total: number; connections: number;
}
export interface Iface { name: string; ip: string; netmask: string; private: boolean; virtual: boolean; default_route: boolean; score: number }
export interface NetworkInfo {
  interfaces: Iface[]; selected: string | null; lan_ip: string | null; ambiguous: boolean; warnings: string[];
  firewall: { platform: string; command: string; note: string };
}
export interface Settings {
  port: number; bind_mode: 'lan' | 'all' | 'local'; interface: string; auth_enabled: boolean; password_set: boolean;
  session_timeout_minutes: number; auto_start_sharing: boolean; allow_symlinks: boolean; include_hidden: boolean;
  default_download: 'inline' | 'download'; allow_public_bind: boolean;
}
export interface BrowseEntry { name: string; is_dir: boolean; size: number; path: string }
export interface Browse { path: string; parent: string | null; home: string; roots: string[]; items: BrowseEntry[] }
export interface AddResult {
  added: Share[]; duplicates: Share[]; errors: { path_hint: string; code: string; message: string }[];
}

export class ApiError extends Error {
  status: number; code: string;
  constructor(status: number, code: string, message: string) { super(message); this.status = status; this.code = code; }
}

export const bus = new EventTarget();

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, {
      method, credentials: 'same-origin',
      headers: { 'X-LocalShare': '1', ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}) },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    bus.dispatchEvent(new Event('unreachable'));
    throw new ApiError(0, 'unreachable', 'Cannot reach the host. Is it still running and on the same Wi-Fi?');
  }
  const text = await res.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { /* non-JSON */ }
  if (!res.ok) {
    const e = data?.error;
    if (res.status === 401 && e?.code === 'auth_required') bus.dispatchEvent(new Event('auth-required'));
    if (res.status === 503 && e?.code === 'sharing_stopped') bus.dispatchEvent(new Event('sharing-stopped'));
    throw new ApiError(res.status, e?.code || `http_${res.status}`, e?.message || res.statusText || 'Request failed');
  }
  return data as T;
}

const get = <T,>(u: string) => req<T>('GET', u);
const post = <T,>(u: string, b?: unknown) => req<T>('POST', u, b ?? {});
const put = <T,>(u: string, b: unknown) => req<T>('PUT', u, b);
const del = <T,>(u: string) => req<T>('DELETE', u);
const qs = (o: Record<string, string | number | boolean | undefined>) =>
  Object.entries(o).filter(([, v]) => v !== undefined && v !== '' && v !== false).map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&');

export const api = {
  me: () => get<Me>('/api/me'),
  login: (password: string) => post<{ ok: boolean }>('/api/auth/login', { password }),
  redeem: (invite: string) => post<{ ok: boolean }>('/api/auth/redeem', { invite }),
  logout: () => post('/api/auth/logout'),
  status: () => get<Status>('/api/server/status'),
  network: () => get<NetworkInfo>('/api/server/network'),
  start: (port?: number) => post<Status>('/api/server/start', port === undefined ? {} : { port }),
  stop: () => post<Status>('/api/server/stop'),
  restart: () => post<Status>('/api/server/restart'),
  regenInvite: () => post<Status>('/api/auth/invite/regenerate'),
  settings: () => get<Settings>('/api/settings'),
  saveSettings: (s: Partial<Settings> & { password?: string; clear_password?: boolean }) =>
    put<{ settings: Settings; restart_required: boolean }>('/api/settings', s),
  shares: () => get<{ shares: Share[]; counts: Status['counts'] }>('/api/shares'),
  addFiles: (paths: string[]) => post<AddResult>('/api/shares/files', { paths }),
  addFolders: (paths: string[]) => post<AddResult>('/api/shares/folders', { paths }),
  removeShare: (id: string) => del('/api/shares/' + id),
  clearShares: () => del('/api/shares'),
  unshareFile: (id: string) => del('/api/files/' + id),
  refresh: (share_id?: string, reset_exclusions = false) => post('/api/shares/refresh', { share_id, reset_exclusions }),
  contents: (folder: string, o: { q?: string; type?: string; sort?: string; order?: string; page?: number; page_size?: number; recursive?: boolean }) =>
    get<Listing>(`/api/folders/${folder}/contents?` + qs({ ...o, type: o.type === 'all' ? undefined : o.type })),
  meta: (id: string) => get<FileMeta>(`/api/files/${id}/metadata`),
  devices: () => get<{ devices: Device[] }>('/api/devices'),
  sessions: (active = false) => get<{ sessions: Session[] }>('/api/sessions' + (active ? '?active=true' : '')),
  browse: (path = '') => get<Browse>('/api/host/browse?' + qs({ path })),
  pick: (kind: 'files' | 'folder') => post<{ paths: string[] }>('/api/host/pick', { kind }),
  link: (o: { file?: string; folder?: string }) => get<{ url: string }>('/api/network/link?' + qs(o)),
  qrUrl: (o: { file?: string; folder?: string; download?: boolean; bust?: string | number } = {}) => '/api/network/qr?' + qs({ ...o, bust: undefined }) + (o.bust !== undefined ? `&_=${o.bust}` : ''),
  streamUrl: (id: string) => `/api/files/${id}/stream`,
  downloadUrl: (id: string) => `/api/files/${id}/download`,
  thumbUrl: (id: string, size = 320) => `/api/files/${id}/thumbnail?size=${size}`,
  subtitleUrl: (id: string) => `/api/files/${id}/subtitle.vtt`,
};
