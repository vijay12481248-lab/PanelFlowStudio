import React from "react";
import { Icons } from "@panelflow/ui";
import type { VideoScene, VisualLayer, StoryEditorState } from "@panelflow/shared-types";
import { sceneTimelineDuration } from "../sceneTiming";

export interface VisualTrackProps {
  timedScenes: (VideoScene & { start_time_sec: number })[];
  rawScenes: VideoScene[];
  selectedSceneId: string | null;
  dragOverSceneId: string | null;
  dragOverInsertIndex: number | null;
  pxPerSec: number;
  isLocked: boolean;
  laneProps?: Record<string, any>;
  getLayerImageUrl: (layer: VisualLayer) => string;
  visualDropEffect: (dt: DataTransfer) => "copy" | "move";
  onSelectScene: (sceneId: string) => void;
  onDeleteScene: (sceneId: string) => void;
  onSelectMotionBadge?: (sceneId: string) => void;
  onSetDragOverInsertIndex: (idx: number | null) => void;
  onSetDragOverSceneId: (id: string | null) => void;
  onSetTrimming: (trim: {
    type: "scene";
    id: string;
    edge: "left" | "right";
    startMouseX: number;
    initialDuration: number;
  } | null) => void;
  onInsertSceneFromPanel: (panel: any, atIndex: number) => void;
  onReorderScenes: (fromIndex: number, toIndex: number) => void;
  onSwapScenes: (fromIndex: number, toIndex: number) => void;
  onReplaceSceneVisual: (panel: any, sceneId: string) => void;
  onAddLayerToScene: (panel: any, sceneId: string) => void;
  onMoveLayer: (layerId: string, fromSceneId: string, toSceneId: string) => void;
  onTransferOrSwapMotion: (motionData: any, toSceneId: string) => void;
  onAttachNarrationToScene: (narrationId: string, toSceneId: string) => void;
  onUpdateState: (updater: (prev: StoryEditorState) => StoryEditorState) => void;
}

export const VisualTrack: React.FC<VisualTrackProps> = ({
  timedScenes,
  rawScenes,
  selectedSceneId,
  dragOverSceneId,
  dragOverInsertIndex,
  pxPerSec,
  isLocked,
  laneProps,
  getLayerImageUrl,
  visualDropEffect,
  onSelectScene,
  onDeleteScene,
  onSelectMotionBadge,
  onSetDragOverInsertIndex,
  onSetDragOverSceneId,
  onSetTrimming,
  onInsertSceneFromPanel,
  onReorderScenes,
  onSwapScenes,
  onReplaceSceneVisual,
  onAddLayerToScene,
  onMoveLayer,
  onTransferOrSwapMotion,
  onAttachNarrationToScene,
  onUpdateState,
}) => {
  return (
    <div
      data-timeline-lane="Visuals"
      {...laneProps}
      onDragOver={(e) => {
        const hasPanel = e.dataTransfer.types.some(
          (t) => t === "application/panelflow-panel" || t === "text/plain"
        );
        const hasReorder = e.dataTransfer.types.some(
          (t) =>
            t === "application/panelflow-scene-reorder" ||
            t === "application/panelflow-layer-move"
        );
        if (hasPanel || hasReorder) {
          e.preventDefault();
          e.dataTransfer.dropEffect = hasReorder ? "move" : "copy";
        }
      }}
      onDrop={(e) => {
        e.stopPropagation();
        const rawPanel =
          e.dataTransfer.getData("application/panelflow-panel") ||
          e.dataTransfer.getData("text/plain");
        if (rawPanel) {
          try {
            const parsed = JSON.parse(rawPanel);
            if (parsed.panelId || parsed.pageId) {
              e.preventDefault();
              onInsertSceneFromPanel(parsed, rawScenes.length);
            }
          } catch (err) {}
        }
      }}
      className="h-10 border-b border-edge/30 relative flex items-center bg-ink/40"
    >
      {timedScenes.map((scene, idx) => {
        const clipLeft = scene.start_time_sec * pxPerSec;
        const clipWidth = Math.max(1, scene.duration_sec * pxPerSec);
        const isSelected = selectedSceneId === scene.id;
        const isDragOverScene = dragOverSceneId === scene.id;
        const isInsertTargetBefore = dragOverInsertIndex === idx;

        return (
          <React.Fragment key={scene.id}>
            {/* Inter-scene drop zone BEFORE this scene */}
            <div
              onDragOver={(e) => {
                e.preventDefault();
                e.dataTransfer.dropEffect = visualDropEffect(e.dataTransfer);
                onSetDragOverInsertIndex(idx);
              }}
              onDragLeave={() => {
                if (dragOverInsertIndex === idx) onSetDragOverInsertIndex(null);
              }}
              onDrop={(e) => {
                e.stopPropagation();
                e.preventDefault();
                onSetDragOverInsertIndex(null);
                const panelData =
                  e.dataTransfer.getData("application/panelflow-panel") ||
                  e.dataTransfer.getData("text/plain");
                const reorderData = e.dataTransfer.getData(
                  "application/panelflow-scene-reorder"
                );
                const layerMoveData = e.dataTransfer.getData(
                  "application/panelflow-layer-move"
                );

                if (panelData) {
                  try {
                    const parsed = JSON.parse(panelData);
                    if (parsed.panelId || parsed.pageId) {
                      onInsertSceneFromPanel(parsed, idx);
                    }
                  } catch (err) {
                    console.error(err);
                  }
                } else if (reorderData) {
                  try {
                    const { fromIndex } = JSON.parse(reorderData);
                    onReorderScenes(fromIndex, idx);
                  } catch (err) {
                    console.error(err);
                  }
                } else if (layerMoveData) {
                  try {
                    const { layerId, fromSceneId } = JSON.parse(layerMoveData);
                    const fromScene = rawScenes.find((s) => s.id === fromSceneId);
                    const targetLayer = fromScene?.layers.find((l) => l.id === layerId);
                    if (targetLayer) {
                      onInsertSceneFromPanel(
                        {
                          pageId: targetLayer.source_page_id,
                          panelId: targetLayer.source_panel_id,
                          pageSequence: targetLayer.page_sequence,
                          crop: targetLayer.crop,
                          imageUrl: targetLayer.image_url,
                          name: targetLayer.name,
                        },
                        idx
                      );
                      onUpdateState((prev) => ({
                        ...prev,
                        scenes: prev.scenes.map((sc) => {
                          if (sc.id !== fromSceneId) return sc;
                          return {
                            ...sc,
                            layers: sc.layers.filter((l) => l.id !== layerId),
                          };
                        }),
                      }));
                    }
                  } catch (err) {
                    console.error(err);
                  }
                }
              }}
              className="absolute h-10 w-1 -ml-0.5 z-20 flex items-center justify-center cursor-pointer"
              style={{ left: `${clipLeft}px` }}
            >
              {isInsertTargetBefore && (
                <div className="pointer-events-none w-1.5 h-8 bg-info rounded-full shadow-[0_0_8px_#22d3ee] animate-pulse" />
              )}
            </div>

            {/* Transition badge if scene has entrance transition */}
            {scene.transition_in && scene.transition_in !== "none" && (
              <div
                onClick={(e) => {
                  e.stopPropagation();
                  onSelectScene(scene.id);
                  onSelectMotionBadge?.(scene.id);
                }}
                className="absolute -top-2 z-30 px-1.5 py-0.5 rounded-full bg-ink border border-accent/80 text-[9px] font-bold text-info shadow-md flex items-center gap-1 cursor-pointer hover:bg-flat hover:border-accent"
                style={{ left: `${clipLeft + 4}px` }}
                title={`Transition: ${scene.transition_in} (${scene.transition_duration_sec ?? 0.5}s)`}
              >
                <Icons.Sparkles className="w-2.5 h-2.5 text-info" />
                <span className="capitalize">{scene.transition_in.replace(/_/g, " ")}</span>
              </div>
            )}

            {/* Scene Clip */}
            <div
              title={scene.title}
              draggable={!isLocked}
              onDragStart={(e) => {
                e.dataTransfer.setData(
                  "application/panelflow-scene-reorder",
                  JSON.stringify({ sceneId: scene.id, fromIndex: idx })
                );
                e.dataTransfer.effectAllowed = "move";
              }}
              onDragOver={(e) => {
                e.preventDefault();
                e.dataTransfer.dropEffect = visualDropEffect(e.dataTransfer);
                onSetDragOverSceneId(scene.id);
              }}
              onDragLeave={() => {
                if (dragOverSceneId === scene.id) onSetDragOverSceneId(null);
              }}
              onDrop={(e) => {
                e.stopPropagation();
                e.preventDefault();
                onSetDragOverSceneId(null);
                const panelData =
                  e.dataTransfer.getData("application/panelflow-panel") ||
                  e.dataTransfer.getData("text/plain");
                const layerMoveData = e.dataTransfer.getData(
                  "application/panelflow-layer-move"
                );
                const reorderData = e.dataTransfer.getData(
                  "application/panelflow-scene-reorder"
                );
                const motionData = e.dataTransfer.getData(
                  "application/panelflow-motion-move"
                );
                const narrData = e.dataTransfer.getData(
                  "application/panelflow-narration-reorder"
                );

                if (panelData) {
                  try {
                    const parsed = JSON.parse(panelData);
                    if (parsed.panelId || parsed.pageId) {
                      if (e.altKey) {
                        onAddLayerToScene(parsed, scene.id);
                      } else {
                        onReplaceSceneVisual(parsed, scene.id);
                      }
                    }
                  } catch (err) {
                    console.error(err);
                  }
                } else if (reorderData) {
                  try {
                    const { fromIndex } = JSON.parse(reorderData);
                    onSwapScenes(fromIndex, idx);
                  } catch (err) {
                    console.error(err);
                  }
                } else if (layerMoveData) {
                  try {
                    const { layerId, fromSceneId } = JSON.parse(layerMoveData);
                    onMoveLayer(layerId, fromSceneId, scene.id);
                  } catch (err) {
                    console.error(err);
                  }
                } else if (motionData) {
                  try {
                    onTransferOrSwapMotion(JSON.parse(motionData), scene.id);
                  } catch (err) {
                    console.error(err);
                  }
                } else if (narrData) {
                  try {
                    const { narrationId } = JSON.parse(narrData);
                    onAttachNarrationToScene(narrationId, scene.id);
                  } catch (err) {
                    console.error(err);
                  }
                }
              }}
              onClick={(e) => {
                e.stopPropagation();
                onSelectScene(scene.id);
              }}
              className={`absolute h-8 rounded-lg overflow-hidden flex items-center border transition-all cursor-pointer shadow-md group ${
                isDragOverScene
                  ? "bg-info/80 border-info ring-2 ring-info/80"
                  : isSelected
                  ? "bg-accent/20 border-accent ring-2 ring-accent/50"
                  : "bg-accent/70 border-accent hover:border-accent"
              }`}
              style={{
                left: `${clipLeft}px`,
                width: `${clipWidth}px`,
              }}
            >
              {/* Left Trim Handle */}
              <div
                onMouseDown={(e) => {
                  e.stopPropagation();
                  onSetTrimming({
                    type: "scene",
                    id: scene.id,
                    edge: "left",
                    startMouseX: e.clientX,
                    initialDuration: scene.duration_sec,
                  });
                }}
                className="absolute left-0 top-0 bottom-0 w-2 cursor-ew-resize hover:bg-info/80 z-20 transition-colors"
                data-timeline-trim
                title="Drag to trim left boundary"
              />

              {/* Filmstrip thumbnails */}
              <div className="flex items-center h-full w-full overflow-hidden pointer-events-none px-1">
                {scene.layers.length > 0 ? (
                  scene.layers.map((ly) => (
                    <img
                      key={ly.id}
                      src={getLayerImageUrl(ly)}
                      alt="Scene strip"
                      className="h-full w-10 object-cover border-r border-edge shrink-0 rounded-sm mr-1"
                    />
                  ))
                ) : (
                  <span className="text-[10px] text-fg-faint px-2 italic">Blank scene</span>
                )}
                <span className="text-[10px] font-bold text-fg truncate">
                  {scene.title}
                </span>
                {isDragOverScene && (
                  <span className="ml-auto text-[9px] bg-info text-black px-1.5 py-0.5 rounded font-bold shrink-0 shadow">
                    Replace Visual
                  </span>
                )}
              </div>

              {/* Delete Scene / Panel Clip Button */}
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onDeleteScene(scene.id);
                }}
                className={`absolute right-1 top-1/2 -translate-y-1/2 p-1 rounded bg-ink/80 hover:bg-bad text-fg-dim hover:text-white transition-all z-30 shadow ${
                  isSelected ? "opacity-90" : "opacity-0 group-hover:opacity-100"
                }`}
                title={`Delete ${scene.title} from timeline (Del)`}
                aria-label={`Delete ${scene.title}`}
              >
                <Icons.Trash className="w-3 h-3 pointer-events-none" />
              </button>

              {/* Right Trim Handle */}
              <div
                onMouseDown={(e) => {
                  e.stopPropagation();
                  onSetTrimming({
                    type: "scene",
                    id: scene.id,
                    edge: "right",
                    startMouseX: e.clientX,
                    initialDuration: scene.duration_sec,
                  });
                }}
                className="absolute right-0 top-0 bottom-0 w-2 cursor-ew-resize hover:bg-info/80 z-20 transition-colors"
                data-timeline-trim
                title="Drag to trim right boundary"
              />
            </div>
          </React.Fragment>
        );
      })}

      {/* Inter-scene drop zone AFTER the last scene */}
      {(() => {
        const totalSec = sceneTimelineDuration(timedScenes);
        const endLeft = totalSec * pxPerSec;
        const lastIdx = rawScenes.length;
        const isTarget = dragOverInsertIndex === lastIdx;

        return (
          <div
            onDragOver={(e) => {
              e.preventDefault();
              e.dataTransfer.dropEffect = visualDropEffect(e.dataTransfer);
              onSetDragOverInsertIndex(lastIdx);
            }}
            onDragLeave={() => {
              if (dragOverInsertIndex === lastIdx) onSetDragOverInsertIndex(null);
            }}
            onDrop={(e) => {
              e.stopPropagation();
              e.preventDefault();
              onSetDragOverInsertIndex(null);
              const panelData =
                e.dataTransfer.getData("application/panelflow-panel") ||
                e.dataTransfer.getData("text/plain");
              const reorderData = e.dataTransfer.getData(
                "application/panelflow-scene-reorder"
              );
              if (panelData) {
                try {
                  const parsed = JSON.parse(panelData);
                  if (parsed.panelId || parsed.pageId) {
                    onInsertSceneFromPanel(parsed, lastIdx);
                  }
                } catch (err) {
                  console.error(err);
                }
              } else if (reorderData) {
                try {
                  const { fromIndex } = JSON.parse(reorderData);
                  onReorderScenes(fromIndex, lastIdx);
                } catch (err) {
                  console.error(err);
                }
              }
            }}
            className="absolute h-10 w-8 flex items-center justify-center cursor-pointer z-20"
            style={{ left: `${endLeft}px` }}
          >
            {isTarget && (
              <div className="pointer-events-none w-1.5 h-8 bg-info rounded-full shadow-[0_0_8px_#22d3ee] animate-pulse" />
            )}
          </div>
        );
      })()}
    </div>
  );
};
