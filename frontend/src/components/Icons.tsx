import type { ReactNode, SVGProps } from 'react';

const S = (p: SVGProps<SVGSVGElement>, kids: ReactNode) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" {...p}>{kids}</svg>
);
type P = SVGProps<SVGSVGElement>;

export const ArrowTab = (p: P) => S(p, <><path d="M4 12h11" /><path d="M11 7l5 5-5 5" /><path d="M20 5v14" /></>);
export const Play = (p: P) => S(p, <path d="M7 4.5v15l12-7.5z" fill="currentColor" />);
export const Stop = (p: P) => S(p, <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" />);
export const Copy = (p: P) => S(p, <><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V6a2 2 0 012-2h9" /></>);
export const Search = (p: P) => S(p, <><circle cx="11" cy="11" r="7" /><path d="M20 20l-4-4" /></>);
export const Folder = (p: P) => S(p, <path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z" />);
export const FileI = (p: P) => S(p, <><path d="M6 3h8l5 5v13H6z" /><path d="M14 3v5h5" /></>);
export const Video = (p: P) => S(p, <><rect x="3" y="5" width="13" height="14" rx="3" /><path d="M16 10l5-3v10l-5-3" /></>);
export const Music = (p: P) => S(p, <><path d="M9 18V5l11-2v13" /><circle cx="6" cy="18" r="3" /><circle cx="17" cy="16" r="3" /></>);
export const ImageI = (p: P) => S(p, <><rect x="3" y="4" width="18" height="16" rx="3" /><circle cx="9" cy="10" r="2" /><path d="M21 16l-5-5-9 9" /></>);
export const Doc = (p: P) => S(p, <><path d="M6 3h8l5 5v13H6z" /><path d="M9 13h7M9 17h7M9 9h3" /></>);
export const Archive = (p: P) => S(p, <><rect x="3" y="4" width="18" height="5" rx="1" /><path d="M5 9v10h14V9M10 13h4" /></>);
export const Close = (p: P) => S(p, <path d="M6 6l12 12M18 6L6 18" />);
export const Download = (p: P) => S(p, <><path d="M12 4v11" /><path d="M7 11l5 5 5-5" /><path d="M5 20h14" /></>);
export const Refresh = (p: P) => S(p, <><path d="M20 11a8 8 0 10-2.3 6" /><path d="M20 4v7h-7" /></>);
export const Trash = (p: P) => S(p, <><path d="M4 7h16M10 11v6M14 11v6" /><path d="M6 7l1 13h10l1-13M9 7V4h6v3" /></>);
export const Plus = (p: P) => S(p, <path d="M12 5v14M5 12h14" />);
export const QrI = (p: P) => S(p, <><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><path d="M14 14h3v3M21 14v1M14 21h3M21 18v3" /></>);
export const Grid = (p: P) => S(p, <><rect x="4" y="4" width="7" height="7" rx="1" /><rect x="13" y="4" width="7" height="7" rx="1" /><rect x="4" y="13" width="7" height="7" rx="1" /><rect x="13" y="13" width="7" height="7" rx="1" /></>);
export const List = (p: P) => S(p, <path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" />);
export const Warn = (p: P) => S(p, <><path d="M12 3l10 18H2z" /><path d="M12 10v5M12 18h.01" /></>);
export const Wifi = (p: P) => S(p, <><path d="M2 9a15 15 0 0120 0M5 13a10 10 0 0114 0M8.5 16.5a5 5 0 017 0" /><path d="M12 20h.01" /></>);
export const ChevL = (p: P) => S(p, <path d="M15 5l-7 7 7 7" />);
export const ChevR = (p: P) => S(p, <path d="M9 5l7 7-7 7" />);
export const Check = (p: P) => S(p, <path d="M5 12l5 5 9-10" />);
export const Menu = (p: P) => S(p, <path d="M4 7h16M4 12h16M4 17h16" />);
export const Full = (p: P) => S(p, <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />);
export const Back10 = (p: P) => S(p, <><path d="M4 12a8 8 0 108-8H7" /><path d="M10 1L7 4l3 3" /></>);
export const Fwd10 = (p: P) => S(p, <><path d="M20 12a8 8 0 11-8-8h5" /><path d="M14 1l3 3-3 3" /></>);
export const Link = (p: P) => S(p, <><path d="M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1" /><path d="M14 10a4 4 0 00-5.7 0l-3 3A4 4 0 0011 18.7l1-1" /></>);
export const Users = (p: P) => S(p, <><circle cx="9" cy="8" r="3.5" /><path d="M2.5 20a6.5 6.5 0 0113 0" /><path d="M16 4.5a3.5 3.5 0 010 7M18 14a6.5 6.5 0 013.5 6" /></>);
export const Out = (p: P) => S(p, <><path d="M10 4H5v16h5" /><path d="M16 8l4 4-4 4M20 12H9" /></>);

export const CatIcon = ({ c, ...p }: { c: string } & P) => {
  switch (c) { case 'video': return <Video {...p} />; case 'audio': return <Music {...p} />; case 'image': return <ImageI {...p} />; case 'document': return <Doc {...p} />; case 'archive': return <Archive {...p} />; default: return <FileI {...p} />; }
};

export const HomeI = (p: P) => S(p, <><path d="M4 11l8-7 8 7" /><path d="M6 10v10h12V10" /></>);
export const Gear = (p: P) => S(p, <><circle cx="12" cy="12" r="3" /><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1" /></>);
