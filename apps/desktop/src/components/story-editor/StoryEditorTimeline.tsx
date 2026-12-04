import React, { useRef, useState, useEffect, useCallback } from "react";
import { resolveSceneTiming, sceneTimelineDuration, trimSceneTiming, insertSceneTiming, alignLinkedNarration } from "./sceneTiming";
import { Icons, Button } from "@panelflow/ui";
import { api } from "@panelflow/api-client";
import { readPanelDrag, panelInsertionIndex, type PanelDragItem } from "./panelDrag";
import type {
  StoryEditorState,
  VideoScene,
  NarrationClip,
  VisualLayer,
  SfxCue,
} from "@panelflow/shared-types";

interface StoryEditorTimelineProps {
  state: StoryEditorState;
  onUpdateState: (updater: (prev: StoryEditorState) => StoryEditorState) => void;
  onSelectScene: (sceneId: string) => void;
  onSelectLayer: (layerId: string, sceneId: string) => void;
  onAddBlankScene: () => void;
  onSplitScene: (sceneId: string, atSec: number) => void;
  onDuplicateScene: (sceneId: string) => void;
  onDeleteScene: (sceneId: string) => void;
  onDeleteLayer?: (layerId: string, sceneId: string) => void;
  projectId?: string;
  canUndo?: boolean;
  canRedo?: boolean;
  onUndo?: () => void;
  onRedo?: () => void;
  onSelectMotionBadge?: (sceneId: string, layerId?: string) => void;
  onOpenNarrationStudio?: (segmentId?: string) => void;
  onOpenAudioLibrary?: (initialType?: "music" | "sfx") => void;
}

import {
  duplicateAudioClip,
  deleteAudioClip,
  applyAudioContractToState,
} from "./audioAdapter";
import {
  AudioPeaks,
  VisualTrack,
  Layer2Track,
  NarrationTrack,
  MotionFXTrack,
  MusicTrack,
  SfxTrack,
} from "./tracks";
import { TimelineEngine } from "./engine/timelineEngine";

const timelineTrackAliases: Record<string, string> = {
  Narration: "narration", Visuals: "visuals", "Layer 2": "layer2",
  "Motion / FX": "motion", Music: "music", SFX: "sfx",
};

export function getTimelineTrackState(tracks: StoryEditorState["track_states"], key: string) {
  return tracks?.[key] || tracks?.[timelineTrackAliases[key]] || { visible: true, locked: false };
}

// Write canonical keys for playback, retaining existing legacy aliases.
export function toggleTimelineTrackState(state: StoryEditorState, key: string, prop: "visible" | "locked"): StoryEditorState {
  const current = getTimelineTrackState(state.track_states, key);
  const next = { ...current, [prop]: !current[prop] };
  const alias = timelineTrackAliases[key];
  return {
    ...state,
    track_states: {
      ...state.track_states,
      [key]: next,
      ...(state.track_states?.[alias] ? { [alias]: next } : {}),
    },
  };
}

export const StoryEditorTimeline: React.FC<StoryEditorTimelineProps> = ({
  state,
  onUpdateState,
  onSelectScene,
  onSelectLayer,
  onAddBlankScene,
  onSplitScene,
  onDuplicateScene,
  onDeleteScene,
  onDeleteLayer,
  projectId,
  canUndo = false,
  canRedo = false,
  onUndo,
  onRedo,
  onSelectMotionBadge,
  onOpenNarrationStudio,
  onOpenAudioLibrary,
}) => {
  const rulerRef = useRef<HTMLDivElement>(null);
  const timelineScrollRef = useRef<HTMLDivElement>(null);
  const autoScrollRafRef = useRef<number | null>(null);
  const latestClientXRef = useRef<number>(0);
  const shiftKeyRef = useRef<boolean>(false);
  const snappingEnabled = state.snapping !== false;

  const getLayerImageUrl = (layer: VisualLayer): string => {
    const projId = projectId || state.project_id;
    if (projId && layer.source_panel_id && (!layer.image_url || layer.image_url.includes("/pages/"))) {
      return `${api.getPanelImageUrl(projId, layer.source_panel_id)}?v=${encodeURIComponent(layer.crop_filename || "detected")}`;
    }
    return layer.image_url;
  };

  // Drag and drop states
  const [dragOverInsertIndex, setDragOverInsertIndex] = useState<number | null>(null);
  const [panelInsertIndex, setPanelInsertIndex] = useState<number | null>(null);
  const [pendingPanelDrop, setPendingPanelDrop] = useState<{ items: PanelDragItem[]; index: number } | null>(null);
  const duplicateDialogRef = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!pendingPanelDrop) return;
    const dialog = duplicateDialogRef.current;
    if (dialog?.showModal) dialog.showModal();
    else dialog?.setAttribute("open", "");
    return () => { if (dialog?.open) dialog.close?.(); };
  }, [pendingPanelDrop]);
  useEffect(() => {
    // Source cards live outside the timeline; cancellation ends on the source.
    const clearInsertion = () => setPanelInsertIndex(null);
    window.addEventListener("dragend", clearInsertion);
    return () => window.removeEventListener("dragend", clearInsertion);
  }, []);
  const [dragOverSceneId, setDragOverSceneId] = useState<string | null>(null);
  const [dragOverLayerId, setDragOverLayerId] = useState<string | null>(null);
  const [dragOverNarrationId, setDragOverNarrationId] = useState<string | null>(null);
  const [dragOverMotionSceneId, setDragOverMotionSceneId] = useState<string | null>(null);

  // Trimming interaction state for scenes, layers, bgm, and sfx
  const [trimming, setTrimming] = useState<{
    type: "scene" | "layer" | "bgm" | "sfx";
    id: string;
    sceneId?: string;
    edge: "left" | "right";
    startMouseX: number;
    initialDuration: number;
    initialStartOffset?: number;
    initialStartTimeSec?: number;
  } | null>(null);

  // Narration drag-to-shift state
  const [draggingNarration, setDraggingNarration] = useState<{
    id: string;
    startMouseX: number;
    initialStartSec: number;
  } | null>(null);

  // Audio clip drag-to-shift state (BGM and SFX)
  const [draggingAudioClip, setDraggingAudioClip] = useState<{
    type: "bgm" | "sfx";
    id: string;
    startMouseX: number;
    initialStartSec: number;
  } | null>(null);

  const timedScenes = resolveSceneTiming(state.scenes);
  const totalDurationSec = sceneTimelineDuration(timedScenes);

  // Dedicated headless timeline engine synchronizer
  const timelineEngineRef = useRef<TimelineEngine | null>(null);
  if (!timelineEngineRef.current) {
    timelineEngineRef.current = new TimelineEngine({
      duration: totalDurationSec,
      fps: 30,
    });
  }

  useEffect(() => {
    const engine = timelineEngineRef.current;
    if (!engine) return;
    engine.setDuration(totalDurationSec);
  }, [totalDurationSec]);

  useEffect(() => {
    const engine = timelineEngineRef.current;
    if (!engine) return;
    if (Math.abs(engine.currentTime - state.playhead_sec) > 0.01) {
      engine.setTime(state.playhead_sec, false);
    }
  }, [state.playhead_sec]);

  useEffect(() => {
    return () => {
      timelineEngineRef.current?.dispose();
    };
  }, []);

  // Pixels per second based on zoom slider (zoom_level 50 to 250)
  const pxPerSec = 40 * (state.zoom_level / 100);
  const totalTimelineWidthPx = Math.max(1100, Math.max(30, totalDurationSec) * pxPerSec + 200);

  // Mouse Move listener for live trimming & narration shifting
  useEffect(() => {
    const handleWindowMouseMove = (e: MouseEvent) => {
      if (trimming) {
        const deltaPx = e.clientX - trimming.startMouseX;
        const deltaSec = deltaPx / pxPerSec;

        if (trimming.type === "scene") {
          const scene = state.scenes.find((s) => s.id === trimming.id);
          if (!scene) return;

          let nextDuration = trimming.initialDuration;
          if (trimming.edge === "right") {
            nextDuration = Math.max(0.8, Math.round((trimming.initialDuration + deltaSec) * 10) / 10);
          } else {
            nextDuration = Math.max(0.8, Math.round((trimming.initialDuration - deltaSec) * 10) / 10);
          }

          onUpdateState((prev) => trimSceneTiming(prev, trimming.id, nextDuration));
        } else if (trimming.type === "layer" && trimming.sceneId) {
          const sceneId = trimming.sceneId;
          const layerId = trimming.id;

          onUpdateState((prev) => ({
            ...prev,
            scenes: prev.scenes.map((sc) => {
              if (sc.id !== sceneId) return sc;
              return {
                ...sc,
                layers: sc.layers.map((ly) => {
                  if (ly.id !== layerId || ly.locked) return ly;
                  const currentStart = trimming.initialStartOffset ?? 0;
                  const currentDur = trimming.initialDuration;

                  if (trimming.edge === "left") {
                    const newStart = Math.max(0, Math.min(currentStart + currentDur - 0.4, currentStart + deltaSec));
                    const newDur = Math.max(0.4, currentDur - (newStart - currentStart));
                    return {
                      ...ly,
                      start_offset_sec: Math.round(newStart * 10) / 10,
                      duration_sec: Math.round(newDur * 10) / 10,
                    };
                  } else {
                    const newDur = Math.max(0.4, Math.min(sc.duration_sec - currentStart, currentDur + deltaSec));
                    return {
                      ...ly,
                      duration_sec: Math.round(newDur * 10) / 10,
                    };
                  }
                }),
              };
            }),
          }));
        } else if (trimming.type === "bgm") {
          onUpdateState((prev) => {
            const deltaPx = e.clientX - trimming.startMouseX;
            const deltaSec = deltaPx / pxPerSec;
            return {
              ...prev,
              bgm_tracks: prev.bgm_tracks.map((b) => {
                if (b.id !== trimming.id) return b;
                if (trimming.edge === "left") {
                  const initStart = trimming.initialStartTimeSec ?? b.start_time_sec;
                  const initDur = trimming.initialDuration;
                  const newStart = Math.max(0, Math.min(initStart + initDur - 0.5, initStart + deltaSec));
                  const newDur = Math.max(0.5, initDur - (newStart - initStart));
                  return {
                    ...b,
                    start_time_sec: Math.round(newStart * 10) / 10,
                    duration_sec: Math.round(newDur * 10) / 10,
                  };
                } else {
                  const newDur = Math.max(0.5, Math.round((trimming.initialDuration + deltaSec) * 10) / 10);
                  return { ...b, duration_sec: newDur };
                }
              }),
            };
          });
        } else if (trimming.type === "sfx") {
          onUpdateState((prev) => {
            const deltaPx = e.clientX - trimming.startMouseX;
            const deltaSec = deltaPx / pxPerSec;
            return {
              ...prev,
              sfx_cues: (prev.sfx_cues || []).map((s) => {
                if (s.id !== trimming.id) return s;
                if (trimming.edge === "left") {
                  const initStart = trimming.initialStartTimeSec ?? s.start_time_sec;
                  const initDur = trimming.initialDuration;
                  const newStart = Math.max(0, Math.min(initStart + initDur - 0.3, initStart + deltaSec));
                  const newDur = Math.max(0.3, initDur - (newStart - initStart));
                  return {
                    ...s,
                    start_time_sec: Math.round(newStart * 10) / 10,
                    duration_sec: Math.round(newDur * 10) / 10,
                  };
                } else {
                  const newDur = Math.max(0.3, Math.round((trimming.initialDuration + deltaSec) * 10) / 10);
                  return { ...s, duration_sec: newDur };
                }
              }),
            };
          });
        }
      } else if (draggingNarration) {
        const deltaPx = e.clientX - draggingNarration.startMouseX;
        const deltaSec = deltaPx / pxPerSec;
        const newStart = Math.max(0, Math.round((draggingNarration.initialStartSec + deltaSec) * 10) / 10);

        onUpdateState((prev) => ({
          ...prev,
          narration_clips: prev.narration_clips.map((n) => {
            if (n.id !== draggingNarration.id) return n;
            const parent = n.linked_to_scene !== false && n.scene_id ? resolveSceneTiming(prev.scenes).find((s) => s.id === n.scene_id) : undefined;
            const boundedStart = parent ? Math.max(parent.start_time_sec, newStart) : newStart;
            const newOffset = parent ? Math.round((boundedStart - parent.start_time_sec) * 10) / 10 : (n.scene_offset_sec || 0);
            return {
              ...n,
              start_time_sec: boundedStart,
              scene_offset_sec: newOffset,
            };
          }),
        }));
      } else if (draggingAudioClip) {
        const deltaPx = e.clientX - draggingAudioClip.startMouseX;
        const deltaSec = deltaPx / pxPerSec;
        let nextStart = Math.max(0, Math.round((draggingAudioClip.initialStartSec + deltaSec) * 10) / 10);

        // Magnetic snapping
        if (snappingEnabled) {
          if (Math.abs(nextStart - state.playhead_sec) < 0.25) {
            nextStart = state.playhead_sec;
          }
          for (const sc of resolveSceneTiming(state.scenes)) {
            let run = sc.start_time_sec;
            if (Math.abs(nextStart - run) < 0.25) {
              nextStart = run;
              break;
            }
            run += sc.duration_sec;
            if (Math.abs(nextStart - run) < 0.25) {
              nextStart = run;
              break;
            }
          }
        }

        if (draggingAudioClip.type === "bgm") {
          onUpdateState((prev) => ({
            ...prev,
            bgm_tracks: prev.bgm_tracks.map((b) =>
              b.id === draggingAudioClip.id ? { ...b, start_time_sec: nextStart } : b
            ),
          }));
        } else {
          onUpdateState((prev) => ({
            ...prev,
            sfx_cues: (prev.sfx_cues || []).map((s) =>
              s.id === draggingAudioClip.id ? { ...s, start_time_sec: nextStart } : s
            ),
          }));
        }
      }
    };

    const handleWindowMouseUp = () => {
      if (trimming) setTrimming(null);
      if (draggingNarration) setDraggingNarration(null);
      if (draggingAudioClip) setDraggingAudioClip(null);
    };

    if (trimming || draggingNarration || draggingAudioClip) {
      window.addEventListener("mousemove", handleWindowMouseMove);
      window.addEventListener("mouseup", handleWindowMouseUp);
    }
    return () => {
      window.removeEventListener("mousemove", handleWindowMouseMove);
      window.removeEventListener("mouseup", handleWindowMouseUp);
    };
  }, [trimming, draggingNarration, draggingAudioClip, snappingEnabled, state.playhead_sec, pxPerSec, state.scenes, onUpdateState]);

  // Smooth Scrubber Drag State
  const [isScrubbing, setIsScrubbing] = useState<boolean>(false);
  const wasPlayingBeforeScrubRef = useRef<boolean>(false);
  const scrubRafRef = useRef<number | null>(null);
  const lastScrubSecRef = useRef<number>(state.playhead_sec);

  // Compute precise time from pointer clientX with smooth thresholding
  const getTimeFromClientX = useCallback(
    (clientX: number, snap: boolean = snappingEnabled) => {
      const scrollContainer = timelineScrollRef.current;
      const ruler = rulerRef.current;
      let clickX = 0;
      if (scrollContainer && ruler) {
        const containerRect = scrollContainer.getBoundingClientRect();
        clickX = (clientX - containerRect.left) + scrollContainer.scrollLeft;
      } else if (ruler) {
        clickX = clientX - ruler.getBoundingClientRect().left;
      }
      let targetSec = Math.max(0, Math.min(totalDurationSec, clickX / pxPerSec));

      if (snap) {
        // Tight 0.12s threshold so snapping never feels sticky or stuttery
        for (const scene of resolveSceneTiming(state.scenes)) {
          let cumulative = scene.start_time_sec;
          if (Math.abs(targetSec - cumulative) < 0.12) {
            targetSec = cumulative;
            break;
          }
          cumulative += scene.duration_sec;
          if (Math.abs(targetSec - cumulative) < 0.12) {
            targetSec = cumulative;
            break;
          }
        }
      }
      return Math.round(targetSec * 1000) / 1000;
    },
    [totalDurationSec, pxPerSec, snappingEnabled, state.scenes]
  );

  // Smooth Scrubber Drag Handler for playhead diamond, line, and ruler
  const handleStartScrub = useCallback(
    (e: React.PointerEvent) => {
      if (e.button !== 0) return; // Only primary button
      e.preventDefault();
      e.stopPropagation();

      wasPlayingBeforeScrubRef.current = state.is_playing;
      if (state.is_playing) {
        onUpdateState((s) => ({ ...s, is_playing: false }));
      }

      setIsScrubbing(true);
      latestClientXRef.current = e.clientX;
      shiftKeyRef.current = e.shiftKey;

      const calcSec = (clientX: number, snap: boolean) => {
        const scrollContainer = timelineScrollRef.current;
        const ruler = rulerRef.current;
        let clickX = 0;
        if (scrollContainer && ruler) {
          const containerRect = scrollContainer.getBoundingClientRect();
          clickX = (clientX - containerRect.left) + scrollContainer.scrollLeft;
        } else if (ruler) {
          clickX = clientX - ruler.getBoundingClientRect().left;
        }
        let targetSec = Math.max(0, Math.min(totalDurationSec, clickX / pxPerSec));
        if (snap) {
          for (const scene of resolveSceneTiming(state.scenes)) {
            let cumulative = scene.start_time_sec;
            if (Math.abs(targetSec - cumulative) < 0.12) {
              targetSec = cumulative;
              break;
            }
            cumulative += scene.duration_sec;
            if (Math.abs(targetSec - cumulative) < 0.12) {
              targetSec = cumulative;
              break;
            }
          }
        }
        return Math.round(targetSec * 1000) / 1000;
      };

      const initialSec = calcSec(e.clientX, snappingEnabled && !e.shiftKey);
      lastScrubSecRef.current = initialSec;
      onUpdateState((s) => ({ ...s, playhead_sec: initialSec }));

      // Auto-scroll timeline while scrubbing near or past container edges
      const autoScrollLoop = () => {
        const scrollContainer = timelineScrollRef.current;
        if (scrollContainer) {
          const rect = scrollContainer.getBoundingClientRect();
          const clientX = latestClientXRef.current;
          const edgeThreshold = 60;
          let scrollDelta = 0;

          if (clientX > rect.right - edgeThreshold) {
            const distance = Math.max(1, clientX - (rect.right - edgeThreshold));
            scrollDelta = Math.min(30, Math.max(4, distance * 0.35));
          } else if (clientX < rect.left + edgeThreshold) {
            const distance = Math.max(1, (rect.left + edgeThreshold) - clientX);
            scrollDelta = -Math.min(30, Math.max(4, distance * 0.35));
          }

          if (scrollDelta !== 0) {
            const prevScroll = scrollContainer.scrollLeft;
            scrollContainer.scrollLeft += scrollDelta;
            if (scrollContainer.scrollLeft !== prevScroll) {
              const sec = calcSec(clientX, snappingEnabled && !shiftKeyRef.current);
              lastScrubSecRef.current = sec;
              onUpdateState((s) => ({ ...s, playhead_sec: sec }));
            }
          }
        }
        autoScrollRafRef.current = requestAnimationFrame(autoScrollLoop);
      };
      autoScrollRafRef.current = requestAnimationFrame(autoScrollLoop);

      const handlePointerMove = (ev: PointerEvent) => {
        ev.preventDefault();
        latestClientXRef.current = ev.clientX;
        shiftKeyRef.current = ev.shiftKey;
        if (scrubRafRef.current) cancelAnimationFrame(scrubRafRef.current);
        scrubRafRef.current = requestAnimationFrame(() => {
          const sec = calcSec(ev.clientX, snappingEnabled && !ev.shiftKey);
          lastScrubSecRef.current = sec;
          onUpdateState((s) => ({ ...s, playhead_sec: sec }));
        });
      };

      const handlePointerUp = (ev: PointerEvent) => {
        ev.preventDefault();
        window.removeEventListener("pointermove", handlePointerMove);
        window.removeEventListener("pointerup", handlePointerUp);
        if (scrubRafRef.current) {
          cancelAnimationFrame(scrubRafRef.current);
          scrubRafRef.current = null;
        }
        if (autoScrollRafRef.current) {
          cancelAnimationFrame(autoScrollRafRef.current);
          autoScrollRafRef.current = null;
        }
        setIsScrubbing(false);
        onUpdateState((s) => ({
          ...s,
          playhead_sec: Math.round(lastScrubSecRef.current * 100) / 100,
        }));
      };

      window.addEventListener("pointermove", handlePointerMove, { passive: false });
      window.addEventListener("pointerup", handlePointerUp);
    },
    [state.is_playing, totalDurationSec, pxPerSec, state.scenes, snappingEnabled, onUpdateState]
  );

  // Auto-scroll timeline to follow playhead during playback
  useEffect(() => {
    if (!state.is_playing || isScrubbing) return;
    const scrollEl = timelineScrollRef.current;
    if (!scrollEl) return;
    const playheadPx = state.playhead_sec * pxPerSec;
    const visibleStart = scrollEl.scrollLeft;
    const visibleEnd = visibleStart + scrollEl.clientWidth;
    if (playheadPx > visibleEnd - 80) {
      scrollEl.scrollLeft = playheadPx - 100;
    } else if (playheadPx < visibleStart) {
      scrollEl.scrollLeft = Math.max(0, playheadPx - 50);
    }
  }, [state.playhead_sec, state.is_playing, isScrubbing, pxPerSec]);

  useEffect(() => {
    return () => {
      if (scrubRafRef.current) cancelAnimationFrame(scrubRafRef.current);
      if (autoScrollRafRef.current) cancelAnimationFrame(autoScrollRafRef.current);
    };
  }, []);

  // Reorder scenes state update
  const handleReorderScenes = (fromIndex: number, toIndex: number) => {
    if (fromIndex === toIndex || fromIndex < 0 || toIndex < 0) return;
    onUpdateState((prev) => {
      const copy = resolveSceneTiming(prev.scenes);
      const [moved] = copy.splice(fromIndex, 1);
      if (!moved) return prev;
      const target = toIndex > fromIndex ? toIndex - 1 : toIndex;
      const resynced = insertSceneTiming(copy, moved, target, prev.ripple_edit !== false);
      const resyncedNarr = alignLinkedNarration(resynced, prev.narration_clips, prev.scenes);

      return {
        ...prev,
        scenes: resynced,
        narration_clips: resyncedNarr,
        selected_object: { type: "scene", id: moved.id },
      };
    });
  };

  // Swap positions of two scenes directly on drop
  const handleSwapScenes = (fromIndex: number, toIndex: number) => {
    if (fromIndex === toIndex || fromIndex < 0 || toIndex < 0) return;
    onUpdateState((prev) => {
      const copy = resolveSceneTiming(prev.scenes);
      if (!copy[fromIndex] || !copy[toIndex]) return prev;
      const sceneA = copy[fromIndex];
      const sceneB = copy[toIndex];

      if (prev.ripple_edit !== false) {
        copy[fromIndex] = sceneB;
        copy[toIndex] = sceneA;
        copy.forEach((sc, i) => {
          sc.sequence = i + 1;
        });
        let currentSec = 0;
        copy.forEach((sc) => {
          sc.start_time_sec = currentSec;
          currentSec += sc.duration_sec;
        });
      } else {
        const startA = sceneA.start_time_sec;
        const startB = sceneB.start_time_sec;
        sceneA.start_time_sec = startB;
        sceneB.start_time_sec = startA;
        copy[fromIndex] = sceneB;
        copy[toIndex] = sceneA;
        copy.sort((a, b) => a.start_time_sec - b.start_time_sec);
        copy.forEach((sc, i) => {
          sc.sequence = i + 1;
        });
      }

      const resyncedNarr = alignLinkedNarration(copy, prev.narration_clips, prev.scenes);
      return {
        ...prev,
        scenes: copy,
        narration_clips: resyncedNarr,
        selected_object: { type: "scene", id: sceneA.id },
      };
    });
  };

  // Insert new scene from panel at index
  const handleInsertSceneFromPanel = (input: PanelDragItem | PanelDragItem[], atIndex: number) => {
    const panels = Array.isArray(input) ? input : [input];
    onUpdateState((prev) => {
      const previousScenes = resolveSceneTiming(prev.scenes);
      const additions: VideoScene[] = [];
      for (const panelData of panels) {
        const projId = projectId || prev.project_id;
        const resolvedImg = panelData.panelId && projId
          ? `${api.getPanelImageUrl(projId, panelData.panelId)}?v=${encodeURIComponent(panelData.cropFilename || "detected")}`
          : panelData.imageUrl;
        const newSceneId = `scene_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
        const newLayerId = `layer_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
        const newLayer: VisualLayer = {
          id: newLayerId,
          source_page_id: panelData.pageId || "",
          source_panel_id: panelData.panelId,
          image_url: resolvedImg || "",
          page_sequence: panelData.pageSequence || 1,
          crop: panelData.crop || { x: 0, y: 0, width: 1, height: 1 },
          transform: { x: 0, y: 0, scale: 1.0, rotation: 0, opacity: 1.0, z_index: 1 },
          motion_preset: "slow_zoom_in",
          name: panelData.name || `Panel #${panelData.pageSequence}`,
          start_offset_sec: 0,
          duration_sec: 4.0,
        };

        const newScene: VideoScene = {
          id: newSceneId,
          sequence: atIndex + 1,
          title: `Scene — ${newLayer.name}`,
          duration_sec: 4.0,
          start_time_sec: 0,
          layers: [newLayer],
          transition_in: atIndex === 0 ? "fade" : "none",
        };

        additions.push(newScene);
      }
      if (!additions.length) return prev;
      const at = Math.max(0, Math.min(atIndex, previousScenes.length));
      const remaining = previousScenes;
      // Explicit insertion makes room even when trim ripple is off. Preserve gaps
      // and earlier anchors; only push following scenes that would overlap.
      const start = at > 0 ? remaining[at - 1].start_time_sec + remaining[at - 1].duration_sec : 0;
      let end = start;
      const placed = additions.map(scene => {
        const result = { ...scene, start_time_sec: end };
        end += scene.duration_sec;
        return result;
      });
      const combined = [...remaining.slice(0, at), ...placed, ...remaining.slice(at)];
      let cursor = 0;
      const resynced = combined.map((scene, index) => {
        const startTime = prev.ripple_edit !== false ? cursor : Math.max(cursor, scene.start_time_sec);
        cursor = startTime + scene.duration_sec;
        return { ...scene, sequence: index + 1, start_time_sec: startTime };
      });

      return {
        ...prev,
        scenes: resynced,
        narration_clips: alignLinkedNarration(resynced, prev.narration_clips, prev.scenes),
        selected_object: { type: "scene", id: placed[0].id },
        playhead_sec: resynced.find(scene => scene.id === placed[0].id)!.start_time_sec,
      };
    });
  };

  // Add layer to existing scene from panel
  const handleAddLayerToScene = (panelData: any, sceneId: string) => {
    onUpdateState((prev) => {
      const targetScene = prev.scenes.find((s) => s.id === sceneId);
      if (!targetScene) return prev;
      const projId = projectId || prev.project_id;
      const resolvedImg = panelData.panelId && projId
        ? `${api.getPanelImageUrl(projId, panelData.panelId)}?v=${encodeURIComponent(panelData.cropFilename || "detected")}`
        : panelData.imageUrl;
      const newLayerId = `layer_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
      const newLayer: VisualLayer = {
        id: newLayerId,
        source_page_id: panelData.pageId,
        source_panel_id: panelData.panelId,
        image_url: resolvedImg,
        page_sequence: panelData.pageSequence,
        crop: panelData.crop,
        transform: {
          x: 0,
          y: 0,
          scale: 1.0,
          rotation: 0,
          opacity: 1.0,
          z_index: targetScene.layers.length + 1,
        },
        motion_preset: "slow_zoom_in",
        name: panelData.name || `Panel #${panelData.pageSequence}`,
        start_offset_sec: 0,
        duration_sec: targetScene.duration_sec,
      };

      return {
        ...prev,
        scenes: prev.scenes.map((sc) => {
          if (sc.id !== sceneId) return sc;
          return {
            ...sc,
            layers: [...sc.layers, newLayer],
          };
        }),
        selected_object: { type: "layer", id: newLayerId, sceneId },
      };
    });
  };

  // Move layer from one scene to another
  const handleMoveLayer = (layerId: string, fromSceneId: string, toSceneId: string) => {
    onUpdateState((prev) => {
      const fromScene = prev.scenes.find((s) => s.id === fromSceneId);
      const toScene = prev.scenes.find((s) => s.id === toSceneId);
      if (!fromScene || !toScene || fromSceneId === toSceneId) return prev;
      const layer = fromScene.layers.find((l) => l.id === layerId);
      if (!layer) return prev;

      return {
        ...prev,
        scenes: prev.scenes.map((sc) => {
          if (sc.id === fromSceneId) {
            return { ...sc, layers: sc.layers.filter((l) => l.id !== layerId) };
          }
          if (sc.id === toSceneId) {
            return {
              ...sc,
              layers: [
                ...sc.layers,
                {
                  ...layer,
                  start_offset_sec: 0,
                  duration_sec: sc.duration_sec,
                  transform: { ...layer.transform, z_index: sc.layers.length + 1 },
                },
              ],
            };
          }
          return sc;
        }),
        selected_object: { type: "layer", id: layerId, sceneId: toSceneId },
      };
    });
  };

  // Replace the visual panel of an existing scene
  const handleReplaceSceneVisual = (panelData: any, sceneId: string) => {
    onUpdateState((prev) => {
      const targetScene = prev.scenes.find((s) => s.id === sceneId);
      if (!targetScene) return prev;
      const projId = projectId || prev.project_id;
      const resolvedImg =
        panelData.panelId && projId
          ? `${api.getPanelImageUrl(projId, panelData.panelId)}?v=${encodeURIComponent(panelData.cropFilename || "detected")}`
          : panelData.imageUrl;

      const newLayerName = panelData.name || `Panel #${panelData.pageSequence || 1}`;

      let updatedLayers: VisualLayer[];
      if (targetScene.layers.length > 0) {
        updatedLayers = targetScene.layers.map((ly, idx) => {
          if (idx === 0) {
            return {
              ...ly,
              source_page_id: panelData.pageId,
              source_panel_id: panelData.panelId,
              image_url: resolvedImg,
              page_sequence: panelData.pageSequence,
              crop: panelData.crop,
              name: newLayerName,
            };
          }
          return ly;
        });
      } else {
        const newLayerId = `layer_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
        updatedLayers = [
          {
            id: newLayerId,
            source_page_id: panelData.pageId,
            source_panel_id: panelData.panelId,
            image_url: resolvedImg,
            page_sequence: panelData.pageSequence,
            crop: panelData.crop,
            transform: { x: 0, y: 0, scale: 1.0, rotation: 0, opacity: 1.0, z_index: 1 },
            motion_preset: "slow_zoom_in",
            name: newLayerName,
            start_offset_sec: 0,
            duration_sec: targetScene.duration_sec,
          },
        ];
      }

      return {
        ...prev,
        scenes: prev.scenes.map((sc) => {
          if (sc.id !== sceneId) return sc;
          return {
            ...sc,
            title: `Scene — ${newLayerName}`,
            layers: updatedLayers,
          };
        }),
        selected_object: { type: "scene", id: sceneId },
      };
    });
  };

  // Replace the image/visual data of a specific layer
  const handleReplaceLayerVisual = (panelData: any, layerId: string, sceneId: string) => {
    onUpdateState((prev) => {
      const projId = projectId || prev.project_id;
      const resolvedImg =
        panelData.panelId && projId
          ? `${api.getPanelImageUrl(projId, panelData.panelId)}?v=${encodeURIComponent(panelData.cropFilename || "detected")}`
          : panelData.imageUrl;

      return {
        ...prev,
        scenes: prev.scenes.map((sc) => {
          if (sc.id !== sceneId) return sc;
          return {
            ...sc,
            layers: sc.layers.map((ly) => {
              if (ly.id !== layerId) return ly;
              return {
                ...ly,
                source_page_id: panelData.pageId,
                source_panel_id: panelData.panelId,
                image_url: resolvedImg,
                page_sequence: panelData.pageSequence,
                crop: panelData.crop,
                name: panelData.name || `Panel #${panelData.pageSequence || 1}`,
              };
            }),
          };
        }),
        selected_object: { type: "layer", id: layerId, sceneId },
      };
    });
  };

  // Swap or replace two visual layers across or within scenes
  const handleSwapOrReplaceLayers = (
    fromLayerId: string,
    fromSceneId: string,
    targetLayerId: string,
    targetSceneId: string
  ) => {
    if (fromLayerId === targetLayerId) return;
    onUpdateState((prev) => {
      const fromScene = prev.scenes.find((s) => s.id === fromSceneId);
      const targetScene = prev.scenes.find((s) => s.id === targetSceneId);
      if (!fromScene || !targetScene) return prev;

      const fromLayer = fromScene.layers.find((l) => l.id === fromLayerId);
      const targetLayer = targetScene.layers.find((l) => l.id === targetLayerId);
      if (!fromLayer || !targetLayer) return prev;

      if (fromSceneId === targetSceneId) {
        return {
          ...prev,
          scenes: prev.scenes.map((sc) => {
            if (sc.id !== fromSceneId) return sc;
            const newLayers = [...sc.layers];
            const iA = newLayers.findIndex((l) => l.id === fromLayerId);
            const iB = newLayers.findIndex((l) => l.id === targetLayerId);
            if (iA >= 0 && iB >= 0) {
              const temp = newLayers[iA];
              newLayers[iA] = newLayers[iB];
              newLayers[iB] = temp;
            }
            return { ...sc, layers: newLayers };
          }),
          selected_object: { type: "layer", id: fromLayerId, sceneId: targetSceneId },
        };
      } else {
        const adjustedFromLayer: VisualLayer = {
          ...fromLayer,
          start_offset_sec: 0,
          duration_sec: targetScene.duration_sec,
        };
        const adjustedTargetLayer: VisualLayer = {
          ...targetLayer,
          start_offset_sec: 0,
          duration_sec: fromScene.duration_sec,
        };

        return {
          ...prev,
          scenes: prev.scenes.map((sc) => {
            if (sc.id === fromSceneId) {
              return {
                ...sc,
                layers: sc.layers.map((l) => (l.id === fromLayerId ? adjustedTargetLayer : l)),
              };
            }
            if (sc.id === targetSceneId) {
              return {
                ...sc,
                layers: sc.layers.map((l) => (l.id === targetLayerId ? adjustedFromLayer : l)),
              };
            }
            return sc;
          }),
          selected_object: { type: "layer", id: fromLayerId, sceneId: targetSceneId },
        };
      }
    });
  };

  // Swap positions & timing of two narration clips
  const handleSwapNarrationClips = (fromId: string, toId: string) => {
    if (fromId === toId) return;
    onUpdateState((prev) => {
      const fromNarr = prev.narration_clips.find((n) => n.id === fromId);
      const toNarr = prev.narration_clips.find((n) => n.id === toId);
      if (!fromNarr || !toNarr) return prev;

      const fromTime = fromNarr.start_time_sec;
      const fromSceneId = fromNarr.scene_id;
      const fromOffset = fromNarr.scene_offset_sec;
      const fromLinked = fromNarr.linked_to_scene;

      const toTime = toNarr.start_time_sec;
      const toSceneId = toNarr.scene_id;
      const toOffset = toNarr.scene_offset_sec;
      const toLinked = toNarr.linked_to_scene;

      const updated = prev.narration_clips.map((n) => {
        if (n.id === fromId) {
          return {
            ...n,
            start_time_sec: toTime,
            scene_id: toSceneId,
            scene_offset_sec: toOffset,
            linked_to_scene: toLinked,
          };
        }
        if (n.id === toId) {
          return {
            ...n,
            start_time_sec: fromTime,
            scene_id: fromSceneId,
            scene_offset_sec: fromOffset,
            linked_to_scene: fromLinked,
          };
        }
        return n;
      });

      return {
        ...prev,
        narration_clips: updated.sort((a, b) => a.start_time_sec - b.start_time_sec),
        selected_object: { type: "narration", id: fromId },
      };
    });
  };

  // Attach/link narration to a scene when dropped onto a scene clip
  const handleAttachNarrationToScene = (narrationId: string, targetSceneId: string) => {
    onUpdateState((prev) => {
      const targetScene = resolveSceneTiming(prev.scenes).find((s) => s.id === targetSceneId);
      if (!targetScene) return prev;

      const updated = prev.narration_clips.map((n) => {
        if (n.id !== narrationId) return n;
        return {
          ...n,
          scene_id: targetSceneId,
          start_time_sec: targetScene.start_time_sec,
          scene_offset_sec: 0,
          linked_to_scene: true,
        };
      });

      return {
        ...prev,
        narration_clips: updated.sort((a, b) => a.start_time_sec - b.start_time_sec),
        selected_object: { type: "narration", id: narrationId },
      };
    });
  };

  // Transfer, replace, or swap motion effects between scenes
  const handleTransferOrSwapMotion = (motionData: any, targetSceneId: string) => {
    const fromSceneId = motionData.fromSceneId;
    if (fromSceneId === targetSceneId) return;

    onUpdateState((prev) => {
      const fromScene = prev.scenes.find((s) => s.id === fromSceneId);
      const targetScene = prev.scenes.find((s) => s.id === targetSceneId);
      if (!targetScene) return prev;

      if (motionData.type === "camera") {
        const sourceCamera = motionData.camera || fromScene?.camera;
        const targetCamera = targetScene.camera;

        return {
          ...prev,
          scenes: prev.scenes.map((sc) => {
            if (sc.id === targetSceneId) {
              return { ...sc, camera: sourceCamera ? { ...sourceCamera } : undefined };
            }
            if (fromScene && sc.id === fromSceneId) {
              return { ...sc, camera: targetCamera ? { ...targetCamera } : { preset: "static" as const } };
            }
            return sc;
          }),
          selected_object: { type: "scene", id: targetSceneId },
        };
      }

      // type === "layer_motion"
      const targetMotionLayer =
        targetScene.layers.find(
          (l) => (l.motion_preset && l.motion_preset !== "none") || l.animation_config?.preset === "custom"
        ) || targetScene.layers[0];

      const fromLayer = fromScene?.layers.find((l) => l.id === motionData.layerId);
      const targetPrevPreset = targetMotionLayer?.motion_preset;
      const targetPrevAnim = targetMotionLayer?.animation_config;

      return {
        ...prev,
        scenes: prev.scenes.map((sc) => {
          if (sc.id === targetSceneId) {
            if (sc.layers.length === 0) return sc;
            const targetLId = targetMotionLayer?.id || sc.layers[0].id;
            return {
              ...sc,
              layers: sc.layers.map((ly) => {
                if (ly.id !== targetLId) return ly;
                return {
                  ...ly,
                  motion_preset: motionData.motionPreset,
                  animation_config: motionData.animationConfig ? { ...motionData.animationConfig } : undefined,
                };
              }),
            };
          }
          if (fromScene && sc.id === fromSceneId && fromLayer) {
            return {
              ...sc,
              layers: sc.layers.map((ly) => {
                if (ly.id !== fromLayer.id) return ly;
                return {
                  ...ly,
                  motion_preset: targetPrevPreset || "none",
                  animation_config: targetPrevAnim ? { ...targetPrevAnim } : undefined,
                };
              }),
            };
          }
          return sc;
        }),
        selected_object: { type: "scene", id: targetSceneId },
      };
    });
  };

  // Toggle narration link
  const handleToggleNarrationLink = (narrationId: string) => {
    onUpdateState((prev) => ({
      ...prev,
      narration_clips: prev.narration_clips.map((n) => {
        if (n.id !== narrationId) return n;
        const willBeLinked = n.linked_to_scene === false;
        if (!willBeLinked) {
          // Unlinking preserves exact absolute timeline position
          return {
            ...n,
            linked_to_scene: false,
          };
        }
        // Relinking: find parent scene under or nearest start_time_sec
        const parentScene = prev.scenes.find(
          (s) => n.start_time_sec >= s.start_time_sec && n.start_time_sec < s.start_time_sec + s.duration_sec
        ) || prev.scenes[0];
        const offset = parentScene ? Math.max(0, Math.round((n.start_time_sec - parentScene.start_time_sec) * 10) / 10) : 0;
        return {
          ...n,
          linked_to_scene: true,
          scene_id: parentScene?.id,
          scene_offset_sec: offset,
        };
      }),
    }));
  };

  // Generate tick markers every 5 seconds
  const tickIntervalSec = 5;
  const ticksCount = Math.ceil(Math.max(30, totalDurationSec) / tickIntervalSec) + 1;

  const formatRulerTime = (secs: number) => {
    const m = Math.floor(secs / 60);
    const s = Math.floor(secs % 60);
    return `${m.toString().padStart(2, "0")}:${s.toString().padStart(2, "0")}`;
  };

  const selectedSceneId =
    state.selected_object?.type === "scene"
      ? state.selected_object.id
      : state.selected_object?.type === "layer"
      ? state.selected_object.sceneId
      : null;

  const isAdvancedMode = state.mode === "advanced";

  const toggleTrack = (trackName: string, prop: "visible" | "locked") => {
    onUpdateState((prev) => toggleTimelineTrackState(prev, trackName, prop));
  };

  const visualDropEffect = (transfer: DataTransfer) =>
    transfer.types.some(
      (type) =>
        type === "application/panelflow-scene-reorder" ||
        type === "application/panelflow-layer-move" ||
        type === "application/panelflow-narration-reorder" ||
        type === "application/panelflow-motion-move"
    )
      ? "move"
      : "copy";

  const laneProps = (key: string) => {
    const track = getTimelineTrackState(state.track_states, key);
    const guardEditing = (e: React.SyntheticEvent) => {
      const mouseDown = e.type === "mousedown";
      if (track.locked || !track.visible || (mouseDown && (e as React.MouseEvent).button !== 0) || (e.type === "dragstart" && trimming)) {
        e.preventDefault();
        e.stopPropagation();
      } else if (mouseDown && (e.target as HTMLElement).closest?.("[data-timeline-trim]")) {
        // A trim is a mouse gesture, never the ancestor clip's native HTML drag.
        e.preventDefault();
      }
    };
    return {
      "data-visible": track.visible,
      "data-locked": track.locked,
      onPointerDown: (e: React.PointerEvent) => {
        // Clips keep their own editing gesture; empty lane space still scrubs.
        if (e.target !== e.currentTarget || track.locked || !track.visible) e.stopPropagation();
      },
      onMouseDownCapture: guardEditing,
      onDragStartCapture: guardEditing,
      onDropCapture: guardEditing,
      onClickCapture: guardEditing,
      onDoubleClickCapture: guardEditing,
    };
  };

  // Keep existing SFX available without inventing audio assets.
  const sfxList: SfxCue[] = state.sfx_cues || [];
  const showSfx = isAdvancedMode || sfxList.length > 0;

  const presetLabels: Record<string, string> = {
    slow_zoom_in: "Zoom In",
    slow_zoom_out: "Zoom Out",
    pan_left: "Pan Left",
    pan_right: "Pan Right",
    pan_up: "Pan Up",
    pan_down: "Pan Down",
    diagonal_pan: "Diag Pan",
    slide_in_left: "Slide L",
    slide_in_right: "Slide R",
    slide_in_top: "Slide Top",
    slide_in_bottom: "Slide Btm",
    slide_out: "Slide Out",
    fade_in: "Fade In",
    fade_out: "Fade Out",
    fade_in_out: "Fade In/Out",
    opacity_reveal: "Reveal",
    shake_impact: "Impact Shake",
    move: "Move",
    rise: "Rise",
    fall: "Fall",
    scale_up: "Scale Up",
    scale_down: "Scale Down",
    rotate: "Rotate",
    flash: "Flash",
    blur: "Blur FX",
    cross_dissolve: "Dissolve",
    wipe: "Wipe FX",
    custom: "Keyframes",
  };

  return (
    <div className="pf-editor-timeline bg-ink flex flex-col select-none shrink-0 overflow-hidden font-sans"
      style={{ height: showSfx ? 282 : 246 }}>
      {pendingPanelDrop && <dialog ref={duplicateDialogRef} aria-label="Add duplicate panels?" aria-describedby="duplicate-panel-message"
        className="fixed inset-0 m-auto w-[min(420px,90vw)] rounded-xl border border-edge bg-ink p-5 text-fg shadow-2xl backdrop:bg-black/70"
        onCancel={event => { event.preventDefault(); setPendingPanelDrop(null); }}>
        <h2 className="text-base font-semibold mb-3">{pendingPanelDrop.items.length === 1 ? "Add duplicate panel?" : "Add duplicate panels?"}</h2>
        <p id="duplicate-panel-message" className="text-sm text-fg-dim mb-5">
          {pendingPanelDrop.items.length === 1
            ? "Are you sure you want to add this duplicate panel to the timeline?"
            : "Some selected panels are already on the timeline. Are you sure you want to add the selected panels, including duplicates?"}
        </p>
        <div className="flex justify-end gap-2">
          <button type="button" autoFocus data-cancel-duplicate-panels className="rounded-md border border-edge px-3 py-2 text-sm hover:bg-flat"
            onClick={() => setPendingPanelDrop(null)}>Cancel</button>
          <button type="button" data-confirm-duplicate-panels className="rounded-md bg-accent px-3 py-2 text-sm text-white hover:bg-accent"
            onClick={() => {
              const pending = pendingPanelDrop;
              setPendingPanelDrop(null);
              handleInsertSceneFromPanel(pending.items, pending.index);
            }}>{pendingPanelDrop.items.length === 1 ? "Add duplicate panel" : "Add panels"}</button>
        </div>
      </dialog>}
      <style>{`
        .pf-editor-timeline { border: 1px solid #162049; border-radius: 14px; background: #0c1433; }
        .pf-editor-timeline .pf-timeline-track-header { height: 34px; flex-shrink: 0; display: flex; align-items: center; justify-content: space-between; padding: 0 12px; border-bottom: 1px solid #162049; font-size: 11px; background: linear-gradient(90deg,#0c1433,#0c1433); }
        .pf-editor-timeline .pf-timeline-track-header button { padding: 3px; border-radius: 4px; }
        .pf-editor-timeline button:hover { filter: brightness(1.25); }
        .pf-editor-timeline button:focus-visible, .pf-editor-timeline input:focus-visible { outline: 2px solid #7aa2ff; outline-offset: 2px; }
        .pf-editor-timeline .pf-timeline-track-header button[aria-pressed=true] { color: #7aa2ff; }
        .pf-editor-timeline [data-timeline-lane] { height: 34px; border-bottom: 1px solid #162049; }
        .pf-editor-timeline [data-timeline-lane][data-visible=false] > * { visibility: hidden; pointer-events: none; }
        .pf-editor-timeline [data-timeline-lane][data-locked=true] { cursor: not-allowed; }
        .pf-editor-timeline .pf-timeline-waveform { display: flex; align-items: center; gap: 2px; height: 20px; width: 90px; overflow: hidden; opacity: .7; pointer-events: none; }
        .pf-editor-timeline .pf-timeline-waveform > span { flex: 1; min-width: 1px; background: currentColor; border-radius: 1px; }
        .pf-editor-timeline .pf-timeline-audio-bar { display: block; width: 36px; height: 2px; border-radius: 2px; background: currentColor; opacity: .35; pointer-events: none; }
        .pf-editor-timeline [data-timeline-lane="Narration"] { color: #46d6a3; }
        .pf-editor-timeline [data-timeline-lane="Visuals"] { color: #3b6bf5; }
        .pf-editor-timeline [data-timeline-lane="Layer 2"] { color: #7aa2ff; }
        .pf-editor-timeline [data-timeline-lane="Motion / FX"] { color: #7aa2ff; }
        .pf-editor-timeline [data-timeline-lane="Music"] { color: #f0b35a; }
      `}</style>
      {/* 1. Timeline Toolbar */}
      <div className="h-10 px-4 bg-navy/95 border-b border-edge flex items-center justify-between shrink-0">
        {/* Left Editing Tools */}
        <div className="flex items-center gap-1.5 text-fg-dim">
          <button
            type="button"
            onClick={onUndo}
            disabled={!canUndo}
            className="p-1.5 rounded hover:text-white disabled:opacity-30 transition-colors"
            aria-label="Undo (Ctrl+Z)"
            title="Undo (Ctrl+Z)"
          >
            <Icons.Undo className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={onRedo}
            disabled={!canRedo}
            className="p-1.5 rounded hover:text-white disabled:opacity-30 transition-colors"
            aria-label="Redo (Ctrl+Y)"
            title="Redo (Ctrl+Y)"
          >
            <Icons.Redo className="w-3.5 h-3.5" />
          </button>

          <div className="h-4 w-px bg-flat mx-1" />

          {(selectedSceneId || state.selected_object?.type === "layer") && (
            <button
              type="button"
              onClick={() => {
                if (state.selected_object?.type === "layer") {
                  const { id: layerId, sceneId } = state.selected_object;
                  const sc = state.scenes.find((s) => s.id === sceneId);
                  if (sc && sc.layers.length <= 1) {
                    onDeleteScene(sceneId);
                  } else if (onDeleteLayer && sceneId) {
                    onDeleteLayer(layerId, sceneId);
                  } else if (selectedSceneId) {
                    onDeleteScene(selectedSceneId);
                  }
                } else if (selectedSceneId) {
                  onDeleteScene(selectedSceneId);
                }
              }}
              className="p-1.5 rounded hover:text-bad transition-colors"
              aria-label="Delete Selected Clip (Del)"
              title="Delete Selected Clip / Panel (Del)"
            >
              <Icons.Trash className="w-3.5 h-3.5" />
            </button>
          )}

          {selectedSceneId && (
            <button
              type="button"
              onClick={() => onSplitScene(selectedSceneId, state.playhead_sec)}
              className="p-1.5 rounded hover:text-info transition-colors"
              aria-label="Split Scene at Playhead (Scissors)"
              title="Split Scene at Playhead (Scissors)"
            >
              <Icons.Scissors className="w-3.5 h-3.5" />
            </button>
          )}

          {selectedSceneId && (
            <button
              type="button"
              onClick={() => onDuplicateScene(selectedSceneId)}
              className="p-1.5 rounded hover:text-white transition-colors"
              aria-label="Duplicate Selected Scene"
              title="Duplicate Selected Scene"
            >
              <Icons.Copy className="w-3.5 h-3.5" />
            </button>
          )}

          <div className="h-4 w-px bg-flat mx-1" />

          {/* Magnetic Snapping Toggle */}
          <button
            type="button"
            onClick={() => onUpdateState((s) => ({ ...s, snapping: s.snapping === false }))}
            className={`p-1.5 rounded transition-colors ${
              snappingEnabled ? "text-info bg-flat" : "hover:text-white"
            }`}
            aria-label="Toggle Magnetic Snapping"
            title="Toggle Magnetic Snapping"
          >
            <Icons.Maximize className="w-3.5 h-3.5" />
          </button>

          {/* Ripple Edit Toggle */}
          <button
            type="button"
            onClick={() =>
              onUpdateState((s) => ({
                ...s,
                ripple_edit: s.ripple_edit === false ? true : false,
              }))
            }
            className={`px-2 py-1 rounded text-[11px] font-semibold flex items-center gap-1 transition-colors ${
              state.ripple_edit !== false
                ? "bg-accent/60 text-info border border-accent/60"
                : "bg-flat text-fg-dim hover:text-white"
            }`}
            aria-label="Ripple Edit: subsequent scenes automatically slide when trimming or moving clips"
            title={state.ripple_edit === false ? "Ripple OFF: existing scene starts stay fixed. Growth stops at the next scene; inserts and moves use a free gap or append at the end." : "Ripple Edit: subsequent scenes automatically slide when trimming or moving clips"}
          >
            <Icons.Layers className="w-3 h-3" />
            <span>Ripple: {state.ripple_edit !== false ? "ON" : "OFF"}</span>
          </button>

          <button
            type="button"
            onClick={onAddBlankScene}
            className="px-2 py-1 rounded bg-flat hover:bg-glass-hi text-xs text-fg font-medium flex items-center gap-1"
            aria-label="Insert new blank scene"
            title="Insert new blank scene"
          >
            <Icons.Plus className="w-3.5 h-3.5" />
            <span>Scene</span>
          </button>
        </div>

        {/* Center Transport & Playback Controls */}
        <div className="flex items-center gap-2.5">
          {/* Return to Start (00:00) */}
          <button
            type="button"
            onClick={() => onUpdateState((s) => ({ ...s, playhead_sec: 0 }))}
            className="p-1 rounded text-fg-dim hover:text-white hover:bg-flat transition-colors"
            aria-label="Return to Start (00:00)"
            title="Return to Start (00:00)"
          >
            <Icons.Rotate className="w-3.5 h-3.5" />
          </button>

          {/* Step Back -0.1s */}
          <button
            type="button"
            onClick={() => onUpdateState((s) => ({ ...s, playhead_sec: Math.max(0, s.playhead_sec - 0.1) }))}
            className="p-1 rounded text-fg-dim hover:text-white hover:bg-flat transition-colors"
            aria-label="Step Back 0.1s"
            title="Step Back 0.1s"
          >
            <Icons.ChevronDown className="w-3.5 h-3.5 rotate-90" />
          </button>

          {/* Main Play / Pause Button */}
          <button
            type="button"
            onClick={() => onUpdateState((s) => ({ ...s, is_playing: !s.is_playing }))}
            className={`px-3 py-1 rounded-full text-xs font-semibold flex items-center gap-1.5 shadow-md transition-all active:scale-95 ${
              state.is_playing
                ? "bg-warn hover:bg-warn text-white ring-2 ring-warn/40"
                : "bg-accent hover:bg-accent text-white ring-2 ring-accent/40"
            }`}
            aria-label={state.is_playing ? "Pause video" : "Play video"}
            title={state.is_playing ? "Pause Video (Space)" : "Play Video (Space)"}
          >
            {state.is_playing ? (
              <>
                <Icons.Pause className="w-3.5 h-3.5 fill-current" />
                <span>Pause</span>
              </>
            ) : (
              <>
                <Icons.Play className="w-3.5 h-3.5 fill-current ml-0.5" />
                <span>Play</span>
              </>
            )}
          </button>

          {/* Step Forward +0.1s */}
          <button
            type="button"
            onClick={() => onUpdateState((s) => ({ ...s, playhead_sec: Math.min(totalDurationSec, s.playhead_sec + 0.1) }))}
            className="p-1 rounded text-fg-dim hover:text-white hover:bg-flat transition-colors"
            aria-label="Step Forward 0.1s"
            title="Step Forward 0.1s"
          >
            <Icons.ChevronDown className="w-3.5 h-3.5 -rotate-90" />
          </button>

          {/* Timecode Readout */}
          <div className="font-mono text-xs flex items-center gap-1 bg-ink/80 px-2 py-0.5 rounded border border-edge shadow-inner">
            <span className="text-fg font-bold">{formatRulerTime(state.playhead_sec)}</span>
            <span className="text-fg-faint">/</span>
            <span className="text-fg-dim">{formatRulerTime(totalDurationSec)}</span>
          </div>

          {/* Mode Indicator */}
          <span className="text-[10px] uppercase font-mono px-2 py-0.5 rounded bg-flat/80 text-fg-dim border border-edge ml-1">
            {isAdvancedMode ? "Advanced Multitrack" : "Simple Storyline"}
          </span>
        </div>

        {/* Right Zoom Controls */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onUpdateState((s) => ({ ...s, zoom_level: Math.max(50, s.zoom_level - 15) }))}
            className="p-1 text-fg-dim hover:text-white"
            aria-label="Zoom Timeline Out"
            title="Zoom Timeline Out"
          >
            <Icons.ZoomOut className="w-3.5 h-3.5" />
          </button>
          <input
            aria-label="Timeline zoom"
            type="range"
            min="50"
            max="250"
            step="10"
            value={state.zoom_level}
            onChange={(e) =>
              onUpdateState((s) => ({ ...s, zoom_level: parseInt(e.target.value) || 100 }))
            }
            className="w-24 accent-accent h-1 bg-flat rounded cursor-pointer"
          />
          <button
            type="button"
            onClick={() => onUpdateState((s) => ({ ...s, zoom_level: Math.min(250, s.zoom_level + 15) }))}
            className="p-1 text-fg-dim hover:text-white"
            aria-label="Zoom Timeline In"
            title="Zoom Timeline In"
          >
            <Icons.ZoomIn className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* 2. Multi-track Container (Track Headers Left + Track Canvas Right) */}
      <div className="flex-1 flex overflow-hidden">
        {/* Left Track Headers Column */}
        <div className="w-60 bg-ink border-r border-edge flex flex-col shrink-0 text-xs select-none">
          {/* Header spacer for ruler */}
          <div className="h-6 border-b border-edge/80 px-3 flex items-center text-[10px] font-mono text-fg-faint">
            TRACKS
          </div>

          {[
            { key: "Narration", label: "Narration", Icon: Icons.MessageSquare, color: "#46d6a3", open: onOpenNarrationStudio ? () => onOpenNarrationStudio() : undefined },
            { key: "Visuals", label: "Visuals", Icon: Icons.Film, color: "#3b6bf5" },
            { key: "Layer 2", label: "Layers", Icon: Icons.Layers, color: "#7aa2ff" },
            { key: "Motion / FX", label: "Motion / FX", Icon: Icons.Sparkles, color: "#7aa2ff" },
            { key: "Music", label: "Music", Icon: Icons.Music, color: "#f0b35a", open: onOpenAudioLibrary ? () => onOpenAudioLibrary("music") : undefined },
            ...(showSfx ? [{ key: "SFX", label: "SFX", Icon: Icons.Volume, color: "#7aa2ff", open: onOpenAudioLibrary ? () => onOpenAudioLibrary("sfx") : undefined }] : []),
          ].map(({ key, label, Icon, color, open }) => {
            const track = getTimelineTrackState(state.track_states, key);
            return (
              <div key={key} className="pf-timeline-track-header" style={{ color }}>
                <span className="flex items-center gap-2 font-semibold min-w-0"><Icon className="w-4 h-4 shrink-0" />{label}</span>
                <div className="flex items-center gap-1 text-fg-dim">
                  {open && <button type="button" onClick={open} aria-label={key === "Narration" ? "Open Narration Studio" : `Add ${label} from Audio Library`} title={key === "Narration" ? "Open Narration Studio" : `Add ${label}`}><Icons.Plus className="w-3 h-3" /></button>}
                  <button type="button" onClick={() => toggleTrack(key, "visible")} aria-label={`Toggle ${label} visibility`} aria-pressed={track.visible} title={`${track.visible ? "Hide" : "Show"} ${label}`}><Icons.Eye className="w-3.5 h-3.5" /></button>
                  <button type="button" onClick={() => toggleTrack(key, "locked")} aria-label={`Toggle ${label} lock`} aria-pressed={track.locked} title={`${track.locked ? "Unlock" : "Lock"} ${label}`}><Icons.Lock className="w-3.5 h-3.5" /></button>
                </div>
              </div>
            );
          })}
        </div>

        {/* Right Shared Time Ruler & Synchronized Track Lanes */}
        <div
          onDragOverCapture={(e) => {
            if (!e.dataTransfer.types.includes("application/panelflow-panel")) return;
            const lane = (e.target as HTMLElement).closest<HTMLElement>("[data-timeline-lane]");
            const track = getTimelineTrackState(state.track_states, lane?.dataset.timelineLane || "Visuals");
            const visuals = getTimelineTrackState(state.track_states, "Visuals");
            e.stopPropagation();
            if (track.locked || !track.visible || visuals.locked || !visuals.visible) { setPanelInsertIndex(null); return; }
            e.preventDefault();
            e.dataTransfer.dropEffect = "copy";
            const time = (e.clientX - (rulerRef.current?.getBoundingClientRect().left ?? 0)) / pxPerSec;
            setPanelInsertIndex(panelInsertionIndex(timedScenes, time));
          }}
          onDropCapture={(e) => {
            const items = readPanelDrag(e.dataTransfer.getData("application/panelflow-panel") || e.dataTransfer.getData("text/plain"));
            if (!items.length) return;
            const lane = (e.target as HTMLElement).closest<HTMLElement>("[data-timeline-lane]");
            const track = getTimelineTrackState(state.track_states, lane?.dataset.timelineLane || "Visuals");
            const visuals = getTimelineTrackState(state.track_states, "Visuals");
            setPanelInsertIndex(null);
            // Alt-drop retains explicit layer replacement; ordinary source drops insert.
            if (e.altKey && lane?.dataset.timelineLane === "Layer 2" && items.length === 1 && lane !== e.target && !track.locked && track.visible) return;
            e.preventDefault();
            e.stopPropagation();
            if (track.locked || !track.visible || visuals.locked || !visuals.visible) return;
            const time = (e.clientX - (rulerRef.current?.getBoundingClientRect().left ?? 0)) / pxPerSec;
            const index = panelInsertionIndex(timedScenes, time);
            if (items.some(item => item.panelId && state.scenes.some(scene => scene.layers.some(layer => layer.source_panel_id === item.panelId)))) {
              setPendingPanelDrop({ items, index });
            } else {
              handleInsertSceneFromPanel(items, index);
            }
          }}
          onDragLeave={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setPanelInsertIndex(null);
          }}
          onDragEnd={() => setPanelInsertIndex(null)}
          onDragOver={(e) => {
            const hasPanel = e.dataTransfer.types.some((t) => t === "application/panelflow-panel" || t === "text/plain");
            const hasMove = e.dataTransfer.types.some(
              (t) =>
                t === "application/panelflow-scene-reorder" ||
                t === "application/panelflow-layer-move" ||
                t === "application/panelflow-motion-move" ||
                t === "application/panelflow-narration-reorder"
            );
            if (hasPanel || hasMove) {
              e.preventDefault();
              e.dataTransfer.dropEffect = hasMove ? "move" : "copy";
            }
          }}
          onDrop={(e) => {
            e.stopPropagation();
            const rawPanel = e.dataTransfer.getData("application/panelflow-panel") || e.dataTransfer.getData("text/plain");
            if (rawPanel) {
              try {
                const parsed = JSON.parse(rawPanel);
                if (parsed.panelId || parsed.pageId) {
                  e.preventDefault();
                  handleInsertSceneFromPanel(parsed, state.scenes.length);
                }
              } catch (err) {}
            }
          }}
          ref={timelineScrollRef}
          onWheel={(e) => {
            if (e.ctrlKey || e.metaKey) {
              e.preventDefault();
              const zoomDelta = e.deltaY < 0 ? 10 : -10;
              onUpdateState((s) => ({
                ...s,
                zoom_level: Math.max(50, Math.min(250, (s.zoom_level || 100) + zoomDelta)),
              }));
            } else if (Math.abs(e.deltaY) > Math.abs(e.deltaX) && !e.shiftKey) {
              if (timelineScrollRef.current) {
                timelineScrollRef.current.scrollLeft += e.deltaY;
              }
            }
          }}
          className="flex-1 overflow-x-auto overflow-y-hidden bg-ink relative select-none"
        >
          <div
            ref={rulerRef}
            onPointerDown={handleStartScrub}
            className="relative h-full cursor-pointer"
            style={{ width: `${totalTimelineWidthPx}px` }}
          >
            {panelInsertIndex !== null && <div aria-label="Panel insertion position"
              className="absolute top-0 bottom-0 z-50 w-0.5 bg-info pointer-events-none"
              style={{ left: `${(panelInsertIndex > 0 ? timedScenes[panelInsertIndex - 1].start_time_sec + timedScenes[panelInsertIndex - 1].duration_sec : 0) * pxPerSec}px` }}>
              <span className="absolute top-0 left-1 whitespace-nowrap rounded bg-info/20 px-2 text-[10px] text-info">Insert panels</span>
            </div>}
            {/* Top Time Ruler */}
            <div className="h-6 border-b border-edge/80 relative text-[10px] font-mono text-fg-faint pointer-events-none select-none">
              {Array.from({ length: ticksCount }).map((_, idx) => {
                const sec = idx * tickIntervalSec;
                const leftPx = sec * pxPerSec;
                return (
                  <div
                    key={sec}
                    className="absolute top-0 bottom-0 border-l border-edge/80 pl-1 flex items-end pb-0.5"
                    style={{ left: `${leftPx}px` }}
                  >
                    <span>{formatRulerTime(sec)}</span>
                  </div>
                );
              })}
            </div>

            {/* Draggable Smooth Playhead Vertical Line */}
            <div
              className={`absolute top-0 bottom-0 z-10 pointer-events-auto transition-opacity ${
                isScrubbing ? "opacity-100" : "opacity-95"
              }`}
              style={{ left: `${state.playhead_sec * pxPerSec}px` }}
            >
              {/* Laser line with cyan glow while scrubbing */}
              <div
                className={`w-0.5 h-full ${
                  isScrubbing
                    ? "bg-info shadow-[0_0_12px_rgba(122,162,255,1)]"
                    : "bg-accent shadow-[0_0_8px_rgba(59,107,245,0.5)]"
                }`}
              />

              {/* Invisible wider grab handle along vertical line */}
              <div
                onPointerDown={handleStartScrub}
                className="absolute top-0 bottom-0 -left-3 w-6 cursor-ew-resize"
                title="Drag Scrubber"
              />

              {/* Sculpted Studio Playhead Cap */}
              <div
                onPointerDown={handleStartScrub}
                className="absolute -left-2.5 -top-1 cursor-ew-resize pointer-events-auto group z-40"
              >
                <svg
                  className={`w-5 h-6 drop-shadow-md transition-transform ${
                    isScrubbing
                      ? "scale-115 text-info fill-info stroke-info"
                      : "text-accent fill-accent stroke-accent group-hover:scale-110 group-hover:text-info"
                  }`}
                  viewBox="0 0 20 24"
                  fill="currentColor"
                  strokeWidth={1}
                >
                  <path d="M2 3a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2v12a2 2 0 0 1-.586 1.414l-6 6a2 2 0 0 1-2.828 0l-6-6A2 2 0 0 1 2 15V3z" />
                </svg>

                {/* Floating live timecode tooltip badge */}
                {isScrubbing && (
                  <div className="absolute -top-7 left-1/2 -translate-x-1/2 bg-ink/95 border border-info text-info font-mono text-[10px] font-bold px-2 py-0.5 rounded shadow-2xl whitespace-nowrap pointer-events-none ring-1 ring-info/40 animate-fadeIn">
                    {formatRulerTime(state.playhead_sec)}
                  </div>
                )}
              </div>
            </div>

            {/* TRACK 1: Narration Track */}
            <NarrationTrack
              narrationClips={state.narration_clips}
              selectedObject={state.selected_object}
              dragOverNarrationId={dragOverNarrationId}
              pxPerSec={pxPerSec}
              isLocked={getTimelineTrackState(state.track_states, "Narration").locked}
              laneProps={laneProps("Narration")}
              onSelectNarration={(id) => onUpdateState((s) => ({ ...s, selected_object: { type: "narration", id } }))}
              onOpenNarrationStudio={onOpenNarrationStudio}
              onToggleNarrationLink={handleToggleNarrationLink}
              onSetDragOverNarrationId={setDragOverNarrationId}
              onSetDraggingNarration={setDraggingNarration}
              onSwapNarrationClips={handleSwapNarrationClips}
            />

            {/* TRACK 2: Visuals Track (Filmstrip Scenes + Drop Indicators + Trim Handles) */}
            <VisualTrack
              timedScenes={timedScenes}
              rawScenes={state.scenes}
              selectedSceneId={selectedSceneId}
              dragOverSceneId={dragOverSceneId}
              dragOverInsertIndex={dragOverInsertIndex}
              pxPerSec={pxPerSec}
              isLocked={getTimelineTrackState(state.track_states, "Visuals").locked}
              laneProps={laneProps("Visuals")}
              getLayerImageUrl={getLayerImageUrl}
              visualDropEffect={visualDropEffect}
              onSelectScene={onSelectScene}
              onDeleteScene={onDeleteScene}
              onSelectMotionBadge={onSelectMotionBadge}
              onSetDragOverInsertIndex={setDragOverInsertIndex}
              onSetDragOverSceneId={setDragOverSceneId}
              onSetTrimming={setTrimming}
              onInsertSceneFromPanel={handleInsertSceneFromPanel}
              onReorderScenes={handleReorderScenes}
              onSwapScenes={handleSwapScenes}
              onReplaceSceneVisual={handleReplaceSceneVisual}
              onAddLayerToScene={handleAddLayerToScene}
              onMoveLayer={handleMoveLayer}
              onTransferOrSwapMotion={handleTransferOrSwapMotion}
              onAttachNarrationToScene={handleAttachNarrationToScene}
              onUpdateState={onUpdateState}
            />

            {/* TRACK 3: Layers Track (Independent Layer Blocks + Trim Handles) */}
            <Layer2Track
              timedScenes={timedScenes}
              selectedObject={state.selected_object}
              dragOverLayerId={dragOverLayerId}
              pxPerSec={pxPerSec}
              isLocked={getTimelineTrackState(state.track_states, "Layer 2").locked}
              isAdvancedMode={isAdvancedMode}
              laneProps={laneProps("Layer 2")}
              getLayerImageUrl={getLayerImageUrl}
              visualDropEffect={visualDropEffect}
              onSelectLayer={onSelectLayer}
              onDeleteLayer={onDeleteLayer}
              onSetDragOverLayerId={setDragOverLayerId}
              onSetTrimming={setTrimming}
              onReplaceLayerVisual={handleReplaceLayerVisual}
              onSwapOrReplaceLayers={handleSwapOrReplaceLayers}
            />

            {/* TRACK 4: Motion / FX Track (Clickable & Draggable Badges + Drop Targets) */}
            <MotionFXTrack
              timedScenes={timedScenes}
              dragOverMotionSceneId={dragOverMotionSceneId}
              pxPerSec={pxPerSec}
              isLocked={getTimelineTrackState(state.track_states, "Motion / FX").locked}
              laneProps={laneProps("Motion / FX")}
              presetLabels={presetLabels}
              onSelectScene={onSelectScene}
              onSelectLayer={onSelectLayer}
              onSelectMotionBadge={onSelectMotionBadge}
              onSetDragOverMotionSceneId={setDragOverMotionSceneId}
              onTransferOrSwapMotion={handleTransferOrSwapMotion}
            />

            {/* TRACK 5: Music Track (Interactive BGM Clips + Trim Handles + Drag + Drop Zone) */}
            <MusicTrack
              bgmTracks={state.bgm_tracks}
              selectedObject={state.selected_object}
              pxPerSec={pxPerSec}
              isLocked={getTimelineTrackState(state.track_states, "Music").locked}
              laneProps={laneProps("Music")}
              onSelectBgm={(id) => onUpdateState((s) => ({ ...s, selected_object: { type: "bgm", id } }))}
              onOpenAudioLibrary={onOpenAudioLibrary}
              onSetDraggingAudioClip={setDraggingAudioClip}
              onSetTrimming={setTrimming}
              onDuplicateClip={(id) => onUpdateState((prev) => duplicateAudioClip(prev, id, "bgm"))}
              onDeleteClip={(id) => onUpdateState((prev) => deleteAudioClip(prev, id, "bgm"))}
              onDropContract={(contract, dropSec) => onUpdateState((prev) => applyAudioContractToState(prev, contract, dropSec))}
            />

            {/* TRACK 6: SFX Track (Interactive SFX Cues + Trim Handles + Drag + Drop Zone) */}
            {showSfx && (
              <SfxTrack
                sfxCues={sfxList}
                selectedObject={state.selected_object}
                pxPerSec={pxPerSec}
                isLocked={getTimelineTrackState(state.track_states, "SFX").locked}
                laneProps={laneProps("SFX")}
                onSelectSfx={(id) => onUpdateState((s) => ({ ...s, selected_object: { type: "sfx", id } }))}
                onOpenAudioLibrary={onOpenAudioLibrary}
                onSetDraggingAudioClip={setDraggingAudioClip}
                onSetTrimming={setTrimming}
                onDuplicateClip={(id) => onUpdateState((prev) => duplicateAudioClip(prev, id, "sfx"))}
                onDeleteClip={(id) => onUpdateState((prev) => deleteAudioClip(prev, id, "sfx"))}
                onDropContract={(contract, dropSec) => onUpdateState((prev) => applyAudioContractToState(prev, contract, dropSec))}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
