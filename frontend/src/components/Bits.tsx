import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { Close } from './Icons';

/* ---- original mascot sticker (a plug-pal blob with shades), white sticker outline ---- */
export function Mascot({ className = 'mascot' }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 160 120" role="img" aria-label="LocalShare mascot">
      <defs><filter id="st"><feMorphology in="SourceAlpha" operator="dilate" radius="3.2" result="d" /><feFlood floodColor="#fff" /><feComposite in2="d" operator="in" result="o" /><feMerge><feMergeNode in="o" /><feMergeNode in="SourceGraphic" /></feMerge></filter></defs>
      <g filter="url(#st)">
        <path d="M14 96c0-30 22-52 56-52s60 22 60 52c0 8-8 12-20 12H34c-12 0-20-4-20-12z" fill="#12402f" />
        <ellipse cx="62" cy="62" rx="32" ry="26" fill="#f5ecd7" />
        <path d="M30 56c10-4 26-5 40-3l10 4-4 14c-18 4-36 2-46-4z" fill="#0b1f16" />
        <circle cx="50" cy="63" r="6.5" fill="#f5ecd7" /><circle cx="72" cy="63" r="6.5" fill="#f5ecd7" />
        <circle cx="51.5" cy="64" r="3" fill="#0b1f16" /><circle cx="73.5" cy="64" r="3" fill="#0b1f16" />
        <path d="M54 79q9 7 19 0" stroke="#ea5328" strokeWidth="3.5" strokeLinecap="round" fill="none" />
        <path d="M108 88c12-4 24 0 26 10 1 7-6 10-12 8l-16-4z" fill="#ea5328" />
        <path d="M118 80c6-12 14-18 22-18" stroke="#ea5328" strokeWidth="8" strokeLinecap="round" fill="none" />
        <path d="M130 52a16 16 0 0116 16M126 44a24 24 0 0124 24" stroke="#f5ecd7" strokeWidth="3.4" strokeLinecap="round" fill="none" />
      </g>
    </svg>
  );
}

export const Cursor = ({ style }: { style?: React.CSSProperties }) => (
  <svg viewBox="0 0 32 32" style={style} aria-hidden="true"><path d="M3 4l24 8.5-10 3.4-3.6 10.6z" fill="currentColor" stroke="#fff" strokeWidth="1.6" strokeLinejoin="round" /></svg>
);

export const Dots = () => (<span className="dots" aria-hidden="true"><i /><i /><i /><i /></span>);

/* ---- toasts ---- */
type Toast = { id: number; text: string; bad?: boolean };
const ToastCtx = createContext<(text: string, bad?: boolean) => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastHost({ children }: { children: ReactNode }) {
  const [items, set] = useState<Toast[]>([]);
  const n = useRef(0);
  const push = useCallback((text: string, bad?: boolean) => {
    const id = ++n.current;
    set((x) => [...x.slice(-3), { id, text, bad }]);
    window.setTimeout(() => set((x) => x.filter((t) => t.id !== id)), bad ? 6000 : 2800);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">{items.map((t) => <div key={t.id} className={'toast' + (t.bad ? ' bad' : '')}>{t.text}</div>)}</div>
    </ToastCtx.Provider>
  );
}

/* ---- modal with focus handling + Esc ---- */
export function Modal({ title, onClose, children, narrow, actions }: { title: ReactNode; onClose: () => void; children: ReactNode; narrow?: boolean; actions?: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); onClose(); } };
    window.addEventListener('keydown', onKey);
    document.body.style.overflow = 'hidden';
    ref.current?.focus();
    return () => { window.removeEventListener('keydown', onKey); document.body.style.overflow = ''; prev?.focus?.(); };
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={'modal' + (narrow ? ' narrow' : '')} role="dialog" aria-modal="true" tabIndex={-1} ref={ref}>
        <div className="modal-head"><h3>{title}</h3><div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>{actions}<button className="icon-btn" onClick={onClose} aria-label="Close"><Close /></button></div></div>
        {children}
      </div>
    </div>
  );
}

export function Notice({ children, bad, icon }: { children: ReactNode; bad?: boolean; icon: ReactNode }) {
  return <div className={'notice' + (bad ? ' bad' : '')} role={bad ? 'alert' : undefined}>{icon}<div>{children}</div></div>;
}

export function Switch({ on, onChange, title, desc }: { on: boolean; onChange: (v: boolean) => void; title: string; desc?: string }) {
  return (
    <div className="switch">
      <div><div className="t">{title}</div>{desc && <div className="d">{desc}</div>}</div>
      <button type="button" className="tog" role="switch" aria-checked={on} aria-label={title} onClick={() => onChange(!on)} />
    </div>
  );
}

export function Pager({ page, pages, onPage }: { page: number; pages: number; onPage: (n: number) => void }) {
  if (pages <= 1) return null;
  return (
    <div className="pager">
      <button className="btn sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>Prev</button>
      <span className="mono">Page {page} of {pages}</span>
      <button className="btn sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
    </div>
  );
}
