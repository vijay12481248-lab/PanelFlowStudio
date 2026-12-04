import test from "node:test";
import assert from "node:assert/strict";
import { reconcileTimelineUpdates } from "../timelineReconciler";
import type { StoryEditorState, VideoScene, NarrationClip } from "@panelflow/shared-types";

test("reconcileTimelineUpdates - preserves manual user scene duration when AI proposes change", () => {
  const baseScene: VideoScene = {
    id: "sc1",
    title: "Battle Begins",
    sequence: 1,
    start_time_sec: 0,
    duration_sec: 4.0,
    layers: [],
    camera: { id: "c1", preset: "static", zoom_start: 1.0, zoom_end: 1.0 },
  };

  const userScene: VideoScene = {
    ...baseScene,
    duration_sec: 2.5, // User manually trimmed to 2.5s
  };

  const incomingScene: VideoScene = {
    ...baseScene,
    duration_sec: 5.0, // AI suggested lengthening to 5.0s
    title: "Battle Begins (AI Refined)",
  };

  const base: StoryEditorState = {
    project_id: "test",
    scenes: [baseScene],
    narration_clips: [],
    bgm_tracks: [],
    sfx_cues: [],
    playhead_sec: 0,
    is_playing: false,
    aspect_ratio: "16:9",
    ripple_edit: true,
  } as any;

  const user: StoryEditorState = { ...base, scenes: [userScene] };
  const incoming: StoryEditorState = { ...base, scenes: [incomingScene] };

  const outcome = reconcileTimelineUpdates(base, user, incoming);

  // User's manual trim to 2.5s must be strictly preserved
  assert.equal(outcome.state.scenes[0].duration_sec, 2.5);
  assert.equal(outcome.conflicts.length, 1);
  assert.equal(outcome.conflicts[0].field, "duration_sec");
  assert.equal(outcome.conflicts[0].resolution, "user_preserved");
});

test("reconcileTimelineUpdates - preserves user customized camera while applying AI script update", () => {
  const baseScene: VideoScene = {
    id: "sc1",
    title: "Scene 1",
    sequence: 1,
    start_time_sec: 0,
    duration_sec: 4.0,
    layers: [],
    camera: { id: "c1", preset: "static", zoom_start: 1.0, zoom_end: 1.0 },
  };

  const userScene: VideoScene = {
    ...baseScene,
    camera: { id: "c1", preset: "slow_zoom_in", zoom_start: 1.0, zoom_end: 1.4 }, // User customized zoom
  };

  const incomingScene: VideoScene = {
    ...baseScene,
    camera: { id: "c1", preset: "pan_right", zoom_start: 1.15, zoom_end: 1.15 }, // AI proposed pan
  };

  const baseClip: NarrationClip = {
    id: "narr1",
    scene_id: "sc1",
    speaker: "Hero",
    text: "Old text",
    emotion: "NEUTRAL",
    speed: 1,
    status: "DRAFT",
    start_time_sec: 0.5,
    duration_sec: 2.0,
  };

  const userClip: NarrationClip = { ...baseClip }; // User didn't touch text
  const incomingClip: NarrationClip = { ...baseClip, text: "Polished punchy dialogue!" }; // AI updated text

  const base: StoryEditorState = {
    project_id: "test",
    scenes: [baseScene],
    narration_clips: [baseClip],
    bgm_tracks: [],
    sfx_cues: [],
    playhead_sec: 0,
    is_playing: false,
    aspect_ratio: "16:9",
    ripple_edit: true,
  } as any;

  const user: StoryEditorState = { ...base, scenes: [userScene], narration_clips: [userClip] };
  const incoming: StoryEditorState = { ...base, scenes: [incomingScene], narration_clips: [incomingClip] };

  const outcome = reconcileTimelineUpdates(base, user, incoming);

  // User's custom camera is preserved
  assert.equal(outcome.state.scenes[0].camera?.preset, "slow_zoom_in");
  assert.equal(outcome.state.scenes[0].camera?.zoom_end, 1.4);

  // AI's text update is applied since user hadn't modified it
  assert.equal(outcome.state.narration_clips[0].text, "Polished punchy dialogue!");
});

test("reconcileTimelineUpdates - integrates newly generated TTS audio without overwriting user script edits", () => {
  const baseClip: NarrationClip = {
    id: "narr1",
    scene_id: "sc1",
    speaker: "Hero",
    text: "Original line",
    emotion: "NEUTRAL",
    speed: 1,
    status: "DRAFT",
    start_time_sec: 0.5,
    duration_sec: 2.0,
  };

  const userClip: NarrationClip = {
    ...baseClip,
    text: "My custom polished actor performance", // User edited text
  };

  const incomingClip: NarrationClip = {
    ...baseClip,
    audio_url: "/audio/takes/hero_take_2.wav",
    status: "READY",
    duration_sec: 2.8,
  };

  const base: StoryEditorState = {
    project_id: "test",
    scenes: [
      { id: "sc1", title: "Scene", sequence: 1, start_time_sec: 0, duration_sec: 4.0, layers: [] },
    ],
    narration_clips: [baseClip],
    bgm_tracks: [],
    sfx_cues: [],
    playhead_sec: 0,
    is_playing: false,
    aspect_ratio: "16:9",
    ripple_edit: true,
  } as any;

  const user: StoryEditorState = { ...base, narration_clips: [userClip] };
  const incoming: StoryEditorState = { ...base, narration_clips: [incomingClip] };

  const outcome = reconcileTimelineUpdates(base, user, incoming);

  // User's custom script text is preserved
  assert.equal(outcome.state.narration_clips[0].text, "My custom polished actor performance");

  // New audio URL is safely attached
  assert.equal(outcome.state.narration_clips[0].audio_url, "/audio/takes/hero_take_2.wav");
  assert.equal(outcome.state.narration_clips[0].status, "READY");
});
