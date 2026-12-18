import { useCallback, useEffect, useState } from 'react';
import { api, type Browse } from '../api';
import { bytes } from '../util';
import { Check, FileI, Folder } from './Icons';
import { Modal, useToast } from './Bits';

// Browsers never reveal real file paths, and LocalShare must reference the ORIGINAL files, so the host UI
// browses the host's own disk through the backend (host-only endpoint) instead of using <input type=file>.
export function FilePicker({ mode, onClose, onDone }: { mode: 'files' | 'folder'; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [data, setData] = useState<Browse | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);

  const load = useCallback((p = '') => {
    setErr(null);
    api.browse(p).then(setData).catch((e) => setErr(e.message));
  }, []);
  useEffect(() => { load(localStorage.getItem('ls-last-dir') || ''); }, [load]);
  useEffect(() => { if (data) try { localStorage.setItem('ls-last-dir', data.path); } catch { /* private mode */ } }, [data]);

  const toggle = (p: string) => setSel((s) => { const n = new Set(s); n.has(p) ? n.delete(p) : n.add(p); return n; });
  const sep = data?.path.includes('\\') ? '\\' : '/';

  const submit = async (paths: string[]) => {
    if (!paths.length) return;
    setBusy(true);
    try {
      const r = await (mode === 'files' ? api.addFiles(paths) : api.addFolders(paths));
      if (r.added.length) toast(`Added ${r.added.length} ${mode === 'files' ? 'file' : 'folder'}${r.added.length === 1 ? '' : 's'}`);
      if (r.duplicates.length) toast(`${r.duplicates.length} already shared`);
      if (r.errors.length) toast(r.errors.map((e) => `${e.path_hint}: ${e.message}`).join(' · '), true);
      if (r.added.length || r.duplicates.length) onDone();
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };

  const native = async () => {
    try { const r = await api.pick(mode); if (r.paths.length) await submit(r.paths); }
    catch (e: any) { toast(e.code === 'no_native_dialog' || e.code === 'no_display' ? 'No desktop dialog here – use the browser below.' : e.message, true); }
  };

  return (
    <Modal title={mode === 'files' ? 'Choose files to share' : 'Choose a folder to share'} onClose={onClose}>
      <div className="modal-body">
        <p className="muted" style={{ marginTop: 0 }}>Files are shared <b>in place</b> – nothing is copied or uploaded. This browser only runs on your device, so only you can see it.</p>
        {data && (
          <>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
              <button className="btn sm" onClick={() => data.parent && load(data.parent)} disabled={!data.parent}>↑ Up</button>
              <button className="btn sm" onClick={() => load(data.home)}>Home</button>
              {data.roots.map((r) => <button key={r} className="btn sm" onClick={() => load(r)}>{r}</button>)}
              <button className="btn sm yellow" onClick={native}>Use system dialog</button>
            </div>
            <div className="pathbar">{data.path}</div>
            <div className="picker-list">
              {data.items.length === 0 && <div className="empty">This folder is empty.</div>}
              {data.items.map((it) => {
                const selectable = mode === 'files' ? !it.is_dir : false;
                const on = sel.has(it.path);
                return (
                  <button key={it.path} className={'pk' + (on ? ' sel' : '')} onClick={() => (it.is_dir ? load(it.path) : selectable && toggle(it.path))} onDoubleClick={() => mode === 'folder' && it.is_dir && load(it.path)} disabled={!it.is_dir && !selectable} style={!it.is_dir && !selectable ? { opacity: 0.4 } : undefined}>
                    {selectable ? <span className="check">{on && <Check width={14} />}</span> : it.is_dir ? <Folder /> : <FileI />}
                    <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{it.is_dir && selectable === false && mode === 'files' ? '📁 ' : ''}{it.name}</span>
                    <span className="muted mono">{it.is_dir ? '' : bytes(it.size)}</span>
                  </button>
                );
              })}
            </div>
          </>
        )}
        {err && <p style={{ color: 'var(--danger)' }}>{err}</p>}
        {!data && !err && <div className="spinner" />}
        <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 16, flexWrap: 'wrap', alignItems: 'center' }}>
          {mode === 'files' && <span className="muted" style={{ marginRight: 'auto' }}>{sel.size} selected {sel.size > 0 && '(selection persists while you browse)'}</span>}
          {mode === 'folder' && data && <span className="muted" style={{ marginRight: 'auto', overflowWrap: 'anywhere' }}>Will share: {data.path.split(sep).pop() || data.path}</span>}
          <button className="btn" onClick={onClose}>Cancel</button>
          {mode === 'files'
            ? <button className="btn lime" disabled={!sel.size || busy} onClick={() => submit([...sel])}>Share {sel.size || ''} file{sel.size === 1 ? '' : 's'}</button>
            : <button className="btn lime" disabled={!data || busy} onClick={() => data && submit([data.path])}>Share this folder</button>}
        </div>
      </div>
    </Modal>
  );
}
