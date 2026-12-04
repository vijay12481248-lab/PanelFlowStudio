import test from "node:test";
import assert from "node:assert/strict";
import { computeBgmDuckingMultiplier } from "../audioAdapter";
import { syncSceneToNarrationDuration, resolveSceneTiming } from "../sceneTiming";
import { solveBezierValue } from "../inspector/MotionCurveInspector";
import type { StoryEditorState, NarrationClip, VideoScene } from "@panelflow/shared-types";

test("computeBgmDuckingMultiplier - ramps smoothly with -8 dB target, 0.25s attack and 0.40s release", () => {
  const clips: NarrationClip[] = [
    {
      id: "n1",
      speaker: "Hero",
      text: "Look out!",
      emotion: "URGENT",
      speed: 1,
      status: "READY",
      start_time_sec: 2.0,
      duration_sec: 3.0, // active from 2.0 to 5.0
    },
  ];

  // 1. Idle time before narration -> Gain = 1.0 (0 dB)
  const gainIdleBefore = computeBgmDuckingMultiplier(1.0, clips, true, -8, 0.25, 0.40);
  assert.equal(gainIdleBefore, 1.0);

  // 2. Exact start -> Gain = 1.0 (beginning of attack)
  const gainAtStart = computeBgmDuckingMultiplier(2.0, clips, true, -8, 0.25, 0.40);
  assert.equal(gainAtStart, 1.0);

  // 3. Midpoint of attack (2.0 + 0.125 = 2.125) -> Intermediate attenuation
  const gainMidAttack = computeBgmDuckingMultiplier(2.125, clips, true, -8, 0.25, 0.40);
  const targetGain = Math.pow(10, -8 / 20); // ~0.3981
  assert.ok(gainMidAttack < 1.0 && gainMidAttack > targetGain, "Mid-attack gain should be between 1.0 and target gain");

  // 4. Fully ducked window (e.g. at 3.0s) -> Gain equals targetGain
  const gainFullyDucked = computeBgmDuckingMultiplier(3.0, clips, true, -8, 0.25, 0.40);
  assert.ok(Math.abs(gainFullyDucked - targetGain) < 0.001, "Should be fully ducked to -8 dB");

  // 5. Exact end of speech (5.0s) -> Still at targetGain, starting release
  const gainAtSpeechEnd = computeBgmDuckingMultiplier(5.0, clips, true, -8, 0.25, 0.40);
  assert.ok(Math.abs(gainAtSpeechEnd - targetGain) < 0.001);

  // 6. Midpoint of release (5.0 + 0.20 = 5.20s) -> Recovering
  const gainMidRelease = computeBgmDuckingMultiplier(5.20, clips, true, -8, 0.25, 0.40);
  assert.ok(gainMidRelease > targetGain && gainMidRelease < 1.0, "Mid-release gain should be recovering back to 1.0");

  // 7. Full release completion (5.40s) -> Gain = 1.0
  const gainAfterRelease = computeBgmDuckingMultiplier(5.45, clips, true, -8, 0.25, 0.40);
  assert.equal(gainAfterRelease, 1.0);
});

test("syncSceneToNarrationDuration - expands scene and ripples subsequent scenes when narration lengthens", () => {
  const initialScenes: VideoScene[] = [
    {
      id: "sc1",
      title: "Scene 1",
      sequence: 1,
      start_time_sec: 0,
      duration_sec: 3.0,
      layers: [],
    },
    {
      id: "sc2",
      title: "Scene 2",
      sequence: 2,
      start_time_sec: 3.0,
      duration_sec: 4.0,
      layers: [],
    },
  ];

  const initialClips: NarrationClip[] = [
    {
      id: "narr_long",
      scene_id: "sc1",
      linked_to_scene: true,
      scene_offset_sec: 0.5,
      start_time_sec: 0.5,
      duration_sec: 4.5, // 0.5 offset + 4.5 duration = 5.0s (exceeds Scene 1 duration of 3.0s)
      speaker: "Hero",
      text: "A very long monologue that needs more screen time.",
      emotion: "DRAMATIC",
      speed: 1,
      status: "READY",
    },
  ];

  const state: StoryEditorState = {
    project_id: "test",
    scenes: initialScenes,
    narration_clips: initialClips,
    bgm_tracks: [],
    sfx_cues: [],
    playhead_sec: 0,
    is_playing: false,
    aspect_ratio: "16:9",
    ripple_edit: true,
  } as any;

  const updatedState = syncSceneToNarrationDuration(state, "narr_long", 0.2);

  // Scene 1 duration should have expanded to offset (0.5) + duration (4.5) + padding (0.2) = 5.2s
  assert.equal(updatedState.scenes[0].duration_sec, 5.2);

  // Scene 2 should ripple to start at 5.2s
  const timed = resolveSceneTiming(updatedState.scenes);
  assert.equal(timed[1].start_time_sec, 5.2);
});

test("solveBezierValue - accurately evaluates cubic bezier curve endpoints and monotonic easing", () => {
  // Linear curve: (0, 0) to (1, 1)
  assert.equal(solveBezierValue(0.0, 0, 0, 1, 1), 0.0);
  assert.equal(solveBezierValue(1.0, 0, 0, 1, 1), 1.0);
  assert.ok(Math.abs(solveBezierValue(0.5, 0, 0, 1, 1) - 0.5) < 0.01);

  // Smoothstep ease curve: (0.25, 0.1, 0.25, 1.0)
  const valAtQuarter = solveBezierValue(0.25, 0.25, 0.1, 0.25, 1.0);
  const valAtThreeQuarter = solveBezierValue(0.75, 0.25, 0.1, 0.25, 1.0);

  assert.ok(valAtQuarter >= 0 && valAtQuarter <= 1);
  assert.ok(valAtThreeQuarter > valAtQuarter, "Bezier curve must be monotonically increasing");
});
