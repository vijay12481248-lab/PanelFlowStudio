import React from "react";
import { Icons } from "@panelflow/ui";
import type { VideoScene, VisualLayer, StoryEditorState } from "@panelflow/shared-types";

export interface Layer2TrackProps {
  timedScenes: (VideoScene & { start_time_sec: number })[];
  selectedObject: StoryEditorState["selected_object"];
  dragOverLayerId: string | null;
  pxPerSec: number;
  isLocked: boolean;
  isAdvancedMode: boolean;
  laneProps?: Record<string, any>;
  getLayerImageUrl: (layer: VisualLayer) => string;
  visualDropEffect: (dt: DataTransfer) => "copy" | "move";
  onSelectLayer: (layerId: string, sceneId: string) => void;
  onDeleteLayer?: (layerId: string, sceneId: string) => void;
  onSetDragOverLayerId: (id: string | null) => void;
  onSetTrimming: (trim: {
    type: "layer";
    id: string;
    sceneId: string;
    edge: "left" | "right";
    startMouseX: number;
    initialDuration: number;
    initialStartOffset: number;
  } | null) => void;
  onReplaceLayerVisual: (panel: any, layerId: string, sceneId: string) => void;
  onSwapOrReplaceLayers: (
    fromLayerId: string,
    fromSceneId: string,
    toLayerId: string,
    toSceneId: string
  ) => void;
}

export const Layer2Track: React.FC<Layer2TrackProps> = ({
  timedScenes,
  selectedObject,
  dragOverLayerId,
  pxPerSec,
  isLocked,
  isAdvancedMode,
  laneProps,
  getLayerImageUrl,
  visualDropEffect,
  onSelectLayer,
  onDeleteLayer,
  onSetDragOverLayerId,
  onSetTrimming,
  onReplaceLayerVisual,
  onSwapOrReplaceLayers,
}) => {
  return (
    <div
      data-timeline-lane="Layer 2"
      {...laneProps}
      className="h-8 border-b border-edge/30 relative flex items-center bg-ink/40"
    >
      {timedScenes.map((scene) => {
        const clipLeft = scene.start_time_sec * pxPerSec;

        return scene.layers.map((ly) => {
          const startOffset = ly.start_offset_sec ?? 0;
          const duration = ly.duration_sec ?? scene.duration_sec;
          const lLeft = clipLeft + startOffset * pxPerSec;
          const visibleDuration = Math.max(
            0,
            Math.min(duration, scene.duration_sec - startOffset)
          );
          if (visibleDuration <= 0) return null;
          const lWidth = Math.max(1, visibleDuration * pxPerSec);
          const isSelected =
            selectedObject?.type === "layer" && selectedObject.id === ly.id;

          return (
            <div
              key={ly.id}
              draggable={!isLocked && !ly.locked}
              onDragStart={(e) => {
                e.dataTransfer.setData(
                  "application/panelflow-layer-move",
                  JSON.stringify({ layerId: ly.id, fromSceneId: scene.id })
                );
                e.dataTransfer.effectAllowed = "move";
              }}
              onDragOver={(e) => {
                e.preventDefault();
                e.dataTransfer.dropEffect = visualDropEffect(e.dataTransfer);
                onSetDragOverLayerId(ly.id);
              }}
              onDragLeave={() => {
                if (dragOverLayerId === ly.id) onSetDragOverLayerId(null);
              }}
              onDrop={(e) => {
                e.stopPropagation();
                e.preventDefault();
                onSetDragOverLayerId(null);
                const panelData =
                  e.dataTransfer.getData("application/panelflow-panel") ||
                  e.dataTransfer.getData("text/plain");
                const layerMoveData = e.dataTransfer.getData(
                  "application/panelflow-layer-move"
                );

                if (panelData) {
                  try {
                    const parsed = JSON.parse(panelData);
                    if (parsed.panelId || parsed.pageId) {
                      onReplaceLayerVisual(parsed, ly.id, scene.id);
                    }
                  } catch (err) {
                    console.error(err);
                  }
                } else if (layerMoveData) {
                  try {
                    const { layerId: fromLayerId, fromSceneId } = JSON.parse(layerMoveData);
                    onSwapOrReplaceLayers(fromLayerId, fromSceneId, ly.id, scene.id);
                  } catch (err) {
                    console.error(err);
                  }
                }
              }}
              onClick={(e) => {
                e.stopPropagation();
                onSelectLayer(ly.id, scene.id);
              }}
              className={`absolute h-6 rounded-md border px-1.5 flex items-center justify-between cursor-pointer shadow transition-all ${
                dragOverLayerId === ly.id
                  ? "bg-accent/20 border-info ring-2 ring-info shadow-md"
                  : isSelected
                  ? "bg-accent/20 border-accent ring-2 ring-accent/60"
                  : "bg-accent/80 border-accent/40 hover:border-accent"
              }`}
              style={{
                left: `${lLeft}px`,
                width: `${lWidth}px`,
              }}
            >
              {/* Layer Left Trim Handle in Advanced Mode */}
              {isAdvancedMode && (
                <div
                  onMouseDown={(e) => {
                    e.stopPropagation();
                    if (ly.locked) return;
                    onSetTrimming({
                      type: "layer",
                      id: ly.id,
                      sceneId: scene.id,
                      edge: "left",
                      startMouseX: e.clientX,
                      initialDuration: duration,
                      initialStartOffset: startOffset,
                    });
                  }}
                  className="absolute left-0 top-0 bottom-0 w-2 cursor-ew-resize hover:bg-info/80 z-20"
                  data-timeline-trim
                  title="Trim layer start"
                />
              )}

              <div className="flex items-center gap-1 overflow-hidden pointer-events-none">
                <img
                  src={getLayerImageUrl(ly)}
                  alt="Layer"
                  className="w-3.5 h-3.5 rounded object-cover shrink-0"
                />
                <span className="text-[10px] font-medium text-info truncate">
                  {ly.name || "Layer"}
                </span>
              </div>

              {onDeleteLayer && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeleteLayer(ly.id, scene.id);
                  }}
                  className={`p-0.5 rounded bg-ink/70 hover:bg-bad text-fg-dim hover:text-white transition-all ml-1 shrink-0 z-30 ${
                    isSelected ? "opacity-90" : "opacity-0 group-hover:opacity-100"
                  }`}
                  title={`Delete layer ${ly.name || "Layer"} (Del)`}
                  aria-label={`Delete layer ${ly.name || "Layer"}`}
                >
                  <Icons.Trash className="w-2.5 h-2.5 pointer-events-none" />
                </button>
              )}

              {/* Keyframe diamond indicators on layer chip in Advanced Mode */}
              {isAdvancedMode && ly.animation_config?.tracks && (
                <div className="absolute inset-0 pointer-events-none overflow-hidden">
                  {(() => {
                    const seenTimes = new Set<number>();
                    const markers: { id: string; time: number }[] = [];
                    Object.values(ly.animation_config.tracks).forEach((track) => {
                      track?.keyframes?.forEach((kf) => {
                        const rounded = Math.round(kf.time_offset_sec * 50) / 50;
                        if (!seenTimes.has(rounded)) {
                          seenTimes.add(rounded);
                          markers.push({ id: kf.id, time: kf.time_offset_sec });
                        }
                      });
                    });
                    return markers.map((m) => (
                      <div
                        key={m.id}
                        className="absolute top-1/2 -translate-y-1/2 w-2 h-2 bg-warn border border-warn rotate-45 shadow-sm"
                        style={{
                          left: `${Math.min(
                            lWidth - 8,
                            Math.max(2, m.time * pxPerSec)
                          )}px`,
                        }}
                        title={`Keyframe at ${m.time.toFixed(2)}s`}
                      />
                    ));
                  })()}
                </div>
              )}

              {/* Layer Right Trim Handle in Advanced Mode */}
              {isAdvancedMode && (
                <div
                  onMouseDown={(e) => {
                    e.stopPropagation();
                    if (ly.locked) return;
                    onSetTrimming({
                      type: "layer",
                      id: ly.id,
                      sceneId: scene.id,
                      edge: "right",
                      startMouseX: e.clientX,
                      initialDuration: duration,
                      initialStartOffset: startOffset,
                    });
                  }}
                  className="absolute right-0 top-0 bottom-0 w-2 cursor-ew-resize hover:bg-info/80 z-20"
                  data-timeline-trim
                  title="Trim layer duration"
                />
              )}
            </div>
          );
        });
      })}
    </div>
  );
};
