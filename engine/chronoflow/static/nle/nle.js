/* ChronoFlow NLE - program monitor (gapless A/B playback driven by the timeline) + multi-track timeline UI. */
(function () {
  'use strict';
  const M = window.NLEModel;
  const $ = (s, r) => (r || document).querySelector(s);
  const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const ZOOM_MIN = 3, ZOOM_MAX = 1800, HEAD_W = 112;
  const H = { v2: 34, v1: 66, a1: 46, snd: 30 };
  const SND = [{ track: 'voice', name: 'A2', label: 'Voice', color: '#46d6a3' }, { track: 'music', name: 'A3', label: 'Music', color: '#b07cf7' }, { track: 'effect', name: 'A4', label: 'Effects', color: '#f0b14a' }];
  const LIB = '/api/audio/library';

  const cfg = { api: '/api/chronoflow', out: '/chronoflow/outputs', inp: '/chronoflow/inputs', token: '' };
  const tl = M.create(24);
  const hist = M.createHistory(tl);
  const ui = { pps: 45, t: 0, playing: false, rate: 1, sel: null, selIds: new Set(), tool: 'select', snap: true, loop: false, jobId: null, sig: '', muted: false };
  const meta = {};            // src -> {fps,width,height,duration,has_audio,peaks,best:{count,url}}
  let root = {}, decks = [], active = 0, seekTok = 0, raf = 0, clockT0 = 0, clockBase = 0, lastBoundaryCheck = 0;
  let audio = null;           // {ctx, master, nodes:[{gain}], anL, anR}
  const listeners = {};
  const emit = (n, d) => (listeners[n] || []).forEach((f) => f(d));

  // ---------- urls ----------
  const q = (u) => (cfg.token ? `${u}${u.includes('?') ? '&' : '?'}token=${encodeURIComponent(cfg.token)}` : u);
  const mediaUrl = (item) => q(`${item.kind === 'image' ? cfg.inp : cfg.out}/${encodeURIComponent(item.src)}?v=${item.version || 0}`);
  const apiUrl = (path, params) => q(`${cfg.api}${path}?${new URLSearchParams(params)}`);
  const clipItem = (c) => ({ src: c.src, kind: 'video', version: c.version });

  // ---------- helpers ----------
  const total = () => M.total(tl);
  const selClip = () => (ui.sel && ui.sel.type === 'clip' ? M.byId(tl, ui.sel.id) : null);
  const selOvl = () => (ui.sel && ui.sel.type === 'ovl' ? tl.overlays.find((o) => o.id === ui.sel.id) : null);
  const selSnd = () => (ui.sel && ui.sel.type === 'snd' ? (tl.audio || []).find((a) => a.id === ui.sel.id) : null);
  const fps = () => tl.fps;
  const tToX = (t) => t * ui.pps;
  const xToT = (x) => x / ui.pps;
  function status(msg) { const s = $('#nleStatus'); if (s) s.textContent = msg || ''; }
  function edit(fn) { hist.checkpoint(); fn(); persist(); renderAll(); refreshAt(); }

  // ---------- persistence (per job, browser-local) ----------
  const key = () => `nle:${ui.jobId}`;
  function persist() { try { if (ui.jobId) localStorage.setItem(key(), JSON.stringify(tl)); } catch (e) { /* private mode */ } ui.lastEdit = Date.now(); pushServer(); }

  // ---------- server mirror: agents (MCP) read and change the same timeline; the studio adopts their versions ----------
  const TAB = Math.random().toString(36).slice(2, 8);
  let putT = 0;
  function pushServer() {
    if (!ui.jobId) return;
    const job = ui.jobId;
    clearTimeout(putT);
    putT = setTimeout(async () => {
      ui.putting = true;
      try {
        const r = await fetch(apiUrl(`/timeline/${encodeURIComponent(job)}`, {}), { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ timeline: tl, source: `ui:${TAB}` }) });
        if (r.ok && job === ui.jobId) ui.tlVersion = (await r.json()).version;
      } catch (e) { /* engine busy: the next edit pushes again */ } finally { ui.putting = false; }
    }, 400);
  }
  async function pullServer(jobId) {
    try { const r = await fetch(apiUrl(`/timeline/${encodeURIComponent(jobId)}`, {})); if (!r.ok) return null; const rec = await r.json(); return rec && rec.version && rec.timeline && (rec.timeline.clips || []).length ? rec : null; } catch (e) { return null; }
  }
  const normalizeFx = () => { if (window.NLEFusionGraph) tl.clips.forEach((c) => { if (c.fusion) window.NLEFusionGraph.normalize(c.fusion); }); };
  /** The studio's sync loop saw a newer timeline version on the server (an agent, or another window): adopt it, undoably. */
  async function syncFromServer(v) {
    if (!ui.jobId || ui.putting || v <= (ui.tlVersion || 0) || Date.now() - (ui.lastEdit || 0) < 1500) return;   // never under an edit in progress
    const rec = await pullServer(ui.jobId);
    if (!rec || rec.version <= (ui.tlVersion || 0)) return;
    ui.tlVersion = rec.version;
    if (String(rec.source) === `ui:${TAB}`) return;                                          // our own echo
    hist.checkpoint();
    Object.keys(tl).forEach((k) => delete tl[k]); Object.assign(tl, rec.timeline);
    if (!Array.isArray(tl.dismissedSrcs)) tl.dismissedSrcs = [];
    if (!tl.aspect) tl.aspect = '16:9';
    normalizeFx();
    try { localStorage.setItem(key(), JSON.stringify(tl)); } catch (e) { /* private mode */ }
    applyAspectRatioUI();
    renderAll(); refreshAt(); emit('load', tl);
    const note = rec.source === 'agent' && rec.timeline.agentEdit && rec.timeline.agentEdit.note;
    status(note ? `Agent: ${note}. Ctrl+Z undoes it.` : `Timeline updated by ${rec.source === 'agent' ? 'an agent' : 'another window'} (version ${rec.version}). Ctrl+Z undoes it.`);
  }
  function restore(sig) {
    try {
      const raw = ui.jobId && localStorage.getItem(key());
      if (!raw) return false;
      const saved = JSON.parse(raw);
      if (!saved.clips || !saved.clips.length) return false;
      Object.keys(tl).forEach((k) => delete tl[k]);
      Object.assign(tl, saved);
      if (!Array.isArray(tl.dismissedSrcs)) tl.dismissedSrcs = [];
      if (!tl.aspect) tl.aspect = '16:9';
      applyAspectRatioUI();
      return true;
    } catch (e) { return false; }
  }

  // ---------- job loading ----------
  async function info(src) {
    if (meta[src] && meta[src].duration) return meta[src];
    const m = meta[src] || (meta[src] = {});
    try { Object.assign(m, await (await fetch(apiUrl('/media/info', { file: src }))).json()); } catch (e) { m.duration = m.duration || 5.17; }
    return m;
  }

  async function loadJob(job) {
    if (!root.stage) return;
    const files = ((job && job.chunks) || []).filter(Boolean).map((u) => u.split('/').pop().split('?')[0]);
    if (!files.length && job && job.master_video) files.push(job.master_video.split('/').pop().split('?')[0]);
    const sig = files.join('|');
    const jobId = job ? job.id : null;
    const isCovered = (f) =>
      (tl.clips && tl.clips.some((c) => c.src === f || (Array.isArray(c.sources) && c.sources.some((s) => s.src === f)))) ||
      (Array.isArray(tl.dismissedSrcs) && tl.dismissedSrcs.includes(f));
    const allFilesCovered = tl.clips && tl.clips.length && files.every(isCovered);
    if (jobId === ui.jobId && sig === ui.sig && allFilesCovered) return;
    ui.jobId = jobId; ui.sig = sig;
    ui.job = job;
    ui.sel = null; if (ui.selIds) ui.selIds.clear(); ui.t = 0; pause(); hist.reset();      // undo must never cross into another job's timeline
    const empty = $('.nle-empty', root.screen);
    if (!files.length) {
      Object.keys(tl).forEach((k) => delete tl[k]); Object.assign(tl, M.create(24));
      empty.style.display = 'flex';
      const sceneCount = (job && job.scenes && job.scenes.length) || (job && job.total_chunks) || 0;
      if (sceneCount > 0) {
        const scTitle = (job && (job.folder_name || job.screenplay_title || 'Imported Scene')) || 'Imported Scene';
        empty.querySelector('.msg').innerHTML = `<span style="font-weight: 700; color: #a9c1ff;">Scene "${scTitle}" Loaded (${sceneCount} Shots)</span><br><span style="font-size: 0.74rem; color: #9aa6d0; margin-top: 4px; display: block;">Select a shot card in the Media Pool below or the Prompts tab to render clips onto the timeline.</span>`;
      } else {
        empty.querySelector('.msg').textContent = job ? 'This job has no rendered clips yet' : 'No job selected';
      }
      renderAll(); emit('load', tl); return;
    }
    empty.style.display = 'none';
    const infos = await Promise.all(files.map(info));

    const getClipPrompt = (idx) => {
      if (!job) return '';
      if (job.chunk_prompts && job.chunk_prompts[idx]) return job.chunk_prompts[idx];
      if (job.scenes && job.scenes[idx] && job.scenes[idx].prompt) return job.scenes[idx].prompt;
      if (job.plan && job.plan.shots && job.plan.shots[idx] && job.plan.shots[idx].prompt) return job.plan.shots[idx].prompt;
      if (job.prompt) return idx === 0 ? job.prompt : `${job.prompt} [continuation sequence ${idx + 1}, fluid motion]`;
      return '';
    };

    const serverRec = await pullServer(jobId);                     // the server copy is the newest (every edit is mirrored there; agents write there)
    if (jobId !== ui.jobId) return;
    ui.tlVersion = serverRec ? serverRec.version : 0;
    if (serverRec) { try { localStorage.setItem(key(), JSON.stringify(serverRec.timeline)); } catch (e) { /* private mode */ } }
    if (restore(sig)) {
      normalizeFx();
      /* Auto-prune any rogue duplicate clips that were mistakenly appended while already subsumed in a merged clip */
      const mergedSources = new Set();
      tl.clips.forEach((c) => {
        if (Array.isArray(c.sources)) {
          c.sources.forEach((s) => { if (s && s.src) mergedSources.add(s.src); });
        }
      });
      if (mergedSources.size > 0) {
        const pruneIndices = [];
        tl.clips.forEach((c, idx) => {
          if (mergedSources.has(c.src) && (!Array.isArray(c.sources) || c.sources.length <= 1)) {
            pruneIndices.push(idx);
          }
        });
        for (let p = pruneIndices.length - 1; p >= 0; p--) {
          const pruned = tl.clips.splice(pruneIndices[p], 1)[0];
          if (pruned && pruned.src && !tl.dismissedSrcs.includes(pruned.src)) {
            tl.dismissedSrcs.push(pruned.src);
          }
        }
      }

      /* keep the user's edit, but ensure prompts exist on clips */
      tl.clips.forEach((c, i) => {
        const shotIdx = c.shot != null ? c.shot : i;
        const p = getClipPrompt(shotIdx);
        if (!c.originalPrompt) c.originalPrompt = p;
        if (!c.prompt) c.prompt = p;
      });

      // Append any newly generated shots from files that are not yet in the timeline and not dismissed
      const existingSrcs = new Set();
      tl.clips.forEach((c) => {
        if (c.src) existingSrcs.add(c.src);
        if (Array.isArray(c.sources)) {
          c.sources.forEach((s) => { if (s && s.src) existingSrcs.add(s.src); });
        }
      });
      if (Array.isArray(tl.dismissedSrcs)) {
        tl.dismissedSrcs.forEach((s) => existingSrcs.add(s));
      }

      let addedAny = false;
      tl.nextId = Math.max(tl.nextId || 1, tl.clips.length + 1);
      files.forEach((f, i) => {
        if (!existingSrcs.has(f)) {
          const p = getClipPrompt(i);
          const dur = (infos[i] && infos[i].duration) || 5.17;
          const c = M.addClip(tl, {
            src: f,
            label: `Shot ${i + 1}`,
            srcDur: dur,
            shot: i,
            prompt: p,
            originalPrompt: p,
          });
          c.prompt = p;
          c.originalPrompt = p;
          existingSrcs.add(f);
          addedAny = true;
        }
      });
      if (addedAny) {
        persist();
      }
    } else {
      Object.keys(tl).forEach((k) => delete tl[k]); Object.assign(tl, M.create(infos[0].fps || 24));
      files.forEach((f, i) => {
        const p = getClipPrompt(i);
        const c = M.addClip(tl, { src: f, label: `Shot ${i + 1}`, srcDur: infos[i].duration, shot: i, prompt: p, originalPrompt: p });
        c.prompt = p;
        c.originalPrompt = p;
      });
    }
    tl.fps = infos[0].fps || tl.fps;
    if (job && (job.aspect_ratio || job.aspect)) {
      tl.aspect = job.aspect_ratio || job.aspect;
    }
    applyAspectRatioUI();
    if (!serverRec) pushServer();                                   // first time: put this timeline where agents can see it
    zoomFit(true);
    renderAll();
    await seek(0);
    emit('load', tl);
    if (window.NLEFrameEdit && typeof window.NLEFrameEdit.syncClipPrompt === 'function') {
      window.NLEFrameEdit.syncClipPrompt(true);
    }
  }

  /** A clip file was regenerated on disk: bump its version so caches and decks reload it. */
  function refreshSource(src) {
    tl.clips.filter((c) => c.src === src).forEach((c) => { c.version = (c.version || 0) + 1; });
    delete meta[src]; decks.forEach((d) => { if (d.src === src) d.url = null; });
    info(src).then(() => { renderAll(); refreshAt(); });
  }

  /** Add or append an explicit shot to the timeline at a given index (from Media Pool chunks or Prompts tab). */
  function addShotToTimeline(spec, index) {
    if (!tl) return null;
    if (!tl.clips) Object.assign(tl, M.create(24));
    const empty = root.screen ? $('.nle-empty', root.screen) : null;
    if (empty) empty.style.display = 'none';
    if (Array.isArray(tl.dismissedSrcs) && spec && spec.src) {
      tl.dismissedSrcs = tl.dismissedSrcs.filter((s) => s !== spec.src);
    }

    const dur = spec.srcDur || (meta[spec.src] && meta[spec.src].duration) || 5.17;
    tl.nextId = Math.max(tl.nextId || 1, (tl.clips ? tl.clips.length : 0) + 1);
    const clipIdx = (index != null && index >= 0 && index <= (tl.clips ? tl.clips.length : 0)) ? index : (tl.clips ? tl.clips.length : 0);
    const shotNum = spec.shot != null ? spec.shot : clipIdx;
    const c = M.addClip(tl, {
      src: spec.src,
      label: spec.label || `Shot ${shotNum + 1}`,
      srcDur: dur,
      shot: shotNum,
      prompt: spec.prompt || null,
      originalPrompt: spec.prompt || null,
    }, clipIdx);
    c.prompt = spec.prompt || null;
    c.originalPrompt = spec.prompt || null;
    persist();
    zoomFit(true);
    renderAll();
    refreshAt();
    emit('load', tl);
    if (window.NLEFrameEdit && typeof window.NLEFrameEdit.syncClipPrompt === 'function') {
      window.NLEFrameEdit.syncClipPrompt(true);
    }
    status(`Added ${c.label} to timeline (${dur.toFixed(1)}s)`);
    return c;
  }

  // ---------- audio graph ----------
  function ensureAudio() {
    if (audio) { if (audio.ctx.state === 'suspended') audio.ctx.resume(); return audio; }
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const master = ctx.createGain();
    const split = ctx.createChannelSplitter(2);
    const anL = ctx.createAnalyser(), anR = ctx.createAnalyser();
    anL.fftSize = anR.fftSize = 512;
    master.connect(split); master.connect(ctx.destination);
    split.connect(anL, 0); split.connect(anR, 1);
    const nodes = decks.map((d) => { const g = ctx.createGain(); ctx.createMediaElementSource(d.el).connect(g); g.connect(master); return { gain: g }; });
    // sounds on named rows pass a peak limiter, as in the export (mix_exact), so a busy moment does not crackle in the preview
    const safe = ctx.createDynamicsCompressor(), trim = ctx.createGain();
    safe.threshold.value = -1.5; safe.knee.value = 0; safe.ratio.value = 20; safe.attack.value = 0.001; safe.release.value = 0.06;
    trim.gain.value = 0.91;   // takes back the make-up gain the browser adds
    safe.connect(trim); trim.connect(master);
    audio = { ctx, master, safe, nodes, anL, anR, bufL: new Float32Array(512), bufR: new Float32Array(512) };
    audio.master.gain.value = ui.muted ? 0 : 1;
    return audio;
  }
  // solo is for listening only: never saved, never exported
  const soloed = (a) => !(ui.solo && ui.solo.size && M.hasRows(tl)) || ui.solo.has(M.rowOf(tl, a).id);
  function applyGain(deckIdx, clip, factor) { if (audio && clip) audio.nodes[deckIdx].gain.gain.value = ui.solo && ui.solo.size ? 0 : clip.volume * (factor == null ? 1 : factor); }
  function meterTick() {
    const set = (id, an, buf) => {
      an.getFloatTimeDomainData(buf);
      let p = 0; for (let i = 0; i < buf.length; i++) p = Math.max(p, Math.abs(buf[i]));
      const db = p > 0 ? 20 * Math.log10(p) : -90;
      root.meter[id].style.height = `${clamp((db + 48) / 48, 0, 1) * 100}%`;
    };
    if (audio && ui.playing) { set(0, audio.anL, audio.bufL); set(1, audio.anR, audio.bufR); }
    else { root.meter[0].style.height = root.meter[1].style.height = '0%'; }
  }

  // ---------- decks (A/B gapless video) ----------
  const seekEl = (v, t) => new Promise((res) => {
    if (Math.abs(v.currentTime - t) < 0.001 && v.readyState >= 2) return res();
    const done = () => { v.removeEventListener('seeked', done); clearTimeout(to); res(); };
    const to = setTimeout(done, 1500);
    v.addEventListener('seeked', done); v.currentTime = t;
  });
  async function loadDeck(d, clip, srcTime) {
    const url = mediaUrl(clipItem(clip));
    if (d.url !== url) {
      d.url = url; d.src = clip.src; d.el.src = url; d.el.load();
      await new Promise((res) => { const done = () => { d.el.removeEventListener('loadeddata', done); clearTimeout(to); res(); }; const to = setTimeout(done, 4000); d.el.addEventListener('loadeddata', done); });
    }
    if (d.url === url) d.clipId = clip.id;        // a newer load may have taken this deck while we awaited
    await seekEl(d.el, srcTime);
  }
  function present(i) {
    active = i; styleBlend(null);
    decks.forEach((d, k) => { d.el.classList.toggle('on', k === i); if (k !== i) d.el.pause(); });
  }
  const standby = () => 1 - active;

  /** Cross-fade the two decks while a transition runs. `inIdx` is the incoming deck; dissolve = incoming fades over the outgoing,
      dip to black = outgoing fades out, then incoming fades in. Audio always cross-fades linearly (same as the export's acrossfade). */
  let blendOn = false;
  function styleBlend(blend, inIdx, inClip) {
    blendOn = !!blend;
    if (!blend) { decks.forEach((d) => { d.el.style.opacity = ''; d.el.style.zIndex = ''; }); return; }
    const p = clamp(blend.progress, 0, 1), dip = blend.kind === 'fadeblack', out = decks[1 - inIdx].el, inn = decks[inIdx].el;
    out.style.zIndex = 1; inn.style.zIndex = 2;
    if (blend.kind === 'j_cut') {
      out.style.opacity = p >= 1 ? 0 : 1;
      inn.style.opacity = p >= 1 ? 1 : 0;
      applyGain(1 - inIdx, blend.from, 1.0);
      applyGain(inIdx, inClip, p);
    } else if (blend.kind === 'l_cut') {
      out.style.opacity = 0;
      inn.style.opacity = 1;
      applyGain(1 - inIdx, blend.from, 1 - p);
      applyGain(inIdx, inClip, 1.0);
    } else {
      out.style.opacity = dip ? Math.max(0, 1 - 2 * p) : 1;
      inn.style.opacity = dip ? Math.max(0, 2 * p - 1) : p;
      applyGain(1 - inIdx, blend.from, 1 - p);
      applyGain(inIdx, inClip, p);
    }
  }

  function applyMotionTransform(t, hit) {
    if (!decks || !decks.length || !decks[active]) return;
    const el = decks[active].el;
    if (!hit || !hit.clip || !hit.clip.motion) {
      if (el && el.style.transform) el.style.transform = '';
      return;
    }
    const m = hit.clip.motion;
    const dur = hit.end - hit.start;
    const p = dur > 0 ? clamp((t - hit.start) / dur, 0, 1) : 0;
    const ep = p * p * (3 - 2 * p); // smoothstep
    const z0 = m.zoom_start != null ? m.zoom_start : 1.0;
    const z1 = m.zoom_end != null ? m.zoom_end : 1.12;
    const x0 = m.pan_x_start || 0, x1 = m.pan_x_end || 0;
    const y0 = m.pan_y_start || 0, y1 = m.pan_y_end || 0;
    const curZ = z0 + (z1 - z0) * ep;
    const curX = x0 + (x1 - x0) * ep;
    const curY = y0 + (y1 - y0) * ep;
    el.style.transform = `scale(${curZ.toFixed(4)}) translate(${curX.toFixed(2)}%, ${curY.toFixed(2)}%)`;
    el.style.transformOrigin = 'center center';
  }

  function renderMonitorGPU(t, hit) {
    if (!window.NLEWebGPU || !window.NLEWebGPU.isSupported() || !hit || !hit.clip) return false;
    const activeDeck = decks[active];
    if (!activeDeck || !activeDeck.el) return false;

    const m = hit.clip.motion || {};
    const dur = hit.end - hit.start;
    const p = dur > 0 ? clamp((t - hit.start) / dur, 0, 1) : 0;
    const ep = p * p * (3 - 2 * p);

    const z0 = m.zoom_start != null ? m.zoom_start : 1.0;
    const z1 = m.zoom_end != null ? m.zoom_end : 1.12;
    const x0 = m.pan_x_start || 0, x1 = m.pan_x_end || 0;
    const y0 = m.pan_y_start || 0, y1 = m.pan_y_end || 0;
    const curZ = z0 + (z1 - z0) * ep;
    const curX = x0 + (x1 - x0) * ep;
    const curY = y0 + (y1 - y0) * ep;

    let transType = 0;
    let transProg = 0;
    let transEl = null;
    let sourceElement = activeDeck.el;
    if (hit.blend) {
      if (hit.blend.kind === 'fadeblack') {
        transType = 2;
        transProg = clamp(hit.blend.progress, 0, 1);
      } else if (hit.blend.kind === 'j_cut') {
        transType = 0;
        transProg = 0;
        const outDeck = decks[standby()];
        if (outDeck && outDeck.el) sourceElement = outDeck.el;
      } else if (hit.blend.kind === 'l_cut') {
        transType = 0;
        transProg = 0;
      } else {
        transType = 1;
        transProg = clamp(hit.blend.progress, 0, 1);
      }
      const o = decks[standby()];
      if (o && o.el) transEl = o.el;
    }

    return window.NLEWebGPU.renderFrame({
      sourceEl: sourceElement,
      transitionEl: transEl,
      zoom: curZ,
      panX: curX,
      panY: curY,
      progress: p,
      transitionType: transType,
      transitionProgress: transProg,
      fillPolicy: 1,
      aspectRatio: tl.aspect || '16:9',
    });
  }

  function updateMonitorVisuals(t, hit) {
    const gpuOk = renderMonitorGPU(t, hit);
    if (!gpuOk) {
      if (window.NLEWebGPU) window.NLEWebGPU.hide();
      applyMotionTransform(t, hit);
    }
  }

  /** Put the picture for timeline time t on screen (paused or while the clock is running). */
  async function show(t) {
    const tok = ++seekTok;
    const hit = M.locate(tl, t);
    updateOverlayImg(t);
    if (!hit) { return; }
    if (hit.blend) {                                   // inside a transition: both clips are on screen
      const inIdx = decks[active].clipId === hit.clip.id ? active : standby();
      await Promise.all([loadDeck(decks[inIdx], hit.clip, hit.srcTime), loadDeck(decks[1 - inIdx], hit.blend.from, hit.blend.fromSrc)]);
      if (tok !== seekTok) return;
      active = inIdx; styleBlend(hit.blend, inIdx, hit.clip);
      updateMonitorVisuals(t, hit);
      return;
    }
    const d = decks[active];
    if (d.clipId === hit.clip.id && d.url === mediaUrl(clipItem(hit.clip))) { await seekEl(d.el, hit.srcTime); }
    else {
      const sb = standby();
      await loadDeck(decks[sb], hit.clip, hit.srcTime);
      if (tok !== seekTok) return;
      present(sb);
    }
    if (blendOn) { styleBlend(null); decks[standby()].el.pause(); }
    applyGain(active, hit.clip);
    updateMonitorVisuals(t, hit);
  }

  function updateOverlayImg(t) {
    const o = tl.overlays.find((x) => t >= x.start && t < x.start + x.dur);
    const img = root.ovl;
    if (!o) { img.style.display = 'none'; img.removeAttribute('data-k'); return; }
    const url = mediaUrl({ src: o.src, kind: 'image' });
    if (img.getAttribute('data-k') !== url) { img.setAttribute('data-k', url); img.src = url; }
    img.style.display = 'block';
  }

  // ---------- transport ----------
  async function seek(t, keepPlaying) {
    ui.t = clamp(t, 0, total());
    if (ui.playing && !keepPlaying) pause();
    await show(ui.t);
    paintTime();
    if (ui.playing) { clockT0 = performance.now(); clockBase = ui.t; scheduleSounds(ui.t); }
  }
  const refreshAt = () => { ui.t = clamp(ui.t, 0, total()); show(ui.t).then(paintTime); };
  const step = (n) => seek(M.frame(ui.t, fps()) + n / fps());

  function play(rate) {
    if (!tl.clips.length) return;
    ensureAudio();
    if (ui.t >= total() - 1e-3) ui.t = ui.loopStart != null ? ui.loopStart : 0;
    ui.rate = rate || 1; ui.playing = true;
    clockT0 = performance.now(); clockBase = ui.t;
    const hit = M.locate(tl, ui.t);
    show(ui.t).then(() => {
      if (!ui.playing) return;
      const v = decks[active].el; v.playbackRate = clamp(hit.clip.speed * Math.max(ui.rate, 0.0625), 0.0625, 16); if (ui.rate > 0) v.play().catch(() => {});
      if (hit.blend && ui.rate > 0) { const o = decks[standby()].el; o.playbackRate = clamp(hit.blend.from.speed * ui.rate, 0.0625, 16); o.play().catch(() => {}); }
    });
    cancelAnimationFrame(raf); raf = requestAnimationFrame(tick);
    scheduleSounds(ui.t);
    root.playBtn.textContent = '⏸'; root.playBtn.classList.add('on');
  }
  function pause() {
    ui.playing = false; cancelAnimationFrame(raf);
    stopSounds();
    decks.forEach((d) => d.el.pause());
    root.playBtn.textContent = '▶'; root.playBtn.classList.remove('on');
    paintTime(); meterTick();
  }
  const togglePlay = () => (ui.playing ? pause() : play(1));
  function shuttle(dir) { // J / K / L like Resolve & Premiere: repeated press speeds up
    if (!ui.playing || Math.sign(ui.rate) !== dir) return play(dir);
    ui.rate = clamp(ui.rate * 2, -8, 8); clockT0 = performance.now(); clockBase = ui.t; scheduleSounds(ui.t);
    const v = decks[active].el; const hit = M.locate(tl, ui.t); if (hit && dir > 0) v.playbackRate = clamp(hit.clip.speed * ui.rate, 0.0625, 16);
  }

  function tick(now) {
    if (!ui.playing) return;
    let t = clockBase + ((now - clockT0) / 1000) * ui.rate;
    const end = ui.outPlay != null ? ui.outPlay : total();
    if (t >= end || t < 0) {
      if (ui.loop && t >= end) { seek(ui.loopStart || 0, true).then(() => { if (ui.playing) decks[active].el.play().catch(() => {}); }); raf = requestAnimationFrame(tick); return; }
      ui.t = clamp(t, 0, total()); pause(); return;
    }
    ui.t = t;
    const hit = M.locate(tl, t);
    if (hit) {
      const d = decks[active];
      if (ui.rate < 0) { if (now - lastBoundaryCheck > 90) { lastBoundaryCheck = now; show(t); } }
      else if (d.clipId !== hit.clip.id) { if (!switching) switchTo(hit, t); }
      else {
        if (d.el.paused && ui.rate > 0) d.el.play().catch(() => {});
        if (Math.abs(d.el.currentTime - hit.srcTime) > 0.3) d.el.currentTime = hit.srcTime;     // drift correction
        if (hit.blend) {
          const o = decks[standby()];                  // the outgoing clip keeps playing until the transition ends
          if (o.clipId === hit.blend.from.id) {
            if (o.el.paused && ui.rate > 0) o.el.play().catch(() => {});
            if (Math.abs(o.el.currentTime - hit.blend.fromSrc) > 0.3) o.el.currentTime = hit.blend.fromSrc;
          }
          styleBlend(hit.blend, active, hit.clip);
        } else {
          if (blendOn) { styleBlend(null); decks[standby()].el.pause(); }
          const nxt = tl.clips[hit.index + 1];
          if (nxt && hit.end - t < 2.5 && decks[standby()].clipId !== nxt.id) loadDeck(decks[standby()], nxt, nxt.in);   // preload next clip
        }
      }
      updateOverlayImg(t);
      updateMonitorVisuals(t, hit);
    }
    paintTime(); meterTick();
    raf = requestAnimationFrame(tick);
  }
  let switching = false;
  async function switchTo(hit, t) {
    switching = true;
    try {
      const sb = standby(), d = decks[sb];
      if (d.clipId !== hit.clip.id) await loadDeck(d, hit.clip, hit.srcTime);
      else if (Math.abs(d.el.currentTime - hit.srcTime) > 0.1) d.el.currentTime = hit.srcTime;
      d.el.playbackRate = clamp(hit.clip.speed * Math.max(ui.rate, 0.0625), 0.0625, 16);
      if (hit.blend) { active = sb; styleBlend(hit.blend, sb, hit.clip); }       // keep the outgoing deck playing under the fade
      else { present(sb); applyGain(sb, hit.clip); }
      if (ui.playing) d.el.play().catch(() => {});
    } finally { switching = false; }
  }

  // ---------- painting ----------
  function paintTime() {
    root.tc.firstChild.nodeValue = M.toTimecode(ui.t, fps());
    root.tcTotal.textContent = `/ ${M.toTimecode(total(), fps())}`;
    const x = tToX(ui.t);
    root.playhead.style.left = `${x}px`;
    const hit = M.locate(tl, ui.t);
    root.badge.textContent = hit ? `${hit.clip.label} · f${Math.round((hit.srcTime) * fps())}` : '';
    if (ui.playing) { const sc = root.scroll, vx = x - sc.scrollLeft; if (vx > sc.clientWidth - 30 || vx < 0) sc.scrollLeft = Math.max(0, x - sc.clientWidth * 0.15); }
    emit('time', ui.t);
  }

  function renderRuler() {
    const r = root.ruler; r.innerHTML = '';
    const w = parseFloat(root.content.style.width);
    // pick a tick step that keeps labels >= 70px apart
    const steps = [1 / fps(), 2 / fps(), 5 / fps(), 0.25, 0.5, 1, 2, 5, 10, 30, 60, 120, 300];
    const stepT = steps.find((s) => s * ui.pps >= 70) || 300;
    for (let t = 0; t * ui.pps < w; t += stepT) {
      const tick = el('div', 'nle-tick'); tick.style.left = `${tToX(t)}px`; tick.style.height = '10px';
      tick.innerHTML = `<span>${stepT < 1 ? M.toTimecode(t, fps()).slice(3) : M.toTimecode(t, fps()).slice(0, 8)}</span>`; r.appendChild(tick);
    }
    const minor = stepT / 5;
    if (minor * ui.pps >= 8) for (let t = 0; t * ui.pps < w; t += minor) { const m = el('div', 'nle-tick'); m.style.left = `${tToX(t)}px`; m.style.height = '4px'; r.appendChild(m); }
    tl.markers.forEach((mk) => { const d = el('div', 'nle-marker'); d.style.left = `${tToX(mk.t)}px`; d.title = `${mk.label || 'Marker'} — ${M.toTimecode(mk.t, fps())} (dbl-click to delete)`; d.ondblclick = (e) => { e.stopPropagation(); edit(() => M.removeMarker(tl, mk.id)); }; d.onmousedown = (e) => e.stopPropagation(); d.onclick = () => seek(mk.t); r.appendChild(d); });
  }

  function renderInOut() {
    const b = root.inout;
    if (tl.inPoint == null && tl.outPoint == null) {
      if (b) b.style.display = 'none';
    } else {
      const a = tl.inPoint == null ? 0 : tl.inPoint, z = tl.outPoint == null ? total() : tl.outPoint;
      if (b) Object.assign(b.style, { display: 'block', left: `${tToX(a)}px`, width: `${tToX(Math.max(0, z - a))}px` });
    }
    if (window.NLEFrameEdit && typeof window.NLEFrameEdit.updateRangeDisplay === 'function') {
      window.NLEFrameEdit.updateRangeDisplay();
    }
    emit('inout', { inPoint: tl.inPoint, outPoint: tl.outPoint });
  }

  function desiredCount(c) {
    const m = meta[c.src] || {}; const aspect = m.width && m.height ? m.width / m.height : 1;
    const tileW = H.v1 * aspect;
    const fullW = (c.srcDur / c.speed) * ui.pps;                        // pixel width of the entire source at this zoom
    const frames = Math.max(1, Math.round(c.srcDur * (m.fps || fps())));
    const ladder = [4, 8, 16, 32, 64, 128, 240];
    const need = Math.ceil(fullW / tileW);
    return Math.min(frames, ladder.find((n) => n >= need) || 240);
  }
  function applyFilm(node, c) {
    const best = (meta[c.src] || {}).best;
    if (!best) { node.style.backgroundImage = ''; return; }
    const fullW = (c.srcDur / c.speed) * ui.pps;
    Object.assign(node.style, { backgroundImage: `url("${best.url}")`, backgroundSize: `${fullW}px 100%`, backgroundPosition: `${-(c.in / c.speed) * ui.pps}px 0` });
  }
  const filmTimers = {};
  function ensureFilm(c) {
    const count = desiredCount(c), m = meta[c.src] || (meta[c.src] = {});
    if (m.best && m.best.count === count && m.best.v === c.version) return;
    clearTimeout(filmTimers[c.src]);
    filmTimers[c.src] = setTimeout(() => {
      const url = apiUrl('/media/filmstrip', { file: c.src, count, height: 72, v: c.version || 0 });
      const img = new Image();
      img.onload = () => { m.best = { count, url, v: c.version }; root.v1.querySelectorAll(`.nle-clip[data-src="${CSS.escape(c.src)}"]`).forEach((n) => { const cl = M.byId(tl, n.dataset.id); if (cl) applyFilm(n.firstChild, cl); }); };
      img.src = url;
    }, 120);
  }
  async function ensurePeaks(c) {
    const m = meta[c.src] || (meta[c.src] = {});
    if (m.peaks !== undefined || m.peaksPending) return;
    m.peaksPending = true;
    try { m.peaks = (await (await fetch(apiUrl('/media/waveform', { file: c.src, bins: 600, v: c.version || 0 }))).json()).peaks || []; } catch (e) { m.peaks = []; }
    m.peaksPending = false; renderAudio();
  }
  function drawWave(canvas, c) {
    const peaks = (meta[c.src] || {}).peaks || [];
    const w = canvas.width = Math.max(2, Math.min(6000, Math.round(canvas.parentNode.clientWidth))), h = canvas.height = H.a1 - 6;
    const g = canvas.getContext('2d'); g.clearRect(0, 0, w, h);
    if (!peaks.length) return;
    const mid = h / 2;
    g.strokeStyle = 'rgba(70, 214, 163, 0.2)';
    g.lineWidth = 1;
    g.beginPath(); g.moveTo(0, mid); g.lineTo(w, mid); g.stroke();

    const grad = g.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, '#38bdf8');
    grad.addColorStop(0.5, '#46d6a3');
    grad.addColorStop(1, '#38bdf8');
    g.fillStyle = grad;

    const a = (c.in / c.srcDur) * peaks.length, z = (c.out / c.srcDur) * peaks.length;
    for (let x = 0; x < w; x++) {
      const i = Math.floor(a + (x / w) * (z - a));
      const p = Math.min(1, (peaks[i] || 0) * c.volume * 1.4);
      const bh = Math.max(1, p * (h / 2) * 0.95);
      g.fillRect(x, mid - bh, 1, bh * 2);
    }
  }

  function renderAudio() {
    const lane = root.a1; lane.innerHTML = '';
    M.layout(tl).forEach(({ clip, start, end, overlap }) => {
      const isSel = ui.sel && ui.sel.id === clip.id;
      const isJ = clip.transition === 'j_cut';
      const isL = clip.transition === 'l_cut';
      const d = el('div', 'nle-clip audio' + (isSel ? ' sel' : '') + (isJ ? ' j-cut' : '') + (isL ? ' l-cut' : ''));
      Object.assign(d.style, { left: `${tToX(start)}px`, width: `${Math.max(2, tToX(end - start))}px` });
      let badge = '';
      if (isJ) badge = ` <span class="nle-split-badge j">✂️ J-Cut -${overlap.toFixed(1)}s</span>`;
      else if (isL) badge = ` <span class="nle-split-badge l">✂️ L-Cut +${overlap.toFixed(1)}s</span>`;
      d.innerHTML = `<canvas></canvas><div class="lbl">${clip.label} · ${Math.round(clip.volume * 100)}%${badge}</div>`;
      d.onclick = () => select({ type: 'clip', id: clip.id });
      lane.appendChild(d); drawWave(d.firstChild, clip); ensurePeaks(clip);
    });
  }


  // ---------- A2-A4: library sounds (Audio Studio) on the timeline ----------
  const sndPeaks = {}, sndBufs = {};
  let sndNodes = [];
  async function ensureSndPeaks(a) {
    const k = `${a.sound}:${a.version}`;
    if (sndPeaks[k]) return;
    sndPeaks[k] = { peaks: [], dur: a.srcDur };
    try { const p = await (await fetch(`${LIB}/sounds/${encodeURIComponent(a.sound)}/peaks?v=${a.version}&bins=2000`)).json(); sndPeaks[k] = { peaks: p.peaks || [], dur: p.duration || a.srcDur }; renderSounds(); emit('peaks'); }
    catch (e) { /* drawn without a waveform */ }
  }
  function drawSndWave(cv, a, color) {
    const w = Math.max(1, Math.round(cv.clientWidth)), hh = Math.max(1, Math.round(cv.clientHeight)); cv.width = w; cv.height = hh;
    const p = sndPeaks[`${a.sound}:${a.version}`], g = cv.getContext('2d'); g.clearRect(0, 0, w, hh);
    if (!p || !p.peaks.length || !window.AudioModel) return;
    const bars = window.AudioModel.peaksToBars(p.peaks, w, a.in / p.dur, a.out / p.dur), gain = Math.pow(10, a.gain_db / 20), mid = hh / 2;
    g.fillStyle = color; g.globalAlpha = 0.85;
    for (let i = 0; i < w; i++) { const t = (i / w) * (a.out - a.in), f = Math.min(1, a.fadeIn ? t / a.fadeIn : 1, a.fadeOut ? (a.out - a.in - t) / a.fadeOut : 1); const v = Math.max(0.5, Math.min(1, bars[i] * gain * f) * mid * 0.9); g.fillRect(i, mid - v, 1, v * 2); }
  }
  function renderSounds() {
    if (!root.snd) return;
    SND.forEach((T) => {
      const muted = M.trackMuted(tl, T.track);
      const lane = root.snd[T.track]; lane.innerHTML = '';
      lane.classList.toggle('muted', muted);
      const btn = root.sndMute[T.track]; if (btn) btn.classList.toggle('on', muted);
      (tl.audio || []).filter((a) => a.track === T.track).forEach((a) => {
        const d = el('div', `nle-clip snd${ui.sel && ui.sel.id === a.id ? ' sel' : ''}`);
        d.dataset.id = a.id; d.style.setProperty('--sc', T.color);
        Object.assign(d.style, { left: `${tToX(a.start)}px`, width: `${Math.max(4, tToX(a.out - a.in))}px` });
        d.innerHTML = `<canvas></canvas><div class="lbl"></div><div class="nle-handle l" data-edge="l"></div><div class="nle-handle r" data-edge="r"></div>`;
        d.querySelector('.lbl').textContent = `${a.label}${a.gain_db ? ` · ${a.gain_db > 0 ? '+' : ''}${a.gain_db} dB` : ''}`;
        lane.appendChild(d); drawSndWave(d.firstChild, a, T.color); ensureSndPeaks(a);
      });
    });
  }
  function bindSounds() {
    SND.forEach((T) => root.snd[T.track].addEventListener('pointerdown', (e) => {
      const node = e.target.closest('.nle-clip');
      if (!node) { if (!e.ctrlKey && !e.metaKey) select(null); return; }
      const a = (tl.audio || []).find((x) => x.id === node.dataset.id);
      if (!a) return;
      e.preventDefault();
      if (ui.tool === 'blade') { const t = M.frame(timeAtEvent(e), fps()); edit(() => M.splitSound(tl, a.id, t)); return; }
      ui.sel = { type: 'snd', id: a.id }; ui.selIds.clear(); ui.selIds.add(a.id); renderAll();
      hist.checkpoint();
      const edge = e.target.dataset.edge, t0 = timeAtEvent(e), s0 = a.start, end0 = M.soundEnd(a), out0 = a.out;
      drag(e, (ev) => {
        const dt = timeAtEvent(ev) - t0;
        if (edge === 'r') M.updateSound(tl, a.id, { out: out0 + (snapT(end0 + dt, [end0]) - end0) });
        else if (edge === 'l') M.trimSoundStart(tl, a.id, snapT(s0 + dt, [s0]));
        else {   // move: snap the start, or the end if that is the one near an edit point
          const ns = Math.max(0, s0 + dt), len = a.out - a.in, ss = snapT(ns, [s0]), se = snapT(ns + len, [end0]) - len;
          M.updateSound(tl, a.id, { start: M.frame(ss !== ns ? ss : se, fps()) });
        }
        renderAll();
      }, () => { persist(); if (ui.playing) scheduleSounds(ui.t); });
    }));
  }
  function bindSoundDrops() {   // a sound dragged from the Media Pool Sounds bin lands on the lane under the pointer, at the pointer's time
    SND.forEach((T) => {
      const lane = root.snd[T.track];
      lane.addEventListener('dragover', (e) => { if (e.dataTransfer.types.includes('application/x-pf-sound')) { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; lane.classList.add('drop'); } });
      lane.addEventListener('dragleave', () => lane.classList.remove('drop'));
      lane.addEventListener('drop', (e) => {
        lane.classList.remove('drop');
        const raw = e.dataTransfer.getData('application/x-pf-sound'); if (!raw) return;
        e.preventDefault();
        let spec; try { spec = JSON.parse(raw); } catch (err) { return; }
        const r = addSound(spec, { start: snapT(Math.max(0, timeAtEvent(e))), track: T.track });
        if (r && r.error) status(r.error);
      });
    });
  }
  function toggleTrackMute(track) {
    edit(() => M.toggleTrack(tl, track));
    if (ui.playing) scheduleSounds(ui.t);
  }

  // playback: each sound decoded once into an AudioBuffer, scheduled on the shared context at the playhead; music ducks under voice (-10 dB)
  async function sndBuffer(a) {
    const k = `${a.sound}:${a.version}`;
    if (!sndBufs[k]) sndBufs[k] = fetch(`${LIB}/sounds/${encodeURIComponent(a.sound)}/file?v=${a.version}`).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.arrayBuffer(); }).then((b) => ensureAudio().ctx.decodeAudioData(b)).catch((e) => { delete sndBufs[k]; throw e; });
    return sndBufs[k];
  }
  function stopSounds() { sndNodes.forEach((n) => { try { n.src.stop(); } catch (e) { /* not started */ } n.src.disconnect(); n.chain.forEach((x) => x.disconnect()); }); sndNodes = []; }
  /** Volume curve, tone and left/right of a sound (Sound page): nodes from the source to its volume node. The export does the same in timeline_mix.py. */
  function soundShape(ctx, a, from, at) {
    const chain = [], add = (n) => { if (chain.length) chain[chain.length - 1].connect(n); chain.push(n); return n; };
    M.toneFilters(a).forEach((f) => { const n = add(ctx.createBiquadFilter()); n.type = f.type; n.frequency.value = f.freq; n.gain.value = f.gain; if (f.type === 'lowpass') n.Q.value = -3.0103; });
    if (a.curve) {
      const g = add(ctx.createGain()).gain, lin = (v) => Math.pow(10, v / 20), t0 = a.start - a.in, off = from - t0;   // curve times are inside the file
      g.setValueAtTime(lin(M.curveAt(a, off)), at(from));
      a.curve.forEach(([t, v]) => { if (t > off) g.exponentialRampToValueAtTime(lin(v), at(t0 + t)); });
    }
    if (a.pan) {
      const two = add(ctx.createGain()); two.channelCount = 2; two.channelCountMode = 'explicit';   // one-channel sounds go to both sides first
      const split = ctx.createChannelSplitter(2), merge = ctx.createChannelMerger(2), sides = M.panGains(a.pan).map((v) => { const g = ctx.createGain(); g.gain.value = v; return g; });
      two.connect(split); sides.forEach((g, i) => { split.connect(g, i); g.connect(merge, 0, i); });
      chain.push(split, ...sides, merge);
    }
    return chain;
  }
  let schedTok = 0;
  async function scheduleSounds(t) {
    stopSounds();
    const tok = ++schedTok;
    if (!ui.playing || ui.rate !== 1 || !(tl.audio || []).length) return;
    const A = ensureAudio(), withRows = M.hasRows(tl), duckLine = withRows ? M.duckPoints(tl) : [];   // with rows the export mixes exactly this (mix_exact)
    const items = tl.audio.filter((a) => M.audible(tl, a) && soloed(a) && M.soundEnd(a) > t);
    const voice = items.filter((a) => a.track === 'voice').map((a) => [a.start, M.soundEnd(a)]);
    const clipVoice = (tl.clips || []).filter((c) => c.prompt && (c.prompt.includes('speak') || c.prompt.includes('says') || c.prompt.includes(':') || c.voice)).map((c) => {
      const loc = M.layout(tl).find((l) => l.clip.id === c.id);
      return loc ? [loc.start, loc.end] : null;
    }).filter(Boolean);
    const allVoice = [...voice, ...clipVoice];
    const bufs = await Promise.all(items.map((a) => sndBuffer(a).catch(() => null)));
    if (tok !== schedTok || !ui.playing) return;
    const now = A.ctx.currentTime + 0.03, t1 = clockBase + ((performance.now() - clockT0) / 1000) * ui.rate + 0.03;   // where the picture will be when these start
    items.forEach((a, i) => {
      const buf = bufs[i]; if (!buf) return;
      const len = a.out - a.in, from = Math.max(t1, a.start), off = a.in + (from - a.start), when = now + (from - t1), base = Math.pow(10, M.soundGain(tl, a) / 20);
      if (off >= a.out) return;
      const src = A.ctx.createBufferSource(), g = A.ctx.createGain(); src.buffer = buf;
      const shape = withRows ? soundShape(A.ctx, a, from, (tt) => when + (tt - from)) : [];
      if (shape.length) { src.connect(shape[0]); shape[shape.length - 1].connect(g); } else src.connect(g);
      const duck = a.track === 'music' && duckLine.length ? A.ctx.createGain() : null;
      const to = withRows ? A.safe : A.master;
      if (duck) { g.connect(duck); duck.connect(to); } else g.connect(to);
      const at = (tt) => when + (tt - from);   // timeline time -> context time
      const env = (tt) => { const x = tt - a.start; return Math.max(0, Math.min(1, a.fadeIn ? x / a.fadeIn : 1, a.fadeOut ? (len - x) / a.fadeOut : 1)); };
      g.gain.setValueAtTime(base * env(from), when);
      if (a.fadeIn && from < a.start + a.fadeIn) g.gain.linearRampToValueAtTime(base, at(a.start + a.fadeIn));
      if (duck) { duck.gain.setValueAtTime(M.levelAt(duckLine, from), when); duckLine.forEach(([p, v]) => { if (p > from) duck.gain.linearRampToValueAtTime(v, at(p)); }); }
      if (a.track === 'music' && !withRows) allVoice.forEach(([v0, v1]) => {   // -8 dB ducking (0.398) with smooth 0.25s attack and 0.40s release
        if (v1 <= from || v0 >= a.start + len) return;
        g.gain.setValueAtTime(base, Math.max(when, at(v0 - 0.25))); g.gain.linearRampToValueAtTime(base * 0.398, Math.max(when, at(v0)));
        g.gain.setValueAtTime(base * 0.398, Math.max(when, at(v1))); g.gain.linearRampToValueAtTime(base, Math.max(when, at(v1 + 0.40)));
      });
      if (a.fadeOut) { const fs = a.start + len - a.fadeOut; if (fs > from) g.gain.setValueAtTime(base, at(fs)); g.gain.linearRampToValueAtTime(0, at(a.start + len)); }
      src.start(when, off, a.out - off);
      sndNodes.push({ src, chain: [...shape, g, ...(duck ? [duck] : [])] });
    });
  }

  /** Quick Audio page -> timeline: replace the sounds an earlier send from the same plan put there, then place each item. */
  function placeSounds(origin, items) {
    if (!ui.jobId || !tl.clips.length) return { error: 'Open a project with clips in the Video Studio first.' };
    edit(() => {
      tl.audio = (tl.audio || []).filter((a) => a.origin !== origin);
      items.forEach((it) => {
        const track = it.kind === 'voice' || it.kind === 'music' ? it.kind : 'effect';
        const a = M.addSound(tl, { sound: it.sound, version: it.version, label: it.label, track, duration: it.duration, start: it.start, origin });
        M.updateSound(tl, a.id, { in: it.in, out: it.out, gain_db: it.gain_db, fadeIn: it.fade_in, fadeOut: it.fade_out });
        a.start = Math.max(0, it.start);   // the mixer's exact place (hit frame minus the take's onset), not frame-rounded
      });
      ui.sel = null;
    });
    status(`Placed ${items.length} sound(s) from the Audio page on A2-A4. Sending again replaces them.`);
    return { count: items.length };
  }

  /** Spoken script lines (library voice sounds, in order) -> A2 Voice: back to back, or one line per picture cut. Returns how many lines run into the next. */
  function placeNarration(sounds, o) {
    if (!ui.jobId || !tl.clips.length) return { error: 'Open a project with clips in the Video Studio first.' };
    const mode = o && o.mode === 'per_cut' ? 'per_cut' : 'sequential';
    const at = M.layout(tl).map((l) => l.start).slice(1);   // the picture cuts (the first clip starts at 0)
    const start = mode === 'per_cut' ? 0 : ui.t;
    const pos = M.placeLines(sounds.map((s) => s.duration_s), { mode, start, gap: o && o.gap, cuts: at });
    const items = sounds.map((s, i) => ({ sound: s.id, version: s.current, label: s.name, kind: 'voice', duration: s.duration_s, start: pos[i].start,
      in: 0, out: s.duration_s, gain_db: 0, fade_in: 0, fade_out: 0 }));
    placeSounds(`script:${Date.now()}`, items);
    const over = pos.filter((p) => p.over > 0.05).length;
    const few = mode === 'per_cut' && at.length + 1 < items.length ? ` (the timeline has ${at.length + 1} picture(s) for ${items.length} lines, so the extra lines follow the last one)` : '';
    status(`Placed ${items.length} spoken line(s) on A2 Voice${few}${over ? `; ${over} run into the next line, so move the lines or use a faster pace` : ''}.`);
    return { count: items.length, over };
  }

  /** Audio Studio -> Video Studio: put a library sound on its track at the playhead. */
  function addSound(spec, where) {
    if (!ui.jobId || !tl.clips.length) return { error: 'Open a project with clips in the Video Studio first, then send the sound again.' };
    const track = (where && where.track) || (spec.kind === 'voice' || spec.kind === 'music' ? spec.kind : 'effect');
    const start = where && where.start != null ? where.start : ui.t;
    let a;
    edit(() => { a = M.addSound(tl, { sound: spec.sound, version: spec.version, label: spec.label, track, duration: spec.duration, start, url: spec.url }); ui.sel = { type: 'snd', id: a.id }; });
    status(`Added "${a.label}" to ${SND.find((x) => x.track === track).name} ${SND.find((x) => x.track === track).label} at ${M.toTimecode(a.start, fps())}.`);
    return { item: a };
  }

  function renderAll() {
    if (!Array.isArray(tl.audio)) tl.audio = [];   // timelines saved before the sound tracks
    const T = Math.max(total(), ...tl.audio.map((a) => M.soundEnd(a)));
    const w = Math.max(root.scroll.clientWidth, tToX(T) + 160);
    root.content.style.width = `${w}px`;
    renderRuler(); renderInOut();
    // ----- V1
    const lane = root.v1;
    const seen = new Set();
    M.layout(tl).forEach(({ clip, start, end, overlap }, i) => {
      seen.add(clip.id);
      let d = lane.querySelector(`[data-id="${clip.id}"]`);
      if (!d) {
        d = el('div', 'nle-clip', '<div class="nle-film"></div><div class="lbl"></div><div class="spd"></div><div class="nle-trans"></div><div class="nle-handle l" data-edge="in"></div><div class="nle-handle r" data-edge="out"></div>');
        d.dataset.id = clip.id; lane.appendChild(d);
      }
      d.dataset.src = clip.src;
      d.classList.toggle('sel', !!ui.sel && ui.sel.id === clip.id);
      d.classList.toggle('multi-sel', !!(ui.selIds && ui.selIds.has(clip.id)));
      Object.assign(d.style, { left: `${tToX(start)}px`, width: `${Math.max(4, tToX(end - start))}px` });
      const hasGrade = !!(clip.grade && window.NLEGrade && !window.NLEGrade.isIdentity(clip.grade));
      const hasFx = !!(clip.fusion && window.NLEFusionGraph && !window.NLEFusionGraph.isIdentity(clip.fusion));
      const fxTag = (hasGrade ? ' 🎨' : '') + (hasFx ? ' ✨' : '');
      d.querySelector('.lbl').textContent = `${clip.label}${fxTag} · ${(end - start).toFixed(2)}s`;
      d.querySelector('.spd').textContent = clip.speed !== 1 ? `${clip.speed}×${clip.speed < 1 ? ' Slow' : ''}` : '';
      const tb = d.querySelector('.nle-trans');
      tb.style.display = overlap > 0 ? 'block' : 'none';
      tb.style.width = `${tToX(overlap)}px`;
      tb.className = `nle-trans ${clip.transition === 'fadeblack' ? 'dip' : (clip.transition === 'j_cut' ? 'j-cut' : (clip.transition === 'l_cut' ? 'l-cut' : ''))}`;
      let transTitle = `${overlap.toFixed(2)}s`;
      if (clip.transition === 'fadeblack') transTitle = `Dip to black ${transTitle}`;
      else if (clip.transition === 'j_cut') transTitle = `✂️ J-Cut (Audio leads by ${transTitle})`;
      else if (clip.transition === 'l_cut') transTitle = `✂️ L-Cut (Audio trails by ${transTitle})`;
      else transTitle = `Cross dissolve ${transTitle}`;
      tb.title = overlap > 0 ? transTitle : '';
      applyFilm(d.firstChild, clip); ensureFilm(clip);
    });
    lane.querySelectorAll('.nle-clip').forEach((n) => { if (!seen.has(n.dataset.id)) n.remove(); });
    // ----- V2 overlays
    root.v2.innerHTML = '';
    tl.overlays.forEach((o) => {
      const isSel = ui.sel && ui.sel.id === o.id;
      const isMulti = ui.selIds && ui.selIds.has(o.id);
      const d = el('div', 'nle-clip ovl' + (isSel ? ' sel' : '') + (isMulti ? ' multi-sel' : ''), `<div class="lbl">${o.label}</div><div class="nle-handle l" data-edge="l"></div><div class="nle-handle r" data-edge="r"></div>`);
      Object.assign(d.style, { left: `${tToX(o.start)}px`, width: `${Math.max(6, tToX(o.dur))}px`, backgroundImage: `url("${mediaUrl({ src: o.src, kind: 'image' })}")` });
      d.dataset.id = o.id; root.v2.appendChild(d);
    });
    renderAudio(); renderSounds(); paintTime(); renderInspector();
    root.zoom.value = Math.log(ui.pps / ZOOM_MIN) / Math.log(ZOOM_MAX / ZOOM_MIN) * 1000;
    root.undo.disabled = !hist.canUndo; root.redo.disabled = !hist.canRedo;
    root.tl.classList.toggle('blade', ui.tool === 'blade');
    root.toolSel.classList.toggle('on', ui.tool === 'select'); root.toolBlade.classList.toggle('on', ui.tool === 'blade');
    root.snapBtn.classList.toggle('on', ui.snap); root.loopBtn.classList.toggle('on', ui.loop);
    const canMerge = (ui.selIds && ui.selIds.size >= 2) || (tl.inPoint != null && tl.outPoint != null && tl.outPoint > tl.inPoint);
    if (root.mergeBtn) {
      root.mergeBtn.classList.toggle('can-merge', canMerge);
      root.mergeBtn.title = canMerge ? 'Merge selected frames / clips (Ctrl+M)' : 'Select 2+ adjacent clips or mark In/Out range to merge';
    }
    emit('render');
  }

  function renderInspector() {
    const c = selClip(), o = selOvl(), snd = selSnd(), i = root.insp;
    if (snd) {
      const T = SND.find((x) => x.track === snd.track), len = snd.out - snd.in;
      i.innerHTML = `<span><b></b> · ${T.name} ${T.label} · ${M.toTimecode(snd.start, fps())} · ${len.toFixed(2)} s</span>
        <label>Gain <input type="range" id="inspSG" min="-40" max="12" step="0.5" value="${snd.gain_db}"> <span id="inspSGL">${snd.gain_db} dB</span></label>
        <label>Fade in <input type="number" id="inspSFI" min="0" max="${(len / 2).toFixed(2)}" step="0.1" value="${snd.fadeIn}"> s</label>
        <label>Fade out <input type="number" id="inspSFO" min="0" max="${(len / 2).toFixed(2)}" step="0.1" value="${snd.fadeOut}"> s</label>
        <span class="grow" style="flex:1"></span>
        <button class="nle-btn" id="inspSNew" hidden></button>
        <button class="nle-btn" id="inspSEdit" title="Open this sound in the Audio Studio editor">Edit in Audio Studio</button>
        <button class="nle-btn" id="inspSDel">🗑 Remove</button>`;
      i.querySelector('b').textContent = snd.label;
      const g = $('#inspSG', i);
      g.onpointerdown = () => hist.checkpoint();
      g.oninput = () => { M.updateSound(tl, snd.id, { gain_db: +g.value }); $('#inspSGL', i).textContent = `${snd.gain_db} dB`; renderSounds(); };
      g.onchange = () => { persist(); if (ui.playing) scheduleSounds(ui.t); };
      $('#inspSFI', i).onchange = (e) => edit(() => M.updateSound(tl, snd.id, { fadeIn: +e.target.value }));
      $('#inspSFO', i).onchange = (e) => edit(() => M.updateSound(tl, snd.id, { fadeOut: +e.target.value }));
      $('#inspSDel', i).onclick = () => edit(() => { M.removeSound(tl, snd.id); ui.sel = null; });
      fetch(`${LIB}/sounds/${encodeURIComponent(snd.sound)}`).then((r) => (r.ok ? r.json() : null)).then((s) => {   // edited since it was placed? offer the newer take
        const b = $('#inspSNew', i);
        if (!s || !b || !selSnd() || selSnd().id !== snd.id || s.current === snd.version) return;
        b.hidden = false; b.textContent = `Update to latest (v${s.current})`; b.title = `Placed v${snd.version}; the Audio Studio has v${s.current}. This resets the trim to the whole new take.`;
        b.onclick = () => edit(() => M.useSoundVersion(tl, snd.id, s.current, s.duration_s));
      }).catch(() => {});
      $('#inspSEdit', i).onclick = () => { if (typeof window.switchTab === 'function') window.switchTab('audio'); if (window.SoundEditor) window.SoundEditor.open().then(() => window.SoundEditor.openSound(snd.sound)); };
      return;
    }
    if (!c && !o) { i.innerHTML = `<span>Select a clip · <b>${tl.clips.length}</b> clips · ${M.toTimecode(total(), fps())} · ${fps()} fps</span>`; return; }
    if (o) { i.innerHTML = `<span>Edited-frame overlay <b>${o.label}</b> · start ${M.toTimecode(o.start, fps())} · ${o.dur.toFixed(2)} s</span><button class="nle-btn" id="inspDel">🗑 Remove overlay</button>`; $('#inspDel', i).onclick = () => edit(() => { M.removeOverlay(tl, o.id); ui.sel = null; }); return; }
    const dur = M.clipDur(c);
    const pText = c.prompt ? c.prompt.replace(/</g, '&lt;').replace(/>/g, '&gt;') : 'No prompt recorded';
    const m = c.motion || { camera_preset: 'none', zoom_start: 1.0, zoom_end: 1.0, pan_x_start: 0, pan_x_end: 0, pan_y_start: 0, pan_y_end: 0, easing: 'smoothstep' };
    const curPreset = m.camera_preset || 'none';
    const zStart = m.zoom_start != null ? m.zoom_start : 1.0;
    const zEnd = m.zoom_end != null ? m.zoom_end : 1.0;
    const panEnd = m.pan_x_end || 0;
    const easing = m.easing || 'smoothstep';

    i.innerHTML = `<span>Inspector: <b>${c.label}</b> · ${dur.toFixed(2)}s · src ${M.toTimecode(c.in, fps()).slice(3)}–${M.toTimecode(c.out, fps()).slice(3)}</span>
      <label>Speed <input type="number" id="inspSpeed" min="0.25" max="4" step="0.05" value="${c.speed}">×</label>
      <label>Volume <input type="range" id="inspVol" min="0" max="2" step="0.05" value="${c.volume}"> <span id="inspVolL">${Math.round(c.volume * 100)}%</span></label>
      <label title="How this clip joins the previous one. A transition overlaps both clips, so the timeline gets shorter by its length.">Transition in
        <select id="inspTrans" ${tl.clips[0] === c ? 'disabled' : ''}>
          <option value="cut">Cut</option>
          <option value="dissolve">Cross dissolve</option>
          <option value="fadeblack">Dip to black</option>
          <option value="j_cut">✂️ J-Cut (Audio leads video)</option>
          <option value="l_cut">✂️ L-Cut (Audio trails video)</option>
        </select>
        <input type="number" id="inspTD" min="0.1" max="3" step="0.1" value="${c.transDur || M.DEFAULT_TRANS}" ${c.transition && c.transition !== 'cut' ? '' : 'disabled'}> s</label>
      <span class="grow" style="flex:1"></span>
      <button class="nle-btn" id="inspRegen">🔄 Regenerate shot</button>

      <div class="nle-insp-speed">
        <b style="color:#46d6a3;">⚡ Speed Ramp</b>
        <div class="nle-speed-presets">
          <button class="nle-btn mini ${c.speed === 0.25 ? 'on' : ''}" data-spd="0.25" title="Quarter Speed (Slow-Mo)">0.25×</button>
          <button class="nle-btn mini ${c.speed === 0.5 ? 'on' : ''}" data-spd="0.5" title="Half Speed (Slow-Mo)">0.5×</button>
          <button class="nle-btn mini ${c.speed === 0.75 ? 'on' : ''}" data-spd="0.75" title="Cinematic 75%">0.75×</button>
          <button class="nle-btn mini ${c.speed === 1.0 ? 'on' : ''}" data-spd="1.0" title="Normal 1.0x Real-time">1.0×</button>
          <button class="nle-btn mini ${c.speed === 1.5 ? 'on' : ''}" data-spd="1.5" title="1.5x Brisk Pace">1.5×</button>
          <button class="nle-btn mini ${c.speed === 2.0 ? 'on' : ''}" data-spd="2.0" title="2.0x Double Speed Timelapse">2.0×</button>
          <button class="nle-btn mini ${c.speed === 4.0 ? 'on' : ''}" data-spd="4.0" title="4.0x Hyperlapse">4.0×</button>
        </div>
        <label title="Live scrub speed rate">
          <input type="range" id="inspSpeedRange" min="0.25" max="4.0" step="0.05" value="${c.speed}">
          <span class="val" id="inspSpeedL">${c.speed}×</span>
        </label>
      </div>

      <div class="nle-insp-split">
        <b style="color:#b07cf7;">✂️ J-Cut / L-Cut</b>
        <div class="nle-split-presets">
          <button class="nle-btn mini ${c.transition === 'j_cut' && (c.transDur || 0.5) === 0.5 ? 'on' : ''}" id="inspQuickJ5" title="Set 0.5s J-Cut (Incoming audio leads by half second)">+0.5s J</button>
          <button class="nle-btn mini ${c.transition === 'j_cut' && (c.transDur || 0.5) === 1.0 ? 'on' : ''}" id="inspQuickJ10" title="Set 1.0s J-Cut (Incoming audio leads by full second)">+1.0s J</button>
          <button class="nle-btn mini ${c.transition === 'l_cut' && (c.transDur || 0.5) === 0.5 ? 'on' : ''}" id="inspQuickL5" title="Set 0.5s L-Cut (Outgoing audio trails by half second)">+0.5s L</button>
          <button class="nle-btn mini ${c.transition === 'l_cut' && (c.transDur || 0.5) === 1.0 ? 'on' : ''}" id="inspQuickL10" title="Set 1.0s L-Cut (Outgoing audio trails by full second)">+1.0s L</button>
          <button class="nle-btn mini" id="inspQuickCut" title="Reset transition to clean cut">Clean Cut</button>
        </div>
      </div>

      <div class="nle-insp-motion">
        <b style="color:#7aa2ff;">🎥 Camera Motion</b>
        <label title="Camera movement preset">Preset
          <select id="inspMotionPreset">
            <option value="none" ${curPreset === 'none' ? 'selected' : ''}>Static</option>
            <option value="slow_zoom_in" ${curPreset === 'slow_zoom_in' ? 'selected' : ''}>🔍 Zoom In (1.0x → 1.15x)</option>
            <option value="slow_zoom_out" ${curPreset === 'slow_zoom_out' ? 'selected' : ''}>🔄 Zoom Out (1.15x → 1.0x)</option>
            <option value="pan_right" ${curPreset === 'pan_right' ? 'selected' : ''}>➡️ Pan Right</option>
            <option value="pan_left" ${curPreset === 'pan_left' ? 'selected' : ''}>⬅️ Pan Left</option>
            <option value="dramatic_push" ${curPreset === 'dramatic_push' ? 'selected' : ''}>⚡ Dramatic Push (1.0x → 1.25x)</option>
            <option value="custom" ${curPreset === 'custom' ? 'selected' : ''}>⚙️ Custom</option>
          </select>
        </label>
        <label title="Start Zoom scale">Start
          <input type="range" id="inspZoomStart" min="1.0" max="2.0" step="0.05" value="${zStart}">
          <span class="val" id="inspZoomStartL">${zStart.toFixed(2)}×</span>
        </label>
        <label title="End Zoom scale">End
          <input type="range" id="inspZoomEnd" min="1.0" max="2.0" step="0.05" value="${zEnd}">
          <span class="val" id="inspZoomEndL">${zEnd.toFixed(2)}×</span>
        </label>
        <label title="Horizontal Pan offset">Pan X
          <input type="range" id="inspPanX" min="-20" max="20" step="1" value="${panEnd}">
          <span class="val" id="inspPanXL">${panEnd > 0 ? '+' : ''}${panEnd}%</span>
        </label>
        <label title="Motion easing curve">Curve
          <select id="inspEasing">
            <option value="smoothstep" ${easing === 'smoothstep' ? 'selected' : ''}>Smoothstep</option>
            <option value="ease_in_out" ${easing === 'ease_in_out' ? 'selected' : ''}>Ease In-Out</option>
            <option value="linear" ${easing === 'linear' ? 'selected' : ''}>Linear</option>
          </select>
        </label>
        <button class="nle-btn" id="inspMotionReset" style="font-size:0.7rem;padding:2px 6px;">Reset</button>
      </div>

      <div class="nle-insp-colorfx">
        <b style="color:#f59e0b;">🎨 Look:</b>
        <span class="badge ${c.gradeLook ? 'active' : ''}" id="inspGradeBadge">${c.gradeLook ? `${c.gradeLook} (${Math.round((c.gradeStrength != null ? c.gradeStrength : 1) * 100)}%)` : 'None'}</span>
        <b style="color:#ec4899;margin-left:8px;">✨ FX:</b>
        <span class="badge ${c.fusionPreset ? 'active' : ''}" id="inspFxBadge">${c.fusionPreset ? c.fusionPreset.replace(/_/g, ' ') : 'None'}</span>
        <button class="nle-btn mini" id="inspOpenFxDrawer" title="Open Color Looks & Fusion FX Preset Drawer">🎨 FX Drawer</button>
        ${c.gradeLook ? `<button class="nle-btn mini" id="inspClearGrade" title="Clear Color Grade">✕ Grade</button>` : ''}
        ${c.fusionPreset ? `<button class="nle-btn mini" id="inspClearFx" title="Clear Fusion FX">✕ FX</button>` : ''}
      </div>

      <div style="flex-basis:100%;margin-top:4px;padding:4px 8px;background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.06);border-radius:4px;font-size:0.75rem;color:#d5dcf5;line-height:1.4;max-height:48px;overflow-y:auto;white-space:pre-wrap;"><b style="color:#7aa2ff;">Clip Prompt:</b> ${pText}</div>`;
    $('#inspSpeed', i).onchange = (e) => edit(() => M.setSpeed(tl, c.id, e.target.value));

    // Speed Ramp handlers
    i.querySelectorAll('.nle-speed-presets [data-spd]').forEach((btn) => {
      btn.onclick = () => {
        const spd = +btn.dataset.spd;
        edit(() => M.setSpeed(tl, c.id, spd));
        status(`Set speed of ${c.label} to ${spd}×`);
      };
    });
    const spdRange = $('#inspSpeedRange', i);
    if (spdRange) {
      spdRange.oninput = () => {
        $('#inspSpeedL', i).textContent = `${(+spdRange.value).toFixed(2)}×`;
        $('#inspSpeed', i).value = spdRange.value;
      };
      spdRange.onchange = () => edit(() => M.setSpeed(tl, c.id, spdRange.value));
    }

    // J-Cut / L-Cut quick preset handlers
    const setQuickTrans = (kind, dur) => {
      if (tl.clips[0] === c) { status('Cannot add transition or split edit to the first clip'); return; }
      edit(() => M.setTransition(tl, c.id, kind, dur));
      status(kind === 'cut' ? `Set ${c.label} to standard Cut` : `Applied ${dur}s ${kind === 'j_cut' ? 'J-Cut (Audio lead)' : 'L-Cut (Audio trail)'} to ${c.label}`);
    };
    const qJ5 = $('#inspQuickJ5', i); if (qJ5) qJ5.onclick = () => setQuickTrans('j_cut', 0.5);
    const qJ10 = $('#inspQuickJ10', i); if (qJ10) qJ10.onclick = () => setQuickTrans('j_cut', 1.0);
    const qL5 = $('#inspQuickL5', i); if (qL5) qL5.onclick = () => setQuickTrans('l_cut', 0.5);
    const qL10 = $('#inspQuickL10', i); if (qL10) qL10.onclick = () => setQuickTrans('l_cut', 1.0);
    const qCut = $('#inspQuickCut', i); if (qCut) qCut.onclick = () => setQuickTrans('cut', 0.5);

    $('#inspTrans', i).value = c.transition || 'cut';
    $('#inspTrans', i).onchange = (e) => edit(() => M.setTransition(tl, c.id, e.target.value, c.transDur));
    $('#inspTD', i).onchange = (e) => edit(() => M.setTransition(tl, c.id, c.transition, e.target.value));
    const vol = $('#inspVol', i);
    vol.oninput = () => { c.volume = +vol.value; $('#inspVolL', i).textContent = `${Math.round(c.volume * 100)}%`; applyGain(active, c); };
    vol.onchange = () => { persist(); renderAudio(); };
    vol.onpointerdown = () => hist.checkpoint();
    $('#inspRegen', i).onclick = () => { if (c.shot != null && typeof openShotDirectorModal === 'function') openShotDirectorModal(c.shot + 1); };

    // Camera Motion Inspector Handlers
    const mPresetSel = $('#inspMotionPreset', i);
    mPresetSel.onchange = (e) => {
      const preset = e.target.value;
      if (preset === 'none') {
        edit(() => { delete c.motion; });
      } else {
        edit(() => {
          let motion = { camera_preset: preset, zoom_start: 1.0, zoom_end: 1.15, pan_x_start: 0, pan_x_end: 0, pan_y_start: 0, pan_y_end: 0, easing: 'smoothstep' };
          if (preset === 'pan_right') motion = { camera_preset: preset, zoom_start: 1.15, zoom_end: 1.15, pan_x_start: -8, pan_x_end: 8, pan_y_start: 0, pan_y_end: 0, easing: 'smoothstep' };
          else if (preset === 'pan_left') motion = { camera_preset: preset, zoom_start: 1.15, zoom_end: 1.15, pan_x_start: 8, pan_x_end: -8, pan_y_start: 0, pan_y_end: 0, easing: 'smoothstep' };
          else if (preset === 'dramatic_push') motion = { camera_preset: preset, zoom_start: 1.0, zoom_end: 1.25, pan_x_start: 0, pan_x_end: 0, pan_y_start: 0, pan_y_end: -5, easing: 'ease_in_out' };
          else if (preset === 'slow_zoom_out') motion = { camera_preset: preset, zoom_start: 1.15, zoom_end: 1.0, pan_x_start: 0, pan_x_end: 0, pan_y_start: 0, pan_y_end: 0, easing: 'smoothstep' };
          c.motion = motion;
        });
      }
      renderInspector();
      show(ui.t);
    };

    const zStartInput = $('#inspZoomStart', i), zEndInput = $('#inspZoomEnd', i);
    const panXInput = $('#inspPanX', i), easingSel = $('#inspEasing', i);

    function applyCustomMotion(isLive) {
      const zs = +zStartInput.value, ze = +zEndInput.value, px = +panXInput.value, es = easingSel.value;
      $('#inspZoomStartL', i).textContent = `${zs.toFixed(2)}×`;
      $('#inspZoomEndL', i).textContent = `${ze.toFixed(2)}×`;
      $('#inspPanXL', i).textContent = `${px > 0 ? '+' : ''}${px}%`;

      c.motion = {
        camera_preset: 'custom',
        zoom_start: zs,
        zoom_end: ze,
        pan_x_start: 0,
        pan_x_end: px,
        pan_y_start: 0,
        pan_y_end: 0,
        easing: es,
      };
      if (mPresetSel.value !== 'custom') mPresetSel.value = 'custom';
      updateMonitorVisuals(ui.t, M.locate(tl, ui.t));
      if (!isLive) {
        persist();
      }
    }

    [zStartInput, zEndInput, panXInput].forEach((slider) => {
      slider.onpointerdown = () => hist.checkpoint();
      slider.oninput = () => applyCustomMotion(true);
      slider.onchange = () => applyCustomMotion(false);
    });

    easingSel.onchange = () => {
      hist.checkpoint();
      applyCustomMotion(false);
    };

    $('#inspMotionReset', i).onclick = () => {
      edit(() => { delete c.motion; });
      renderInspector();
      show(ui.t);
    };

    // Color Looks & Fusion FX quick handlers
    const btnDrawer = $('#inspOpenFxDrawer', i);
    if (btnDrawer) btnDrawer.onclick = () => { if (window.NLEColorFX) window.NLEColorFX.openDrawer(); };
    const btnClrG = $('#inspClearGrade', i);
    if (btnClrG) btnClrG.onclick = () => { if (window.NLEColorFX) window.NLEColorFX.clearLook(); };
    const btnClrFx = $('#inspClearFx', i);
    if (btnClrFx) btnClrFx.onclick = () => { if (window.NLEColorFX) window.NLEColorFX.clearFx(); };
  }

  // ---------- selection / zoom ----------
  function select(s, keepMulti) {
    ui.sel = s;
    if (!keepMulti && ui.selIds) {
      ui.selIds.clear();
      if (s) ui.selIds.add(s.id);
    }
    renderAll();
    if (s && s.type === 'clip') {
      const l = M.layout(tl).find((x) => x.clip.id === s.id);
      if (l && (ui.t < l.start || ui.t > l.end)) seek(l.start);
    }
    emit('select', s);
    if (window.NLEFrameEdit && typeof window.NLEFrameEdit.syncClipPrompt === 'function') {
      window.NLEFrameEdit.syncClipPrompt(true);
    }
    if (window.NLEColorFX && typeof window.NLEColorFX.update === 'function') {
      window.NLEColorFX.update();
    }
  }
  function setZoom(pps, anchorX) {
    const sc = root.scroll, ax = anchorX == null ? sc.clientWidth / 2 : anchorX;
    const tAnchor = xToT(sc.scrollLeft + ax);
    ui.pps = clamp(pps, ZOOM_MIN, ZOOM_MAX); renderAll();
    sc.scrollLeft = Math.max(0, tToX(tAnchor) - ax);
  }
  function zoomFit(silent) {
    const T = Math.max(total(), 1); ui.pps = clamp((root.scroll.clientWidth - 90) / T, ZOOM_MIN, ZOOM_MAX);
    if (!silent) { renderAll(); root.scroll.scrollLeft = 0; }
  }

  // ---------- pointer interaction ----------
  const timeAtEvent = (e) => xToT(e.clientX - root.content.getBoundingClientRect().left);
  const snapT = (t, exclude) => (ui.snap ? M.snap(t, M.snapPoints(tl, [ui.t]).filter((p) => !exclude || !exclude.includes(p)), 8 / ui.pps) : t);

  function drag(e, onMove, onUp) {
    const move = (ev) => onMove(ev), up = (ev) => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); if (onUp) onUp(ev); };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
  }

  function bindTimeline() {
    // scrub
    const scrub = (e) => { e.preventDefault(); if (ui.playing) pause(); const go = (ev) => { const t = M.frame(clamp(timeAtEvent(ev), 0, total()), fps()); ui.t = t; paintTime(); show(t); }; go(e); drag(e, go); };
    root.ruler.addEventListener('pointerdown', (e) => { if (e.target === root.ruler || e.target.classList.contains('nle-tick') || e.target.parentNode.classList.contains('nle-tick')) scrub(e); });
    root.playhead.addEventListener('pointerdown', scrub);
    root.playhead.style.pointerEvents = 'none';
    root.playhead.querySelector('i').addEventListener('pointerdown', scrub);

    // V1 clips: select / reorder / trim / blade
    root.v1.addEventListener('pointerdown', (e) => {
      const node = e.target.closest('.nle-clip');
      if (!node) {
        if (!e.ctrlKey && !e.metaKey && !e.shiftKey) select(null);
        return;
      }
      const id = node.dataset.id, clip = M.byId(tl, id);
      if (!clip) return;
      if (ui.tool === 'blade') {
        const t = M.frame(timeAtEvent(e), fps());
        edit(() => { M.splitAt(tl, t); });
        return;
      }
      const edge = e.target.dataset.edge;
      if (edge) {
        e.preventDefault();
        select({ type: 'clip', id });
        return startTrim(e, clip, edge);
      }

      if (e.ctrlKey || e.metaKey) {
        e.preventDefault();
        if (ui.selIds.has(id)) {
          ui.selIds.delete(id);
          const next = ui.selIds.values().next().value;
          ui.sel = next ? { type: 'clip', id: next } : null;
        } else {
          ui.selIds.add(id);
          ui.sel = { type: 'clip', id };
        }
        renderAll();
        return;
      }

      if (e.shiftKey && ui.sel && ui.sel.type === 'clip') {
        e.preventDefault();
        const prevIdx = tl.clips.findIndex((c) => c.id === ui.sel.id);
        const curIdx = tl.clips.findIndex((c) => c.id === id);
        if (prevIdx !== -1 && curIdx !== -1) {
          const [start, end] = prevIdx < curIdx ? [prevIdx, curIdx] : [curIdx, prevIdx];
          for (let i = start; i <= end; i++) {
            ui.selIds.add(tl.clips[i].id);
          }
          ui.sel = { type: 'clip', id };
          renderAll();
          return;
        }
      }

      e.preventDefault();
      ui.selIds.clear();
      ui.selIds.add(id);
      ui.sel = { type: 'clip', id };
      startReorder(e, node, clip);
    });
    root.v1.addEventListener('pointermove', (e) => { if (ui.tool !== 'blade') { root.blade.style.display = 'none'; return; } root.blade.style.display = 'block'; root.blade.style.left = `${tToX(timeAtEvent(e))}px`; });
    root.v1.addEventListener('pointerleave', () => { root.blade.style.display = 'none'; });

    // V2 overlays: move / resize
    root.v2.addEventListener('pointerdown', (e) => {
      const node = e.target.closest('.nle-clip');
      if (!node) {
        if (!e.ctrlKey && !e.metaKey && !e.shiftKey) select(null);
        return;
      }
      const o = tl.overlays.find((x) => x.id === node.dataset.id);
      if (!o) return;

      const edge = e.target.dataset.edge;
      if (edge) {
        e.preventDefault();
        ui.sel = { type: 'ovl', id: o.id };
        renderAll();
        hist.checkpoint();
        const t0 = timeAtEvent(e), s0 = o.start, d0 = o.dur;
        drag(e, (ev) => {
          const dt = timeAtEvent(ev) - t0;
          if (edge === 'r') M.updateOverlay(tl, o.id, { dur: snapT(s0 + d0 + dt, [s0 + d0]) - s0 });
          else if (edge === 'l') { const ns = clamp(snapT(s0 + dt, [s0]), 0, s0 + d0 - M.minDur(tl)); M.updateOverlay(tl, o.id, { start: ns, dur: s0 + d0 - ns }); }
          renderAll(); updateOverlayImg(ui.t);
        }, () => { persist(); });
        return;
      }

      if (e.ctrlKey || e.metaKey) {
        e.preventDefault();
        if (ui.selIds.has(o.id)) {
          ui.selIds.delete(o.id);
          const next = ui.selIds.values().next().value;
          ui.sel = next ? { type: 'ovl', id: next } : null;
        } else {
          ui.selIds.add(o.id);
          ui.sel = { type: 'ovl', id: o.id };
        }
        renderAll();
        return;
      }

      if (e.shiftKey && ui.sel && ui.sel.type === 'ovl') {
        e.preventDefault();
        const prevIdx = tl.overlays.findIndex((x) => x.id === ui.sel.id);
        const curIdx = tl.overlays.findIndex((x) => x.id === o.id);
        if (prevIdx !== -1 && curIdx !== -1) {
          const [start, end] = prevIdx < curIdx ? [prevIdx, curIdx] : [curIdx, prevIdx];
          for (let i = start; i <= end; i++) {
            ui.selIds.add(tl.overlays[i].id);
          }
          ui.sel = { type: 'ovl', id: o.id };
          renderAll();
          return;
        }
      }

      e.preventDefault();
      ui.selIds.clear();
      ui.selIds.add(o.id);
      ui.sel = { type: 'ovl', id: o.id };
      renderAll();
      hist.checkpoint();
      const t0 = timeAtEvent(e), s0 = o.start;
      drag(e, (ev) => {
        const dt = timeAtEvent(ev) - t0;
        M.updateOverlay(tl, o.id, { start: snapT(s0 + dt, [s0]) });
        renderAll(); updateOverlayImg(ui.t);
      }, () => { persist(); });
    });

    // Marquee drag-to-select on timeline
    let marqueeEl = null;
    root.content.addEventListener('pointerdown', (e) => {
      if (ui.tool !== 'select') return;
      if (e.target.closest('.nle-clip') || e.target.closest('.nle-ruler') || e.target.closest('.nle-play')) return;
      if (e.button !== 0) return;
      
      const startX = e.clientX - root.content.getBoundingClientRect().left;
      if (!e.ctrlKey && !e.metaKey && !e.shiftKey) {
        ui.selIds.clear();
        ui.sel = null;
        renderAll();
      }
      
      if (!marqueeEl) {
        marqueeEl = document.createElement('div');
        marqueeEl.className = 'nle-marquee';
        root.content.appendChild(marqueeEl);
      }
      marqueeEl.style.display = 'block';
      marqueeEl.style.left = `${startX}px`;
      marqueeEl.style.width = '0px';

      drag(e, (ev) => {
        const curX = ev.clientX - root.content.getBoundingClientRect().left;
        const left = Math.min(startX, curX);
        const width = Math.abs(curX - startX);
        marqueeEl.style.left = `${left}px`;
        marqueeEl.style.width = `${width}px`;
        
        const mStartT = xToT(left);
        const mEndT = xToT(left + width);

        // Check intersection with V1 clips
        const layouts = M.layout(tl);
        layouts.forEach((l) => {
          if (l.start < mEndT && l.end > mStartT) {
            ui.selIds.add(l.clip.id);
            if (!ui.sel) ui.sel = { type: 'clip', id: l.clip.id };
          }
        });

        // Check intersection with V2 overlays
        tl.overlays.forEach((o) => {
          if (o.start < mEndT && (o.start + o.dur) > mStartT) {
            ui.selIds.add(o.id);
            if (!ui.sel) ui.sel = { type: 'ovl', id: o.id };
          }
        });
        renderAll();
      }, () => {
        if (marqueeEl) {
          marqueeEl.style.display = 'none';
        }
      });
    });

    // wheel: ctrl/alt = zoom at pointer, otherwise horizontal scroll
    root.scroll.addEventListener('wheel', (e) => {
      if (e.ctrlKey || e.altKey || e.metaKey) { e.preventDefault(); setZoom(ui.pps * (e.deltaY < 0 ? 1.18 : 1 / 1.18), e.clientX - root.scroll.getBoundingClientRect().left); }
      else if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) { e.preventDefault(); root.scroll.scrollLeft += e.deltaY; }
    }, { passive: false });

    // Drag-and-drop external clips (from Media Pool chunks or Prompts cards) onto timeline
    const onTimelineDragOver = (e) => {
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';
      const t = Math.max(0, timeAtEvent(e));
      const others = M.layout(tl);
      const targetIdx = others.filter((l) => (l.start + l.end) / 2 < t).length;
      const edgeT = targetIdx === 0 ? 0 : (others[targetIdx - 1] ? others[targetIdx - 1].end : 0);
      root.drop.style.display = 'block';
      root.drop.style.left = `${tToX(edgeT) - 1}px`;
    };

    const onTimelineDrop = (e) => {
      e.preventDefault();
      root.drop.style.display = 'none';
      let payload = null;
      try {
        const raw = e.dataTransfer.getData('application/json') || e.dataTransfer.getData('text/plain');
        if (raw) payload = JSON.parse(raw);
      } catch (err) {
        console.warn('Failed to parse dropped clip data:', err);
      }
      if (!payload || !payload.src) return;

      const t = Math.max(0, timeAtEvent(e));
      const others = M.layout(tl);
      const targetIdx = others.filter((l) => (l.start + l.end) / 2 < t).length;

      addShotToTimeline(payload, targetIdx);
    };

    root.content.addEventListener('dragover', onTimelineDragOver);
    root.content.addEventListener('dragleave', (e) => {
      if (!root.content.contains(e.relatedTarget)) {
        root.drop.style.display = 'none';
      }
    });
    root.content.addEventListener('drop', onTimelineDrop);

    root.scroll.addEventListener('dragover', onTimelineDragOver);
    root.scroll.addEventListener('dragleave', (e) => {
      if (!root.scroll.contains(e.relatedTarget)) {
        root.drop.style.display = 'none';
      }
    });
    root.scroll.addEventListener('drop', onTimelineDrop);
  }

  function startTrim(e, clip, edge) {
    hist.checkpoint();
    const L = M.layout(tl).find((l) => l.clip.id === clip.id), start = L.start, x0 = e.clientX, in0 = clip.in, out0 = clip.out;
    drag(e, (ev) => {
      const dt = (ev.clientX - x0) / ui.pps;
      if (edge === 'out') { const newEnd = snapT(start + (out0 - in0) / clip.speed + dt, [L.end]); M.trimEdge(tl, clip.id, 'out', in0 + (newEnd - start) * clip.speed); }
      else { const newStartEdge = snapT(start + dt, [start]); M.trimEdge(tl, clip.id, 'in', in0 + (newStartEdge - start) * clip.speed); }
      renderAll(); show(edge === 'out' ? Math.max(start, start + M.clipDur(clip) - 1 / fps()) : start);
    }, () => { persist(); refreshAt(); });
  }

  function startReorder(e, node, clip) {
    renderAll();
    const x0 = e.clientX; let moved = false, targetIdx = tl.clips.indexOf(clip);
    node = root.v1.querySelector(`[data-id="${clip.id}"]`);
    drag(e, (ev) => {
      if (!moved && Math.abs(ev.clientX - x0) < 5) return;
      if (!moved) { moved = true; hist.checkpoint(); node.classList.add('dragging'); }
      const t = timeAtEvent(ev), others = M.layout(tl).filter((l) => l.clip.id !== clip.id);
      targetIdx = others.filter((l) => (l.start + l.end) / 2 < t).length;
      const edgeT = targetIdx === 0 ? 0 : others[targetIdx - 1].end;
      root.drop.style.display = 'block'; root.drop.style.left = `${tToX(edgeT) - 1}px`;
      node.style.transform = `translateX(${ev.clientX - x0}px)`;
    }, () => {
      root.drop.style.display = 'none';
      if (moved) { M.moveClip(tl, clip.id, targetIdx); persist(); renderAll(); refreshAt(); }
      else { renderAll(); select({ type: 'clip', id: clip.id }, true); }
    });
  }

  // ---------- actions ----------
  function splitAtPlayhead() { const t = M.frame(ui.t, fps()); const snd = selSnd(); if (snd) { edit(() => M.splitSound(tl, snd.id, t)); return; } const clip = (M.locate(tl, t) || {}).clip; if (!clip) return; edit(() => M.splitAt(tl, t)); }
  function deleteSelection() {
    if (ui.selIds && ui.selIds.size > 1) {
      edit(() => {
        const delClips = tl.clips.filter((c) => ui.selIds.has(c.id));
        const delOvls = tl.overlays.filter((o) => ui.selIds.has(o.id));
        if (delClips.length >= tl.clips.length) {
          status('At least one clip must remain on V1.');
          return;
        }
        delClips.forEach((c) => M.removeClip(tl, c.id));
        delOvls.forEach((o) => M.removeOverlay(tl, o.id));
        ui.selIds.clear();
        ui.sel = null;
      });
      status('Deleted selected items');
      return;
    }
    const c = selClip(), o = selOvl(), snd = selSnd();
    if (snd) { edit(() => { M.removeSound(tl, snd.id); ui.sel = null; ui.selIds.delete(snd.id); }); return; }
    if (c) {
      if (tl.clips.length <= 1) return status('At least one clip must remain on V1.');
      const shotIndex = c.shot != null ? c.shot : (typeof c.label === 'string' && c.label.startsWith('Shot ') ? parseInt(c.label.replace('Shot ', ''), 10) - 1 : null);
      edit(() => { M.removeClip(tl, c.id); ui.sel = null; if (ui.selIds) ui.selIds.delete(c.id); });
      if (ui.jobId && shotIndex != null && !isNaN(shotIndex) && shotIndex >= 0) {
        fetch(apiUrl(`/delete_shot/${ui.jobId}/${shotIndex}`), { method: 'POST' }).catch(() => {});
      }
    } else if (o) {
      edit(() => { M.removeOverlay(tl, o.id); ui.sel = null; if (ui.selIds) ui.selIds.delete(o.id); });
    }
  }

  function toggleDissolve() {
    const c = selClip();
    if (!c || tl.clips[0] === c) return status('Select a clip after the first one to add a dissolve at its start.');
    edit(() => M.setTransition(tl, c.id, c.transition === 'dissolve' ? 'cut' : 'dissolve', c.transDur || M.DEFAULT_TRANS));
  }

  function duplicateSel() {
    if (ui.selIds && ui.selIds.size > 1) {
      edit(() => {
        const toDup = tl.clips.filter((c) => ui.selIds.has(c.id));
        ui.selIds.clear();
        toDup.forEach((c) => {
          const dup = M.duplicateClip(tl, c.id);
          ui.selIds.add(dup.id);
          ui.sel = { type: 'clip', id: dup.id };
        });
      });
      status('Duplicated selected clips');
      return;
    }
    const c = selClip();
    if (c) edit(() => {
      const dup = M.duplicateClip(tl, c.id);
      ui.sel = { type: 'clip', id: dup.id };
      if (ui.selIds) { ui.selIds.clear(); ui.selIds.add(dup.id); }
    });
  }

  function mergeSelectedFrames() {
    // 1. Multiple V1 clips selected
    const selectedV1 = tl.clips.filter((c) => ui.selIds && ui.selIds.has(c.id));
    if (selectedV1.length >= 2) {
      const firstIdx = tl.clips.indexOf(selectedV1[0]);
      const lastIdx = tl.clips.indexOf(selectedV1[selectedV1.length - 1]);
      if (lastIdx - firstIdx + 1 === selectedV1.length) {
        edit(() => {
          const merged = M.mergeClips(tl, selectedV1.map((c) => c.id));
          if (merged) {
            ui.selIds.clear();
            ui.selIds.add(merged.id);
            ui.sel = { type: 'clip', id: merged.id };
            status(`Merged ${selectedV1.length} clips into "${merged.label}"`);
          }
        });
        return;
      } else {
        status('Selected clips must be adjacent to merge.');
        return;
      }
    }

    // 2. Multiple V2 overlays selected
    const selectedV2 = tl.overlays.filter((o) => ui.selIds && ui.selIds.has(o.id));
    if (selectedV2.length >= 2) {
      edit(() => {
        const merged = M.mergeOverlays(tl, selectedV2.map((o) => o.id));
        if (merged) {
          ui.selIds.clear();
          ui.selIds.add(merged.id);
          ui.sel = { type: 'ovl', id: merged.id };
          status(`Merged ${selectedV2.length} frame overlays`);
        }
      });
      return;
    }

    // 3. Fallback: In/Out range marked across clips
    if (tl.inPoint != null && tl.outPoint != null && tl.outPoint > tl.inPoint) {
      const layouts = M.layout(tl);
      const clipsInRange = layouts
        .filter((l) => l.start < tl.outPoint && l.end > tl.inPoint)
        .map((l) => l.clip);
      if (clipsInRange.length >= 2) {
        edit(() => {
          const merged = M.mergeClips(tl, clipsInRange.map((c) => c.id));
          if (merged) {
            ui.selIds.clear();
            ui.selIds.add(merged.id);
            ui.sel = { type: 'clip', id: merged.id };
            status(`Merged ${clipsInRange.length} clips within In/Out range`);
          }
        });
        return;
      }
    }

    status('Select 2 or more adjacent clips / frame overlays, or mark an In/Out range [I/O] to merge.');
  }
  const setTool = (t) => { ui.tool = t; renderAll(); };
  function markIn() { edit(() => { tl.inPoint = M.frame(ui.t, fps()); if (tl.outPoint != null && tl.outPoint <= tl.inPoint) tl.outPoint = null; }); syncLoopRange(); }
  function markOut() { edit(() => { tl.outPoint = M.frame(ui.t, fps()); if (tl.inPoint != null && tl.inPoint >= tl.outPoint) tl.inPoint = null; }); syncLoopRange(); }
  function clearRange() { edit(() => { tl.inPoint = tl.outPoint = null; }); syncLoopRange(); }
  function syncLoopRange() { ui.loopStart = tl.inPoint != null ? tl.inPoint : 0; ui.outPlay = tl.outPoint != null ? tl.outPoint : null; }
  const addMarker = () => edit(() => M.addMarker(tl, M.frame(ui.t, fps()), ''));
  function undo() { if (hist.undo()) { persist(); ui.sel = null; renderAll(); refreshAt(); } }
  function redo() { if (hist.redo()) { persist(); ui.sel = null; renderAll(); refreshAt(); } }

  /** Current program frame as a PNG data URL (what the viewer sees right now, overlay included). */
  function captureFrame() {
    const v = decks[active].el, ovl = root.ovl.style.display !== 'none' && root.ovl.complete && root.ovl.naturalWidth ? root.ovl : null;
    const src = ovl || v, w = ovl ? ovl.naturalWidth : v.videoWidth, h = ovl ? ovl.naturalHeight : v.videoHeight;
    if (!w || !h) return null;
    const c = document.createElement('canvas'); c.width = w; c.height = h; c.getContext('2d').drawImage(src, 0, 0, w, h);
    return { dataUrl: c.toDataURL('image/png'), width: w, height: h };
  }

  let lastBake = null;   // {body, data}: the same timeline baked twice reuses the file (the Audio page makes one sound plan per file)
  /** Bake the timeline to one master video (throws on failure). withSounds:false leaves A2-A4 out: the Audio page plans those itself. */
  async function bakeCut({ withSounds = true } = {}) {
    if (!tl.clips.length) throw new Error('the timeline has no clips');
    const graded = window.NLEColor ? window.NLEColor.gradedCount() : 0;
    const fxCount = window.NLEFusion ? tl.clips.filter((c) => window.NLEFusion.hasFusion(c)).length : 0;
    const isVert = (tl.aspect || '16:9') === '9:16';
    let exportMsg = isVert ? '📱 Baking 9:16 Vertical Master Cut (1080×1920) with NVENC…' : '🚀 Baking master cut with NVENC hardware acceleration…';
    if (graded && fxCount) exportMsg = `🚀 Baking ${isVert ? '9:16 ' : ''}master cut with NVENC (${graded} graded, ${fxCount} Fusion FX)…`;
    else if (graded) exportMsg = `🚀 Baking ${isVert ? '9:16 ' : ''}master cut with NVENC (${graded} graded clip${graded === 1 ? '' : 's'})…`;
    else if (fxCount) exportMsg = `🚀 Baking ${isVert ? '9:16 ' : ''}master cut with NVENC (${fxCount} Fusion FX clip${fxCount === 1 ? '' : 's'})…`;
    const edl = M.toEdl(tl, window.NLEColor && window.NLEColor.lutFor);
    if (!withSounds) edl.audio = [];
    const body = JSON.stringify(edl);
    if (lastBake && lastBake.body === body) return lastBake.data;
    status(exportMsg);
    const res = await fetch(`${cfg.api}/timeline/export`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body });
    const data = await res.json();
    if (!res.ok || !data.success) throw new Error(data.detail || data.error || res.status);
    lastBake = { body, data };
    return data;
  }

  async function exportCut() {
    try {
      const data = await bakeCut();
      const url = q(data.master_video.replace(/^\/outputs\//, `${cfg.out}/`));
      status('Master cut ready — downloading.');
      const defaultFilename = (tl.aspect || '16:9') === '9:16' ? 'chronoflow_vertical_master_9x16.mp4' : 'chronoflow_master.mp4';
      const a = document.createElement('a'); a.href = url; a.download = data.filename || defaultFilename; document.body.appendChild(a); a.click(); a.remove();
    } catch (err) { status(`Export failed: ${err.message}`); }
  }

  // ---------- keyboard ----------
  function onKey(e) {
    const tag = (e.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select' || e.target.isContentEditable) return;
    if (!root.tl.offsetParent) return;                                           // timeline tab not visible
    const k = e.key, ctrl = e.ctrlKey || e.metaKey;
    const map = {
      ' ': () => togglePlay(), k: () => pause(), j: () => shuttle(-1), l: () => (ctrl ? (ui.loop = !ui.loop, renderAll()) : shuttle(1)),
      ArrowLeft: () => (e.shiftKey ? seek(ui.t - 1) : step(-1)), ArrowRight: () => (e.shiftKey ? seek(ui.t + 1) : step(1)),
      ArrowUp: () => seek(M.neighbour(tl, ui.t, -1)), ArrowDown: () => seek(M.neighbour(tl, ui.t, 1)),
      Home: () => seek(0), End: () => seek(total()), i: markIn, o: markOut, m: () => (ctrl ? mergeSelectedFrames() : addMarker()), v: () => setTool('select'), b: () => (ctrl ? splitAtPlayhead() : setTool('blade')),
      s: splitAtPlayhead, n: () => { ui.snap = !ui.snap; renderAll(); }, Delete: deleteSelection, Backspace: deleteSelection,
      d: () => ctrl && duplicateSel(), t: () => ctrl && toggleDissolve(), z: () => (ctrl ? (e.shiftKey ? redo() : undo()) : e.shiftKey && zoomFit()), y: () => ctrl && redo(),
      '=': () => setZoom(ui.pps * 1.4), '+': () => setZoom(ui.pps * 1.4), '-': () => setZoom(ui.pps / 1.4), x: () => e.altKey && clearRange(),
    };
    const fn = map[k.length === 1 ? k.toLowerCase() : k];
    if (!fn) return;
    if (/^[dyt]$/i.test(k) && !ctrl) return;                     // D / Y / T only act with Ctrl
    e.preventDefault(); fn();
  }

  // ---------- aspect ratio & safe-area guides (Shorts / Reels) ----------
  function toggleAspectRatio() {
    const current = tl.aspect || '16:9';
    const next = current === '9:16' ? '16:9' : '9:16';
    tl.aspect = next;
    applyAspectRatioUI();
    persist();
    show(ui.t);
    status(next === '9:16'
      ? '📱 Switched to 9:16 Vertical Shorts/Reels mode (1080×1920 NVENC export with safe-area guides)'
      : '📐 Switched to 16:9 Landscape mode (1920×1080 NVENC export)');
  }

  function toggleGuides() {
    ui.showGuides = ui.showGuides === false ? true : false;
    applyAspectRatioUI();
    status(ui.showGuides !== false ? 'Safe-area guides visible' : 'Safe-area guides hidden');
  }

  function applyAspectRatioUI() {
    const isVert = (tl.aspect || '16:9') === '9:16';
    if (root.aspectBtn) {
      root.aspectBtn.textContent = isVert ? '📱 9:16' : '📐 16:9';
      root.aspectBtn.classList.toggle('on', isVert);
      root.aspectBtn.title = isVert
        ? 'Current: 9:16 Vertical Shorts/Reels (Click to switch to 16:9 Landscape)'
        : 'Current: 16:9 Landscape (Click to switch to 9:16 Vertical Shorts/Reels)';
    }
    if (root.guidesBtn) {
      root.guidesBtn.style.display = isVert ? '' : 'none';
      root.guidesBtn.classList.toggle('on', isVert && ui.showGuides !== false);
    }
    if (root.screen) {
      root.screen.classList.toggle('vertical-9-16', isVert);
    }
    if (root.safeArea) {
      root.safeArea.style.display = (isVert && ui.showGuides !== false) ? 'block' : 'none';
    }
  }

  // ---------- mount ----------
  function mount(opts) {
    Object.assign(cfg, opts || {});
    const body = $('#nleMonitorBody'), tlMount = $('#nleTimeline');
    body.className = 'nle-body';
    body.innerHTML = `
      <div class="nle-stage">
        <div class="nle-screen" id="nleScreen">
          <video playsinline preload="auto"></video><video playsinline preload="auto"></video>
          <img class="nle-ovl" alt="">
          <canvas class="nle-brush"></canvas>
          <div class="nle-safe-area" id="nleSafeArea" style="display:none">
            <div class="safe-zone-box">
              <span class="safe-label top-label">📱 9:16 Shorts / Reels Safe Area</span>
              <span class="safe-label center-cross">+</span>
            </div>
            <div class="safe-deadzone top-deadzone">
              <span class="deadzone-tag">Top Header (Search / Sound)</span>
            </div>
            <div class="safe-deadzone right-deadzone">
              <div class="deadzone-pill">❤️ Like</div>
              <div class="deadzone-pill">💬 Comment</div>
              <div class="deadzone-pill">↗ Share</div>
              <div class="deadzone-pill">🎵 Audio</div>
            </div>
            <div class="safe-deadzone bottom-deadzone">
              <span class="deadzone-tag">Captions, Username & Audio Title</span>
            </div>
          </div>
          <div class="nle-badge"></div>
          <div class="nle-empty"><div style="font-size:34px;opacity:.4">🎬</div><div class="msg">No job selected</div></div>
        </div>
        <div class="nle-meter" title="Master level (real, from the audio being played)"><div class="ch"><i></i></div><div class="ch"><i></i></div></div>
      </div>
      <div class="nle-hud" id="nleBrushHud"></div>
      <div class="nle-transport">
        <button class="nle-btn" data-a="home" title="Start (Home)">⏮</button>
        <button class="nle-btn" data-a="prev" title="Previous frame (←)">◀|</button>
        <button class="nle-btn" data-a="rev" title="Shuttle back (J)">⏪</button>
        <button class="nle-btn" data-a="play" style="min-width:38px" title="Play / pause (Space)">▶</button>
        <button class="nle-btn" data-a="fwd" title="Shuttle forward (L)">⏩</button>
        <button class="nle-btn" data-a="next" title="Next frame (→)">|▶</button>
        <button class="nle-btn" data-a="end" title="End (End)">⏭</button>
        <button class="nle-btn" data-a="loop" title="Loop (Ctrl+L)">🔁</button>
        <span class="nle-sep"></span>
        <button class="nle-btn" data-a="mute" title="Mute">🔊</button>
        <span class="grow"></span>
        <div class="nle-tc" id="nleTc">00:00:00:00<small id="nleTcTotal">/ 00:00:00:00</small></div>
      </div>
      <div class="nle-status" id="nleStatus"></div>`;   // #nleFrameMount (shot prompt / Regen) lives in the AI Tools panel in index.html
    tlMount.className = 'nle-tl';
    tlMount.innerHTML = `
      <div class="nle-tl-bar">
        <button class="nle-btn on" data-t="select" title="Selection (V)">↖ Select</button>
        <button class="nle-btn" data-t="blade" title="Blade (B) · split at playhead: S or Ctrl+B">✂ Blade</button>
        <button class="nle-btn" data-t="split" title="Split at playhead (S)">⎍ Split</button>
        <button class="nle-btn" data-t="dup" title="Duplicate (Ctrl+D)">⧉ Duplicate</button>
        <button class="nle-btn" data-t="merge" title="Merge selected frames / clips (Ctrl+M)">🔗 Merge Frames</button>
        <button class="nle-btn" data-t="dissolve" title="Add / remove a cross dissolve at the start of the selected clip (Ctrl+T)">⧖ Dissolve</button>
        <button class="nle-btn" data-t="del" title="Ripple delete (Del)">🗑 Delete</button>
        <span class="nle-sep"></span>
        <button class="nle-btn" data-t="undo" title="Undo (Ctrl+Z)">↶</button><button class="nle-btn" data-t="redo" title="Redo (Ctrl+Shift+Z)">↷</button>
        <span class="nle-sep"></span>
        <button class="nle-btn on" data-t="snap" title="Magnetic snap (N)">🧲 Snap</button>
        <button class="nle-btn" data-t="in" title="Mark in (I)">I ⟦</button><button class="nle-btn" data-t="out" title="Mark out (O)">⟧ O</button>
        <button class="nle-btn" data-t="clr" title="Clear in/out (Alt+X)">✕ range</button>
        <button class="nle-btn" data-t="mk" title="Add marker (M)">◆ Marker</button>
        <span class="grow"></span>
        <button class="nle-btn" data-t="zout" title="Zoom out (-)">−</button>
        <input class="nle-zoom" type="range" min="0" max="1000" title="Zoom (Ctrl+wheel)">
        <button class="nle-btn" data-t="zin" title="Zoom in (=)">+</button>
        <button class="nle-btn" data-t="fit" title="Fit timeline (Shift+Z)">⇔ Fit</button>
        <button class="nle-btn" data-t="frames" title="Zoom to individual frames">▦ Frames</button>
        <span class="nle-sep"></span>
        <button class="nle-btn" data-t="aspect" id="nleAspectBtn" title="Switch between 16:9 Landscape and 9:16 Vertical Shorts/Reels">📐 16:9</button>
        <button class="nle-btn" data-t="guides" id="nleGuidesBtn" title="Toggle Safe-Area UI Guides" style="display:none">🛡 Guides</button>
        <button class="nle-btn" data-t="colorfx" id="nleColorFxBtn" title="Open Color Grade & Fusion FX Preset Drawer">🎨 FX Drawer</button>
        <span class="nle-sep"></span>
        <button class="nle-btn primary" data-t="export" title="Bake the timeline to a master video with NVIDIA NVENC hardware acceleration">🚀 Bake Master Cut (NVENC)</button>
      </div>
      <div class="nle-tl-grid">
        <div class="nle-heads">
          <div class="nle-head" style="height:26px"></div>
          <div class="nle-head" style="height:${H.v2}px"><i class="strip" style="background:#a855f7"></i><b>V2</b> Frames</div>
          <div class="nle-head" style="height:${H.v1}px"><i class="strip" style="background:#3b82f6"></i><b>V1</b> Video</div>
          <div class="nle-head" style="height:${H.a1}px"><i class="strip" style="background:#5b6b9a"></i><b>A1</b> Clip<span class="tb"><button data-t="amute" title="Mute all sound">M</button></span></div>
          ${SND.map((T) => `<div class="nle-head" style="height:${H.snd}px"><i class="strip" style="background:${T.color}"></i><b>${T.name}</b> ${T.label}<span class="tb"><button data-smute="${T.track}" title="Mute ${T.label} (also left out of the export)">M</button></span></div>`).join('')}
        </div>
        <div class="nle-scroll"><div class="nle-content">
          <div class="nle-ruler"></div>
          <div class="nle-lane" style="height:${H.v2}px" data-lane="v2"></div>
          <div class="nle-lane" style="height:${H.v1}px" data-lane="v1"></div>
          <div class="nle-lane" style="height:${H.a1}px" data-lane="a1"></div>
          ${SND.map((T) => `<div class="nle-lane snd-lane" style="height:${H.snd}px" data-lane="${T.track}" title="${T.label}: send sounds here from the Audio Studio"></div>`).join('')}
          <div class="nle-inout"></div><div class="nle-drop"></div><div class="nle-blade"></div>
          <div class="nle-play"><i style="position:absolute;top:0;left:-8px;width:16px;height:14px;pointer-events:auto;cursor:ew-resize"></i></div>
        </div></div>
      </div>
      <div class="nle-insp"></div>`;

    const scr = $('#nleScreen');
    root = { stage: body, screen: scr, tl: tlMount, ovl: $('.nle-ovl', scr), badge: $('.nle-badge', scr), insp: $('.nle-insp', tlMount),
      meter: [...tlMount.ownerDocument.querySelectorAll('.nle-meter i')], tc: $('#nleTc'), tcTotal: $('#nleTcTotal'), playBtn: $('[data-a=play]', body),
      scroll: $('.nle-scroll', tlMount), content: $('.nle-content', tlMount), ruler: $('.nle-ruler', tlMount), playhead: $('.nle-play', tlMount),
      v2: $('[data-lane=v2]', tlMount), v1: $('[data-lane=v1]', tlMount), a1: $('[data-lane=a1]', tlMount), inout: $('.nle-inout', tlMount),
      snd: Object.fromEntries(SND.map((T) => [T.track, $(`[data-lane=${T.track}]`, tlMount)])), sndMute: Object.fromEntries(SND.map((T) => [T.track, $(`[data-smute=${T.track}]`, tlMount)])),
      drop: $('.nle-drop', tlMount), blade: $('.nle-blade', tlMount), zoom: $('.nle-zoom', tlMount),
      undo: $('[data-t=undo]', tlMount), redo: $('[data-t=redo]', tlMount), toolSel: $('[data-t=select]', tlMount), toolBlade: $('[data-t=blade]', tlMount),
      mergeBtn: $('[data-t=merge]', tlMount),
      aspectBtn: $('#nleAspectBtn', tlMount), guidesBtn: $('#nleGuidesBtn', tlMount), safeArea: $('#nleSafeArea', scr),
      snapBtn: $('[data-t=snap]', tlMount), loopBtn: $('[data-a=loop]', body) };
    decks = [...scr.querySelectorAll('video')].map((v) => ({ el: v, clipId: null, url: null, src: null }));
    decks[0].el.classList.add('on');
    if (window.NLEWebGPU && typeof window.NLEWebGPU.init === 'function') {
      window.NLEWebGPU.init(scr);
    }

    const act = { home: () => seek(0), prev: () => step(-1), next: () => step(1), end: () => seek(total()), play: togglePlay, rev: () => shuttle(-1), fwd: () => shuttle(1),
      loop: () => { ui.loop = !ui.loop; renderAll(); },
      mute: (b) => { ui.muted = !ui.muted; if (audio) audio.master.gain.value = ui.muted ? 0 : 1; b.textContent = ui.muted ? '🔇' : '🔊'; $('[data-t=amute]', tlMount).classList.toggle('on', ui.muted); } };
    body.addEventListener('click', (e) => { const b = e.target.closest('[data-a]'); if (b && act[b.dataset.a]) act[b.dataset.a](b); });
    const tools = { select: () => setTool('select'), blade: () => setTool('blade'), split: splitAtPlayhead, dup: duplicateSel, merge: mergeSelectedFrames, dissolve: toggleDissolve, del: deleteSelection, undo, redo, in: markIn, out: markOut, clr: clearRange, mk: addMarker,
      snap: () => { ui.snap = !ui.snap; renderAll(); }, zin: () => setZoom(ui.pps * 1.4), zout: () => setZoom(ui.pps / 1.4), fit: () => zoomFit(), frames: () => setZoom(fps() * 40),
      aspect: toggleAspectRatio, guides: toggleGuides, colorfx: () => (window.NLEColorFX && window.NLEColorFX.openDrawer()),
      export: exportCut, amute: () => act.mute($('[data-a=mute]', body)) };
    tlMount.addEventListener('click', (e) => { const b = e.target.closest('[data-t]'); if (b && tools[b.dataset.t]) tools[b.dataset.t](); const m = e.target.closest('[data-smute]'); if (m) toggleTrackMute(m.dataset.smute); });
    root.zoom.oninput = () => setZoom(ZOOM_MIN * Math.pow(ZOOM_MAX / ZOOM_MIN, root.zoom.value / 1000));
    bindTimeline(); bindSounds(); bindSoundDrops();
    document.addEventListener('keydown', onKey);
    new ResizeObserver(() => { if (tl.clips.length) renderAll(); }).observe(root.scroll);
    if (window.NLEFrameEdit) window.NLEFrameEdit.mount(api);
    renderAll();
    applyAspectRatioUI();
  }

  window.NLEMotion = {
    applyPreset: function (preset) {
      const clip = selClip() || (M.locate(tl, ui.t) || {}).clip;
      if (!clip) { status('Select a clip on the timeline first'); return; }
      edit(() => {
        let motion = { camera_preset: preset, zoom_start: 1.0, zoom_end: 1.15, pan_x_start: 0, pan_x_end: 0, pan_y_start: 0, pan_y_end: 0, easing: 'smoothstep' };
        if (preset === 'pan_right') {
          motion = { camera_preset: preset, zoom_start: 1.15, zoom_end: 1.15, pan_x_start: -8, pan_x_end: 8, pan_y_start: 0, pan_y_end: 0, easing: 'smoothstep' };
        } else if (preset === 'pan_left') {
          motion = { camera_preset: preset, zoom_start: 1.15, zoom_end: 1.15, pan_x_start: 8, pan_x_end: -8, pan_y_start: 0, pan_y_end: 0, easing: 'smoothstep' };
        } else if (preset === 'dramatic_push') {
          motion = { camera_preset: preset, zoom_start: 1.0, zoom_end: 1.25, pan_x_start: 0, pan_x_end: 0, pan_y_start: 0, pan_y_end: -5, easing: 'ease_in_out' };
        } else if (preset === 'slow_zoom_out') {
          motion = { camera_preset: preset, zoom_start: 1.15, zoom_end: 1.0, pan_x_start: 0, pan_x_end: 0, pan_y_start: 0, pan_y_end: 0, easing: 'smoothstep' };
        }
        clip.motion = motion;
      });
      status(`Applied ${preset.replace(/_/g, ' ')} motion to ${clip.label || clip.id}`);
      show(ui.t);
    },
    autoComposeAll: async function () {
      if (!tl.clips.length) { status('Timeline has no clips to compose motion for'); return; }
      status('AI analyzing scenes and composing camera motion…');
      try {
        const res = await fetch(apiUrl('/timeline/motion/compose', {}), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ clips: tl.clips, aspect_ratio: tl.aspect || '16:9' }),
        });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.detail || 'Motion composition failed');
        edit(() => {
          data.clips.forEach((c) => {
            const local = M.byId(tl, c.id);
            if (local) {
              if (c.motion) local.motion = c.motion;
              if (c.transition) local.transition = c.transition;
              if (c.transDur) local.transDur = c.transDur;
            }
          });
        });
        status('✨ AI Camera Motion & transitions applied to all timeline shots!');
        show(ui.t);
      } catch (err) {
        status(`AI Motion failed: ${err.message}`);
      }
    },
    resetMotion: function () {
      const clip = selClip() || (M.locate(tl, ui.t) || {}).clip;
      if (!clip) return;
      edit(() => { delete clip.motion; });
      status(`Cleared motion on ${clip.label || clip.id}`);
      show(ui.t);
    }
  };

  const api = {
    mount, loadJob, refreshSource, syncFromServer, get tlVersion() { return ui.tlVersion || 0; }, addShotToTimeline, seek, play, pause, step, captureFrame, select, edit, status, exportCut, bakeCut,
    markIn, markOut, clearRange, total, fps, mergeSelectedFrames, persist, deleteSelection, checkpoint: () => hist.checkpoint(), decks: () => decks,
    selectedClips: () => tl.clips.filter((c) => ui.selIds && ui.selIds.has(c.id)),
    on: (n, f) => (listeners[n] = listeners[n] || []).push(f),
    get tl() { return tl; }, get ui() { return ui; }, get root() { return root; }, cfg, mediaUrl, apiUrl, q, info, selectedClip: selClip,
    addSound, placeSounds, placeNarration, clipAtPlayhead: () => M.locate(tl, ui.t), poolItems: () => tl.clips.map((c, i) => ({ clip: c, index: i })), renderAll, refreshAt,
    toggleAspectRatio, toggleGuides, applyAspectRatioUI, undo, redo, togglePlay,
    canUndo: () => hist.canUndo, canRedo: () => hist.canRedo,
    setSolo: (ids) => { ui.solo = new Set(ids); applyGain(active, (decks[active].clipId && M.byId(tl, decks[active].clipId)) || null); if (ui.playing) scheduleSounds(ui.t); },
    soundShape,
    replaySounds: () => { if (ui.playing) scheduleSounds(ui.t); },                          // after a change made while playing
    soundPeaks: (a) => { ensureSndPeaks(a); return sndPeaks[`${a.sound}:${a.version}`]; },   // {peaks, dur}; 'peaks' fires when they arrive
  };
  window.NLE = api;
})();
