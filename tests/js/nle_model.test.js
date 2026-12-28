// Run: node --test tests/js
const test = require('node:test');
const assert = require('node:assert/strict');
const M = require('../../engine/chronoflow/static/nle/model.js');

const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} !~ ${b}`);
function three() {
  const tl = M.create(24);
  for (const n of ['a', 'b', 'c']) M.addClip(tl, { src: `${n}.mp4`, srcDur: 4 });
  return tl;
}

test('layout is gapless and total is the sum of durations (speed applied)', () => {
  const tl = three();
  M.setSpeed(tl, tl.clips[1].id, 2);
  assert.deepEqual(M.layout(tl).map((l) => [l.start, l.end]), [[0, 4], [4, 6], [6, 10]]);
  near(M.total(tl), 10);
});

test('locate maps timeline time to source time, honouring in-point and speed', () => {
  const tl = three();
  tl.clips[1].in = 1; tl.clips[1].speed = 2;           // 3 source seconds -> 1.5 timeline seconds
  const hit = M.locate(tl, 4.75);                      // 0.75 s into clip b -> src 1 + 1.5
  assert.equal(hit.index, 1);
  near(hit.srcTime, 2.5);
  assert.equal(M.locate(tl, M.total(tl)).index, 2);     // the end frame belongs to the last clip
  assert.equal(M.locate(tl, 99), null);
});

test('split cuts the source at the playhead and keeps total duration', () => {
  const tl = three();
  const before = M.total(tl);
  const { left, right } = M.splitAt(tl, 5);
  assert.equal(tl.clips.length, 4);
  near(left.out, 1); near(right.in, 1);
  near(M.total(tl), before);
  assert.equal(M.splitAt(tl, 4), null);                // exactly on an edit: nothing to cut
  assert.equal(M.splitAt(tl, 4 + 0.01), null);         // under 2 frames from the edge
});

test('trim ripples later clips and never inverts or exceeds the source', () => {
  const tl = three();
  const b = tl.clips[1];
  M.trimEdge(tl, b.id, 'out', 3);
  near(M.layout(tl)[2].start, 7);
  M.trimEdge(tl, b.id, 'in', 99);                      // clamped to leave 2 frames
  near(M.clipDur(b), 2 / 24);
  M.trimEdge(tl, b.id, 'out', 99);                     // clamped to the source length
  assert.equal(b.out, 4);
});

test('move reorders, remove ripples, duplicate inserts after', () => {
  const tl = three();
  const [a, b, c] = tl.clips.map((x) => x.id);
  M.moveClip(tl, a, 2);
  assert.deepEqual(tl.clips.map((x) => x.id), [b, c, a]);
  M.removeClip(tl, c);
  near(M.total(tl), 8);
  const d = M.duplicateClip(tl, b);
  assert.deepEqual(tl.clips.map((x) => x.id), [b, d.id, a]);
});

test('speed and volume are clamped', () => {
  const tl = three();
  assert.equal(M.setSpeed(tl, tl.clips[0].id, 99).speed, 4);
  assert.equal(M.setSpeed(tl, tl.clips[0].id, 0.01).speed, 0.25);
  assert.equal(M.setVolume(tl, tl.clips[0].id, 9).volume, 2);
});

test('snap picks the nearest edit point within tolerance only', () => {
  const tl = three();
  M.addMarker(tl, 2.5, 'beat');
  const pts = M.snapPoints(tl);
  assert.equal(M.snap(3.96, pts, 0.1), 4);
  assert.equal(M.snap(2.45, pts, 0.1), 2.5);
  assert.equal(M.snap(3.0, pts, 0.1), 3.0);
  assert.equal(M.neighbour(tl, 4, 1), 8);
  assert.equal(M.neighbour(tl, 4, -1), 2.5);
});

test('timecode is HH:MM:SS:FF and frame() quantises to the frame grid', () => {
  assert.equal(M.toTimecode(3661.5, 24), '01:01:01:12');
  assert.equal(M.toTimecode(0, 24), '00:00:00:00');
  near(M.frame(1.01, 24), 24 / 24);
  near(M.frame(1.03, 24), 25 / 24);
});

test('overlays enforce a minimum length; EDL carries clips and overlays', () => {
  const tl = three();
  const o = M.addOverlay(tl, { src: 'fix.png', start: 5, dur: 0 });
  assert.ok(o.dur >= 2 / 24);
  M.updateOverlay(tl, o.id, { dur: 2 });
  const edl = M.toEdl(tl);
  assert.equal(edl.clips.length, 3);
  assert.deepEqual(edl.overlays, [{ filename: 'fix.png', start: 5, duration: 2 }]);
});

test('history undoes and redoes in place', () => {
  const tl = three();
  const h = M.createHistory(tl);
  h.checkpoint(); M.removeClip(tl, tl.clips[0].id);
  h.checkpoint(); M.splitAt(tl, 1);
  assert.equal(tl.clips.length, 3);
  assert.ok(h.undo()); assert.equal(tl.clips.length, 2);
  assert.ok(h.undo()); assert.equal(tl.clips.length, 3);
  assert.equal(h.undo(), false);
  assert.ok(h.redo()); assert.equal(tl.clips.length, 2);
  h.checkpoint();                                      // a new edit clears redo
  assert.equal(h.canRedo, false);
  h.reset();                                           // switching jobs drops the old job's undo stack
  assert.equal(h.canUndo, false);
  assert.equal(h.undo(), false);
});

test('a dissolve overlaps the neighbours: later clips move earlier and the total shrinks by the overlap', () => {
  const tl = three();                                   // 3 x 4 s
  M.setTransition(tl, tl.clips[1].id, 'dissolve', 1);
  assert.deepEqual(M.layout(tl).map((l) => [l.start, l.end]), [[0, 4], [3, 7], [7, 11]]);
  near(M.total(tl), 11);
  M.setTransition(tl, tl.clips[2].id, 'fadeblack', 0.5);
  assert.deepEqual(M.layout(tl).map((l) => [l.start, l.end]), [[0, 4], [3, 7], [6.5, 10.5]]);
});

test('transition length is clamped to half of each neighbour; the first clip never has one; cut restores the join', () => {
  const tl = three();
  M.setTransition(tl, tl.clips[1].id, 'dissolve', 99);          // setTransition clamps to 3 s, the layout to half the clip (2 s)
  near(M.layout(tl)[1].overlap, 2);
  M.setTransition(tl, tl.clips[0].id, 'dissolve', 1);
  assert.equal(M.layout(tl)[0].overlap, 0);
  M.setTransition(tl, tl.clips[1].id, 'cut');
  near(M.total(tl), 12);
  assert.equal(M.setTransition(tl, tl.clips[1].id, 'wipe'), null);   // unknown kinds are refused
});

test('locate reports the blend (outgoing clip, its source time, progress) only inside the overlap', () => {
  const tl = three();
  M.setTransition(tl, tl.clips[1].id, 'dissolve', 1);            // clip b runs 3..7, overlap 3..4
  let hit = M.locate(tl, 3.25);
  assert.equal(hit.index, 1);
  assert.equal(hit.blend.from.id, tl.clips[0].id);
  near(hit.blend.progress, 0.25); near(hit.blend.fromSrc, 3.25); near(hit.srcTime, 0.25);
  assert.equal(hit.blend.kind, 'dissolve');
  assert.equal(M.locate(tl, 2.9).blend, null);
  assert.equal(M.locate(tl, 4.5).blend, null);
  assert.equal(M.locate(tl, 4.5).index, 1);
});

test('splitting a clip leaves a plain cut between its halves, and the EDL carries the transition', () => {
  const tl = three();
  M.setTransition(tl, tl.clips[1].id, 'dissolve', 1);
  const { left, right } = M.splitAt(tl, 5.5);
  assert.equal(left.transition, 'dissolve');
  assert.equal(right.transition, 'cut');
  const edl = M.toEdl(tl);
  assert.equal(edl.clips[1].transition, 'dissolve');
  assert.equal(edl.clips[1].trans_dur, 1);
  assert.equal(edl.clips[2].transition, 'cut');
});

// ---------- A2-A4 library sounds
test('sounds: add at a frame, move, trim both edges, fades and gain are clamped', () => {
  const tl = M.create(24);
  const a = M.addSound(tl, { sound: 'snd_1', version: 2, label: 'Line', track: 'voice', duration: 3, start: 1.01 });
  assert.equal(a.start, 1); assert.equal(a.out, 3); assert.equal(a.track, 'voice');
  assert.equal(M.addSound(tl, { sound: 'x', track: 'drums', duration: 1 }).track, 'effect');
  M.updateSound(tl, a.id, { out: 99 }); assert.equal(a.out, 3, 'out stays inside the sound');
  M.updateSound(tl, a.id, { out: 2 }); assert.equal(M.soundEnd(a), 3);
  M.trimSoundStart(tl, a.id, 1.5); assert.equal(a.start, 1.5); assert.equal(a.in, 0.5);
  M.trimSoundStart(tl, a.id, 0); assert.equal(a.start, 1); assert.equal(a.in, 0, 'the left edge cannot go before the sound starts');
  M.updateSound(tl, a.id, { gain_db: 40, fadeIn: 5, fadeOut: 0.3 }); assert.equal(a.gain_db, 12); assert.equal(a.fadeIn, 1); assert.equal(a.fadeOut, 0.3);
  M.updateSound(tl, a.id, { start: -4 }); assert.equal(a.start, 0);
});

test('placeLines: back to back, per picture cut, and how far a line runs into the next', () => {
  const seq = M.placeLines([2, 3, 1], { mode: 'sequential', start: 1, gap: 0.5 });
  assert.deepEqual(seq.map((p) => p.start), [1, 3.5, 7]);
  assert.ok(seq.every((p) => p.over === 0));
  const cut = M.placeLines([4, 1, 1, 1], { mode: 'per_cut', start: 0, gap: 0.5, cuts: [3, 6] });
  assert.deepEqual(cut.map((p) => p.start), [0, 3, 6, 7.5]);   // line 3 is on the last cut, line 4 follows it
  near(cut[0].over, 1);                                          // 4 s of speech into a 3 s picture
  assert.equal(cut[1].over, 0);
});

test('useSoundVersion points an item at the newer take and resets the trim', () => {
  const tl = M.create(24);
  M.addClip(tl, { src: 'a.mp4', srcDur: 4 });
  const a = M.addSound(tl, { sound: 's', version: 1, track: 'voice', duration: 4, start: 1 });
  M.updateSound(tl, a.id, { in: 1, fadeIn: 1.5 });
  M.useSoundVersion(tl, a.id, 3, 2);
  assert.deepEqual([a.version, a.in, a.out, a.srcDur, a.start, a.fadeIn], [3, 0, 2, 2, 1, 1]);
});

test('sounds: split, what plays at a time, snapping, removal, EDL with muted tracks left out', () => {
  const tl = M.create(24);
  const a = M.addSound(tl, { sound: 's', track: 'music', duration: 4, start: 2 });
  const b = M.splitSound(tl, a.id, 3);
  assert.equal(a.out, 1); assert.equal(b.start, 3); assert.equal(b.in, 1); assert.equal(b.out, 4);
  assert.equal(M.splitSound(tl, a.id, 2.01), null, 'too close to the edge');
  assert.deepEqual(M.soundsAt(tl, 3.5).map((x) => [x.item.id, x.offset]), [[b.id, 1.5]]);
  assert.ok(M.snapPoints(tl).includes(6));
  const v = M.addSound(tl, { sound: 'v', track: 'voice', duration: 1 });
  tl.mutedTracks = ['music'];
  const edl = M.toEdl(tl);
  assert.deepEqual(edl.audio.map((x) => x.sound), ['v']);
  assert.deepEqual(Object.keys(edl.audio[0]).sort(), ['fade_in', 'fade_out', 'gain_db', 'in', 'out', 'sound', 'start', 'track', 'version']);
  assert.ok(M.removeSound(tl, v.id)); assert.equal(tl.audio.length, 2);
  const old = { fps: 24, clips: [], overlays: [], markers: [] };
  assert.deepEqual(M.toEdl(old).audio, [], 'an old timeline without audio still exports');
});

// ---------- named rows (the Sound page)
function sounds() {
  const tl = three();
  const add = (track, start, duration) => M.addSound(tl, { sound: `${track}${start}`, track, start, duration });
  return { tl, v: add('voice', 2, 2), m: add('music', 0, 10), e: add('effect', 1, 1), e2: add('effect', 1.5, 1) };
}

test('rows: an older timeline shows its three lanes as rows and is not changed by looking', () => {
  const { tl, e } = sounds(); tl.mutedTracks = ['effect'];
  const before = JSON.stringify(tl);
  assert.deepEqual(M.rows(tl).map((r) => [r.id, r.mute]), [['voice', false], ['music', false], ['effect', true]]);
  assert.equal(M.audible(tl, e), false);
  assert.equal(JSON.stringify(tl), before);
  assert.ok(!('exact' in M.toEdl(tl).audio[0]), 'the old mix stays for old timelines');
});

test('rows: first edit writes them, lane mutes move over, sounds move between rows', () => {
  const { tl, m, e } = sounds(); tl.mutedTracks = ['effect'];
  const r = M.addRow(tl, { name: '  Mei steps ', type: 'effect' });
  assert.equal(r.name, 'Mei steps'); assert.deepEqual(tl.mutedTracks, []);
  assert.equal(M.audible(tl, e), false, 'still muted, now by its row');
  M.moveToRow(tl, e.id, r.id); assert.equal(M.audible(tl, e), true);
  M.moveToRow(tl, m.id, r.id); assert.equal(m.track, 'effect', 'a sound takes the kind of its row');
  assert.equal(M.moveToRow(tl, e.id, 'nope'), null);
});

test('rows: row volume adds to the sound volume in the export, muted rows are left out', () => {
  const { tl, m } = sounds();
  M.updateSound(tl, m.id, { gain_db: -6 }); M.updateRow(tl, 'music', { gain_db: -3 }); M.updateRow(tl, 'effect', { mute: true });
  M.updateRow(tl, 'voice', { gain_db: 99, name: ' ' });
  assert.equal(tl.rows[0].gain_db, 12); assert.equal(tl.rows[0].name, 'Voice', 'an empty name is ignored');
  const a = M.toEdl(tl).audio;
  assert.deepEqual(a.map((x) => [x.track, x.gain_db, x.exact]), [['voice', 12, true], ['music', -9, true]]);
});

test('rows: removing a row removes its sounds, the last row stays', () => {
  const { tl } = sounds();
  assert.ok(M.removeRow(tl, 'effect')); assert.equal(tl.audio.length, 2);
  assert.ok(M.removeRow(tl, 'music')); assert.equal(M.removeRow(tl, 'voice'), false);
  const late = M.addSound(tl, { sound: 'z', track: 'effect', duration: 1 });
  assert.equal(M.rowOf(tl, late).id, 'voice', 'a sound whose kind has no row still shows and plays');
});

test('rows: the Edit page mute covers all rows of a kind', () => {
  const { tl } = sounds(); M.addRow(tl, { name: 'Kite', type: 'effect' });
  M.updateRow(tl, 'effect', { mute: true }); assert.equal(M.trackMuted(tl, 'effect'), false, 'one row still plays');
  M.toggleTrack(tl, 'effect'); assert.ok(tl.rows.filter((r) => r.type === 'effect').every((r) => r.mute));
  M.toggleTrack(tl, 'effect'); assert.equal(M.trackMuted(tl, 'effect'), false);
});

test('rows: overlapping sounds stack, touching ones share a line', () => {
  const it = (id, start, len) => ({ id, start, in: 0, out: len });
  const s = M.stackSounds([it('a', 0, 2), it('b', 1, 2), it('c', 2, 1), it('d', 1.5, 1)]);
  assert.deepEqual(s.line, { a: 0, b: 1, d: 2, c: 0 }); assert.equal(s.count, 3);
  assert.equal(M.stackSounds([]).count, 1);
});

test('rows: music ducks under voice with close lines joined', () => {
  const { tl } = sounds(); M.addSound(tl, { sound: 'v2', track: 'voice', start: 4.25, duration: 1 });
  assert.deepEqual(M.duckPoints(tl), [[1.75, 1], [2, 0.398], [5.25, 0.398], [5.65, 1]]);
  near(M.levelAt(M.duckPoints(tl), 1.875), 0.699); assert.equal(M.levelAt([], 3), 1); assert.equal(M.levelAt(M.duckPoints(tl), 9), 1);
});

test('sound tools: curve, side and tone are kept inside limits, leave no empty fields, and reach the export', () => {
  const { tl, m, e } = sounds();
  M.updateSound(tl, m.id, { curve: [[8, -90], [2, 3], [99, 0]], pan: -2, tone: { low: 40, muffle: 0.5 } });
  assert.deepEqual([m.curve, m.pan, m.tone], [[[2, 3], [8, -60], [10, 0]], -1, { low: 18, muffle: 0.5 }]);
  near(M.curveAt(m, 5), -28.5); assert.equal(M.curveAt(m, 0), 3); assert.equal(M.curveAt(e, 1), 0);
  M.ensureRows(tl); const x = M.toEdl(tl).audio.find((a) => a.track === 'music');
  assert.deepEqual([x.curve.length, x.pan, x.tone.low], [3, -1, 18]);
  M.updateSound(tl, m.id, { curve: [], pan: 0, tone: { low: 0, muffle: 0 } });
  assert.ok(!('curve' in m) && !('pan' in m) && !('tone' in m));
  assert.deepEqual(M.panGains(0), [1, 1]); near(M.panGains(1)[0], 0); assert.equal(M.panGains(1)[1], 1);
});

test('sound tools: the halves of a split do not share their curve', () => {
  const { tl, m } = sounds(); M.updateSound(tl, m.id, { curve: [[1, 0], [9, -10]] });
  const b = M.splitSound(tl, m.id, 5); near(M.curveAt(b, 5), M.curveAt(m, 5));
  M.updateSound(tl, b.id, { curve: [[6, -3]] }); b.curve[0][1] = 9; assert.deepEqual(m.curve, [[1, 0], [9, -10]]);
});

test('sound tools: copies keep their distance and rows, and are their own', () => {
  const { tl, e, e2 } = sounds(); M.updateSound(tl, e.id, { tone: { low: 3 } }); e.origin = 'plan';
  const c = M.pasteSounds(tl, [e2, e], 6);
  assert.deepEqual(c.map((a) => [a.start, a.row]), [[6.5, 'effect'], [6, 'effect']]);
  assert.ok(new Set(tl.audio.map((a) => a.id)).size === tl.audio.length && !c[1].origin); c[1].tone.low = 9; assert.equal(e.tone.low, 3);
  near(M.shiftSounds(tl, [e.id, e2.id], -5), -1); assert.deepEqual([e.start, e2.start], [0, 0.5]);
});

test('sound tools: a swapped sound keeps volume and side, and its strike stays on the same moment', () => {
  const { tl, e } = sounds(); M.updateSound(tl, e.id, { gain_db: -7, fadeOut: 0.4, pan: 0.5, curve: [[0, -3]] });
  M.swapSound(tl, e.id, { sound: 'new', version: 2, label: 'New', duration: 0.5, hit: 0.3, wasHit: 0.1 });
  assert.deepEqual([e.sound, e.version, e.start, e.in, e.out, e.gain_db, e.fadeOut, e.pan, e.curve], ['new', 2, 0.8, 0, 0.5, -7, 0.25, 0.5, undefined]);
  M.updateSound(tl, e.id, { start: 0 }); M.swapSound(tl, e.id, { sound: 'z', duration: 1, hit: 0.5, wasHit: 0.3 });
  assert.deepEqual([e.start, e.in], [0, 0.2], 'no room before 0:00: the head is trimmed');
});

test('sound tools: a changed copy plays the same part in the same place', () => {
  const { tl, m } = sounds(); M.updateSound(tl, m.id, { in: 2, out: 6, curve: [[2, 0], [6, -6]] }); const at = m.start;
  M.useVariant(tl, m.id, { sound: 'fast', duration: 5, scale: 0.5 });
  assert.deepEqual([m.start, m.in, m.out, m.srcDur, m.curve], [at, 1, 3, 5, [[1, 0], [3, -6]]]);
  M.useVariant(tl, m.id, { sound: 'back', duration: 5, reverse: true });
  assert.deepEqual([m.in, m.out, m.curve], [2, 4, [[2, -6], [4, 0]]]);
  M.updateSound(tl, m.id, { in: 0, out: 5 }); M.useVariant(tl, m.id, { sound: 'hall', duration: 7 });
  assert.equal(m.out, 7, 'the tail of a room is heard when the whole sound was');
});
