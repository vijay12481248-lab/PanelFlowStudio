/* ChronoFlow NLE - pure timeline model (no DOM). V1 is a gapless, ripple sequence of clips; V2 holds free-placed still overlays;
   A2 voice / A3 music / A4 effects hold free-placed library sounds (tl.audio).
   Every time is in seconds; clip duration on the timeline = (out - in) / speed. */
(function (root) {
  'use strict';

  const TRANSITIONS = ['cut', 'dissolve', 'fadeblack', 'j_cut', 'l_cut'];
  const DEFAULT_TRANS = 0.5;
  const MIN_FRAMES = 2;               // a clip never gets shorter than this many frames
  const SPEED_MIN = 0.25, SPEED_MAX = 4;
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const r6 = (v) => Math.round(v * 1e6) / 1e6;

  function create(fps) {
    return { fps: fps || 24, clips: [], overlays: [], audio: [], markers: [], dismissedSrcs: [], inPoint: null, outPoint: null, nextId: 1, aspect: '16:9' };
  }
  const newId = (tl, p) => `${p}${tl.nextId++}`;
  const clipDur = (c) => (c.out - c.in) / c.speed;
  const minDur = (tl) => MIN_FRAMES / tl.fps;
  const frame = (t, fps) => Math.round(t * fps) / fps;

  /** Seconds the clip at index i overlaps the one before it (a transition eats half of each neighbour at most). */
  function overlapAt(tl, i) {
    const c = tl.clips[i];
    if (!i || !c || !c.transition || c.transition === 'cut') return 0;
    return r6(Math.min(c.transDur || DEFAULT_TRANS, clipDur(tl.clips[i - 1]) / 2, clipDur(c) / 2));
  }

  /** Each clip starts where the previous one ends, minus its transition overlap. */
  function layout(tl) {
    let end = 0;
    return tl.clips.map((clip, i) => {
      const overlap = overlapAt(tl, i), start = i ? end - overlap : 0;
      end = start + clipDur(clip);
      return { clip, start: r6(start), end: r6(end), overlap };
    });
  }
  const total = (tl) => { const L = layout(tl); return L.length ? L[L.length - 1].end : 0; };

  /** Clip under time t (the incoming clip during a transition; the last clip owns its end frame).
      Returns {index, clip, start, end, srcTime, blend} or null. blend = {from, fromSrc, progress, kind} while a transition is running. */
  function locate(tl, t) {
    const L = layout(tl);
    for (let i = L.length - 1; i >= 0; i--) {
      const last = i === L.length - 1;
      if (t >= L[i].start && (t < L[i].end || (last && t <= L[i].end))) {
        const c = L[i].clip, hit = { index: i, clip: c, start: L[i].start, end: L[i].end, srcTime: c.in + (t - L[i].start) * c.speed, blend: null };
        if (L[i].overlap > 0 && t < L[i].start + L[i].overlap) {
          const p = L[i - 1].clip;
          hit.blend = { from: p, fromSrc: p.in + (t - L[i - 1].start) * p.speed, progress: (t - L[i].start) / L[i].overlap, kind: c.transition };
        }
        return hit;
      }
    }
    return null;
  }

  function addClip(tl, spec, index) {
    const dur = spec.srcDur || 5;
    const clip = {
      id: newId(tl, 'c'), src: spec.src, label: spec.label || spec.src, srcDur: dur,
      in: spec.in || 0, out: spec.out == null ? dur : spec.out, speed: spec.speed || 1, volume: spec.volume == null ? 1 : spec.volume,
      shot: spec.shot == null ? null : spec.shot, version: spec.version || 0,
      prompt: spec.prompt || null, originalPrompt: spec.originalPrompt || spec.prompt || null,
    };
    tl.clips.splice(index == null ? tl.clips.length : index, 0, clip);
    return clip;
  }
  const byId = (tl, id) => tl.clips.find((c) => c.id === id) || null;

  /** Blade: cut the clip under t into two. Returns {left, right} or null when t is on/too near an edge. */
  function splitAt(tl, t) {
    const hit = locate(tl, t);
    if (!hit) return null;
    const edge = minDur(tl);
    if (t - hit.start < edge || hit.end - t < edge) return null;
    const cut = r6(hit.srcTime);
    const right = { ...hit.clip, id: newId(tl, 'c'), in: cut, transition: 'cut' };   // two halves of one take join without a transition
    hit.clip.out = cut;
    tl.clips.splice(hit.index + 1, 0, right);
    return { left: hit.clip, right };
  }

  /** Ripple-trim one edge of a clip to a source time. */
  function trimEdge(tl, id, edge, srcTime) {
    const c = byId(tl, id);
    if (!c) return null;
    const gap = minDur(tl) * c.speed;
    if (edge === 'in') c.in = r6(clamp(srcTime, 0, c.out - gap));
    else c.out = r6(clamp(srcTime, c.in + gap, c.srcDur));
    return c;
  }

  function moveClip(tl, id, toIndex) {
    const from = tl.clips.findIndex((c) => c.id === id);
    if (from < 0) return false;
    const [c] = tl.clips.splice(from, 1);
    tl.clips.splice(clamp(toIndex, 0, tl.clips.length), 0, c);
    return true;
  }

  function removeClip(tl, id) {
    const i = tl.clips.findIndex((c) => c.id === id);
    if (i < 0) return false;
    const [c] = tl.clips.splice(i, 1);
    if (tl) {
      if (!Array.isArray(tl.dismissedSrcs)) tl.dismissedSrcs = [];
      if (c && c.src && !tl.dismissedSrcs.includes(c.src)) tl.dismissedSrcs.push(c.src);
      if (c && Array.isArray(c.sources)) {
        c.sources.forEach((s) => {
          if (s && s.src && !tl.dismissedSrcs.includes(s.src)) tl.dismissedSrcs.push(s.src);
        });
      }
    }
    return true;
  }

  function setTransition(tl, id, kind, dur) {
    const c = byId(tl, id);
    if (!c || !TRANSITIONS.includes(kind)) return null;
    c.transition = kind;
    if (dur != null) c.transDur = clamp(+dur || DEFAULT_TRANS, 0.1, 3);
    return c;
  }
  const setSpeed = (tl, id, v) => { const c = byId(tl, id); if (c) c.speed = clamp(+v || 1, SPEED_MIN, SPEED_MAX); return c; };
  const setVolume = (tl, id, v) => { const c = byId(tl, id); if (c) c.volume = clamp(+v, 0, 2); return c; };

  function duplicateClip(tl, id) {
    const i = tl.clips.findIndex((c) => c.id === id);
    if (i < 0) return null;
    const copy = { ...tl.clips[i], id: newId(tl, 'c') };
    tl.clips.splice(i + 1, 0, copy);
    return copy;
  }

  /** Merge multiple selected clips on track V1.
   * If contiguous slices of the same source video, joins them back into a single continuous take.
   * If distinct clips, consolidates them into a single continuous merged sequence clip.
   */
  function mergeClips(tl, clipIds) {
    if (!tl || !tl.clips || !clipIds || clipIds.length < 2) return null;
    const ids = new Set(clipIds);
    const matched = tl.clips.filter((c) => ids.has(c.id));
    if (matched.length < 2) return null;

    const firstIdx = tl.clips.indexOf(matched[0]);
    const lastIdx = tl.clips.indexOf(matched[matched.length - 1]);
    if (lastIdx - firstIdx + 1 !== matched.length) {
      // Must be adjacent clips on timeline
      return null;
    }

    const first = matched[0];
    const sameSrc = matched.every((c) => c.src === first.src);

    let mergedClip = null;
    if (sameSrc) {
      const minIn = Math.min(...matched.map((c) => c.in));
      const maxOut = Math.max(...matched.map((c) => c.out));
      mergedClip = {
        ...first,
        id: newId(tl, 'c'),
        in: minIn,
        out: maxOut,
        transition: 'cut',
      };
    } else {
      const totalDur = matched.reduce((acc, c) => acc + (c.out - c.in) / (c.speed || 1), 0);
      const labels = matched.map((c) => c.label.replace(/^Shot\s*/i, '#')).join(' + ');
      mergedClip = {
        id: newId(tl, 'c'),
        src: first.src,
        sources: matched.map((c) => ({ src: c.src, in: c.in, out: c.out, speed: c.speed || 1 })),
        label: `Merged (${labels})`,
        srcDur: totalDur,
        in: 0,
        out: totalDur,
        speed: 1,
        volume: first.volume == null ? 1 : first.volume,
        shot: first.shot != null ? first.shot : 0,
        version: 0,
        prompt: matched.map((c) => c.prompt).filter(Boolean).join('\n---\n') || first.prompt,
        originalPrompt: first.originalPrompt || first.prompt,
      };
    }

    tl.clips.splice(firstIdx, matched.length, mergedClip);
    return mergedClip;
  }

  /** Merge multiple selected frame overlays on track V2. */
  function mergeOverlays(tl, ovlIds) {
    if (!tl || !tl.overlays || !ovlIds || ovlIds.length < 2) return null;
    const ids = new Set(ovlIds);
    const matched = tl.overlays.filter((o) => ids.has(o.id));
    if (matched.length < 2) return null;

    const minStart = Math.min(...matched.map((o) => o.start));
    const maxEnd = Math.max(...matched.map((o) => o.start + o.dur));
    const first = matched[0];

    const mergedOvl = {
      id: newId(tl, 'o'),
      src: first.src,
      label: `Merged frames (${matched.length})`,
      start: minStart,
      dur: r6(maxEnd - minStart),
    };

    tl.overlays = tl.overlays.filter((o) => !ids.has(o.id));
    tl.overlays.push(mergedOvl);
    tl.overlays.sort((a, b) => a.start - b.start);
    return mergedOvl;
  }

  /** Sorted unique edit points (clip edges, markers, in/out) for magnetic snapping. */
  function snapPoints(tl, extra) {
    const pts = new Set([0]);
    layout(tl).forEach((l) => { pts.add(l.start); pts.add(l.end); });
    tl.overlays.forEach((o) => { pts.add(o.start); pts.add(r6(o.start + o.dur)); });
    (tl.audio || []).forEach((a) => { pts.add(a.start); pts.add(soundEnd(a)); });
    tl.markers.forEach((m) => pts.add(m.t));
    if (tl.inPoint != null) pts.add(tl.inPoint);
    if (tl.outPoint != null) pts.add(tl.outPoint);
    (extra || []).forEach((p) => pts.add(p));
    return [...pts].sort((a, b) => a - b);
  }
  function snap(t, points, tol) {
    let best = t, bestD = tol;
    for (const p of points) { const d = Math.abs(p - t); if (d <= bestD) { best = p; bestD = d; } }
    return best;
  }

  /** Previous / next edit point around t (for Up/Down arrow jumps). */
  function neighbour(tl, t, dir) {
    const pts = snapPoints(tl);
    const eps = 1e-4;
    return dir < 0 ? [...pts].reverse().find((p) => p < t - eps) ?? 0 : pts.find((p) => p > t + eps) ?? total(tl);
  }

  function addOverlay(tl, spec) {
    const o = { id: newId(tl, 'o'), src: spec.src, label: spec.label || 'Edited frame', start: r6(spec.start), dur: Math.max(minDur(tl), spec.dur || 1) };
    tl.overlays.push(o);
    return o;
  }
  function updateOverlay(tl, id, patch) {
    const o = tl.overlays.find((x) => x.id === id);
    if (!o) return null;
    if (patch.start != null) o.start = r6(Math.max(0, patch.start));
    if (patch.dur != null) o.dur = r6(Math.max(minDur(tl), patch.dur));
    return o;
  }
  const removeOverlay = (tl, id) => { const n = tl.overlays.length; tl.overlays = tl.overlays.filter((o) => o.id !== id); return tl.overlays.length < n; };

  const CURVE_MIN = -60, CURVE_MAX = 12;   // the same numbers as in timeline_mix.py and timeline_sound.py
  // ---------- A2-A4: library sounds, free-placed (no ripple). Item: {id, sound, version, url, label, track, start, in, out, srcDur, gain_db, fadeIn, fadeOut}
  const SOUND_TRACKS = ['voice', 'music', 'effect'];
  const soundEnd = (a) => r6(a.start + (a.out - a.in));
  function addSound(tl, spec) {
    if (!Array.isArray(tl.audio)) tl.audio = [];
    const dur = Math.max(minDur(tl), +spec.duration || 1);
    const a = { id: newId(tl, 'a'), sound: spec.sound, version: spec.version || 1, url: spec.url || '', label: spec.label || 'Sound',
      track: SOUND_TRACKS.includes(spec.track) ? spec.track : 'effect', start: r6(frame(Math.max(0, +spec.start || 0), tl.fps)), in: 0, out: r6(dur), srcDur: r6(dur),
      gain_db: 0, fadeIn: 0, fadeOut: 0 };
    if (spec.origin) a.origin = spec.origin;   // e.g. the Sound Plan it came from, so sending again replaces instead of duplicating
    tl.audio.push(a);
    return a;
  }
  /** patch: start (moves), in / out (trim inside the sound), gain_db, fadeIn, fadeOut, track. Values are clamped; the item keeps at least MIN_FRAMES. */
  function updateSound(tl, id, patch) {
    const a = (tl.audio || []).find((x) => x.id === id);
    if (!a) return null;
    const md = minDur(tl);
    if (patch.start != null) a.start = r6(Math.max(0, patch.start));
    if (patch.in != null) a.in = r6(clamp(patch.in, 0, a.out - md));
    if (patch.out != null) a.out = r6(clamp(patch.out, a.in + md, a.srcDur));
    if (patch.gain_db != null) a.gain_db = r6(clamp(+patch.gain_db, -40, 12));
    const len = a.out - a.in;
    if (patch.fadeIn != null) a.fadeIn = r6(clamp(+patch.fadeIn, 0, len / 2));
    if (patch.fadeOut != null) a.fadeOut = r6(clamp(+patch.fadeOut, 0, len / 2));
    a.fadeIn = Math.min(a.fadeIn, len / 2); a.fadeOut = Math.min(a.fadeOut, len / 2);
    if (patch.pan != null) { const v = r6(clamp(+patch.pan || 0, -1, 1)); if (v) a.pan = v; else delete a.pan; }
    if (patch.tone != null) {   // {low, high: dB on the shelves, muffle: 0..1}; the filters are in soundTone
      const t = { ...(a.tone || {}), ...patch.tone }, out = {};
      [['low', -18, 18], ['high', -18, 18], ['muffle', 0, 1]].forEach(([k, lo, hi]) => { const v = r6(clamp(+t[k] || 0, lo, hi)); if (v) out[k] = v; });
      if (Object.keys(out).length) a.tone = out; else delete a.tone;
    }
    if (patch.curve !== undefined) {   // [[seconds inside the sound file, dB]...]: added to the volume, straight lines in dB
      const pts = (patch.curve || []).map(([t, v]) => [r6(clamp(+t || 0, 0, a.srcDur)), r6(clamp(+v || 0, CURVE_MIN, CURVE_MAX))]).sort((x, y) => x[0] - y[0]);
      if (pts.length) a.curve = pts; else delete a.curve;
    }
    if (patch.track != null && SOUND_TRACKS.includes(patch.track) && patch.track !== a.track) { a.track = patch.track; delete a.row; }
    return a;
  }
  /** Trim from the left edge to timeline time t: the start moves and the sound's in point moves with it. */
  function trimSoundStart(tl, id, t) {
    const a = (tl.audio || []).find((x) => x.id === id);
    if (!a) return null;
    const nin = clamp(a.in + (t - a.start), 0, a.out - minDur(tl));
    a.start = r6(a.start + (nin - a.in)); a.in = r6(nin);
    a.fadeIn = Math.min(a.fadeIn, (a.out - a.in) / 2);
    return a;
  }
  /** Start times for spoken lines of known lengths. sequential: back to back from `start` with `gap`. per_cut: line i starts on picture cut i (cuts after `start`),
   *  and lines beyond the cuts follow the last one. `over` = seconds a line runs into the next one (0 when it fits). */
  function placeLines(durs, o) {
    const start = +o.start || 0, gap = o.gap == null ? 0.4 : +o.gap;
    const anchors = o.mode === 'per_cut' ? [start].concat((o.cuts || []).filter((c) => c > start).sort((a, b) => a - b)) : [start];
    const out = []; let t = start;
    durs.forEach((d, i) => {
      if (o.mode === 'per_cut' && i < anchors.length) t = anchors[i];
      out.push({ start: r6(t), over: 0 });
      t = t + d + gap;
    });
    out.forEach((p, i) => { if (i + 1 < out.length) p.over = r6(Math.max(0, p.start + durs[i] - out[i + 1].start)); });
    return out;
  }
  /** Point a timeline sound at a newer version of the same library sound (whole new take: trim reset, fades kept inside the new length). */
  function useSoundVersion(tl, id, version, duration) {
    const a = (tl.audio || []).find((x) => x.id === id);
    if (!a) return null;
    const d = Math.max(minDur(tl), +duration || a.srcDur);
    a.version = version; a.srcDur = r6(d); a.in = 0; a.out = r6(d);
    a.fadeIn = Math.min(a.fadeIn, d / 2); a.fadeOut = Math.min(a.fadeOut, d / 2);
    return a;
  }
  // ---------- named rows (the Sound page). tl.rows: [{id, name, type: voice|music|effect, gain_db, mute}]; a sound names its row in a.row.
  // Without tl.rows the three classic lanes stand in as rows, so older timelines keep working (and exporting) as before.
  const CLASSIC = { voice: 'Voice', music: 'Music', effect: 'Effects' };
  const hasRows = (tl) => Array.isArray(tl.rows) && tl.rows.length > 0;
  const rows = (tl) => (hasRows(tl) ? tl.rows : SOUND_TRACKS.map((t) => ({ id: t, name: CLASSIC[t], type: t, gain_db: 0, mute: (tl.mutedTracks || []).includes(t) })));
  function rowOf(tl, a) { const R = rows(tl); return R.find((r) => r.id === a.row) || R.find((r) => r.type === a.track) || R[0]; }
  /** Write the rows into the timeline (first edit on the Sound page): every sound gets its row, lane mutes become row mutes. */
  function ensureRows(tl) {
    if (!hasRows(tl)) { tl.rows = rows(tl); tl.mutedTracks = []; }
    (tl.audio || []).forEach((a) => { const r = rowOf(tl, a); a.row = r.id; a.track = r.type; });
    return tl.rows;
  }
  function addRow(tl, spec) {
    ensureRows(tl);
    const r = { id: newId(tl, 'r'), name: String((spec && spec.name) || 'New row').trim().slice(0, 40) || 'New row', type: SOUND_TRACKS.includes(spec && spec.type) ? spec.type : 'effect', gain_db: 0, mute: false };
    tl.rows.push(r);
    return r;
  }
  function updateRow(tl, id, patch) {
    ensureRows(tl);
    const r = tl.rows.find((x) => x.id === id);
    if (!r) return null;
    if (patch.name != null && String(patch.name).trim()) r.name = String(patch.name).trim().slice(0, 40);
    if (patch.gain_db != null) r.gain_db = r6(clamp(+patch.gain_db || 0, -40, 12));
    if (patch.mute != null) r.mute = !!patch.mute;
    return r;
  }
  /** Remove a row with its sounds; the last row stays. */
  function removeRow(tl, id) {
    ensureRows(tl);
    if (tl.rows.length < 2 || !tl.rows.some((r) => r.id === id)) return false;
    tl.audio = (tl.audio || []).filter((a) => a.row !== id);
    tl.rows = tl.rows.filter((r) => r.id !== id);
    return true;
  }
  function moveToRow(tl, soundId, rowId) {
    ensureRows(tl);
    const a = (tl.audio || []).find((x) => x.id === soundId), r = tl.rows.find((x) => x.id === rowId);
    if (!a || !r) return null;
    a.row = r.id; a.track = r.type;
    return a;
  }
  const trackMuted = (tl, track) => { const R = rows(tl).filter((r) => r.type === track); return R.length > 0 && R.every((r) => r.mute); };
  function toggleTrack(tl, track) {   // the Edit page's M button: all rows of that kind at once
    const mute = !trackMuted(tl, track);
    if (hasRows(tl)) tl.rows.forEach((r) => { if (r.type === track) r.mute = mute; });
    else tl.mutedTracks = mute ? [...(tl.mutedTracks || []), track] : (tl.mutedTracks || []).filter((t) => t !== track);
    return mute;
  }
  const audible = (tl, a) => !rowOf(tl, a).mute;
  const soundGain = (tl, a) => r6(a.gain_db + (rowOf(tl, a).gain_db || 0));   // what is heard: the sound's volume plus its row's
  /** Sounds of one row that overlap go on lines under each other: {line: {id: 0..}, count}. */
  function stackSounds(items) {
    const ends = [], line = {};
    items.slice().sort((a, b) => a.start - b.start || a.id.localeCompare(b.id)).forEach((a) => {
      let k = ends.findIndex((e) => e <= a.start + 1e-6);
      if (k < 0) k = ends.length;
      ends[k] = soundEnd(a); line[a.id] = k;
    });
    return { line, count: Math.max(1, ends.length) };
  }
  /** Music under voice on a timeline with rows: [[t, gain]...] straight lines, the same numbers as DUCK in timeline_mix.py. */
  const DUCK = { gain: 0.398, attack: 0.25, release: 0.4 };
  function duckPoints(tl) {
    const spans = [];
    (tl.audio || []).filter((a) => a.track === 'voice' && audible(tl, a)).map((a) => [a.start, soundEnd(a)]).sort((a, b) => a[0] - b[0]).forEach(([s, e]) => {
      const last = spans[spans.length - 1];
      if (last && s - last[1] < DUCK.attack + DUCK.release) last[1] = Math.max(last[1], e); else spans.push([s, e]);
    });
    return spans.flatMap(([s, e]) => [[r6(s - DUCK.attack), 1], [s, DUCK.gain], [e, DUCK.gain], [r6(e + DUCK.release), 1]]);
  }
  function levelAt(points, t) {
    if (!points.length || t <= points[0][0]) return 1;
    for (let i = 1; i < points.length; i++) if (t < points[i][0]) { const [a, x] = points[i - 1], [b, y] = points[i]; return x + (y - x) * (t - a) / (b - a); }
    return 1;
  }

  /** Volume curve of a sound at t seconds inside its file, in dB. */
  function curveAt(a, t) {
    const p = a.curve; if (!p || !p.length) return 0;
    if (t <= p[0][0]) return p[0][1];
    for (let i = 1; i < p.length; i++) if (t < p[i][0]) return p[i - 1][1] + (p[i][1] - p[i - 1][1]) * (t - p[i - 1][0]) / (p[i][0] - p[i - 1][0]);
    return p[p.length - 1][1];
  }
  /** Left/right as volumes of the two sides: the far side goes down, the near side stays. */
  const panGains = (pan) => [pan > 0 ? Math.cos(pan * Math.PI / 2) : 1, pan < 0 ? Math.cos(pan * Math.PI / 2) : 1];
  /** The tone filters of a sound: [{type, freq, gain}], as Web Audio biquads; timeline_mix.py computes the same ones. */
  function toneFilters(a) {
    const t = a.tone || {}, out = [];
    if (t.low) out.push({ type: 'lowshelf', freq: 200, gain: t.low });
    if (t.high) out.push({ type: 'highshelf', freq: 4000, gain: t.high });
    if (t.muffle) out.push({ type: 'lowpass', freq: r6(20000 * Math.pow(300 / 20000, t.muffle)), gain: 0 });
    return out;
  }
  const copyOf = (a) => JSON.parse(JSON.stringify(a));
  /** Put copies of sounds in the timeline, the earliest at t, the others keeping their distance; each on its own row (or the first one). */
  function pasteSounds(tl, items, t) {
    if (!items.length) return [];
    ensureRows(tl);
    const first = Math.min(...items.map((a) => a.start));
    return items.map((a) => {
      const b = { ...copyOf(a), id: newId(tl, 'a'), start: r6(Math.max(0, t + a.start - first)) }; delete b.origin;   // sending a plan again must not remove copies
      const r = rowOf(tl, b); b.row = r.id; b.track = r.type;
      tl.audio.push(b);
      return b;
    });
  }
  /** Put another library sound in place of this one: start, volume, fades, tone and side stay. spec.hit / spec.wasHit (seconds inside the files) keep the strike on its moment. */
  function swapSound(tl, id, spec) {
    const a = (tl.audio || []).find((x) => x.id === id); if (!a) return null;
    const d = Math.max(minDur(tl), +spec.duration || 1), at = a.start;
    if (Number.isFinite(spec.hit) && Number.isFinite(spec.wasHit)) a.start = at + (spec.wasHit - a.in) - spec.hit;
    const cut = Math.max(0, -a.start);   // would begin before the film: trim its head instead
    Object.assign(a, { sound: spec.sound, version: spec.version || 1, label: spec.label || a.label, url: '', srcDur: r6(d), in: r6(Math.min(cut, d - minDur(tl))), out: r6(d), start: r6(Math.max(0, a.start)) });
    delete a.curve; delete a.origin;   // drawn for the old sound
    return updateSound(tl, id, {});
  }
  /** A changed copy (pitch, speed, room...) takes the place of the file it was made from: same place, same part of the sound. */
  function useVariant(tl, id, spec) {
    const a = (tl.audio || []).find((x) => x.id === id); if (!a) return null;
    const f = +spec.scale || 1, d = r6(Math.max(minDur(tl), +spec.duration || a.srcDur)), whole = a.out >= a.srcDur - 1e-3;
    let i = a.in * f, o = whole ? d : Math.min(d, a.out * f), c = (a.curve || []).map(([t, v]) => [t * f, v]);
    if (spec.reverse) { [i, o] = [whole ? 0 : d - o, d - a.in * f]; c = c.map(([t, v]) => [d - t, v]); }
    Object.assign(a, { sound: spec.sound, version: spec.version || 1, label: spec.label || a.label, url: '', srcDur: d, in: r6(clamp(i, 0, d - minDur(tl))), out: r6(o) }); delete a.origin;
    return updateSound(tl, id, c.length ? { curve: c } : {});
  }
  /** Move several sounds together by d seconds; none passes 0:00. Returns the distance used. */
  function shiftSounds(tl, ids, d) {
    const S = (tl.audio || []).filter((a) => ids.includes(a.id)); if (!S.length) return 0;
    const m = Math.max(d, -Math.min(...S.map((a) => a.start)));
    S.forEach((a) => { a.start = r6(a.start + m); });
    return m;
  }

  const removeSound = (tl, id) => { const n = (tl.audio || []).length; tl.audio = (tl.audio || []).filter((a) => a.id !== id); return tl.audio.length < n; };
  /** Split the sound under t into two items; returns the new right-hand item or null. */
  function splitSound(tl, id, t) {
    const a = (tl.audio || []).find((x) => x.id === id);
    if (!a || t <= a.start + minDur(tl) || t >= soundEnd(a) - minDur(tl)) return null;
    const cut = r6(a.in + (t - a.start));
    const b = { ...copyOf(a), id: newId(tl, 'a'), start: r6(t), in: cut, fadeIn: 0 };
    a.out = cut; a.fadeOut = 0;
    tl.audio.push(b);
    return b;
  }
  /** What the timeline is playing on the sound tracks at t: [{item, offset}] (offset into the sound file). */
  const soundsAt = (tl, t) => (tl.audio || []).filter((a) => t >= a.start && t < soundEnd(a)).map((a) => ({ item: a, offset: r6(a.in + (t - a.start)) }));

  function addMarker(tl, t, label) {
    const m = { id: newId(tl, 'm'), t: r6(t), label: label || '' };
    tl.markers.push(m);
    tl.markers.sort((a, b) => a.t - b.t);
    return m;
  }
  const removeMarker = (tl, id) => { const n = tl.markers.length; tl.markers = tl.markers.filter((m) => m.id !== id); return tl.markers.length < n; };

  function toTimecode(t, fps) {
    const f = Math.round(Math.max(0, t) * fps);
    const ff = f % Math.round(fps), s = Math.floor(f / fps);
    const p = (n) => String(n).padStart(2, '0');
    return `${p(Math.floor(s / 3600))}:${p(Math.floor((s % 3600) / 60))}:${p(s % 60)}:${p(ff)}`;
  }

  /** Payload for POST /timeline/export (the server's EDL renderer).
      lutFor(clip) -> {id, cube} | null supplies a colour grade as a baked 3D LUT; clips name it in "lut" and the cube text goes once into "luts".
      fusionFor(clip) -> ffmpeg filter string | null supplies node VFX filters (blur, vignette, text, transform, shake, etc.). */
  function toEdl(tl, lutFor, fusionFor) {
    const clips = [], luts = {};
    const lutOf = (c) => { const g = lutFor ? lutFor(c) : null; if (!g) return {}; luts[g.id] = g.cube; return { lut: g.id }; };
    const fusionOf = (c) => {
      if (fusionFor) {
        const f = fusionFor(c);
        if (f) return { fusion_filter: f };
      }
      if (typeof window !== 'undefined' && window.NLEFusionGraph && c.fusion && !window.NLEFusionGraph.isIdentity(c.fusion)) {
        const f = window.NLEFusionGraph.toFfmpegFilter(c.fusion);
        if (f) return { fusion_filter: f };
      }
      return {};
    };
    tl.clips.forEach((c) => {
      const lut = lutOf(c);
      const fx = fusionOf(c);
      if (c.sources && c.sources.length) {
        c.sources.forEach((s) => {
          clips.push({ filename: s.src, in_point: s.in, out_point: s.out, speed: s.speed || 1, volume: c.volume, transition: 'cut', ...lut, ...fx });
        });
      } else {
        clips.push({ filename: c.src, in_point: c.in, out_point: c.out, speed: c.speed, volume: c.volume, transition: c.transition || 'cut', trans_dur: c.transDur || DEFAULT_TRANS, motion: c.motion || null, ...lut, ...fx });
      }
    });
    return {
      clips: clips,
      overlays: tl.overlays.map((o) => ({ filename: o.src, start: o.start, duration: o.dur })),
      audio: (tl.audio || []).filter((a) => audible(tl, a)).map((a) => ({ sound: a.sound, version: a.version, track: a.track, start: a.start, in: a.in, out: a.out, gain_db: soundGain(tl, a), fade_in: a.fadeIn, fade_out: a.fadeOut,
        ...(hasRows(tl) ? { exact: true, ...(a.pan ? { pan: a.pan } : {}), ...(a.tone ? { tone: a.tone } : {}), ...(a.curve ? { curve: a.curve } : {}) } : {}) })),   // exact: mixed as heard on the Sound page
      luts: luts,
      aspect_ratio: tl.aspect || '16:9',
    };
  }

  /** Snapshot undo/redo that restores into the same timeline object. */
  function createHistory(tl, limit) {
    const max = limit || 100;
    let past = [], future = [];
    const snap0 = () => JSON.stringify(tl);
    const restore = (s) => { const next = JSON.parse(s); Object.keys(tl).forEach((k) => delete tl[k]); Object.assign(tl, next); };
    return {
      checkpoint() { past.push(snap0()); if (past.length > max) past.shift(); future = []; },
      undo() { if (!past.length) return false; future.push(snap0()); restore(past.pop()); return true; },
      redo() { if (!future.length) return false; past.push(snap0()); restore(future.pop()); return true; },
      reset() { past = []; future = []; },
      get canUndo() { return past.length > 0; },
      get canRedo() { return future.length > 0; },
    };
  }

  const api = {
    SPEED_MIN, SPEED_MAX, TRANSITIONS, DEFAULT_TRANS, overlapAt, setTransition, create, clipDur, minDur, frame, layout, total, locate, addClip, byId, splitAt, trimEdge, moveClip,
    removeClip, setSpeed, setVolume, duplicateClip, mergeClips, mergeOverlays, snapPoints, snap, neighbour, addOverlay, updateOverlay, removeOverlay,
    addMarker, removeMarker, toTimecode, toEdl, createHistory, SOUND_TRACKS, addSound, updateSound, placeLines, useSoundVersion, trimSoundStart, removeSound, splitSound, soundsAt, soundEnd,
    hasRows, rows, rowOf, ensureRows, addRow, updateRow, removeRow, moveToRow, trackMuted, toggleTrack, audible, soundGain, stackSounds, duckPoints, levelAt,
    CURVE_MIN, CURVE_MAX, curveAt, panGains, toneFilters, pasteSounds, swapSound, useVariant, shiftSounds,
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.NLEModel = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
