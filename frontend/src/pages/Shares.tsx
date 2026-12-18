import { useCallback, useEffect, useState } from 'react';
import { api, type Share } from '../api';
import { useLive } from '../ws';
import { reason, when } from '../util';
import { Folder, FileI, Plus, QrI, Refresh, Trash } from '../components/Icons';
import { Modal, Notice, useToast } from '../components/Bits';
import { FilePicker } from '../components/FilePicker';
import { Warn } from '../components/Icons';

export function Shares({ sharing }: { sharing: boolean }) {
  const toast = useToast();
  const [shares, setShares] = useState<Share[] | null>(null);
  const [pick, setPick] = useState<null | 'files' | 'folder'>(null);
  const [qr, setQr] = useState<Share | null>(null);

  // Inside the Android app the system document picker (Storage Access Framework) replaces the desktop file browser.
  const native = (window as any).LocalShareHost as { pick(kind: string): void } | undefined;
  const startPick = (kind: 'files' | 'folder') => {
    if (!native) { setPick(kind); return; }
    (window as any).__lsPicked = async (json: string, k: string) => {
      try {
        const uris: string[] = JSON.parse(json);
        if (!uris.length) return;
        const r = await (k === 'folder' ? api.addFolders(uris) : api.addFiles(uris));
        if (r.added.length) toast(`Added ${r.added.length}`);
        if (r.duplicates.length) toast(`${r.duplicates.length} already shared`);
        if (r.errors.length) toast(r.errors.map((e) => e.message).join(' · '), true);
        load();
      } catch (e: any) { toast(e.message, true); }
    };
    native.pick(kind);
  };

  const load = useCallback(() => { api.shares().then((d) => setShares(d.shares)).catch((e) => toast(e.message, true)); }, [toast]);
  useEffect(load, [load]);
  useLive((e) => { if (/^(file_|folder_)/.test(e.type)) load(); });

  const act = async (fn: () => Promise<unknown>, ok: string) => { try { await fn(); toast(ok); load(); } catch (e: any) { toast(e.message, true); } };
  const bad = shares?.filter((s) => s.status !== 'available').length ?? 0;

  return (
    <div className="wrap">
      <div className="page-head">
        <h1 className="page-title">Shared <em>items</em></h1>
        <p className="muted" style={{ margin: '10px 0 0' }}>Files stay exactly where they are. LocalShare keeps a reference and streams the original when someone opens it.</p>
      </div>
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', margin: '10px 0 24px' }}>
        <button className="btn lime" onClick={() => startPick('files')}><Plus /> Add files</button>
        <button className="btn yellow" onClick={() => startPick('folder')}><Plus /> Add folder</button>
        <button className="btn" onClick={() => act(() => api.refresh(), 'Refreshed all folders')} disabled={!shares?.length}><Refresh /> Refresh all</button>
        <button className="btn dark" disabled={!shares?.length} onClick={() => confirm('Stop sharing everything? Your files are not deleted.') && act(() => api.clearShares(), 'Cleared')}><Trash /> Clear all</button>
      </div>
      {!sharing && shares && shares.length > 0 && <Notice icon={<Warn />}>Sharing is off, so other devices can't see these yet. Press <b>Start sharing</b> at the top.</Notice>}
      {bad > 0 && <Notice bad icon={<Warn />}>{bad} item{bad === 1 ? ' is' : 's are'} unavailable. Fix it on the device (restore the file or reconnect the drive) and press Refresh.</Notice>}

      <div className="panel">
        {!shares && <div className="spinner" />}
        {shares && shares.length === 0 && <div className="empty"><div className="display">Nothing shared</div>Add files or a folder to get started.</div>}
        {shares && shares.length > 0 && (
          <div className="scroll-x"><table className="tbl">
            <thead><tr><th>Name</th><th>Kind</th><th>Status</th><th className="r">Files</th><th>Added</th><th className="r">Actions</th></tr></thead>
            <tbody>{shares.map((s) => (
              <tr key={s.id}>
                <td><span style={{ display: 'inline-flex', gap: 10, alignItems: 'center' }}>{s.kind === 'folder' ? <Folder width={22} /> : <FileI width={22} />}<b>{s.name}</b></span></td>
                <td>{s.kind === 'folder' ? 'Folder' : 'File'}</td>
                <td>{s.status === 'available' ? <span className="badge ok">Available</span> : <span className="badge bad" title={reason(s.error)}>{reason(s.error) || 'Unavailable'}</span>}{s.truncated && <span className="badge warn" style={{ marginLeft: 6 }}>Index limit reached</span>}</td>
                <td className="r mono">{s.file_count}</td>
                <td className="muted">{when(s.added)}</td>
                <td className="r" style={{ whiteSpace: 'nowrap' }}>
                  {s.kind === 'folder' && <button className="icon-btn" title="Refresh folder index" aria-label={`Refresh ${s.name}`} onClick={() => act(() => api.refresh(s.id), 'Folder refreshed')}><Refresh /></button>}
                  <button className="icon-btn" title="QR / link" aria-label={`QR code for ${s.name}`} disabled={!sharing} onClick={() => setQr(s)}><QrI /></button>
                  <button className="icon-btn" title="Stop sharing" aria-label={`Stop sharing ${s.name}`} onClick={() => act(() => api.removeShare(s.id), 'Removed')}><Trash /></button>
                </td>
              </tr>))}</tbody></table></div>
        )}
        {shares?.some((s) => s.kind === 'folder') && <p className="muted" style={{ fontSize: 14, marginBottom: 0 }}>Tip: open a folder in the <a href="#/library">Library</a> to hide single files from it. “Refresh all” re-indexes folders and brings hidden files back only if you choose to reset exclusions in the API.</p>}
      </div>

      {pick && <FilePicker mode={pick} onClose={() => setPick(null)} onDone={() => { setPick(null); load(); }} />}
      {qr && (
        <Modal narrow title={qr.name} onClose={() => setQr(null)}>
          <div className="modal-body qr">
            <img src={api.qrUrl(qr.kind === 'file' ? { file: qr.file_id! } : { folder: qr.folder_id! })} alt={`QR code for ${qr.name}`} style={{ background: 'var(--cream)' }} />
            <button className="btn lime" onClick={async () => { const { url } = await api.link(qr.kind === 'file' ? { file: qr.file_id! } : { folder: qr.folder_id! }); const { copy } = await import('../util'); toast((await copy(url)) ? 'Link copied' : url); }}>Copy {qr.kind} link</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
