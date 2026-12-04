import test from "node:test";
import assert from "node:assert/strict";
import { resolveSceneTiming, packSceneTiming, sceneAtTime } from "../sceneTiming";
import { computeBgmDuckingMultiplier } from "../audioAdapter";
import { reconcileTimelineUpdates } from "../engine/timelineReconciler";
import { TimelineEngine } from "../engine/timelineEngine";
import type { StoryEditorState, VideoScene, NarrationClip, BgmTrack, SfxCue } from "@panelflow/shared-types";

test("Stress Test - 500+ Scenes & Narration Clips Timeline Performance", () => {
  const numScenes = 500;
  const scenes: VideoScene[] = [];
  const narrationClips: NarrationClip[] = [];

  for (let i = 0; i < numScenes; i++) {
    scenes.push({
      id: `sc_${i}`,
      title: `Scene #${i + 1}`,
      sequence: i + 1,
      start_time_sec: i * 4.0,
      duration_sec: 4.0,
      layers: [],
      camera: {
        id: `cam_${i}`,
        preset: i % 2 === 0 ? "slow_zoom_in" : "pan_right",
        zoom_start: 1.0,
        zoom_end: 1.15,
      },
    });

    narrationClips.push({
      id: `narr_${i}`,
      scene_id: `sc_${i}`,
      linked_to_scene: true,
      speaker: i % 3 === 0 ? "Narrator" : "Hero",
      text: `Line of dramatic monologue #${i + 1}`,
      emotion: "NEUTRAL",
      speed: 1,
      status: "READY",
      start_time_sec: i * 4.0 + 0.5,
      duration_sec: 2.8,
    });
  }

  // 1. Benchmark resolveSceneTiming and packSceneTiming
  const t0 = performance.now();
  const resolved = resolveSceneTiming(scenes);
  const packed = packSceneTiming(resolved);
  const timingDurationMs = performance.now() - t0;

  assert.equal(resolved.length, 500);
  assert.equal(packed.length, 500);
  assert.ok(timingDurationMs < 30, `resolveSceneTiming + packSceneTiming for 500 scenes took ${timingDurationMs.toFixed(2)}ms (must be < 30ms)`);

  // 2. Benchmark sceneAtTime scrubbing across 5,000 random seek operations
  const tSeekStart = performance.now();
  const totalDuration = 500 * 4.0; // 2000 seconds
  for (let s = 0; s < 5000; s++) {
    const randomTime = (s * 37.13) % totalDuration;
    const found = sceneAtTime(resolved, randomTime);
    assert.ok(found !== null, `Must locate scene at timestamp ${randomTime}`);
  }
  const seekDurationMs = performance.now() - tSeekStart;
  const avgSeekMs = seekDurationMs / 5000;
  assert.ok(avgSeekMs < 0.05, `Average seek latency was ${avgSeekMs.toFixed(4)}ms (must be < 0.05ms)`);

  // 3. Benchmark real-time speech ducking across 1,000 timeline positions
  const tDuckStart = performance.now();
  for (let d = 0; d < 1000; d++) {
    const time = (d * 19.7) % totalDuration;
    const gain = computeBgmDuckingMultiplier(time, narrationClips, true, -8, 0.25, 0.40);
    assert.ok(gain >= 0.39 && gain <= 1.0);
  }
  const duckDurationMs = performance.now() - tDuckStart;
  assert.ok(duckDurationMs < 50, `1,000 ducking calculations took ${duckDurationMs.toFixed(2)}ms (must be < 50ms)`);

  // 4. Benchmark 3-way reconciliation on 500 scenes and 500 clips
  const baseState: StoryEditorState = {
    project_id: "stress_proj",
    scenes: resolved,
    narration_clips: narrationClips,
    bgm_tracks: [],
    sfx_cues: [],
    playhead_sec: 0,
    is_playing: false,
    aspect_ratio: "16:9",
    ripple_edit: true,
  } as any;

  // Simulate user editing 10 scenes and 10 narration clips
  const userScenes = resolved.map((sc, i) => (i % 50 === 0 ? { ...sc, duration_sec: 3.2 } : sc));
  const userNarration = narrationClips.map((nc, i) => (i % 50 === 0 ? { ...nc, text: `User modified text #${i}` } : nc));
  const userState: StoryEditorState = { ...baseState, scenes: userScenes, narration_clips: userNarration };

  // Simulate AI incoming draft with newly generated audio for scene 200
  const incomingNarration = narrationClips.map((nc, i) =>
    i === 200 ? { ...nc, audio_url: "/new_audio_take.wav", status: "READY" as const, duration_sec: 3.5 } : nc
  );
  const incomingState: StoryEditorState = { ...baseState, narration_clips: incomingNarration };

  const tReconcileStart = performance.now();
  const outcome = reconcileTimelineUpdates(baseState, userState, incomingState);
  const reconcileDurationMs = performance.now() - tReconcileStart;

  assert.equal(outcome.state.scenes.length, 500);
  assert.equal(outcome.state.narration_clips.length, 500);
  assert.ok(reconcileDurationMs < 60, `3-way merge on 500 clips took ${reconcileDurationMs.toFixed(2)}ms (must be < 60ms)`);

  // 5. Headless TimelineEngine clock accuracy over 2,000s duration
  const engine = new TimelineEngine({ duration: totalDuration, fps: 60 });
  engine.setTime(1542.85);
  assert.equal(Math.round(engine.currentTime * 100) / 100, 1542.85);
  engine.dispose();
});
