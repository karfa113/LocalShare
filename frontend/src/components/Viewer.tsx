import { useCallback, useEffect, useRef, useState } from 'react';
import { api, type FileItem, type FileMeta } from '../api';
import { useLive } from '../ws';
import { explain, probe, type Probe } from '../probe';
import { bytes, copy, reason, when, CAT_COLOR } from '../util';
import { Back10, ChevL, ChevR, CatIcon, Copy, Download, Full, Fwd10, QrI, Trash, Warn } from './Icons';
import { Modal, Notice, useToast } from './Bits';

const TEXT_EXT = new Set(['txt', 'md', 'log', 'csv', 'json', 'xml', 'yml', 'yaml', 'ini', 'srt', 'vtt', 'js', 'ts', 'py', 'css', 'html', 'c', 'cpp', 'h', 'java', 'sh', 'toml']);

interface Props {
  id: string; siblings: FileItem[]; isHost: boolean; onClose: () => void; onNavigate: (id: string) => void; onRemoved: () => void;
}

export function Viewer({ id, siblings, isHost, onClose, onNavigate, onRemoved }: Props) {
  const toast = useToast();
  const [meta, setMeta] = useState<FileMeta | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [qr, setQr] = useState(false);

  const load = useCallback(() => {
    api.meta(id).then((m) => { setMeta(m); setError(null); }).catch((e) => { setMeta(null); setError(e.message); });
  }, [id]);
  useEffect(() => { setMeta(null); setError(null); load(); }, [load]);
  useLive((e) => { if (e.type === 'file_unavailable' && e.file_id === id) load(); });

  const idx = siblings.findIndex((s) => s.id === id);
  const cat = meta?.category;
  const sameKind = siblings.filter((s) => s.category === (cat ?? s.category));
  const pos = sameKind.findIndex((s) => s.id === id);
  const prev = pos > 0 ? sameKind[pos - 1] : null;
  const next = pos >= 0 && pos < sameKind.length - 1 ? sameKind[pos + 1] : null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (/INPUT|SELECT|TEXTAREA/.test(t.tagName)) return;
      if (cat !== 'video' && cat !== 'audio') {
        if (e.key === 'ArrowLeft' && prev) onNavigate(prev.id);
        if (e.key === 'ArrowRight' && next) onNavigate(next.id);
      }
      if (e.key === 'PageUp' && prev) onNavigate(prev.id);
      if (e.key === 'PageDown' && next) onNavigate(next.id);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [cat, prev, next, onNavigate]);

  const shareLink = async () => {
    try {
      const url = isHost ? (await api.link({ file: id })).url : `${location.origin}/#/v/${id}`;
      toast((await copy(url)) ? 'Link copied' : 'Could not copy – select it manually: ' + url, false);
    } catch (e: any) { toast(e.message, true); }
  };
  const unshare = async () => {
    if (!confirm('Stop sharing this file? The original file on your device is not touched.')) return;
    try { await api.unshareFile(id); toast('Removed from sharing'); onRemoved(); } catch (e: any) { toast(e.message, true); }
  };

  const ok = meta && meta.status === 'available';
  return (
    <Modal title={meta?.name ?? (error ? 'Unavailable' : 'Loading…')} onClose={onClose}>
      <div className="viewer">
        <div className="stage-v">
          {(prev || next) && cat !== 'video' && (
            <>
              {prev && <button className="icon-btn nav-arrow l btn dark" style={{ width: 52, height: 52 }} onClick={() => onNavigate(prev.id)} aria-label="Previous"><ChevL /></button>}
              {next && <button className="icon-btn nav-arrow r btn dark" style={{ width: 52, height: 52 }} onClick={() => onNavigate(next.id)} aria-label="Next"><ChevR /></button>}
            </>
          )}
          {error && <div style={{ padding: 40, textAlign: 'center' }}><Warn width={44} /><p>{error}</p></div>}
          {!meta && !error && <div className="spinner" />}
          {meta && !ok && (
            <div style={{ padding: 40, textAlign: 'center', maxWidth: 440 }}>
              <Warn width={48} style={{ color: 'var(--orange)' }} />
              <h4 className="display" style={{ fontSize: 40, margin: '10px 0' }}>File unavailable</h4>
              <p>{reason(meta.error) || 'The host cannot read this file right now.'}</p>
              <button className="btn sm" onClick={load}>Try again</button>
            </div>
          )}
          {ok && <Media key={meta.id} meta={meta} onNext={next ? () => onNavigate(next.id) : undefined} onRetry={load} />}
        </div>
        <aside className="side">
          {meta && (
            <>
              <dl className="meta-list">
                <div><dt>Type</dt><dd>{meta.mime}</dd></div>
                <div><dt>Extension</dt><dd>.{meta.ext || '–'}</dd></div>
                <div><dt>Size</dt><dd>{bytes(meta.size)}</dd></div>
                <div><dt>Modified</dt><dd>{when(meta.mtime)}</dd></div>
                <div><dt>Status</dt><dd style={{ color: ok ? 'var(--lime)' : 'var(--danger)' }}>{ok ? 'Available' : 'Unavailable'}</dd></div>
                {sameKind.length > 1 && pos >= 0 && <div><dt>In folder</dt><dd>{pos + 1} of {sameKind.length}</dd></div>}
              </dl>
              {meta.playback.note && (cat === 'video' || cat === 'audio') && <p className="muted" style={{ margin: 0, fontSize: 14 }}>{meta.playback.note}</p>}
              <div style={{ display: 'grid', gap: 10 }}>
                <a className="btn lime" href={api.downloadUrl(id)} download={meta.name}><Download /> Download</a>
                <button className="btn" onClick={shareLink}><Copy /> Copy link</button>
                {isHost && <button className="btn yellow" onClick={() => setQr(true)}><QrI /> QR for this file</button>}
                {isHost && <button className="btn dark" onClick={unshare}><Trash /> Stop sharing</button>}
              </div>
            </>
          )}
          {idx < 0 && meta && <span className="muted" style={{ fontSize: 13 }}>Opened from a shared link.</span>}
        </aside>
      </div>
      {qr && <Modal narrow title="Scan to open" onClose={() => setQr(false)}><div className="modal-body qr"><img src={api.qrUrl({ file: id, bust: Date.now() })} alt="QR code linking to this file" /><p className="muted" style={{ margin: 0 }}>Opens this file on any device on the same Wi-Fi.</p></div></Modal>}
    </Modal>
  );
}

/* ------------------------------------------------------------------------------------------- */
function Media({ meta, onNext, onRetry }: { meta: FileMeta; onNext?: () => void; onRetry: () => void }) {
  const url = api.streamUrl(meta.id);
  switch (meta.category) {
    case 'video': return <VideoPlayer meta={meta} url={url} />;
    case 'audio': return <AudioPlayer meta={meta} url={url} onNext={onNext} />;
    case 'image': return <ImageView meta={meta} url={url} />;
    default:
      if (meta.mime === 'application/pdf') return <PdfView meta={meta} url={url} />;
      if (meta.mime.startsWith('text/') || TEXT_EXT.has(meta.ext)) return <TextView meta={meta} url={url} />;
      return <NoPreview meta={meta} onRetry={onRetry} />;
  }
}

function NoPreview({ meta }: { meta: FileMeta; onRetry: () => void }) {
  return (
    <div style={{ padding: 48, textAlign: 'center' }}>
      <div style={{ width: 120, height: 120, borderRadius: 28, background: CAT_COLOR[meta.category], color: 'var(--bg-ink)', display: 'grid', placeItems: 'center', margin: '0 auto 16px' }}><CatIcon c={meta.category} width={56} /></div>
      <h4 className="display" style={{ fontSize: 40 }}>No preview</h4>
      <p className="muted">Browsers can't display .{meta.ext || 'this'} files. Download it to open it on your device.</p>
    </div>
  );
}

function VideoPlayer({ meta, url }: { meta: FileMeta; url: string }) {
  const v = useRef<HTMLVideoElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const [fail, setFail] = useState<string | null>(null);
  const [info, setInfo] = useState<Probe | null>(null);
  const [rate, setRate] = useState(1);
  const [audioOnly, setAudioOnly] = useState(false);

  useEffect(() => { let live = true; probe(url, meta.ext, true).then((p) => live && setInfo(p)); return () => { live = false; }; }, [url, meta.ext]);

  const fullscreen = () => {
    const el: any = box.current, vid: any = v.current;
    if (document.fullscreenElement || (document as any).webkitFullscreenElement) { (document.exitFullscreen || (document as any).webkitExitFullscreen)?.call(document); return; }
    if (el?.requestFullscreen) el.requestFullscreen(); else if (el?.webkitRequestFullscreen) el.webkitRequestFullscreen(); else vid?.webkitEnterFullscreen?.(); // iOS Safari
  };
  const seek = (d: number) => { const el = v.current; if (el) el.currentTime = Math.max(0, Math.min(el.duration || 1e9, el.currentTime + d)); };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = v.current, t = e.target as HTMLElement;
      if (!el || /INPUT|SELECT|TEXTAREA|BUTTON/.test(t.tagName) && e.key === ' ') return;
      if (/INPUT|SELECT|TEXTAREA/.test(t.tagName)) return;
      switch (e.key) {
        case ' ': case 'k': e.preventDefault(); el.paused ? el.play() : el.pause(); break;
        case 'ArrowLeft': e.preventDefault(); seek(-5); break;
        case 'ArrowRight': e.preventDefault(); seek(5); break;
        case 'j': seek(-10); break; case 'l': seek(10); break;
        case 'ArrowUp': e.preventDefault(); el.volume = Math.min(1, el.volume + 0.1); break;
        case 'ArrowDown': e.preventDefault(); el.volume = Math.max(0, el.volume - 0.1); break;
        case 'm': el.muted = !el.muted; break;
        case 'f': fullscreen(); break;
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const onError = () => {
    const el = v.current;
    // MEDIA_ERR_SRC_NOT_SUPPORTED (4) or DECODE (3): ask the probe which part is unsupported
    const code = el?.error?.code;
    if (code === 1) return; // aborted by the user/navigation
    if (code === 2) { setFail('Network error while loading the video. Check your Wi-Fi connection and try again.'); return; }
    setFail(explain(info, meta.ext));
  };
  const onMeta = () => {
    const el = v.current;
    if (el && el.videoWidth === 0 && el.duration > 0) setAudioOnly(true); // audio plays, picture codec missing
  };

  return (
    <div style={{ width: '100%' }}>
      <div ref={box} style={{ position: 'relative', background: '#000' }}>
        <video ref={v} src={url} controls playsInline preload="metadata" onError={onError} onLoadedMetadata={onMeta} onRateChange={() => v.current && setRate(v.current.playbackRate)} crossOrigin="use-credentials">
          {meta.subtitles.map((s, i) => <track key={s.id} kind="subtitles" src={api.subtitleUrl(s.id)} label={s.label} srcLang={s.label.slice(0, 2).toLowerCase()} default={i === 0} />)}
        </video>
        {(fail || audioOnly) && (
          <div style={{ position: fail ? 'absolute' : 'static', inset: 0, display: 'grid', placeItems: 'center', background: fail ? 'rgba(7,20,13,.94)' : undefined, padding: 20 }}>
            <div style={{ maxWidth: 520 }}>
              <Notice bad icon={<Warn />}>
                {fail ?? `Audio is playing, but this browser can't decode the picture (${(info?.codecs.filter((c) => c.kind === 'video' && c.supported === false).map((c) => c.label).join(', ')) || 'video codec'}).`}
                {fail && <div style={{ marginTop: 12 }}><a className="btn lime sm" href={api.downloadUrl(meta.id)} download={meta.name}><Download /> Download instead</a></div>}
              </Notice>
            </div>
          </div>
        )}
      </div>
      <div className="vctl">
        <button className="btn sm" onClick={() => seek(-10)} aria-label="Back 10 seconds"><Back10 /> 10s</button>
        <button className="btn sm" onClick={() => seek(10)} aria-label="Forward 10 seconds">10s <Fwd10 /></button>
        <label className="sr" htmlFor="rate">Playback speed</label>
        <select id="rate" className="select" style={{ padding: '6px 34px 6px 14px' }} value={rate} onChange={(e) => { const r = Number(e.target.value); setRate(r); if (v.current) v.current.playbackRate = r; }}>
          {[0.5, 0.75, 1, 1.25, 1.5, 1.75, 2].map((r) => <option key={r} value={r}>{r}×</option>)}
        </select>
        <span className="grow" />
        <button className="btn sm" onClick={fullscreen}><Full /> Fullscreen</button>
      </div>
      <PlaybackCheck probeInfo={info} meta={meta} />
    </div>
  );
}

function PlaybackCheck({ probeInfo, meta }: { probeInfo: Probe | null; meta: FileMeta }) {
  if (!probeInfo || (!probeInfo.container && !probeInfo.codecs.length)) return null;
  const tone = (s: boolean | null) => (s === false ? 'bad' : s === true ? 'ok' : 'warn');
  return (
    <div style={{ padding: '10px 14px 14px', display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', background: 'var(--bg-ink)' }}>
      <span className="muted" style={{ fontSize: 13, textTransform: 'uppercase', letterSpacing: '.06em' }}>Browser check</span>
      {probeInfo.container && <span className={'badge ' + tone(probeInfo.containerSupported)}>Container: {probeInfo.container}{probeInfo.containerSupported === false ? ' ✕' : probeInfo.containerSupported ? ' ✓' : ' ?'}</span>}
      {probeInfo.codecs.map((c) => <span key={c.label} className={'badge ' + tone(c.supported)}>{c.kind === 'video' ? 'Video' : 'Audio'}: {c.label}{c.supported === false ? ' ✕' : c.supported ? ' ✓' : ''}</span>)}
      <span className="muted" style={{ fontSize: 12 }} title={meta.name}>(no transcoding – the original file is streamed)</span>
    </div>
  );
}

function AudioPlayer({ meta, url, onNext }: { meta: FileMeta; url: string; onNext?: () => void }) {
  const [playing, setPlaying] = useState(false);
  const [fail, setFail] = useState<string | null>(null);
  const [info, setInfo] = useState<Probe | null>(null);
  const [auto, setAuto] = useState(true);
  useEffect(() => { let live = true; probe(url, meta.ext, false).then((p) => live && setInfo(p)); return () => { live = false; }; }, [url, meta.ext]);
  return (
    <div style={{ width: '100%', display: 'grid', justifyItems: 'center', padding: '10px 0 24px' }}>
      <div className={'disc' + (playing ? ' go' : '')}><CatIcon c="audio" width={44} style={{ color: 'var(--bg-ink)' }} /></div>
      <h4 className="display" style={{ fontSize: 34, margin: '22px 14px 0', textAlign: 'center' }}>{meta.name.replace(/\.[^.]+$/, '')}</h4>
      <audio src={url} controls autoPlay preload="metadata" crossOrigin="use-credentials" onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onEnded={() => { setPlaying(false); if (auto && onNext) onNext(); }} onError={() => setFail(explain(info, meta.ext))} />
      {onNext && <label style={{ display: 'flex', gap: 8, alignItems: 'center' }}><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> Play next track automatically</label>}
      {fail && <div style={{ maxWidth: 480, padding: '0 16px' }}><Notice bad icon={<Warn />}>{fail}</Notice></div>}
      <PlaybackCheck probeInfo={info} meta={meta} />
    </div>
  );
}

function ImageView({ meta, url }: { meta: FileMeta; url: string }) {
  const original = meta.ext === 'gif' || meta.ext === 'svg' || meta.mime === 'image/avif' || meta.mime === 'image/heic';
  const [full, setFull] = useState(original);
  const [dim, setDim] = useState('');
  const [bad, setBad] = useState(false);
  return (
    <div style={{ width: '100%', display: 'grid', justifyItems: 'center' }}>
      {bad
        ? <div style={{ padding: 40 }}><Notice bad icon={<Warn />}>This browser can't display .{meta.ext} images. Download the file to open it.</Notice></div>
        : <img className="full" src={full ? url : api.thumbUrl(meta.id, 1600)} alt={meta.name} onLoad={(e) => setDim(`${e.currentTarget.naturalWidth} × ${e.currentTarget.naturalHeight}`)} onError={() => { if (!full) setFull(true); else setBad(true); }} />}
      <div className="vctl">
        <span className="muted">{full ? 'Full resolution' : 'Preview'} {dim && `· ${dim}`}</span><span className="grow" />
        {!original && <button className="btn sm" onClick={() => setFull(!full)}>{full ? 'Show preview' : 'Load full resolution'}</button>}
        <a className="btn sm" href={url} target="_blank" rel="noreferrer">Open original</a>
      </div>
    </div>
  );
}

function PdfView({ meta, url }: { meta: FileMeta; url: string }) {
  const supported = (navigator as any).pdfViewerEnabled !== false;
  if (!supported) {
    return (
      <div style={{ padding: 44, textAlign: 'center' }}>
        <div style={{ width: 110, height: 110, borderRadius: 26, background: 'var(--cream)', color: 'var(--bg-ink)', display: 'grid', placeItems: 'center', margin: '0 auto 16px' }}><CatIcon c="document" width={52} /></div>
        <p>This browser has no built-in PDF viewer.</p>
        <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap' }}>
          <a className="btn lime" href={url} target="_blank" rel="noreferrer">Open in new tab</a>
          <a className="btn" href={api.downloadUrl(meta.id)} download={meta.name}><Download /> Download</a>
        </div>
      </div>
    );
  }
  return <div style={{ width: '100%' }}><iframe title={meta.name} src={url} /><div className="vctl"><span className="muted">Using your browser's PDF viewer</span><span className="grow" /><a className="btn sm" href={url} target="_blank" rel="noreferrer">Open in new tab</a></div></div>;
}

function TextView({ meta, url }: { meta: FileMeta; url: string }) {
  const [text, setText] = useState<string | null>(null);
  const LIMIT = 200 * 1024;
  useEffect(() => {
    let live = true;
    fetch(url, { headers: { Range: `bytes=0-${LIMIT - 1}` }, credentials: 'same-origin' }).then((r) => r.text()).then((t) => live && setText(t)).catch(() => live && setText('Could not load the file.'));
    return () => { live = false; };
  }, [url]);
  return (
    <div style={{ width: '100%', display: 'grid' }}>
      {text === null ? <div className="spinner" /> : <pre>{text}</pre>}
      {meta.size > LIMIT && <div className="vctl"><span className="muted">Showing the first 200 KB of {bytes(meta.size)}. Download for the rest.</span></div>}
    </div>
  );
}
