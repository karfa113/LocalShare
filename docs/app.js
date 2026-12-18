/* LocalShare product site – no framework, no build step. */
// ★ EDIT THESE TWO LINES after you create your GitHub repo ★
var REPO = 'YOUR-USERNAME/localshare';       // e.g. 'jane/localshare'
var DOCS = 'https://github.com/' + REPO + '/tree/main/docs';
(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---------- links ---------- */
  var rel = 'https://github.com/' + REPO + '/releases/latest';
  $$('[data-asset]').forEach(function (a) { a.href = rel + '/download/' + a.getAttribute('data-asset'); });
  ['#relLink'].forEach(function (s) { var e = $(s); if (e) e.href = rel; });
  var gh = $('#gh'); if (gh) gh.href = 'https://github.com/' + REPO;
  var dc = $('#docs'); if (dc) dc.href = DOCS;
  var base = 'https://github.com/' + REPO;
  [['#f-rel', rel], ['#f-src', base], ['#f-docs', DOCS], ['#f-ts', DOCS + '/TROUBLESHOOTING.md'], ['#f-iss', base + '/issues/new']].forEach(function (p) { var e = $(p[0]); if (e) e.href = p[1]; });

  /* ---------- toast ---------- */
  function toast(t) { var h = $('#toasts'); var d = document.createElement('div'); d.className = 'toast'; d.textContent = t; h.appendChild(d); setTimeout(function () { d.remove(); }, 2600); }
  if (REPO.indexOf('YOUR-USERNAME') === 0) {
    $$('[data-asset], #relLink, #f-rel').forEach(function (a) { a.addEventListener('click', function (e) { e.preventDefault(); toast('Set REPO in app.js to your GitHub repo first'); }); });
  }

  /* ---------- OS detection ---------- */
  var ua = navigator.userAgent || '', plat = (navigator.platform || '');
  var os = /Android/i.test(ua) ? 'android' : /iPhone|iPad|iPod/i.test(ua) ? 'ios' : /Win/i.test(plat) ? 'windows' : /Mac/i.test(plat) ? 'mac' : /Linux|X11/i.test(plat + ua) ? 'linux' : '';
  var names = { windows: 'Windows', mac: 'macOS', linux: 'Linux', android: 'Android' };
  if (names[os]) {
    var c = $('[data-os="' + os + '"]'); if (c) { c.classList.add('me'); var b = document.createElement('span'); b.className = 'badge ok'; b.textContent = 'Your device'; c.insertBefore(b, c.children[1]); }
    var n = $('#osnote'); if (n) n.textContent = 'Detected: ' + names[os] + ' · hosts: Windows, Linux, Android (beta), macOS (from source)';
  } else if (os === 'ios') { var n2 = $('#osnote'); if (n2) n2.textContent = 'On iPhone? Open the host\u2019s link in Safari to watch. Host apps: Windows, Linux, Android (beta), macOS (from source)'; }

  /* ---------- menu ---------- */
  var burger = $('#burger'), menu = $('#menu');
  function closeMenu() { menu.classList.remove('open'); burger.setAttribute('aria-expanded', 'false'); }
  burger.addEventListener('click', function (e) { e.stopPropagation(); var o = menu.classList.toggle('open'); burger.setAttribute('aria-expanded', o); });
  document.addEventListener('click', function (e) { if (menu.classList.contains('open') && !menu.contains(e.target)) closeMenu(); });
  window.addEventListener('resize', function () { if (window.innerWidth > 860) closeMenu(); });
  $$('a', menu).forEach(function (a) { a.addEventListener('click', closeMenu); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') { closeMenu(); closeViewer(); } });

  /* ---------- active nav link ---------- */
  var links = $$('.nav-links a'), secs = links.map(function (a) { return $(a.getAttribute('href')); });
  if ('IntersectionObserver' in window) {
    var io = new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting) { links.forEach(function (a) { a.classList.toggle('on', a.getAttribute('href') === '#' + e.target.id); }); } }); }, { rootMargin: '-40% 0px -55% 0px' });
    secs.forEach(function (s) { if (s) io.observe(s); });
    var rv = new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('in'); rv.unobserve(e.target); } }); }, { threshold: .08 });
    $$('.reveal').forEach(function (e) { rv.observe(e); });
  } else { $$('.reveal').forEach(function (e) { e.classList.add('in'); }); }

  /* ---------- how-to tabs ---------- */
  var tabs = $$('[role=tab]');
  tabs.forEach(function (t) {
    t.addEventListener('click', function () { select(t); });
    t.addEventListener('keydown', function (e) { var i = tabs.indexOf(t); if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { var n = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length]; select(n); n.focus(); } });
  });
  function select(t) { tabs.forEach(function (x) { var on = x === t; x.setAttribute('aria-selected', on); x.tabIndex = on ? 0 : -1; $('#' + x.getAttribute('aria-controls')).hidden = !on; }); }
  select(tabs[0]);

  /* ---------- FAQ: one open at a time ---------- */
  var fq = $$('#faqlist details');
  var EASE = 'cubic-bezier(.2,.8,.2,1)', DUR = 320;
  function slide(d, opening) {
    var ans = $('.ans', d), anim = d._anim; if (anim) anim.cancel();
    d.classList.toggle('is-open', opening);
    if (opening) d.open = true;
    if (reduce || !ans.animate) { if (!opening) d.open = false; return; }
    var full = ans.scrollHeight, from = opening ? 0 : ans.offsetHeight, to = opening ? full : 0;
    anim = d._anim = ans.animate([{ height: from + 'px', opacity: opening ? 0 : 1 }, { height: to + 'px', opacity: opening ? 1 : 0 }], { duration: DUR, easing: EASE });
    anim.onfinish = function () { d._anim = null; if (!opening) d.open = false; };
    anim.oncancel = function () { d._anim = null; };
  }
  fq.forEach(function (d) {
    if (d.open) d.classList.add('is-open');
    $('summary', d).addEventListener('click', function (e) {
      e.preventDefault();
      var opening = !d.classList.contains('is-open');
      if (opening) fq.forEach(function (o) { if (o !== d && o.classList.contains('is-open')) slide(o, false); });
      slide(d, opening);
    });
  });

  /* ---------- demo data (pretend files) ---------- */
  var FILES = [
    { id: 1, name: 'Beach Trip.mp4', type: 'video', ext: 'MP4', size: '842 MB', dur: 252, tint: '#ea5328', art: 'linear-gradient(135deg,#ea5328,#fad524,#ea5328)', chk: [['Container MP4', 1], ['H.264', 1], ['AAC', 1]] },
    { id: 2, name: 'Movie Night.mkv', type: 'video', ext: 'MKV', size: '4.1 GB', dur: 5400, tint: '#ea5328', art: 'linear-gradient(135deg,#17382a,#ea5328,#17382a)', chk: [['Container MKV', 0], ['H.264', 1], ['AAC', 1]], warn: 'Chrome and Safari cannot play MKV. The viewer tells you so instead of failing silently.' },
    { id: 3, name: 'Road Trip Mix.mp3', type: 'audio', ext: 'MP3', size: '9.4 MB', dur: 225, tint: '#fad524', art: 'repeating-radial-gradient(circle at 50% 50%,#fad524 0 14px,#0f2a1e 15px 17px)', chk: [['Container MP3', 1], ['MP3 audio', 1]] },
    { id: 4, name: 'Holiday.jpg', type: 'image', ext: 'JPG', size: '3.2 MB', tint: '#b6f522', art: 'linear-gradient(160deg,#b6f522,#fad524 60%,#ea5328)' },
    { id: 5, name: 'Invoice.pdf', type: 'doc', ext: 'PDF', size: '212 KB', tint: '#f5ecd7', art: 'linear-gradient(#f5ecd7,#f5ecd7)' },
    { id: 6, name: 'Notes.txt', type: 'doc', ext: 'TXT', size: '4 KB', tint: '#f5ecd7', art: 'linear-gradient(#f5ecd7,#f5ecd7)' }
  ];
  var cards = $('#dcards'), q = $('#dq'), curType = 'all';
  function renderCards() {
    var term = (q.value || '').toLowerCase().trim();
    var list = FILES.filter(function (f) { return (curType === 'all' || f.type === curType) && f.name.toLowerCase().indexOf(term) > -1; });
    cards.innerHTML = '';
    if (!list.length) { cards.innerHTML = '<div class="demo-empty">No sample files match.</div>'; return; }
    list.forEach(function (f) {
      var b = document.createElement('button'); b.className = 'card'; b.type = 'button';
      b.innerHTML = '<div class="th" style="background:' + f.tint + '">' + f.ext + (f.warn ? '<span class="flag">Check codec</span>' : '') + '</div><div class="mt"><span class="nm"></span><span class="sb">' + f.size + '</span></div>';
      $('.nm', b).textContent = f.name; b.addEventListener('click', function () { openViewer(f, b); }); cards.appendChild(b);
    });
  }
  q.addEventListener('input', renderCards);
  $$('#dchips .chip').forEach(function (c) { c.addEventListener('click', function () { curType = c.getAttribute('data-t'); $$('#dchips .chip').forEach(function (x) { x.setAttribute('aria-selected', x === c); x.setAttribute('aria-pressed', x === c); }); renderCards(); }); });
  renderCards();

  /* ---------- demo viewer ---------- */
  var ov = $('#ov'), scr = $('#scr'), seek = $('#seek'), tm = $('#tm'), pp = $('#pp'), spd = $('#spd'), vctl = $('#vctl'), cur = null, pos = 0, rate = 1, timer = null, lastFocus = null;
  var rates = [1, 1.5, 2];
  function fmt(s) { s = Math.max(0, Math.floor(s)); var h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return (h ? h + ':' + (m < 10 ? '0' : '') : '') + m + ':' + (x < 10 ? '0' : '') + x; }
  function paint() { var p = cur && cur.dur ? pos / cur.dur * 1000 : 0; seek.value = p; seek.style.setProperty('--p', (p / 10) + '%'); tm.textContent = cur && cur.dur ? fmt(pos) + ' / ' + fmt(cur.dur) : ''; }
  function setPlaying(on) {
    scr.classList.toggle('playing', on); pp.textContent = on ? 'Pause' : 'Play'; clearInterval(timer);
    if (on) timer = setInterval(function () { pos += .25 * rate * (cur.dur > 600 ? 12 : 1); if (pos >= cur.dur) { pos = cur.dur; setPlaying(false); } paint(); }, 250);
  }
  function openViewer(f, from) {
    cur = f; pos = 0; rate = 1; spd.textContent = '1×'; lastFocus = from; $('#vt').textContent = f.name; $('#art').style.setProperty('--art', f.art); $('#big').textContent = f.ext;
    var media = !!f.dur; vctl.style.display = media ? '' : 'none'; $('#pbtn').style.display = media ? '' : 'none'; scr.classList.remove('playing');
    $('#art').style.animationPlayState = ''; paint();
    var chk = $('#chk'); chk.innerHTML = '';
    if (f.chk) { var b = document.createElement('b'); b.textContent = 'Browser check:'; chk.appendChild(b); f.chk.forEach(function (c) { var s = document.createElement('span'); s.className = 'badge ' + (c[1] ? 'ok' : ''); s.style.cssText = c[1] ? '' : 'background:var(--orange);color:var(--cream)'; s.textContent = c[0] + (c[1] ? ' ✓' : ' ✕'); chk.appendChild(s); }); if (f.warn) { var w = document.createElement('span'); w.className = 'muted'; w.textContent = f.warn; chk.appendChild(w); } }
    else { chk.innerHTML = '<span class="muted">Images, PDFs and text open right in the browser. Other files can be downloaded.</span>'; }
    ov.hidden = false; document.body.style.overflow = 'hidden'; $('#vx').focus();
  }
  function closeViewer() { if (ov.hidden) return; setPlaying(false); ov.hidden = true; document.body.style.overflow = ''; if (lastFocus) lastFocus.focus(); }
  $('#vx').addEventListener('click', closeViewer); ov.addEventListener('click', function (e) { if (e.target === ov) closeViewer(); });
  function toggle() { if (!cur || !cur.dur) return; if (cur.warn && !scr.classList.contains('playing')) { toast('Real app: "This browser can\u2019t play MKV"'); return; } setPlaying(!scr.classList.contains('playing')); }
  pp.addEventListener('click', toggle); $('#pbtn').addEventListener('click', toggle);
  seek.addEventListener('input', function () { pos = seek.value / 1000 * cur.dur; paint(); });
  spd.addEventListener('click', function () { rate = rates[(rates.indexOf(rate) + 1) % rates.length]; spd.textContent = rate + '×'; });

  /* ---------- sharing switch, QR, devices ---------- */
  var tog = $('#tog'), qb = $('#qrbox'), devs = $('#devs'), sw = $('#sw-l');
  var DEVICES = [['Living-room TV', 'Watching Beach Trip.mp4'], ['Sam\u2019s iPhone', 'Browsing library'], ['Mum\u2019s laptop', 'Playing Road Trip Mix.mp3']];
  function drawQR() {
    var c = $('#qr'), x = c.getContext('2d'), n = 29, s = 7; c.width = c.height = n * s; x.fillStyle = '#f5ecd7'; x.fillRect(0, 0, c.width, c.height); x.fillStyle = '#0f2a1e';
    var seed = 20241218; function r() { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; }
    function finder(ox, oy) { for (var i = 0; i < 7; i++) for (var j = 0; j < 7; j++) { var e = i === 0 || j === 0 || i === 6 || j === 6, m = i > 1 && i < 5 && j > 1 && j < 5; if (e || m) x.fillRect((ox + i) * s, (oy + j) * s, s, s); } }
    for (var i = 0; i < n; i++) for (var j = 0; j < n; j++) { var inF = (i < 8 && j < 8) || (i > n - 9 && j < 8) || (i < 8 && j > n - 9); if (!inF && r() > .52) x.fillRect(i * s, j * s, s, s); }
    finder(0, 0); finder(n - 7, 0); finder(0, n - 7);
  }
  drawQR();
  var dtimers = [];
  function setSharing(on) {
    tog.setAttribute('aria-checked', on); qb.classList.toggle('off', !on); dtimers.forEach(clearTimeout); dtimers = []; devs.innerHTML = '';
    sw.innerHTML = on ? '<span class="live-dot"></span>Sharing is on' : 'Sharing is off'; $('#qrurl').textContent = on ? '192.168.1.23:8000' : 'Start sharing to get a link';
    $('#demoUrl').textContent = on ? 'http://192.168.1.23:8000' : 'Sharing is off · only this device can see it';
    if (!on) { devs.innerHTML = '<li><span class="muted">Nobody connected. Stopping disconnects everyone.</span></li>'; return; }
    DEVICES.forEach(function (d, i) { dtimers.push(setTimeout(function () { var li = document.createElement('li'); li.innerHTML = '<span><b></b><small></small></span><span class="badge ok">Online</span>'; $('b', li).textContent = d[0]; $('small', li).textContent = d[1]; devs.appendChild(li); }, reduce ? 0 : 500 + i * 900)); });
  }
  tog.addEventListener('click', function () { var on = tog.getAttribute('aria-checked') !== 'true'; setSharing(on); toast(on ? 'Sharing started' : 'Sharing stopped. All guests disconnected'); });
  setSharing(true);

  /* ---------- footer ---------- */
  var yr = $('#yr'); if (yr) yr.textContent = new Date().getFullYear();
  $('#totop').addEventListener('click', function () { window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' }); });
  var cb = $('#copycmd'), cl = $('#cmdlab'), ctimer;
  function copied(ok) { cl.textContent = ok ? 'Copied!' : 'Press Ctrl+C'; cb.classList.toggle('done', ok); clearTimeout(ctimer); ctimer = setTimeout(function () { cl.textContent = 'Copy'; cb.classList.remove('done'); }, 1800); }
  cb.addEventListener('click', function () {
    var t = './run.sh --start-sharing';
    if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(t).then(function () { copied(true); }, function () { fallback(t); }); } else { fallback(t); }
  });
  function fallback(t) { var a = document.createElement('textarea'); a.value = t; a.style.cssText = 'position:fixed;opacity:0'; document.body.appendChild(a); a.select(); var ok = false; try { ok = document.execCommand('copy'); } catch (e) {} a.remove(); copied(ok); }

  var panel = $('.fpanel'), word = $('#fword'), pupils = $$('.pupil'), mascot = $('#fmascot');
  word.innerHTML = ''; 'LOCALSHARE'.split('').forEach(function (ch) { var s = document.createElement('span'); s.textContent = ch; word.appendChild(s); });
  var letters = $$('span', word), COLORS = ['#ea5328', '#fad524', '#b6f522'];
  letters.forEach(function (s, i) { s.addEventListener('pointerenter', function () { if (reduce) return; s.style.transform = 'translateY(-.09em) rotate(' + (i % 2 ? 4 : -4) + 'deg)'; s.style.color = COLORS[i % 3]; }); s.addEventListener('pointerleave', function () { s.style.transform = ''; s.style.color = ''; }); });
  var raf = 0, px = 0, py = 0;
  function frame() {
    raf = 0; var pr = panel.getBoundingClientRect();
    panel.style.setProperty('--mx', (px - pr.left) + 'px'); panel.style.setProperty('--my', (py - pr.top) + 'px');
    if (reduce) return;
    var mr = mascot.getBoundingClientRect(), cx = mr.left + mr.width * .38, cy = mr.top + mr.height * .53, ang = Math.atan2(py - cy, px - cx), dist = Math.min(1, Math.hypot(px - cx, py - cy) / 160);
    pupils.forEach(function (p) { p.style.transform = 'translate(' + (Math.cos(ang) * 2.6 * dist).toFixed(2) + 'px,' + (Math.sin(ang) * 2.6 * dist).toFixed(2) + 'px)'; });
  }
  panel.addEventListener('pointermove', function (e) { px = e.clientX; py = e.clientY; if (!raf) raf = requestAnimationFrame(frame); });
  panel.addEventListener('pointerleave', function () { pupils.forEach(function (p) { p.style.transform = ''; }); });
})();
