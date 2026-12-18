import { useState } from 'react';
import { api, type FileItem, type FolderItem, type Item } from '../api';
import { bytes, CAT_COLOR, reason, when } from '../util';
import { CatIcon, Folder, Trash } from './Icons';

interface Common { onOpenFolder: (f: FolderItem) => void; onOpenFile: (f: FileItem) => void; onRemove?: (i: Item) => void }

function Thumb({ f }: { f: FileItem }) {
  const [bad, setBad] = useState(false);
  const showImg = f.category === 'image' && f.status === 'available' && !bad && !['svg', 'heic', 'avif'].includes(f.ext);
  return (
    <div className="thumb" style={{ ['--tint' as any]: CAT_COLOR[f.category] }}>
      {showImg ? <img src={api.thumbUrl(f.id)} alt="" loading="lazy" onError={() => setBad(true)} /> : f.ext && f.ext.length <= 4 ? <span className="ext">{f.ext}</span> : <CatIcon c={f.category} />}
      {f.status !== 'available' && <span className="flag badge bad">Unavailable</span>}
      {f.category === 'video' && f.status === 'available' && <span className="flag badge" style={{ background: 'var(--bg-ink)', color: 'var(--cream)' }}>▶ Video</span>}
    </div>
  );
}

export function ItemCard({ item, onOpenFolder, onOpenFile, onRemove }: { item: Item } & Common) {
  const open = () => (item.type === 'folder' ? onOpenFolder(item) : onOpenFile(item));
  const bad = item.status !== 'available';
  return (
    <div style={{ position: 'relative' }}>
      <button className={'card' + (item.type === 'folder' ? ' folder' : '') + (bad ? ' bad' : '')} onClick={open} title={bad ? reason(item.error) : item.name}>
        {item.type === 'folder'
          ? <div className="thumb"><Folder /></div>
          : <Thumb f={item} />}
        <div className="meta">
          <div className="name">{item.name}</div>
          <div className="sub">
            {item.type === 'folder' ? <span>{item.item_count} item{item.item_count === 1 ? '' : 's'}</span> : <><span>{bytes(item.size)}</span><span>{item.mime.split('/')[1]?.split('+')[0]?.slice(0, 14)}</span></>}
          </div>
          {bad && <div className="sub" style={{ color: 'var(--danger)' }}>{reason(item.error)}</div>}
        </div>
      </button>
      {onRemove && <button className="rm" style={{ position: 'absolute', top: 8, right: 8, zIndex: 3, width: 34, height: 34, borderRadius: '50%', border: '2px solid var(--outline)', background: 'var(--cream)', color: 'var(--bg-ink)', display: 'grid', placeItems: 'center' }} aria-label={`Remove ${item.name} from sharing`} onClick={() => onRemove(item)}><Trash width={16} /></button>}
    </div>
  );
}

export function ItemRow({ item, onOpenFolder, onOpenFile, onRemove }: { item: Item } & Common) {
  const open = () => (item.type === 'folder' ? onOpenFolder(item) : onOpenFile(item));
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: 8, alignItems: 'center' }}>
      <button className="row" onClick={open}>
        <span className="ico" style={{ ['--tint' as any]: item.type === 'folder' ? 'var(--yellow)' : CAT_COLOR[item.category] }}>
          {item.type === 'folder' ? <Folder /> : item.ext && item.ext.length <= 3 ? item.ext : <CatIcon c={item.category} />}
        </span>
        <span style={{ minWidth: 0 }}>
          <span className="nm" style={{ display: 'block' }}>{item.name}</span>
          {item.status !== 'available' && <span style={{ color: 'var(--danger)', fontSize: 14 }}>{reason(item.error)}</span>}
        </span>
        <span className="muted hide-sm mono">{item.type === 'file' ? when(item.mtime) : ''}</span>
        <span className="mono" style={{ minWidth: 80, textAlign: 'right' }}>{item.type === 'folder' ? `${item.item_count} items` : bytes(item.size)}</span>
      </button>
      {onRemove && <button className="icon-btn" aria-label={`Remove ${item.name} from sharing`} onClick={() => onRemove(item)}><Trash /></button>}
    </div>
  );
}
