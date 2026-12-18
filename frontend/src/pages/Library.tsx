import { useCallback, useEffect, useRef, useState } from 'react';
import { api, type FileItem, type FolderItem, type Item, type Listing, type Me } from '../api';
import { useLive } from '../ws';
import { go, type Route } from '../router';
import { CAT_COLOR, CAT_LABEL } from '../util';
import { Grid, List, Search } from '../components/Icons';
import { ItemCard, ItemRow } from '../components/Items';
import { Pager, useToast } from '../components/Bits';
import { Viewer } from '../components/Viewer';

const TYPES = ['all', 'video', 'audio', 'image', 'document', 'archive', 'other'];

export function Library({ me, route }: { me: Me; route: Route }) {
  const toast = useToast();
  const host = me.role === 'host';
  const [folder, setFolder] = useState('root');
  const [q, setQ] = useState('');
  const [dq, setDq] = useState('');
  const [type, setType] = useState('all');
  const [sort, setSort] = useState('name');
  const [order, setOrder] = useState('asc');
  const [page, setPage] = useState(1);
  const [recursive, setRecursive] = useState(false);
  const [view, setView] = useState<'grid' | 'list'>(() => (localStorage.getItem('ls-view') as any) || 'grid');
  const [data, setData] = useState<Listing | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const seq = useRef(0);

  // route -> folder / viewer
  const viewId = route.name === 'view' ? route.id! : null;
  useEffect(() => {
    if (route.name === 'folder') { setFolder(route.id!); setPage(1); }
    else if (route.name === 'library') { setFolder('root'); setPage(1); }
    else if (route.name === 'view' && route.id) {
      api.meta(route.id).then((m) => setFolder((f) => (f === 'root' || f === m.parent_folder_id ? m.parent_folder_id : f))).catch(() => {});
    }
  }, [route.name, route.id]);
  useEffect(() => { const t = window.setTimeout(() => { setDq(q); setPage(1); }, 250); return () => window.clearTimeout(t); }, [q]);
  useEffect(() => { try { localStorage.setItem('ls-view', view); } catch { /* ignore */ } }, [view]);

  const load = useCallback(() => {
    const n = ++seq.current;
    api.contents(folder, { q: dq, type, sort, order, page, page_size: 48, recursive: recursive || !!dq }).then((d) => { if (n === seq.current) { setData(d); setErr(null); if (d.page !== page) setPage(d.page); } })
      .catch((e) => { if (n === seq.current) { setErr(e.message); setData(null); } });
  }, [folder, dq, type, sort, order, page, recursive]);
  useEffect(load, [load]);
  // live updates: no manual reload needed
  useLive((e) => { if (/^(file_|folder_)/.test(e.type)) load(); });

  const openFolder = (f: FolderItem) => go('#/f/' + f.id);
  const openFile = (f: FileItem) => {
    if (f.status !== 'available') { toast(f.error ? `Unavailable: ${f.error.replace(/_/g, ' ')}` : 'File unavailable', true); return; }
    if (me.prefs.default_download === 'download') { window.location.href = api.downloadUrl(f.id); return; }
    go('#/v/' + f.id);
  };
  const remove = async (i: Item) => {
    const what = i.type === 'folder' ? `Stop sharing the folder "${i.name}"?` : `Stop sharing "${i.name}"?`;
    if (!confirm(what + ' Nothing is deleted from your device.')) return;
    try {
      if (i.type === 'folder') await api.removeShare(i.share_id); else await api.unshareFile(i.id);
      toast('Removed from sharing'); load();
    } catch (e: any) { toast(e.message, true); }
  };

  const files = (data?.items.filter((i) => i.type === 'file') ?? []) as FileItem[];
  const crumbs = data?.breadcrumbs ?? [{ id: 'root', name: 'Shared' }];
  const closeViewer = () => go(folder === 'root' ? '#/library' : '#/f/' + folder);

  return (
    <div className="wrap">
      <div className="page-head">
        <h1 className="page-title">The <em>library</em></h1>
        <p className="muted" style={{ margin: '10px 0 0' }}>
          {data ? `${data.total_files} file${data.total_files === 1 ? '' : 's'}${data.total_folders ? ` · ${data.total_folders} folder${data.total_folders === 1 ? '' : 's'}` : ''}` : 'Loading…'}
          {host && ' · you are the host, you can remove items from sharing here'}
        </p>
      </div>

      <div className="toolbar">
        <div className="toolbar-row">
          <label className="search"><Search /><span className="sr">Search by file name</span><input type="search" placeholder="Search by file name…" value={q} onChange={(e) => setQ(e.target.value)} /></label>
          <label className="sr" htmlFor="sort">Sort by</label>
          <select id="sort" className="select desk" value={sort} onChange={(e) => { setSort(e.target.value); setPage(1); }}>
            <option value="name">Sort: Name</option><option value="size">Sort: Size</option><option value="modified">Sort: Date modified</option><option value="type">Sort: Type</option>
          </select>
          <button className="chip desk" onClick={() => { setOrder(order === 'asc' ? 'desc' : 'asc'); setPage(1); }} aria-label="Toggle sort order">{order === 'asc' ? '↑ Ascending' : '↓ Descending'}</button>
          <button className="icon-btn" onClick={() => setView(view === 'grid' ? 'list' : 'grid')} aria-label={`Switch to ${view === 'grid' ? 'list' : 'grid'} view`}>{view === 'grid' ? <List /> : <Grid />}</button>
        </div>
        <div className="toolbar-row desk" role="group" aria-label="Filter by type">
          {TYPES.map((t) => <button key={t} className={'chip' + (type === t ? ' on' : '')} aria-pressed={type === t} onClick={() => { setType(t); setPage(1); }}>{t !== 'all' && <i style={{ ['--c' as any]: CAT_COLOR[t] }} />}{t === 'all' ? 'All' : CAT_LABEL[t]}</button>)}
          <button className={'chip' + (recursive ? ' on' : '')} aria-pressed={recursive} onClick={() => { setRecursive(!recursive); setPage(1); }} style={{ marginLeft: 'auto' }}>Include subfolders</button>
        </div>
      </div>

      <nav className="crumbs" aria-label="Folder path">
        {crumbs.map((c, i) => (
          <span key={c.id} style={{ display: 'contents' }}>
            {i > 0 && <span className="sep">/</span>}
            <a href={c.id === 'root' ? '#/library' : '#/f/' + c.id} className={i === crumbs.length - 1 ? 'here' : ''}>{c.name}</a>
          </span>
        ))}
        {dq && <span className="badge warn" style={{ marginLeft: 8 }}>Searching all subfolders for “{dq}”</span>}
      </nav>

      {err && <div className="empty"><div className="display">Can't load</div>{err}</div>}
      {!err && !data && <div className="spinner" />}
      {data && data.items.length === 0 && (
        <div className="empty">
          <div className="display">{dq || type !== 'all' ? 'Nothing matches' : 'Nothing shared yet'}</div>
          {dq || type !== 'all' ? 'Try a different search or filter.' : host ? <>Add files or folders on the <a href="#/shares">Shares</a> page.</> : 'The host has not shared anything yet. This page updates automatically.'}
        </div>
      )}
      {data && data.items.length > 0 && (view === 'grid'
        ? <div className="cards">{data.items.map((i) => <ItemCard key={i.id} item={i} onOpenFolder={openFolder} onOpenFile={openFile} onRemove={host && (i.type === 'file' || (i.type === 'folder' && i.is_share_root)) ? remove : undefined} />)}</div>
        : <div className="rows">{data.items.map((i) => <ItemRow key={i.id} item={i} onOpenFolder={openFolder} onOpenFile={openFile} onRemove={host && (i.type === 'file' || (i.type === 'folder' && i.is_share_root)) ? remove : undefined} />)}</div>)}
      {data && <Pager page={data.page} pages={data.pages} onPage={(n) => { setPage(n); window.scrollTo({ top: 0 }); }} />}

      {viewId && <Viewer id={viewId} siblings={files} isHost={host} onClose={closeViewer} onNavigate={(id) => go('#/v/' + id)} onRemoved={() => { closeViewer(); load(); }} />}
    </div>
  );
}
