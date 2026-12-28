/* ChronoFlow Sound page: the film on top, every sound on named rows under it. Same timeline, undo and export as the Edit page (NLE.tl);
   rows and gain rules live in model.js. Right panel: the selected sound, or the sound library. Spec: docs/superpowers/specs/2026-12-23-sound-page-design.md */
(function () {
  'use strict';
  const M = window.NLEModel, N = () => window.NLE, LIB = '/api/audio/library';
  const COLOR = { voice: '#46d6a3', music: '#b07cf7', effect: '#f0b14a' }, KIND = { voice: 'Voice', music: 'Music', effect: 'Effects' };
  const HEAD = 210, PPS_MIN = 4, PPS_MAX = 1200;
  const S = { open: false, mounted: false, pps: 40, fitted: null, row: null, tab: 'sound', lib: [], q: '', kind: '', drag: false, live: null,
    multi: new Set(), clip: [], solo: new Set(), curves: false, takes: [], making: false };
  const line = () => (S.curves ? 66 : 26);   // height of one line of sounds; taller while volume curves are drawn
  const el = {};
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const db = (v) => `${v > 0 ? '+' : ''}${Math.round(v * 10) / 10} dB`;
  const sec = (v) => `${(Math.round(v * 100) / 100).toFixed(2)} s`;

  function h(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith('on')) n[k] = v; else if (k === 'class') n.className = v; else if (k === 'value') n.value = v; else n.setAttribute(k, v === true ? '' : v);
    }
    n.append(...kids.flat().filter((k) => k != null && k !== false));
    return n;
  }
  const btn = (text, title, onclick, cls) => h('button', { type: 'button', class: cls || 'cfx-btn', title, 'aria-label': title, onclick }, text);
  const tl = () => N().tl;
  const sel = () => { const s = N().ui.sel; return s && s.type === 'snd' ? (tl().audio || []).find((a) => a.id === s.id) : null; };
  const pick = (id) => { S.tab = 'sound'; S.multi = new Set(id ? [id] : []); N().select(id ? { type: 'snd', id } : null); };
  /** Every selected sound, in time order (the studio itself knows one; the page keeps the others). */
  function picked() {
    const a = sel(); if (!a) return [];
    if (!S.multi.has(a.id)) S.multi = new Set([a.id]);
    return tl().audio.filter((x) => S.multi.has(x.id)).sort((x, y) => x.start - y.start);
  }
  function pickMany(ids) { S.tab = 'sound'; S.multi = new Set(ids); N().select(ids.length ? { type: 'snd', id: ids[0] } : null); }
  function togglePick(id) { const ids = new Set(picked().map((a) => a.id)); if (!ids.delete(id)) ids.add(id); pickMany([...ids]); }
  const names = (A) => (A.length === 1 ? `"${A[0].label}"` : `${A.length} sounds`);
  /** A call to the sound library; an engine started before these tools existed answers 404/405. */
  async function call(path, body) {
    const r = await fetch(`${LIB}${path}`, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : undefined), d = await r.json().catch(() => ({}));
    if (r.ok) return d;
    if (r.status === 405 || (r.status === 404 && d.detail === 'Not Found')) throw new Error('close PanelFlow and start it again once, this tool is new');
    throw new Error(typeof d.detail === 'string' ? d.detail : `HTTP ${r.status}`);
  }
  const say = (t) => N().status(t);
  const length = () => Math.max(N().total(), ...(tl().audio || []).map(M.soundEnd), 1);
  const ready = () => !!(N().ui.jobId && tl().clips.length);
  /** One undoable change; while playing, the sounds restart at the playhead with it. */
  function edit(fn) { let r; N().edit(() => { M.ensureRows(tl()); r = fn(); }); N().replaySounds(); return r; }

  /** Undo or redo, keeping the sounds that still exist selected, so one can try, undo and try again. */
  function travel(fn) { const ids = picked().map((a) => a.id); fn(); const left = ids.filter((id) => (tl().audio || []).some((a) => a.id === id)); if (left.length) pickMany(left); N().replaySounds(); }

  // ---------- a slider that changes the timeline while it moves, as ONE undo step
  function slider(key, label, o) {
    const out = h('output', null, o.fmt(o.get()));
    const inp = h('input', { type: 'range', min: o.min, max: o.max, step: o.step, value: o.get(), 'data-k': key, 'aria-label': label });
    inp.oninput = () => {
      if (S.live !== key) { N().checkpoint(); M.ensureRows(tl()); S.live = key; }
      o.set(+inp.value); out.textContent = o.fmt(o.get()); paintBlocks();
    };
    inp.onchange = () => { if (S.live !== key) return; S.live = null; N().persist(); N().renderAll(); N().replaySounds(); };
    inp.ondblclick = () => { if (o.reset == null) return; inp.value = o.reset; inp.oninput(); inp.onchange(); };
    return h('label', { class: 'sp-slide', title: o.reset != null ? `${label}. Double-click to reset.` : label }, h('span', null, label), inp, out);
  }

  // ---------- actions
  function currentRow(kind) {
    const R = M.rows(tl()), a = sel();
    return R.find((r) => r.id === S.row && (!kind || r.type === kind)) || (a && !kind && M.rowOf(tl(), a)) || R.find((r) => r.type === kind) || R.find((r) => r.id === S.row) || R[0];
  }
  function addSound(s, at, rowId) {
    if (!ready()) { say('Open a video first: Media, then bring it into a project.'); return; }
    const row = (rowId && M.rows(tl()).find((r) => r.id === rowId)) || currentRow(s.kind), start = at != null ? at : N().ui.t;
    const a = edit(() => { const x = M.addSound(tl(), { sound: s.sound, version: s.version, label: s.label, duration: s.duration, start }); M.moveToRow(tl(), x.id, row.id); return x; });
    pick(a.id); say(`Added "${a.label}" to ${row.name} at ${M.toTimecode(a.start, tl().fps)}.`);
  }
  function remove() { const A = picked(); if (!A.length) return; edit(() => { A.forEach((a) => M.removeSound(tl(), a.id)); N().ui.sel = null; }); say(`Deleted ${names(A)}. Ctrl+Z brings ${A.length === 1 ? 'it' : 'them'} back.`); }
  function copy() { const A = picked(); if (!A.length) { say('Select a sound first, then copy it.'); return; } S.clip = JSON.parse(JSON.stringify(A)); el.paste.disabled = false; say(`Copied ${names(A)}. Move the red line, then paste (Ctrl+V).`); }
  function paste() { if (!ready() || !S.clip.length) return; const B = edit(() => M.pasteSounds(tl(), S.clip, M.frame(N().ui.t, tl().fps))); pickMany(B.map((a) => a.id)); say(`Pasted ${names(B)} at the red line.`); }
  function duplicate() {
    const A = picked(); if (!A.length) return;
    const end = Math.max(...A.map(M.soundEnd)), B = edit(() => M.pasteSounds(tl(), A, M.frame(end, tl().fps))); pickMany(B.map((a) => a.id));
  }
  const pickRow = () => pickMany((tl().audio || []).filter((a) => M.rowOf(tl(), a).id === S.row).sort((x, y) => x.start - y.start).map((a) => a.id));
  function solo(r) {
    if (!S.solo.delete(r.id)) S.solo.add(r.id);
    N().setSolo([...S.solo]); render(); say(S.solo.size ? 'Solo: you hear only the rows marked S. The exported film still has every row.' : 'You hear every row again.');
  }
  function toggleCurves() {
    S.curves = !S.curves; el.curves.classList.toggle('on', S.curves); el.curves.setAttribute('aria-pressed', S.curves); render();
    if (S.curves) say('Volume curves: click a sound to select it, click it again to add a point, drag the point, right-click to remove it.');
  }
  // where a sound strikes: asked from the library once per sound and trim
  const hits = {}, hitKey = (a) => `${a.sound}:${a.version}:${a.in}:${a.out}`;
  async function hitOf(a) { const k = hitKey(a); if (hits[k] == null) hits[k] = (await call(`/sounds/${encodeURIComponent(a.sound)}/hit?v=${a.version}&a=${a.in}&b=${a.out}`)).hit; return hits[k]; }
  async function hitToLine() {
    const A = picked(); if (!A.length) { say('Select a sound first. Its strike then goes to the red line.'); return; }
    const at = M.frame(N().ui.t, tl().fps);
    try {
      const d = at - (A[0].start + (await hitOf(A[0])) - A[0].in);
      if (Math.min(...A.map((a) => a.start)) + d < 0) { say('It cannot strike that early: the sound would have to start before the film.'); return; }
      edit(() => M.shiftSounds(tl(), A.map((a) => a.id), d)); say(`${names(A)} strike${A.length === 1 ? 's' : ''} at ${M.toTimecode(at, tl().fps)} now (moved ${d >= 0 ? '+' : ''}${d.toFixed(3)} s).`);
    } catch (e) { say(`Strike not found: ${e.message}.`); }
  }
  async function swapWith(s) {
    const A = picked(); if (!A.length) { say('Select the sound to replace first.'); return; }
    const soft = (p) => p.catch(() => undefined), d = +s.duration;
    const hit = await soft(hitOf({ sound: s.sound, version: s.version, in: 0, out: d })), was = await Promise.all(A.map((a) => soft(hitOf(a))));
    edit(() => A.forEach((a, i) => M.swapSound(tl(), a.id, { ...s, hit, wasHit: was[i] })));
    say(`Swapped ${names(A)} for "${s.label}". Volume, fades and timing stay.`);
  }
  async function change(a, op, params) {
    say(`Changing "${a.label}"…`);
    try {
      const s = await call(`/sounds/${encodeURIComponent(a.sound)}/variant`, { op, params, version: a.version });
      if (!tl().audio.some((x) => x.id === a.id)) return;
      edit(() => M.useVariant(tl(), a.id, { sound: s.id, version: s.current, label: s.name, duration: s.duration_s, scale: op === 'speed' ? 1 / params.factor : 1, reverse: op === 'reverse' }));
      say(`Now playing "${s.name}". Ctrl+Z goes back to the sound before.`);
    } catch (e) { say(`Could not change it: ${e.message}.`); }
  }
  async function makeTakes(body) {
    if (S.making) return;
    S.making = true; S.takes = []; S.makeErr = ''; paintMake();
    try { S.takes = (await call('/generate', body)).candidates; say(`${S.takes.length} take${S.takes.length === 1 ? '' : 's'} ready. Listen, then add the one you like.`); } catch (e) { S.makeErr = e.message; }
    S.making = false; paintMake(); el.takes.scrollIntoView({ block: 'nearest' });
  }
  /** A take becomes a library sound the first time it is used. */
  async function useTake(t, how) {
    try {
      if (!t.kept) { const d = await call('/effects/keep', { candidate_id: t.id }); t.kept = { sound: d.id, version: d.current, label: d.name, duration: d.duration_s, kind: d.kind }; }
      await how(t.kept);
    } catch (e) { say(`Could not use this take: ${e.message}.`); }
  }
  function split() {
    const P = picked(), t = N().ui.t, md = M.minDur(tl()); if (!P.length) { say('Select a sound first, then split it at the red line.'); return; }
    const A = P.filter((a) => t > a.start + md && t < M.soundEnd(a) - md);
    if (!A.length) { say('Move the red line inside the selected sound, then split.'); return; }
    edit(() => A.forEach((a) => M.splitSound(tl(), a.id, t)));
  }
  function addRow() {
    if (!ready()) return;
    const base = currentRow(), r = edit(() => M.addRow(tl(), { name: 'New row', type: base ? base.type : 'effect' }));
    S.row = r.id; render();
    const i = el.rows.querySelector(`[data-k="name:${r.id}"]`); if (i) { i.scrollIntoView({ block: 'nearest' }); i.focus(); i.select(); }
  }
  function removeRow(r) {
    const n = (tl().audio || []).filter((a) => M.rowOf(tl(), a).id === r.id).length;
    if (!edit(() => M.removeRow(tl(), r.id))) { say('The last row stays.'); return; }
    N().ui.sel = null; render(); say(`Removed "${r.name}"${n ? ` with ${n} sound${n === 1 ? '' : 's'}` : ''}. Ctrl+Z brings it back.`);
  }
  async function exportFilm() { if (ready()) { N().pause(); await N().exportCut(); } }

  // ---------- zoom and time
  const width = () => Math.max(120, el.scroll.clientWidth - HEAD);
  function zoom(pps, anchorT) {
    const t = anchorT != null ? anchorT : N().ui.t, x = t * S.pps - el.scroll.scrollLeft;
    S.pps = clamp(pps, PPS_MIN, PPS_MAX); render(); el.scroll.scrollLeft = t * S.pps - x;
  }
  function fit() { S.pps = clamp((width() - 24) / length(), PPS_MIN, PPS_MAX); S.fitted = N().ui.jobId; render(); el.scroll.scrollLeft = 0; }
  const timeAt = (e) => Math.max(0, (e.clientX - el.ruler.getBoundingClientRect().left) / S.pps);
  function scrub(e) {
    const go = (ev) => N().seek(clamp(timeAt(ev), 0, N().total()));
    go(e); const up = () => { window.removeEventListener('pointermove', go); window.removeEventListener('pointerup', up); };
    window.addEventListener('pointermove', go); window.addEventListener('pointerup', up);
  }
  function movePlayhead(t) {
    if (!S.open) return;
    el.play.textContent = N().ui.playing ? '⏸ Pause' : '▶ Play';
    const x = t * S.pps; el.head.style.left = `${Math.round(HEAD + x)}px`;
    if (N().ui.playing && !S.drag) { const v = x - el.scroll.scrollLeft; if (v < 0 || v > width() - 30) el.scroll.scrollLeft = x - 40; }
  }

  // ---------- drawing
  function drawWave(cv, a, cw = cv.clientWidth, ch = cv.clientHeight) {
    const w = Math.max(1, Math.min(4000, Math.round(cw))), H = Math.max(1, Math.round(ch)), g = cv.getContext('2d'), p = N().soundPeaks(a);
    cv.width = w; cv.height = H; if (!p || !p.peaks.length) return;
    const bars = window.AudioModel.peaksToBars(p.peaks, w, a.in / p.dur, a.out / p.dur), gain = 10 ** (M.soundGain(tl(), a) / 20), len = a.out - a.in;
    g.fillStyle = COLOR[a.track] || COLOR.effect; g.globalAlpha = 0.8;
    for (let i = 0; i < w; i++) {
      const t = (i / w) * len, f = Math.min(1, a.fadeIn ? t / a.fadeIn : 1, a.fadeOut ? (len - t) / a.fadeOut : 1);
      const v = Math.max(0.03, Math.min(1, bars[i] * gain * f * (a.curve ? 10 ** (M.curveAt(a, a.in + t) / 20) : 1)) ** 0.45) * (H / 2 - 1);   // curved, so quiet sounds can still be seen
      g.fillRect(i, H / 2 - v, 1, v * 2);
    }
    g.globalAlpha = 1;
    const k = hits[hitKey(a)]; if (k != null && S.multi.has(a.id)) { g.fillStyle = '#fff'; g.fillRect(Math.round((k - a.in) / len * w), 0, 1, H); }   // where it strikes
    if (a.curve || S.curves) {
      g.strokeStyle = a.curve ? '#fff' : 'rgba(255,255,255,.45)'; g.lineWidth = 1.5; g.beginPath();
      for (let i = 0; i <= w; i += 2) g[i ? 'lineTo' : 'moveTo'](i, dbToY(M.curveAt(a, a.in + (i / w) * len), H));
      g.stroke();
    }
  }
  // volume curve: +12 dB at the top of a sound, -60 dB (silence) at the bottom
  const dbToY = (v, H) => 4 + (M.CURVE_MAX - v) / (M.CURVE_MAX - M.CURVE_MIN) * (H - 8);
  const yToDb = (y, H) => clamp(M.CURVE_MAX - (y - 4) / (H - 8) * (M.CURVE_MAX - M.CURVE_MIN), M.CURVE_MIN, M.CURVE_MAX);
  function paintPoints(d, a) {
    d.querySelectorAll('b').forEach((b) => b.remove());
    if (!S.curves || !S.multi.has(a.id)) return;
    (a.curve || []).forEach(([t, v], i) => {
      if (t < a.in - 1e-6 || t > a.out + 1e-6) return;
      const b = h('b', { 'data-i': i, title: `${db(v)}. Drag to change, right-click to remove.` });
      b.style.cssText = `left:${(t - a.in) * S.pps}px;top:${dbToY(v, d.clientHeight)}px`;
      b.onpointerdown = (e) => dragPoint(e, d, a.id, i);
      b.oncontextmenu = (e) => { e.preventDefault(); edit(() => M.updateSound(tl(), a.id, { curve: a.curve.filter((_, j) => j !== i) })); };
      d.append(b);
    });
  }
  function dragPoint(e, d, id, i) {   // i = null: a new point where the sound was clicked
    if (e.button !== 0) return;
    e.preventDefault(); e.stopPropagation();
    const a = tl().audio.find((x) => x.id === id), box = d.getBoundingClientRect(), at = (ev) => [clamp(a.in + (ev.clientX - box.left) / S.pps, a.in, a.out), yToDb(ev.clientY - box.top, d.clientHeight)];
    N().checkpoint(); M.ensureRows(tl());
    const c = (a.curve || []).map((p) => p.slice());
    if (i == null) { const p = at(e), j = c.findIndex((q) => q[0] > p[0]); i = j < 0 ? c.length : j; c.splice(i, 0, p); }
    S.drag = true;
    const paint = () => { M.updateSound(tl(), id, { curve: c }); drawWave(d.firstChild, a); paintPoints(d, a); el.status.textContent = `${sec(a.start + c[i][0] - a.in)}: ${db(c[i][1])}`; };
    const move = (ev) => { const p = at(ev); c[i] = [clamp(p[0], i ? c[i - 1][0] + 0.001 : 0, i < c.length - 1 ? c[i + 1][0] - 0.001 : a.srcDur), Math.abs(p[1]) < 1 ? 0 : Math.round(p[1] * 2) / 2]; paint(); };
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); S.drag = false; N().persist(); N().renderAll(); N().replaySounds(); };
    paint(); window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up);
  }
  function paintBlocks() {   // sizes and waves of the blocks that are already there (used while a slider moves)
    const by = new Map(tl().audio.map((a) => [a.id, a])), B = [...el.rows.querySelectorAll('.sp-snd')].filter((d) => by.has(d.dataset.id)).map((d) => ({ d, a: by.get(d.dataset.id) }));
    B.forEach(({ d, a }) => Object.assign(d.style, { left: `${a.start * S.pps}px`, width: `${Math.max(5, (a.out - a.in) * S.pps)}px` }));
    B.forEach((b) => { b.w = b.d.firstChild.clientWidth; b.h = b.d.firstChild.clientHeight; });   // measure all, then draw all: measuring between drawings lays the page out again for every sound
    B.forEach(({ d, a, w, h: H }) => { drawWave(d.firstChild, a, w, H); paintPoints(d, a); });
  }
  function block(a, k, selected) {
    const d = h('div', { class: `sp-snd${selected ? ' sel' : ''}`, 'data-id': a.id, title: `${a.label}\n${M.toTimecode(a.start, tl().fps)}, ${sec(a.out - a.in)}, ${db(a.gain_db)}` },
      h('canvas'), h('span', null, a.label), h('i', { class: 'l' }), h('i', { class: 'r' }));
    d.style.cssText = `--c:${COLOR[a.track] || COLOR.effect};top:${4 + k * line()}px;height:${line() - 3}px;left:${a.start * S.pps}px;width:${Math.max(5, (a.out - a.in) * S.pps)}px`;
    d.onpointerdown = (e) => dragBlock(e, d, a.id);
    return d;
  }
  function dragBlock(e, d, id) {
    if (e.button !== 0) return;
    const P = picked(), mine = P.some((x) => x.id === id);
    if (S.curves && mine && !e.ctrlKey && !e.metaKey && !e.shiftKey && e.target.tagName !== 'I') { dragPoint(e, d, id, null); return; }
    e.preventDefault(); e.stopPropagation();
    if (e.ctrlKey || e.metaKey || e.shiftKey) { togglePick(id); return; }
    const a = tl().audio.find((x) => x.id === id); if (!a) return;
    const group = mine && P.length > 1 && e.target.tagName !== 'I' ? P : [a], ids = group.map((x) => x.id), oneRow = group.every((x) => M.rowOf(tl(), x).id === M.rowOf(tl(), a).id);
    const early = Math.min(...group.map((x) => x.start)), els = group.map((x) => [el.rows.querySelector(`.sp-snd[data-id="${x.id}"]`) || d, x.start]);
    const edge = e.target.tagName === 'I' ? e.target.className : '', x0 = e.clientX, was = { ...a }, home = M.rowOf(tl(), a).id;
    const frames = (ev) => Math.round((ev.clientX - x0) / S.pps * tl().fps) / tl().fps;   // whole frames, so a hit keeps its exact offset
    let moved = false, over = home;
    const move = (ev) => {
      if (!moved && Math.abs(ev.clientX - x0) < 4 && Math.abs(ev.clientY - e.clientY) < 8) return;
      moved = true; S.drag = true; d.classList.add('drag');
      const f = frames(ev);
      if (edge) { const g = edge === 'r' ? clamp(was.out + f, was.in, was.srcDur) - was.in : was.out - clamp(was.in + f, 0, was.out); d.style.width = `${Math.max(5, g * S.pps)}px`; if (edge === 'l') d.style.left = `${(M.soundEnd(was) - g) * S.pps}px`; return; }
      els.forEach(([n, s]) => { n.style.left = `${(s + Math.max(f, -early)) * S.pps}px`; });
      if (!oneRow) return;
      const hit = [...el.rows.querySelectorAll('.sp-row')].find((r) => { const b = r.getBoundingClientRect(); return ev.clientY >= b.top && ev.clientY < b.bottom; });
      over = hit ? hit.dataset.id : over;
      el.rows.querySelectorAll('.sp-row').forEach((r) => r.classList.toggle('drop', r.dataset.id === over && over !== home));
    };
    const up = (ev) => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up);
      S.drag = false;
      if (moved && ev.type === 'pointerup') {
        const f = frames(ev);
        edit(() => {
          if (edge === 'r') M.updateSound(tl(), id, { out: was.out + f });
          else if (edge === 'l') M.trimSoundStart(tl(), id, was.start + f);
          else { M.shiftSounds(tl(), ids, f); if (over !== home) { ids.forEach((x) => M.moveToRow(tl(), x, over)); S.row = over; } }
        });
      }
      if (over) S.row = over;
      if (moved && ids.length > 1) pickMany([id, ...ids.filter((x) => x !== id)]); else pick(id);
    };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up);
  }
  /** Shift and drag on an empty part of the rows: select every sound the box touches. */
  function boxSelect(e) {
    e.preventDefault();
    const b = h('div', { class: 'sp-box' }), R = (ev) => ({ l: Math.min(e.clientX, ev.clientX), r: Math.max(e.clientX, ev.clientX), t: Math.min(e.clientY, ev.clientY), b: Math.max(e.clientY, ev.clientY) });
    const move = (ev) => { const q = R(ev); b.style.cssText = `left:${q.l}px;top:${q.t}px;width:${q.r - q.l}px;height:${q.b - q.t}px`; };
    const up = (ev) => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); b.remove();
      const q = R(ev); pickMany([...el.rows.querySelectorAll('.sp-snd')].filter((d) => { const c = d.getBoundingClientRect(); return c.right > q.l && c.left < q.r && c.bottom > q.t && c.top < q.b; }).map((d) => d.dataset.id));
    };
    document.body.append(b); move(e); window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
  }
  function rowEl(r, items, on) {
    const st = M.stackSounds(items), H = Math.max(56, 8 + st.count * line());
    const name = h('input', { type: 'text', class: 'sp-name', value: r.name, maxlength: 40, 'data-k': `name:${r.id}`, 'aria-label': 'Row name', title: 'Click to rename this row' });
    name.oninput = () => { S.typing = true; };
    name.onchange = () => { S.typing = false; edit(() => M.updateRow(tl(), r.id, { name: name.value })); };
    name.onblur = () => { if (S.typing) { S.typing = false; soon(); } };
    name.onkeydown = (e) => { if (e.key === 'Enter') name.blur(); };
    const live = () => M.rows(tl()).find((x) => x.id === r.id) || r;
    const lane = h('div', { class: 'sp-lane' }, items.map((a) => block(a, st.line[a.id], on.has(a.id))));
    lane.onpointerdown = (e) => { if (e.button !== 0) return; if (e.shiftKey) { boxSelect(e); return; } S.row = r.id; if (sel()) pick(null); else render(); scrub(e); };
    lane.ondragover = (e) => { if (e.dataTransfer.types.includes('application/x-pf-sound')) { e.preventDefault(); lane.parentNode.classList.add('drop'); } };
    lane.ondragleave = () => lane.parentNode.classList.remove('drop');
    lane.ondrop = (e) => { const raw = e.dataTransfer.getData('application/x-pf-sound'); if (!raw) return; e.preventDefault(); addSound(JSON.parse(raw), timeAt(e), r.id); };
    const n = h('div', { class: `sp-row${r.id === S.row ? ' on' : ''}${r.mute || (S.solo.size && !S.solo.has(r.id)) ? ' muted' : ''}`, 'data-id': r.id },
      h('div', { class: 'sp-rhead', onpointerdown: () => { if (S.row !== r.id) { S.row = r.id; el.rows.querySelectorAll('.sp-row').forEach((x) => x.classList.toggle('on', x.dataset.id === r.id)); } } },
        h('div', { class: 'sp-rtop' }, h('i', { class: 'sp-dot', style: `background:${COLOR[r.type]}`, title: KIND[r.type] }), name,
          btn('S', S.solo.has(r.id) ? `Hear every row again` : `Hear only ${r.name}`, () => solo(r), `sp-mini solo${S.solo.has(r.id) ? ' on' : ''}`),
          btn('M', r.mute ? `Turn ${r.name} on` : `Mute ${r.name}`, () => edit(() => M.updateRow(tl(), r.id, { mute: !r.mute })), `sp-mini${r.mute ? ' on' : ''}`),
          btn('×', `Remove the row ${r.name}`, () => removeRow(r), 'sp-mini')),
        slider(`row:${r.id}`, 'Volume', { min: -40, max: 12, step: 0.5, reset: 0, fmt: db, get: () => live().gain_db || 0, set: (v) => M.updateRow(tl(), r.id, { gain_db: v }) })),
      lane);
    n.style.height = `${H}px`;
    return n;
  }
  function renderRuler() {
    const T = length(), step = [0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120].find((s) => s * S.pps >= 58) || 300, out = [];
    for (let k = 0; k * step <= T + 1e-6; k++) { const t = k * step, s = h('span', null, `${Math.floor(t / 60)}:${(t % 60).toFixed(step < 1 ? 2 : 0).padStart(step < 1 ? 5 : 2, '0')}`); s.style.left = `${t * S.pps}px`; out.push(s); }
    el.ruler.replaceChildren(...out);
    el.pics.replaceChildren(...M.layout(tl()).map((l) => { const d = h('div', { class: 'sp-pic', title: l.clip.label }, l.clip.label || 'Picture'); d.style.cssText = `left:${l.start * S.pps}px;width:${(l.end - l.start) * S.pps}px`; return d; }));
  }
  const soon = () => { if (S.open && !S.soon) S.soon = setTimeout(() => { S.soon = 0; render(); }, 0); };
  function render() {
    if (!S.open || S.drag || S.live || S.typing) return;   // typing: a redraw would replace the name box under the user's hands; it follows when they leave the box
    clearTimeout(S.soon); S.soon = 0;
    const focus = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.k : null;
    const ok = ready(), a = sel(); el.empty.hidden = ok; el.scroll.hidden = !ok;
    if (ok) {
      if (S.fitted !== N().ui.jobId) { if (S.solo.size) { S.solo.clear(); N().setSolo([]); } S.fitted = N().ui.jobId; S.pps = clamp((width() - 24) / length(), PPS_MIN, PPS_MAX); }
      const R = M.rows(tl()), by = {}, on = new Set(picked().map((x) => x.id)); (tl().audio || []).forEach((x) => { const id = M.rowOf(tl(), x).id; (by[id] = by[id] || []).push(x); });
      if (!R.some((r) => r.id === S.row)) S.row = a ? M.rowOf(tl(), a).id : R[0].id;
      el.content.style.width = `${HEAD + Math.max(width(), length() * S.pps + 24)}px`;
      renderRuler();
      el.rows.replaceChildren(...R.map((r) => rowEl(r, by[r.id] || [], on)));
      paintBlocks(); movePlayhead(N().ui.t);
    }
    el.undo.disabled = !N().canUndo(); el.redo.disabled = !N().canRedo();
    renderSide();
    if (focus) { const f = [...document.querySelectorAll('#soundPanel [data-k], #soundSide [data-k]')].find((x) => x.dataset.k === focus); if (f && f !== document.activeElement) f.focus({ preventScroll: true }); }
  }

  // ---------- right panel
  function renderSide() {
    el.tabs.querySelectorAll('button').forEach((b) => { const on = b.dataset.tab === S.tab; b.classList.toggle('on', on); b.setAttribute('aria-selected', on); });
    el.sound.hidden = S.tab !== 'sound'; el.lib.hidden = S.tab !== 'lib'; el.make.hidden = S.tab !== 'make';
    const A = picked(), a = A[0];
    if (!a) { el.sound.replaceChildren(h('p', { class: 'sp-hint' }, 'Click a sound under the film to change it. To bring one in, open the Sound library. To select several, hold Ctrl and click them, or hold Shift and drag a box.')); return; }
    const id = a.id, len = a.out - a.in, half = Math.max(0.05, Math.min(10, Math.floor(len / 2 * 100) / 100));
    const many = A.length > 1, now = () => tl().audio.find((x) => x.id === id) || a, all = (patch) => A.forEach((x) => M.updateSound(tl(), x.id, patch));
    const get = (k) => () => now()[k] || 0, set = (k) => (v) => all({ [k]: v });
    const tone = (k) => ({ get: () => (now().tone || {})[k] || 0, set: (v) => all({ tone: { [k]: v } }) });
    let rel = 0; const was = A.map((x) => x.gain_db);   // several sounds: louder or softer together, each keeps its own level
    const rowSel = h('select', { 'data-k': 'row', 'aria-label': 'Row' }, M.rows(tl()).map((r) => h('option', { value: r.id }, r.name)));
    rowSel.value = M.rowOf(tl(), a).id; rowSel.onchange = () => { S.row = rowSel.value; edit(() => A.forEach((x) => M.moveToRow(tl(), x.id, rowSel.value))); };
    const start = h('input', { type: 'number', min: 0, step: 0.01, value: (Math.round(a.start * 1000) / 1000), 'data-k': 'start', 'aria-label': 'Starts at, in seconds' });
    start.onchange = () => { const v = parseFloat(start.value); if (Number.isFinite(v)) edit(() => M.updateSound(tl(), id, { start: v })); else render(); };
    el.sound.replaceChildren(
      h('h4', null, many ? `${A.length} sounds selected` : a.label),
      many ? slider('gain', 'Louder / softer', { min: -24, max: 24, step: 0.5, reset: 0, fmt: db, get: () => rel, set: (v) => { rel = v; A.forEach((x, i) => M.updateSound(tl(), x.id, { gain_db: was[i] + v })); } })
        : slider('gain', 'Volume', { min: -40, max: 12, step: 0.5, reset: 0, fmt: db, get: get('gain_db'), set: set('gain_db') }),
      slider('fadeIn', 'Fade in', { min: 0, max: half, step: 0.01, reset: 0, fmt: sec, get: get('fadeIn'), set: set('fadeIn') }),
      slider('fadeOut', 'Fade out', { min: 0, max: half, step: 0.01, reset: 0, fmt: sec, get: get('fadeOut'), set: set('fadeOut') }),
      slider('pan', 'Left / right', { min: -1, max: 1, step: 0.05, reset: 0, fmt: (v) => (Math.abs(v) < 0.01 ? 'Middle' : `${Math.round(Math.abs(v) * 100)}% ${v < 0 ? 'left' : 'right'}`), get: get('pan'), set: set('pan') }),
      slider('low', 'Deep tones', { min: -18, max: 18, step: 0.5, reset: 0, fmt: db, ...tone('low') }), slider('high', 'Bright tones', { min: -18, max: 18, step: 0.5, reset: 0, fmt: db, ...tone('high') }),
      slider('muffle', 'Far away', { min: 0, max: 1, step: 0.01, reset: 0, fmt: (v) => `${Math.round(v * 100)}%`, ...tone('muffle') }),
      many ? null : h('label', { class: 'sp-field' }, h('span', null, 'Starts at (s)'), start), h('label', { class: 'sp-field' }, h('span', null, 'Row'), rowSel),
      many ? null : h('p', { class: 'sp-hint', 'data-k': 'about' }, `Plays ${sec(len)} of ${sec(a.srcDur)}. Drag its edges on the row to trim it.`),
      h('div', { class: 'sp-acts' }, many ? null : btn('Hear it alone', 'Play only this sound, as it is in the library', () => hear(a.sound, a.version)),
        btn('Strike at the red line', 'Move it so that the hit lands exactly on the frame at the red line (H)', hitToLine), btn('Split at the red line', 'Split at the red line (S)', split),
        btn('Copy', 'Copy (Ctrl+C), then paste at the red line (Ctrl+V)', copy), btn('Delete', 'Delete (Delete key)', remove, 'cfx-btn sp-danger')),
      many ? null : changer(a));
    if (!many) hitOf(a).then((t) => { const p = el.sound.querySelector('[data-k="about"]'), x = now(); if (!p || picked()[0] !== x || hitKey(x) !== hitKey(a)) return; p.textContent = `Strikes at ${sec(x.start + t - x.in)}. ${p.textContent}`; const d = el.rows.querySelector(`.sp-snd[data-id="${id}"] canvas`); if (d) drawWave(d, x); }).catch(() => {});
  }
  const CHANGES = [['pitch', 'Pitch, higher or lower', { key: 'semitones', min: -12, max: 12, step: 1, value: 2, unit: 'steps' }], ['speed', 'Speed, same pitch', { key: 'factor', min: 0.5, max: 2, step: 0.05, value: 1.1, unit: 'times' }],
    ['reverb', 'Echo of a room', null, { room: 'room' }], ['reverb', 'Echo of a big hall', null, { room: 'hall' }], ['echo', 'Repeating echo'], ['denoise', 'Less background noise'], ['reverse', 'Backwards']];
  function changer(a) {   // makes a changed copy in the library and plays it here instead
    const s = h('select', { 'aria-label': 'Change the sound itself', 'data-k': 'change' }, CHANGES.map((c, i) => h('option', { value: i }, c[1]))), n = h('input', { type: 'number', 'aria-label': 'Amount', 'data-k': 'amount' }), u = h('small');
    s.value = S.change || 0;
    const fit = () => { S.change = +s.value; const p = CHANGES[S.change][2]; n.hidden = u.hidden = !p; if (p) { Object.assign(n, { min: p.min, max: p.max, step: p.step, value: p.value }); u.textContent = p.unit; } };
    s.onchange = fit; fit();
    return h('div', { class: 'sp-change' }, h('span', null, 'Change the sound itself'), h('div', null, s, n, u, btn('Change', 'Make a changed copy and play it here', () => { const c = CHANGES[+s.value], p = c[2]; change(a, c[0], p ? { [p.key]: clamp(+n.value || p.value, p.min, p.max) } : c[3] || {}); })));
  }
  const hear = (id, v) => play(`${id}:${v}`, `/sounds/${encodeURIComponent(id)}/file?v=${v}`);
  function play(key, path) {
    N().pause();
    if (el.player.dataset.id === key && !el.player.paused) { el.player.pause(); return; }
    el.player.dataset.id = key; el.player.src = N().q(`${LIB}${path}`);
    el.player.play().catch((e) => { if (e.name !== 'AbortError') say(`Could not play it: ${e.message}`); });
  }
  let libTok = 0;
  async function loadLib() {
    const tok = ++libTok, qs = new URLSearchParams(); if (S.kind) qs.set('kind', S.kind); if (S.q) qs.set('q', S.q);
    try { const r = await fetch(`${LIB}/sounds?${qs}`); if (!r.ok) throw new Error(`HTTP ${r.status}`); const d = await r.json(); if (tok !== libTok) return; S.lib = d; } catch (e) { if (tok === libTok) { S.lib = []; say(`Sound library: ${e.message}`); } }
    if (tok === libTok) paintLib();
  }
  function paintLib() {
    const spec = (s) => ({ sound: s.id, version: s.current, label: s.name, duration: s.duration_s, kind: s.kind });
    el.list.replaceChildren(...(S.lib.length ? S.lib.map((s) => h('div', { class: 'sp-item', draggable: 'true', ondragstart: (e) => { e.dataTransfer.setData('application/x-pf-sound', JSON.stringify(spec(s))); e.dataTransfer.effectAllowed = 'copy'; } },
      btn('▶', `Hear ${s.name}`, () => hear(s.id, s.current), 'sp-mini'), h('i', { class: 'sp-dot', style: `background:${COLOR[s.kind]}` }), h('span', { title: s.name }, s.name), h('small', null, `${s.duration_s.toFixed(1)} s`),
      btn('Swap', `Put ${s.name} in place of the selected sound`, () => swapWith(spec(s)), 'sp-mini add'), btn('+ Add', `Add ${s.name} at the red line`, () => addSound(spec(s)), 'sp-mini add')))
      : [h('p', { class: 'sp-hint' }, S.q ? `No sound matches "${S.q}".` : 'No sounds yet. Bring in a file, or make one in the Audio Studio.')]));
  }
  function mountMake() {
    const text = h('textarea', { rows: 2, maxlength: 600, 'aria-label': 'Describe the sound', placeholder: 'One heavy wooden gate closing, close by, quiet outdoors' });
    const kind = h('select', { 'aria-label': 'Kind' }, h('option', { value: 'effect' }, 'Effect'), h('option', { value: 'music' }, 'Music'));
    const secs = h('input', { type: 'number', min: 1, max: 180, step: 0.5, value: 4, 'aria-label': 'Seconds' }), takes = h('select', { 'aria-label': 'Takes' }, [1, 2, 3, 4].map((n) => h('option', { value: n }, `${n} take${n > 1 ? 's' : ''}`)));
    takes.value = 2; kind.onchange = () => { if (kind.value === 'music' && +secs.value < 10) secs.value = 20; };
    el.go = btn('Make it', 'Make the sound on this computer', () => { const d = text.value.trim(); if (!d) { text.focus(); say('Describe the sound first.'); return; } makeTakes({ description: d, kind: kind.value, seconds: clamp(+secs.value || 4, 1, 180), takes: +takes.value }); }, 'cfx-primary sm');
    el.takes = h('div', { class: 'sp-list', role: 'status' });
    el.make.append(h('p', { class: 'sp-hint' }, 'Describe one sound: what makes it, how close it is, and where. Stable Audio 3 makes it on this computer; ComfyUI must be running.'),
      text, h('div', { class: 'sp-mk' }, kind, h('label', { class: 'sp-secs' }, secs, 'sec'), takes, el.go), el.takes,
      h('p', { class: 'sp-hint' }, 'Before you sell work with these sounds, register for the free Stability AI Community License (yearly revenue under 1 million US dollars).'));
  }
  function paintMake() {
    el.go.disabled = S.making; el.go.textContent = S.making ? 'Making…' : 'Make it';
    el.takes.replaceChildren(...(S.making ? [h('p', { class: 'sp-hint' }, 'Making it. The first one takes longer, because the model has to load.')] : S.makeErr ? [h('p', { class: 'sp-hint sp-err' }, `It did not work: ${S.makeErr}`)]
      : S.takes.map((t) => h('div', { class: 'sp-item' }, btn('▶', `Hear ${t.label}`, () => play(t.id, `/effects/candidates/${t.id}/file`), 'sp-mini'), h('i', { class: 'sp-dot', style: `background:${COLOR[t.sound_kind]}` }), h('span', { title: t.intent }, t.label), h('small', null, `${t.duration_s.toFixed(1)} s`),
        btn('Swap', `Put ${t.label} in place of the selected sound`, () => useTake(t, swapWith), 'sp-mini add'), btn('+ Add', `Add ${t.label} at the red line`, () => useTake(t, (s) => addSound(s)), 'sp-mini add')))));
  }
  async function bringFiles(files) {
    for (const f of files) {
      say(`Bringing in ${f.name}…`);
      const row = currentRow(), body = new FormData(); body.append('file', f); body.append('kind', row ? row.type : 'effect');
      try {
        const r = await fetch(`${LIB}/sounds/upload`, { method: 'POST', body }), d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : `HTTP ${r.status}`);
        addSound({ sound: d.id, version: d.current, label: d.name, duration: d.duration_s, kind: d.kind }, null, row && row.id);
      } catch (e) { say(`${f.name} could not be brought in: ${e.message}`); }
    }
    loadLib();
  }

  // ---------- keys (the Edit page's own keys are off while its timeline is hidden)
  function onKey(e) {
    if (!S.open || !el.panel.offsetParent) return;
    const t = e.target, tag = (t.tagName || '').toLowerCase(), range = tag === 'input' && t.type === 'range';
    if ((tag === 'input' && !range) || tag === 'textarea' || tag === 'select' || t.isContentEditable) return;
    const ctrl = e.ctrlKey || e.metaKey, k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    if (range && /^(Arrow|Home|End|Page)/.test(k)) return;
    if (tag === 'button' && (k === ' ' || k === 'Enter')) return;
    if (ctrl && k === 'c' && String(window.getSelection())) return;   // copying text
    const act = ctrl ? { z: () => travel(e.shiftKey ? N().redo : N().undo), y: () => travel(N().redo), c: copy, v: paste, d: duplicate, a: pickRow }[k]
      : { ' ': () => N().togglePlay(), ArrowLeft: () => (e.shiftKey ? N().seek(N().ui.t - 1) : N().step(-1)), ArrowRight: () => (e.shiftKey ? N().seek(N().ui.t + 1) : N().step(1)),
        Home: () => N().seek(0), End: () => N().seek(N().total()), Delete: remove, Backspace: remove, Escape: () => pick(null), s: split, h: hitToLine, c: toggleCurves, '+': () => zoom(S.pps * 1.4), '=': () => zoom(S.pps * 1.4), '-': () => zoom(S.pps / 1.4) }[k];
    if (!act) return;
    e.preventDefault(); act();
  }

  function mount() {
    el.panel = document.getElementById('soundPanel'); el.side = document.getElementById('soundSide');
    if (S.mounted || !el.panel || !el.side || !window.NLE || !N().root.stage) return;
    el.player = new Audio();
    el.file = h('input', { type: 'file', accept: 'audio/*,video/*', multiple: true, hidden: true, onchange: () => { const f = [...el.file.files]; el.file.value = ''; bringFiles(f); } });
    el.undo = btn('↶ Undo', 'Undo (Ctrl+Z)', () => travel(N().undo)); el.redo = btn('↷', 'Redo (Ctrl+Y)', () => travel(N().redo));
    el.status = h('span', { class: 'sp-status', role: 'status' });
    el.paste = btn('Paste', 'Paste the copied sounds at the red line (Ctrl+V)', paste); el.paste.disabled = true;
    el.curves = btn('Curves', 'Draw the volume over time on the sounds (C)', toggleCurves); el.curves.setAttribute('aria-pressed', false);
    el.play = btn('▶ Play', 'Play or pause (Space)', () => N().togglePlay(), 'cfx-btn sp-play');
    const bar = h('div', { class: 'sp-bar' }, el.play, btn('+ Add sound', 'Open the sound library', () => { S.tab = 'lib'; renderSide(); loadLib(); }, 'cfx-primary sm'), btn('+ Add row', 'Add an empty row', addRow),
      btn('Split', 'Split the selected sound at the red line (S)', split), btn('Delete', 'Delete the selected sound (Delete key)', remove), el.paste, el.curves, el.undo, el.redo,
      btn('−', 'Zoom out (−)', () => zoom(S.pps / 1.4)), btn('+', 'Zoom in (+, or Ctrl and wheel)', () => zoom(S.pps * 1.4)), btn('Fit', 'Show the whole film', fit), el.status,
      btn('Export film', 'Make a video file with these sounds', exportFilm, 'cfx-primary sm'));
    bar.addEventListener('mousedown', (e) => { if (e.target.closest('button')) e.preventDefault(); });   // keep Space for play after a click
    el.ruler = h('div', { class: 'sp-ruler', onpointerdown: scrub }); el.pics = h('div', { class: 'sp-pics' }); el.rows = h('div', { class: 'sp-rows' }); el.head = h('div', { class: 'sp-playhead' });
    el.content = h('div', { class: 'sp-content' }, h('div', { class: 'sp-top' }, h('div', { class: 'sp-corner' }, 'Time'), el.ruler), h('div', { class: 'sp-picrow' }, h('div', { class: 'sp-corner' }, 'Picture'), el.pics), el.rows, el.head);
    el.scroll = h('div', { class: 'sp-scroll' }, el.content);
    el.scroll.addEventListener('wheel', (e) => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); zoom(S.pps * (e.deltaY < 0 ? 1.2 : 1 / 1.2), timeAt(e)); } else if (e.shiftKey && !e.deltaX) { e.preventDefault(); el.scroll.scrollLeft += e.deltaY; } }, { passive: false });
    el.empty = h('p', { class: 'sp-hint big' }, 'No film is open. Go to Media, bring in your video, then come back here.');
    el.panel.append(bar, el.empty, el.scroll, el.file);

    el.tabs = h('div', { class: 'sp-tabs', role: 'tablist' }, [['sound', 'Selected sound'], ['lib', 'Sound library'], ['make', 'Make a sound']].map(([id, t]) => h('button', { type: 'button', role: 'tab', 'data-tab': id, onclick: () => { S.tab = id; renderSide(); if (id === 'lib') loadLib(); } }, t)));
    el.sound = h('div', { class: 'sp-pane' });
    const kind = h('select', { 'aria-label': 'Kind of sound', onchange: () => { S.kind = kind.value; loadLib(); } }, [['', 'All'], ['effect', 'Effects'], ['music', 'Music'], ['voice', 'Voice']].map(([v, t]) => h('option', { value: v }, t)));
    let wait; const q = h('input', { type: 'search', placeholder: 'Find a sound', 'aria-label': 'Find a sound', oninput: () => { clearTimeout(wait); wait = setTimeout(() => { S.q = q.value.trim(); loadLib(); }, 200); } });
    el.list = h('div', { class: 'sp-list' });
    el.lib = h('div', { class: 'sp-pane' }, h('div', { class: 'sp-find' }, q, kind), btn('Bring in a file from this computer', 'Choose sound or video files', () => el.file.click()), el.list);
    el.make = h('div', { class: 'sp-pane' }); mountMake();
    el.side.append(el.tabs, el.sound, el.lib, el.make);

    const src = document.getElementById('nleStatus'); if (src) new MutationObserver(() => { el.status.textContent = src.textContent; el.status.title = src.textContent; }).observe(src, { childList: true, characterData: true, subtree: true });
    N().on('render', soon); N().on('load', soon); N().on('time', movePlayhead); N().on('peaks', () => { if (S.open && !S.drag) { clearTimeout(S.pk); S.pk = setTimeout(paintBlocks, 60); } });
    window.addEventListener('resize', soon); document.addEventListener('keydown', onKey);
    S.mounted = true;
  }
  function open() { mount(); if (!S.mounted) return; S.open = true; render(); }
  function close() { if (!S.open) return; S.open = false; if (S.solo.size) { S.solo.clear(); N().setSolo([]); } if (el.player) el.player.pause(); }

  window.NLESound = { open, close, render, fit, zoom, addSound, get state() { return S; } };
})();
