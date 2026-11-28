/* Research hub chapter kit: the parts of the Overview ("The 467") design language that other pages reuse.
   Loaded after scope-bar.js and before shell.js; exposed as window.HUB_CH (and module.exports under Node, for
   unit tests). The pure helpers have no DOM access; the DOM part (mount, trackTopbar, reducedMotion) touches
   the document only when called.

   Pure helpers
     pad2(n)                      '07'
     shortTitle(t, max)           the first clause of a title, clipped at a word boundary (as the Overview did)
     num(n)                       thousands-grouped integer text ('2,307'); '' for a non-number
     ratio(n, of)                 n / of, or null when `of` is not a positive number
     pctText(n, of)               whole-percent text ('98%', '<1%' for a non-zero share under one half percent,
                                  '' when `of` is not positive); computed, never typed
     xofy(n, of, noun)            'n of N noun (p%)'; without `of` just 'n noun'
     niceScale(max, target)       {max, step, ticks}: a round axis from zero covering `max`
     clampPct(v, max)             0..100 width of v on a 0..max axis
     esc(s)                       HTML-escaped text
     tone(t)                      'var(--t)' for a token name made of [a-z0-9-], else 'var(--mut)'
   Plots (return HTML or SVG strings; every colour is a CSS variable, so a theme change needs no redraw)
     hbars(rows, opts)            horizontal bars from zero with gridlines, an axis and 'n of N' labels
     columns(opts)                (stacked) columns over categories, y axis and gridlines
     line(opts)                   one line with area, axes, an optional reference diagonal and annotations
     legend(items)                swatch list
   Chapters
     chapter(spec)                numbered chapter: kicker, title, computed lead sentence, n label, body
     nav(items)                   chapter jump buttons (buttons, not anchors: the hub uses the URL hash for state)
     mount(root, opts)            scroll reveal (IntersectionObserver, no scroll-jacking), active chapter, tooltips,
                                  responsive redraw of `[data-draw]` plots; returns {destroy}.
   Motion: with prefers-reduced-motion, or without IntersectionObserver, nothing is hidden or animated. Hidden
   states only fade or move content (never display:none or visibility:hidden), a focus inside a chapter reveals
   it, and printing shows everything. */
(function(root){
const MARKS_MAX = 400;

const pad2 = n => String(n).padStart(2, '0');
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const isNum = v => typeof v === 'number' && isFinite(v);
const num = n => isNum(n) ? Math.round(n).toLocaleString('en-GB') : '';
const ratio = (n, of) => (isNum(n) && isNum(of) && of > 0) ? n / of : null;
function pctText(n, of){
  const r = ratio(n, of);
  if (r == null) return '';
  const p = Math.round(100 * r);
  return (p === 0 && n > 0) ? '<1%' : p + '%';
}
function xofy(n, of, noun){
  const tail = noun ? ' ' + noun : '';
  if (!isNum(of) || of <= 0) return num(n) + tail;
  return num(n) + ' of ' + num(of) + tail + ' (' + pctText(n, of) + ')';
}
function shortTitle(t, max = 30){
  let s = String(t || '').split(/[:–—]/)[0].replace(/^(The |A |An )/i, '').trim();
  if (s.length > max) {
    s = s.slice(0, max);
    const sp = s.lastIndexOf(' ');
    if (sp > 10) s = s.slice(0, sp);
    s += '…';
  }
  return s;
}
function niceScale(max, target = 5){
  if (!isNum(max) || max <= 0) return {max: 1, step: 1, ticks: [0, 1]};
  const raw = max / Math.max(1, target);
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  const m = raw / p;
  const step = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
  const top = Math.round(Math.ceil(max / step - 1e-9) * step * 1e9) / 1e9;
  const ticks = [];
  for (let i = 0; i * step <= top + step / 2; i++) ticks.push(Math.round(i * step * 1e9) / 1e9);
  return {max: top, step, ticks};
}
const clampPct = (v, max) => (isNum(v) && isNum(max) && max > 0) ? Math.max(0, Math.min(100, 100 * v / max)) : 0;
const tone = t => 'var(--' + (/^[a-z0-9-]+$/.test(String(t || '')) ? t : 'mut') + ')';
const fitWidth = w => Math.max(280, Math.min(960, Math.round(isNum(w) && w > 0 ? w : 640)));

/* ---------- horizontal bars (HTML grid: crisp text, responsive without a redraw) ---------- */
/* rows: [{key, label, value, of, tone, href, note, tip, state}]
   `of` draws a track from zero to it and prints 'n of N (p%)'. `state` ('na') prints `note` and no bar.
   opts: {max, unit, label, ticks}. The axis runs from zero to max (default: the largest `of` or value). */
function hbars(rows, opts = {}){
  rows = (rows || []).filter(r => r);
  const maxIn = isNum(opts.max) ? opts.max : Math.max(0, ...rows.map(r => Math.max(isNum(r.of) ? r.of : 0, isNum(r.value) ? r.value : 0)));
  const sc = niceScale(maxIn, opts.ticks || 5);
  const grid = sc.ticks.map(v => `<i style="left:${clampPct(v, sc.max)}%"></i>`).join('');
  const axis = sc.ticks.map(v => `<span style="left:${clampPct(v, sc.max)}%">${esc(num(v))}</span>`).join('');
  const body = rows.map((r, i) => {
    const lab = r.href ? `<a href="${esc(r.href)}">${esc(r.label)}</a>` : esc(r.label);
    const na = r.state === 'na' || !isNum(r.value);
    const txt = na ? (r.note || 'not applicable') : xofy(r.value, r.of, opts.unit || '');
    const aria = esc(r.label + ': ' + txt);
    const track = na ? '' : (isNum(r.of) && r.of > 0 ? `<span class="ch-hb-of" style="width:${clampPct(r.of, sc.max)}%"></span>` : '')
      + `<span class="ch-mark ch-grow ch-hb-bar" style="width:${clampPct(r.value, sc.max)}%;--c:${tone(r.tone || 'acc')}" tabindex="0" role="img" aria-label="${aria}" data-tip="${esc(r.tip || aria)}"></span>`;
    const val = na ? `<span class="ch-hb-note">${esc(txt)}</span>`
      : `<b>${esc(num(r.value))}</b>${isNum(r.of) && r.of > 0 ? `<span> of ${esc(num(r.of))} · ${esc(pctText(r.value, r.of))}</span>` : ''}${r.note ? `<span class="ch-hb-note">${esc(r.note)}</span>` : ''}`;
    return `<div class="ch-hb-row" style="--i:${i};--r:${i + 1}"><div class="ch-hb-lab">${lab}</div><div class="ch-hb-track">${track}</div><div class="ch-hb-val">${val}</div></div>`;
  }).join('');
  return `<figure class="ch-plot ch-hbars" data-reveal role="group" aria-label="${esc(opts.label || 'Bars')}">`
    + `<div class="ch-hb-body"><div class="ch-hb-grid" style="grid-row:1 / span ${Math.max(1, rows.length)}" aria-hidden="true">${grid}</div>${body}<div class="ch-hb-axis" style="grid-row:${rows.length + 1}" aria-hidden="true">${axis}</div></div></figure>`;
}

/* ---------- SVG plots ---------- */
const M = {l: 46, r: 10, t: 12, b: 26};
function yAxis(sc, W, H, unit){
  const iw = W - M.l - M.r, ih = H - M.t - M.b;
  const y = v => M.t + ih - ih * clampPct(v, sc.max) / 100;
  return sc.ticks.map(v => `<line class="ch-gl" x1="${M.l}" x2="${W - M.r}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}"></line>`
    + `<text class="ch-ax" x="${M.l - 6}" y="${(y(v) + 4).toFixed(1)}" text-anchor="end">${esc(num(v))}</text>`).join('')
    + (unit ? `<text class="ch-ax" x="${M.l}" y="9">${esc(unit)}</text>` : '');
}

/* opts: {cats:[{label, long}], series:[{key,label,tone,values[]}], width, height, unit, label}
   Stacked in series order. A category's tooltip lists each series value and the total. */
function columns(opts){
  const cats = opts.cats || [], series = opts.series || [];
  const W = fitWidth(opts.width), H = opts.height || 260;
  const iw = W - M.l - M.r, ih = H - M.t - M.b;
  const totals = cats.map((_, i) => series.reduce((a, s) => a + (isNum(s.values[i]) ? s.values[i] : 0), 0));
  const sc = niceScale(Math.max(0, ...totals), 4);
  const band = cats.length ? iw / cats.length : iw, bw = Math.max(2, band * 0.68);
  const every = Math.max(1, Math.ceil(cats.length / Math.max(2, Math.floor(iw / 64))));
  let marks = '', xl = '';
  cats.forEach((c, i) => {
    const x = M.l + band * i + (band - bw) / 2;
    let acc = 0;
    const tipParts = series.filter(s => isNum(s.values[i]) && s.values[i] > 0).map(s => s.label + ' ' + num(s.values[i]));
    const tip = (c.long || c.label) + ': ' + num(totals[i]) + (tipParts.length > 1 ? ' (' + tipParts.join(', ') + ')' : '');
    series.forEach(s => {
      const v = isNum(s.values[i]) ? s.values[i] : 0;
      if (v <= 0) return;
      const h = ih * v / sc.max, y = M.t + ih - ih * (acc + v) / sc.max;
      acc += v;
      marks += `<rect class="ch-mark ch-growy" style="--i:${i};--c:${tone(s.tone)}" x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" tabindex="0" role="img" aria-label="${esc(tip)}" data-tip="${esc(tip)}"></rect>`;
    });
    if (i % every === 0) xl += `<text class="ch-ax" x="${(x + bw / 2).toFixed(1)}" y="${H - 8}" text-anchor="middle">${esc(c.label)}</text>`;
  });
  return `<svg class="ch-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="group" aria-label="${esc(opts.label || 'Columns')}">`
    + yAxis(sc, W, H, opts.unit) + `<line class="ch-base" x1="${M.l}" x2="${W - M.r}" y1="${M.t + ih}" y2="${M.t + ih}"></line>` + marks + xl + '</svg>';
}

/* opts: {points:[y...] (index = x), xMax, yMax, width, height, unit, xUnit, label, ref:{y1} (diagonal from the
   origin to (xMax, y1)), notes:[{x, label}] (annotation labels at the line's value at x)}. */
function line(opts){
  const pts = opts.points || [];
  const W = fitWidth(opts.width), H = opts.height || 260;
  const iw = W - M.l - M.r, ih = H - M.t - M.b;
  const xMax = Math.max(1, opts.xMax || pts.length - 1);
  const ys = Math.max(0, opts.yMax || 0, ...pts.filter(isNum));
  const sc = niceScale(ys, 4), sx = niceScale(xMax, 5);
  const X = v => M.l + iw * Math.min(1, v / sx.max), Y = v => M.t + ih - ih * clampPct(v, sc.max) / 100;
  const step = Math.max(1, Math.ceil(pts.length / MARKS_MAX));
  const idx = [];
  for (let i = 0; i < pts.length; i += step) idx.push(i);
  if (pts.length && idx[idx.length - 1] !== pts.length - 1) idx.push(pts.length - 1);
  const d = idx.map((i, k) => (k ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(pts[i]).toFixed(1)).join('');
  const area = idx.length ? d + 'L' + X(idx[idx.length - 1]).toFixed(1) + ' ' + Y(0).toFixed(1) + 'L' + X(0).toFixed(1) + ' ' + Y(0).toFixed(1) + 'Z' : '';
  const xt = sx.ticks.map(v => `<text class="ch-ax" x="${X(v).toFixed(1)}" y="${H - 8}" text-anchor="middle">${esc(num(v))}</text>`).join('');
  const ref = opts.ref && isNum(opts.ref.y1) ? `<line class="ch-ref" x1="${X(0).toFixed(1)}" y1="${Y(0).toFixed(1)}" x2="${X(xMax).toFixed(1)}" y2="${Y(opts.ref.y1).toFixed(1)}"></line>` : '';
  const notes = (opts.notes || []).filter(n => n && isNum(n.x) && isNum(pts[Math.min(pts.length - 1, Math.round(n.x))])).map((n, k) => {
    const i = Math.min(pts.length - 1, Math.round(n.x));
    return `<g class="ch-note ch-fade" style="--i:${k + 2}"><circle class="ch-mark" cx="${X(i).toFixed(1)}" cy="${Y(pts[i]).toFixed(1)}" r="4" tabindex="0" role="img" aria-label="${esc(n.label)}" data-tip="${esc(n.label)}"></circle></g>`;
  }).join('');
  return `<svg class="ch-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="group" aria-label="${esc(opts.label || 'Line')}">`
    + yAxis(sc, W, H, opts.unit) + `<line class="ch-base" x1="${M.l}" x2="${W - M.r}" y1="${M.t + ih}" y2="${M.t + ih}"></line>` + xt
    + (opts.xUnit ? `<text class="ch-ax" x="${W - M.r}" y="${H - 20}" text-anchor="end">${esc(opts.xUnit)}</text>` : '')
    + ref + (area ? `<path class="ch-area ch-fade" d="${area}"></path>` : '')
    + (idx.length ? `<path class="ch-ln ch-draw" pathLength="1" d="${d}"></path>` : '') + notes + '</svg>';
}

function legend(items){
  return `<ul class="ch-legend">${(items || []).map(it => `<li><i style="background:${tone(it.tone)}"></i>${esc(it.label)}${it.n == null ? '' : ' <b>' + esc(num(it.n)) + '</b>'}</li>`).join('')}</ul>`;
}

/* A plot slot redrawn at the width it has: `draw` names a function in mount()'s opts.draw. */
const slot = (key, label) => `<figure class="ch-plot ch-resp" data-reveal data-draw="${esc(key)}" role="group" aria-label="${esc(label || key)}"></figure>`;

/* ---------- chapters ---------- */
/* spec: {id, n, kicker, title, lead, count, info (trusted HTML), link:{href,text}, body (trusted HTML)}
   `lead` and `count` are text built by the page from payload numbers (escaped here). */
function chapter(s){
  const id = 'ch-' + String(s.id).replace(/[^a-z0-9-]/gi, '');
  const link = s.link && s.link.href ? `<a class="ch-link" href="${esc(s.link.href)}">${esc(s.link.text)}</a>` : '';
  return `<section class="ch" id="${id}" data-ch="${esc(s.id)}" tabindex="-1" aria-labelledby="${id}-t">`
    + `<div class="ch-side" data-reveal><div class="ch-kick">${pad2(s.n)} · ${esc(s.kicker)}</div>`
    + `<h2 class="ch-title" id="${id}-t">${esc(s.title)}</h2><p class="ch-lead">${esc(s.lead)}</p>`
    + `<div class="ch-meta">${s.count ? `<span class="ch-n">${esc(s.count)}</span>` : ''}${s.info || ''}${link}</div></div>`
    + `<div class="ch-body">${s.body || ''}</div></section>`;
}
/* items: [{id, n, label}] */
function nav(items){
  return `<nav class="ch-nav" aria-label="Chapters"><ol>${(items || []).map(it => `<li><button type="button" class="ch-pill" data-go="ch-${esc(String(it.id).replace(/[^a-z0-9-]/gi, ''))}"><span>${pad2(it.n)}</span> ${esc(it.label)}</button></li>`).join('')}</ol></nav>`;
}

/* ---------- DOM ---------- */
const reducedMotion = () => !!(root.matchMedia && root.matchMedia('(prefers-reduced-motion: reduce)').matches);

/* Mirrors the sticky top bar's height into a custom property (default --ch-top). Returns a stop function. */
function trackTopbar(varName){
  const name = varName || '--ch-top', doc = root.document;
  const tb = doc.querySelector('.topbar');
  const set = () => doc.documentElement.style.setProperty(name, (tb ? tb.offsetHeight : 62) + 'px');
  set();
  let ro = null;
  if (tb && root.ResizeObserver) { ro = new root.ResizeObserver(set); ro.observe(tb); }
  return () => { if (ro) ro.disconnect(); };
}

/* opts: {tip: (text, ev) => void  (the shell's H.tip; '' hides), draw: {key: width => svgString}}.
   Returns {destroy, reveal}. Safe to call again after the root's content was replaced (destroy first). */
function mount(rootEl, opts = {}){
  const doc = root.document, undo = [];
  const on = (t, ev, fn, o) => { t.addEventListener(ev, fn, o); undo.push(() => t.removeEventListener(ev, fn, o)); };
  const reveal = el => el.classList.add('ch-in');
  const targets = () => [...rootEl.querySelectorAll('[data-reveal]')];
  const mq = root.matchMedia ? root.matchMedia('(prefers-reduced-motion: reduce)') : null;
  let io = null;
  const stopIo = () => { if (io) io.disconnect(); io = null; };
  function arm(){
    stopIo();
    if (reducedMotion() || !root.IntersectionObserver) {
      rootEl.classList.remove('ch-js');
      targets().forEach(reveal);
      return;
    }
    rootEl.classList.add('ch-js');
    io = new root.IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { reveal(e.target); io.unobserve(e.target); } }), {threshold: 0.12, rootMargin: '0px 0px -6% 0px'});
    targets().forEach(t => { if (!t.classList.contains('ch-in')) io.observe(t); });
  }
  arm();
  if (mq && mq.addEventListener) { mq.addEventListener('change', arm); undo.push(() => mq.removeEventListener('change', arm)); }
  undo.push(stopIo);
  /* keyboard focus never lands on a faded chapter */
  on(rootEl, 'focusin', e => { const c = e.target.closest && e.target.closest('.ch'); if (c) c.querySelectorAll('[data-reveal]').forEach(reveal); });

  /* tooltips */
  const tipFn = opts.tip;
  if (tipFn) {
    const text = e => { const t = e.target.closest && e.target.closest('[data-tip]'); return t ? t.getAttribute('data-tip') : null; };
    let shown = false;
    on(rootEl, 'mousemove', e => { const s = text(e); if (s) { shown = true; tipFn(s, e); } else if (shown) { shown = false; tipFn('', e); } });
    on(rootEl, 'mouseout', e => { if (shown && text(e)) { shown = false; tipFn('', e); } });
    on(rootEl, 'focusin', e => { const s = text(e); if (s) { const r = e.target.getBoundingClientRect(); tipFn(s, {clientX: r.left + r.width / 2, clientY: r.top}); } });
    on(rootEl, 'focusout', () => tipFn(''));
    on(doc, 'keydown', e => { if (e.key === 'Escape') tipFn(''); });
  }

  /* chapter jump buttons and the active chapter */
  const chs = [...rootEl.querySelectorAll('.ch')];
  const pills = [...rootEl.querySelectorAll('[data-go]')];
  pills.forEach(b => on(b, 'click', () => {
    const t = doc.getElementById(b.getAttribute('data-go'));
    if (!t) return;
    t.scrollIntoView({behavior: reducedMotion() ? 'auto' : 'smooth', block: 'start'});
    t.focus({preventScroll: true});
  }));
  let raf = 0;
  function pick(){
    raf = 0;
    if (!chs.length) return;
    const mid = root.innerHeight * 0.4;
    let best = chs[0], dist = Infinity;
    chs.forEach(c => { const r = c.getBoundingClientRect(); const d = r.top <= mid && r.bottom >= mid ? 0 : Math.min(Math.abs(r.top - mid), Math.abs(r.bottom - mid)); if (d < dist) { dist = d; best = c; } });
    chs.forEach(c => c.classList.toggle('ch-active', c === best));
    pills.forEach(b => { if (b.getAttribute('data-go') === best.id) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current'); });
  }
  const sched = () => { if (!raf) raf = root.requestAnimationFrame(pick); };
  on(root, 'scroll', sched, {passive: true});
  on(root, 'resize', sched);
  pick();

  /* responsive plots */
  const draw = opts.draw || {};
  const slots = [...rootEl.querySelectorAll('[data-draw]')];
  let ro = null;
  const paint = el => {
    const fn = draw[el.getAttribute('data-draw')];
    if (!fn) return;
    const w = fitWidth(el.clientWidth || 640);
    if (el.getAttribute('data-w') === String(w)) return;
    el.setAttribute('data-w', String(w));
    el.innerHTML = fn(w);
  };
  slots.forEach(paint);
  if (root.ResizeObserver && slots.length) { ro = new root.ResizeObserver(es => es.forEach(e => paint(e.target))); slots.forEach(s => ro.observe(s)); undo.push(() => ro.disconnect()); }
  return {destroy(){ undo.splice(0).forEach(f => f()); if (raf) root.cancelAnimationFrame(raf); if (tipFn) tipFn(''); }, reveal};
}

const api = {pad2, esc, num, ratio, pctText, xofy, shortTitle, niceScale, clampPct, tone, fitWidth,
  hbars, columns, line, legend, slot, chapter, nav, mount, trackTopbar, reducedMotion};
root.HUB_CH = api;
if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
