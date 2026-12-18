// Playback probe: reads the first 128 KB of a media file (HTTP Range, no transcoding) to learn
// the CONTAINER and the CODECS inside it, then asks the browser what it can actually decode.
// This lets the viewer say "container OK, but HEVC video isn't supported here" instead of "can't play".

export interface CodecInfo { label: string; supported: boolean | null; kind: 'video' | 'audio' }
export interface Probe {
  container: string | null;
  containerSupported: boolean | null; // null = unknown / varies
  codecs: CodecInfo[];
}

const VIDEO_TEST: Record<string, [string, string]> = {
  'H.264 / AVC': ['video/mp4', 'avc1.64001f'],
  'H.265 / HEVC': ['video/mp4', 'hvc1.1.6.L93.B0'],
  VP9: ['video/webm', 'vp09.00.10.08'],
  VP8: ['video/webm', 'vp8'],
  AV1: ['video/mp4', 'av01.0.05M.08'],
  'MPEG-4 Part 2': ['video/mp4', 'mp4v.20.9'],
};
const AUDIO_TEST: Record<string, [string, string]> = {
  AAC: ['audio/mp4', 'mp4a.40.2'],
  MP3: ['audio/mpeg', 'mp3'],
  Opus: ['audio/webm', 'opus'],
  Vorbis: ['audio/webm', 'vorbis'],
  FLAC: ['audio/mp4', 'flac'],
  'AC-3 (Dolby Digital)': ['audio/mp4', 'ac-3'],
  'E-AC-3 (Dolby Digital+)': ['audio/mp4', 'ec-3'],
  'DTS': ['audio/mp4', 'dtsc'],
  'TrueHD': ['audio/mp4', 'mlpa'],
};

// signature -> label (strings found inside Matroska Tracks / MP4 sample descriptions)
const SIGS: [string, string, 'video' | 'audio'][] = [
  ['V_MPEG4/ISO/AVC', 'H.264 / AVC', 'video'], ['avc1', 'H.264 / AVC', 'video'], ['avc3', 'H.264 / AVC', 'video'],
  ['V_MPEGH/ISO/HEVC', 'H.265 / HEVC', 'video'], ['hvc1', 'H.265 / HEVC', 'video'], ['hev1', 'H.265 / HEVC', 'video'],
  ['V_VP9', 'VP9', 'video'], ['vp09', 'VP9', 'video'], ['V_VP8', 'VP8', 'video'],
  ['V_AV1', 'AV1', 'video'], ['av01', 'AV1', 'video'], ['V_MS/VFW/FOURCC', 'MPEG-4 Part 2', 'video'], ['mp4v', 'MPEG-4 Part 2', 'video'],
  ['A_AAC', 'AAC', 'audio'], ['mp4a', 'AAC', 'audio'], ['A_OPUS', 'Opus', 'audio'], ['Opus', 'Opus', 'audio'],
  ['A_VORBIS', 'Vorbis', 'audio'], ['A_FLAC', 'FLAC', 'audio'], ['A_MPEG/L3', 'MP3', 'audio'],
  ['A_AC3', 'AC-3 (Dolby Digital)', 'audio'], ['ac-3', 'AC-3 (Dolby Digital)', 'audio'],
  ['A_EAC3', 'E-AC-3 (Dolby Digital+)', 'audio'], ['ec-3', 'E-AC-3 (Dolby Digital+)', 'audio'],
  ['A_DTS', 'DTS', 'audio'], ['dtsc', 'DTS', 'audio'], ['A_TRUEHD', 'TrueHD', 'audio'],
];

function can(el: HTMLMediaElement, mime: string, codec: string): boolean | null {
  const r = el.canPlayType(`${mime}; codecs="${codec}"`);
  return r === '' ? false : true;
}

function sniff(b: Uint8Array): string | null {
  const s = (a: number, n: number) => String.fromCharCode(...b.slice(a, a + n));
  if (s(4, 4) === 'ftyp') return s(8, 4) === 'qt  ' ? 'QuickTime (MOV)' : 'MP4';
  if (b[0] === 0x1a && b[1] === 0x45 && b[2] === 0xdf && b[3] === 0xa3) return new TextDecoder('latin1').decode(b.slice(0, 64)).includes('webm') ? 'WebM' : 'Matroska (MKV)';
  if (s(0, 4) === 'RIFF' && s(8, 4) === 'AVI ') return 'AVI';
  if (s(0, 4) === 'RIFF' && s(8, 4) === 'WAVE') return 'WAV';
  if (s(0, 4) === 'OggS') return 'Ogg';
  if (s(0, 4) === 'fLaC') return 'FLAC';
  if (s(0, 3) === 'ID3' || (b[0] === 0xff && (b[1] & 0xe0) === 0xe0)) return 'MP3';
  if (s(0, 4) === '.RMF') return 'RealMedia';
  if (s(0, 4) === '0&\xb2u' || (b[0] === 0x30 && b[1] === 0x26 && b[2] === 0xb2)) return 'ASF / WMV';
  if (s(0, 3) === 'FLV') return 'Flash Video';
  if (b[0] === 0x47 && b[188] === 0x47) return 'MPEG-TS';
  return null;
}

function containerSupport(name: string | null, ext: string, el: HTMLMediaElement): boolean | null {
  switch (name) {
    case 'MP4': return !!el.canPlayType('video/mp4') || !!el.canPlayType('audio/mp4');
    case 'WebM': return !!el.canPlayType('video/webm') || !!el.canPlayType('audio/webm');
    case 'Ogg': return !!el.canPlayType('video/ogg') || !!el.canPlayType('audio/ogg');
    case 'MP3': return !!el.canPlayType('audio/mpeg');
    case 'WAV': return !!el.canPlayType('audio/wav');
    case 'FLAC': return !!el.canPlayType('audio/flac');
    case 'QuickTime (MOV)': return !!el.canPlayType('video/quicktime') || !!el.canPlayType('video/mp4'); // Chrome plays H.264 MOV
    case 'Matroska (MKV)': return el.canPlayType('video/x-matroska') ? true : null; // Chromium/Firefox demux it without advertising it
    case 'AVI': case 'ASF / WMV': case 'Flash Video': case 'RealMedia': case 'MPEG-TS': return false;
    default: return ext ? null : null;
  }
}

export async function probe(url: string, ext: string, isVideo: boolean): Promise<Probe | null> {
  try {
    const r = await fetch(url, { headers: { Range: 'bytes=0-131071' }, credentials: 'same-origin' });
    if (!r.ok && r.status !== 206) return null;
    const buf = new Uint8Array(await r.arrayBuffer());
    const el = document.createElement(isVideo ? 'video' : 'audio');
    const name = sniff(buf);
    const text = new TextDecoder('latin1').decode(buf);
    const found = new Map<string, CodecInfo>();
    for (const [sig, label, kind] of SIGS) {
      if (text.includes(sig) && !found.has(label)) {
        const t = (kind === 'video' ? VIDEO_TEST : AUDIO_TEST)[label];
        found.set(label, { label, kind, supported: t ? can(el, t[0], t[1]) : null });
      }
    }
    return { container: name, containerSupported: containerSupport(name, ext, el), codecs: [...found.values()] };
  } catch {
    return null;
  }
}

export function explain(p: Probe | null, ext: string): string {
  const unsupported = p?.codecs.filter((c) => c.supported === false) ?? [];
  if (p?.container && p.containerSupported === false)
    return `This browser can't open the ${p.container} container (.${ext}). It is the container, not the codec, that is the problem. Download the file to play it in a desktop player such as VLC.`;
  if (unsupported.length)
    return `The ${p?.container ?? ext.toUpperCase()} container is fine, but this browser can't decode ${unsupported.map((c) => c.label + ' ' + c.kind).join(' and ')}. ` +
      'A different browser or device may play it; otherwise download it and use a player such as VLC.';
  if (p?.container)
    return `The ${p.container} container was recognised but the browser still refused to play it. A codec inside may be unsupported (e.g. HEVC, Dolby/DTS audio) or the file may be damaged. You can download it instead.`;
  return `This browser could not play .${ext}. The container or a codec inside is not supported here. You can download the file instead.`;
}
