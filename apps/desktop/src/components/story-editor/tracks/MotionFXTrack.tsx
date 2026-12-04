import React from "react";
import { Icons } from "@panelflow/ui";
import type { VideoScene } from "@panelflow/shared-types";

export interface MotionFXTrackProps {
  timedScenes: (VideoScene & { start_time_sec: number })[];
  dragOverMotionSceneId: string | null;
  pxPerSec: number;
  isLocked: boolean;
  laneProps?: Record<string, any>;
  presetLabels: Record<string, string>;
  onSelectScene: (sceneId: string) => void;
  onSelectLayer: (layerId: string, sceneId: string) => void;
  onSelectMotionBadge?: (sceneId: string, layerId?: string) => void;
  onSetDragOverMotionSceneId: (id: string | null) => void;
  onTransferOrSwapMotion: (motionData: any, toSceneId: string) => void;
}

export const MotionFXTrack: React.FC<MotionFXTrackProps> = ({
  timedScenes,
  dragOverMotionSceneId,
  pxPerSec,
  isLocked,
  laneProps,
  presetLabels,
  onSelectScene,
  onSelectLayer,
  onSelectMotionBadge,
  onSetDragOverMotionSceneId,
  onTransferOrSwapMotion,
}) => {
  return (
    <div
      data-timeline-lane="Motion / FX"
      {...laneProps}
      className="h-8 border-b border-edge/30 relative flex items-center bg-ink/40"
    >
      {timedScenes.map((scene) => {
        const clipLeft = scene.start_time_sec * pxPerSec;
        const clipWidth = Math.max(80, scene.duration_sec * pxPerSec);
        const isDragOverMotion = dragOverMotionSceneId === scene.id;

        const hasCamera = scene.camera && scene.camera.preset !== "static";
        const motionLayer = scene.layers.find(
          (l) =>
            (l.motion_preset && l.motion_preset !== "none") ||
            l.animation_config?.preset === "custom"
        );

        return (
          <div
            key={`motion_slot_${scene.id}`}
            onDragOver={(e) => {
              e.preventDefault();
              e.dataTransfer.dropEffect = "move";
              onSetDragOverMotionSceneId(scene.id);
            }}
            onDragLeave={() => {
              if (dragOverMotionSceneId === scene.id)
                onSetDragOverMotionSceneId(null);
            }}
            onDrop={(e) => {
              e.stopPropagation();
              e.preventDefault();
              onSetDragOverMotionSceneId(null);
              const motionData = e.dataTransfer.getData(
                "application/panelflow-motion-move"
              );
              if (motionData) {
                try {
                  onTransferOrSwapMotion(JSON.parse(motionData), scene.id);
                } catch (err) {
                  console.error(err);
                }
              }
            }}
            className={`absolute h-7 rounded flex items-center gap-1.5 px-1 transition-all ${
              isDragOverMotion
                ? "bg-accent/70 border border-accent ring-2 ring-accent/80 z-20"
                : "border border-transparent"
            }`}
            style={{ left: `${clipLeft}px`, width: `${clipWidth}px` }}
          >
            {/* Layer Motion Badge */}
            {motionLayer && (
              <div
                draggable={!isLocked}
                onDragStart={(e) => {
                  e.dataTransfer.setData(
                    "application/panelflow-motion-move",
                    JSON.stringify({
                      fromSceneId: scene.id,
                      layerId: motionLayer.id,
                      type: "layer_motion",
                      motionPreset: motionLayer.motion_preset,
                      animationConfig: motionLayer.animation_config,
                    })
                  );
                  e.dataTransfer.effectAllowed = "move";
                }}
                onClick={(e) => {
                  e.stopPropagation();
                  onSelectLayer(motionLayer.id, scene.id);
                  onSelectMotionBadge?.(scene.id, motionLayer.id);
                }}
                className="h-6 rounded-md px-2 flex items-center gap-1 text-[10px] font-bold text-info bg-accent/80 border border-accent/40 shadow-sm hover:border-accent cursor-grab active:cursor-grabbing transition-all select-none"
                title="Click to configure in Inspector; Drag to transfer or swap motion with another scene"
              >
                <Icons.Sparkles className="w-3 h-3 text-info" />
                <span className="truncate max-w-[90px]">
                  {motionLayer.animation_config?.preset === "custom"
                    ? "Keyframes"
                    : presetLabels[motionLayer.motion_preset || ""] || "Motion"}
                </span>
              </div>
            )}

            {/* Scene Camera Badge */}
            {hasCamera && (
              <div
                draggable={!isLocked}
                onDragStart={(e) => {
                  e.dataTransfer.setData(
                    "application/panelflow-motion-move",
                    JSON.stringify({
                      fromSceneId: scene.id,
                      type: "camera",
                      camera: scene.camera,
                    })
                  );
                  e.dataTransfer.effectAllowed = "move";
                }}
                onClick={(e) => {
                  e.stopPropagation();
                  onSelectScene(scene.id);
                  onSelectMotionBadge?.(scene.id);
                }}
                className="h-6 rounded-md px-2 flex items-center gap-1 text-[10px] font-bold text-info bg-info/80 border border-info/40 shadow-sm hover:border-info cursor-grab active:cursor-grabbing transition-all select-none"
                title="Click to configure in Inspector; Drag to transfer or swap camera preset"
              >
                <Icons.Film className="w-3 h-3 text-info" />
                <span className="truncate max-w-[90px]">
                  Cam: {presetLabels[scene.camera?.preset || ""] || scene.camera?.preset}
                </span>
              </div>
            )}

            {/* Empty motion slot drop placeholder */}
            {!motionLayer && !hasCamera && isDragOverMotion && (
              <span className="text-[9px] font-mono font-medium text-info animate-pulse">
                + Drop motion effect
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
};
