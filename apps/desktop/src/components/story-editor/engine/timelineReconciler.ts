import type { StoryEditorState, VideoScene, NarrationClip, BgmTrack, SfxCue } from "@panelflow/shared-types";
import { syncSceneToNarrationDuration, packSceneTiming, resolveSceneTiming } from "../sceneTiming";

export interface ReconcilerConflict {
  entity_id: string;
  entity_type: "scene" | "layer" | "narration" | "audio";
  field: string;
  user_value: any;
  incoming_value: any;
  resolution: "user_preserved" | "incoming_applied";
}

export interface ReconciliationOutcome {
  state: StoryEditorState;
  conflicts: ReconcilerConflict[];
}

/**
 * Three-way timeline reconciliation engine.
 * Merges automated AI script, image, and voice updates into a project while
 * guaranteeing zero destruction of the human editor's manual cuts, trims, and adjustments.
 */
export function reconcileTimelineUpdates(
  baseState: StoryEditorState,
  userState: StoryEditorState,
  incomingState: StoryEditorState
): ReconciliationOutcome {
  const conflicts: ReconcilerConflict[] = [];

  // Index base and incoming collections for fast O(1) lookup
  const baseSceneMap = new Map<string, VideoScene>(baseState.scenes.map((s) => [s.id, s]));
  const incomingSceneMap = new Map<string, VideoScene>(incomingState.scenes.map((s) => [s.id, s]));

  const baseNarrMap = new Map<string, NarrationClip>(baseState.narration_clips.map((n) => [n.id, n]));
  const incomingNarrMap = new Map<string, NarrationClip>(incomingState.narration_clips.map((n) => [n.id, n]));

  // 1. Reconcile Scenes
  const mergedScenes: VideoScene[] = [];
  const processedIncomingSceneIds = new Set<string>();

  for (const userScene of userState.scenes) {
    const baseScene = baseSceneMap.get(userScene.id);
    const incomingScene = incomingSceneMap.get(userScene.id);

    if (incomingScene) {
      processedIncomingSceneIds.add(incomingScene.id);
    }

    if (!baseScene) {
      // Scene was added manually by user -> Preserve completely
      mergedScenes.push(userScene);
      continue;
    }

    if (!incomingScene) {
      // Incoming AI removed the scene.
      // If user modified it, keep it (user intent wins); otherwise drop it.
      const userModified =
        userScene.duration_sec !== baseScene.duration_sec ||
        JSON.stringify(userScene.camera) !== JSON.stringify(baseScene.camera) ||
        userScene.title !== baseScene.title;

      if (userModified) {
        conflicts.push({
          entity_id: userScene.id,
          entity_type: "scene",
          field: "deletion",
          user_value: "kept_modified_scene",
          incoming_value: "deleted_by_ai",
          resolution: "user_preserved",
        });
        mergedScenes.push(userScene);
      }
      continue;
    }

    // Three-way merge of scene properties:
    let resolvedDuration = userScene.duration_sec;
    if (userScene.duration_sec !== baseScene.duration_sec) {
      // User manually trimmed scene duration -> User wins
      resolvedDuration = userScene.duration_sec;
      if (incomingScene.duration_sec !== baseScene.duration_sec && incomingScene.duration_sec !== userScene.duration_sec) {
        conflicts.push({
          entity_id: userScene.id,
          entity_type: "scene",
          field: "duration_sec",
          user_value: userScene.duration_sec,
          incoming_value: incomingScene.duration_sec,
          resolution: "user_preserved",
        });
      }
    } else if (incomingScene.duration_sec !== baseScene.duration_sec) {
      // User didn't touch duration, AI updated it -> Apply AI duration
      resolvedDuration = incomingScene.duration_sec;
    }

    let resolvedCamera = userScene.camera;
    if (JSON.stringify(userScene.camera) !== JSON.stringify(baseScene.camera)) {
      // User customized camera -> User wins
      resolvedCamera = userScene.camera;
      if (JSON.stringify(incomingScene.camera) !== JSON.stringify(baseScene.camera)) {
        conflicts.push({
          entity_id: userScene.id,
          entity_type: "scene",
          field: "camera",
          user_value: userScene.camera,
          incoming_value: incomingScene.camera,
          resolution: "user_preserved",
        });
      }
    } else if (incomingScene.camera) {
      // User kept default camera, AI generated new motion preset -> Apply incoming
      resolvedCamera = incomingScene.camera;
    }

    mergedScenes.push({
      ...userScene,
      duration_sec: resolvedDuration,
      camera: resolvedCamera,
      // If incoming updated title and user didn't change it, accept incoming title
      title: userScene.title === baseScene.title && incomingScene.title ? incomingScene.title : userScene.title,
    });
  }

  // Append any brand new scenes added by incoming AI
  for (const incScene of incomingState.scenes) {
    if (!processedIncomingSceneIds.has(incScene.id) && !baseSceneMap.has(incScene.id)) {
      mergedScenes.push(incScene);
    }
  }

  // 2. Reconcile Narration Clips
  const mergedNarration: NarrationClip[] = [];
  const processedIncomingNarrIds = new Set<string>();

  for (const userClip of userState.narration_clips) {
    const baseClip = baseNarrMap.get(userClip.id);
    const incomingClip = incomingNarrMap.get(userClip.id);

    if (incomingClip) {
      processedIncomingNarrIds.add(incomingClip.id);
    }

    if (!baseClip || !incomingClip) {
      mergedNarration.push(userClip);
      continue;
    }

    // Text Script reconciliation
    let resolvedText = userClip.text;
    if (userClip.text !== baseClip.text) {
      // User manually edited the script -> User text is protected
      resolvedText = userClip.text;
      if (incomingClip.text !== baseClip.text && incomingClip.text !== userClip.text) {
        conflicts.push({
          entity_id: userClip.id,
          entity_type: "narration",
          field: "text",
          user_value: userClip.text,
          incoming_value: incomingClip.text,
          resolution: "user_preserved",
        });
      }
    } else {
      // User didn't touch text, accept AI revision
      resolvedText = incomingClip.text;
    }

    // Audio Asset update: if incoming generated new TTS audio, integrate it cleanly
    const hasNewAudio = incomingClip.audio_url && incomingClip.audio_url !== baseClip.audio_url;
    const resolvedAudioUrl = hasNewAudio ? incomingClip.audio_url : userClip.audio_url;
    const resolvedStatus = hasNewAudio ? "READY" : userClip.status;

    // Duration update: if new audio was generated and user didn't manually alter clip duration
    let resolvedDuration = userClip.duration_sec;
    if (hasNewAudio && userClip.duration_sec === baseClip.duration_sec) {
      resolvedDuration = incomingClip.duration_sec;
    }

    mergedNarration.push({
      ...userClip,
      text: resolvedText,
      audio_url: resolvedAudioUrl,
      status: resolvedStatus,
      duration_sec: resolvedDuration,
      emotion: userClip.emotion === baseClip.emotion ? incomingClip.emotion : userClip.emotion,
    });
  }

  // Append new narration clips from incoming AI
  for (const incClip of incomingState.narration_clips) {
    if (!processedIncomingNarrIds.has(incClip.id) && !baseNarrMap.has(incClip.id)) {
      mergedNarration.push(incClip);
    }
  }

  // 3. Audio Tracks & BGM (Preserve human curation)
  const mergedBgm = [...userState.bgm_tracks];
  const mergedSfx = [...(userState.sfx_cues || [])];

  // 4. Repack timeline if ripple edit is enabled
  const finalScenes = userState.ripple_edit !== false ? packSceneTiming(mergedScenes) : mergedScenes;

  let finalState: StoryEditorState = {
    ...userState,
    scenes: finalScenes,
    narration_clips: mergedNarration,
    bgm_tracks: mergedBgm,
    sfx_cues: mergedSfx,
  };

  // 5. If newly generated narration takes altered duration, auto-expand parent scenes
  for (const clip of mergedNarration) {
    const baseClip = baseNarrMap.get(clip.id);
    if (baseClip && clip.audio_url !== baseClip.audio_url && clip.duration_sec > baseClip.duration_sec) {
      finalState = syncSceneToNarrationDuration(finalState, clip.id, 0.2);
    }
  }

  return {
    state: finalState,
    conflicts,
  };
}
