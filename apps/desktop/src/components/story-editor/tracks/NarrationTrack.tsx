import React from "react";
import { Icons } from "@panelflow/ui";
import type { NarrationClip, StoryEditorState } from "@panelflow/shared-types";
import { AudioPeaks } from "./AudioPeaks";

export interface NarrationTrackProps {
  narrationClips: NarrationClip[];
  selectedObject: StoryEditorState["selected_object"];
  dragOverNarrationId: string | null;
  pxPerSec: number;
  isLocked: boolean;
  laneProps?: Record<string, any>;
  onSelectNarration: (id: string) => void;
  onOpenNarrationStudio?: (id?: string) => void;
  onToggleNarrationLink: (id: string) => void;
  onSetDragOverNarrationId: (id: string | null) => void;
  onSetDraggingNarration: (drag: {
    id: string;
    startMouseX: number;
    initialStartSec: number;
  } | null) => void;
  onSwapNarrationClips: (fromId: string, toId: string) => void;
}

export const NarrationTrack: React.FC<NarrationTrackProps> = ({
  narrationClips,
  selectedObject,
  dragOverNarrationId,
  pxPerSec,
  isLocked,
  laneProps,
  onSelectNarration,
  onOpenNarrationStudio,
  onToggleNarrationLink,
  onSetDragOverNarrationId,
  onSetDraggingNarration,
  onSwapNarrationClips,
}) => {
  return (
    <div
      data-timeline-lane="Narration"
      {...laneProps}
      className="h-8 border-b border-edge/30 relative flex items-center bg-ink/40"
    >
      {narrationClips.map((narration) => {
        const clipLeft = narration.start_time_sec * pxPerSec;
        const clipWidth = Math.max(48, narration.duration_sec * pxPerSec);
        const isSelected =
          selectedObject?.type === "narration" && selectedObject.id === narration.id;
        const isLinked = narration.linked_to_scene !== false;

        return (
          <div
            key={narration.id}
            draggable={!isLocked}
            onDragStart={(e) => {
              onSetDraggingNarration(null);
              e.dataTransfer.setData(
                "application/panelflow-narration-reorder",
                JSON.stringify({
                  narrationId: narration.id,
                  startTimeSec: narration.start_time_sec,
                })
              );
              e.dataTransfer.effectAllowed = "move";
            }}
            onDragOver={(e) => {
              e.preventDefault();
              e.dataTransfer.dropEffect = "move";
              onSetDragOverNarrationId(narration.id);
            }}
            onDragLeave={() => {
              if (dragOverNarrationId === narration.id) onSetDragOverNarrationId(null);
            }}
            onDrop={(e) => {
              e.stopPropagation();
              e.preventDefault();
              onSetDragOverNarrationId(null);
              const narrData = e.dataTransfer.getData(
                "application/panelflow-narration-reorder"
              );
              if (narrData) {
                try {
                  const { narrationId: fromNarrId } = JSON.parse(narrData);
                  onSwapNarrationClips(fromNarrId, narration.id);
                } catch (err) {
                  console.error(err);
                }
              }
            }}
            onClick={(e) => {
              e.stopPropagation();
              onSelectNarration(narration.id);
            }}
            onDoubleClick={(e) => {
              e.stopPropagation();
              onOpenNarrationStudio?.(narration.id);
            }}
            onMouseDown={(e) => {
              // Allow horizontal drag to shift unlinked narration or fine-tune
              e.stopPropagation();
              onSetDraggingNarration({
                id: narration.id,
                startMouseX: e.clientX,
                initialStartSec: narration.start_time_sec,
              });
            }}
            className={`absolute h-6 rounded-md px-1.5 flex items-center justify-between text-xs font-mono border transition-all cursor-move select-none ${
              dragOverNarrationId === narration.id
                ? "bg-ok/60 border-info ring-2 ring-info shadow-lg"
                : isSelected
                ? "bg-ok/30 border-ok text-ok ring-1 ring-ok shadow-md"
                : narration.status === "OUTDATED"
                ? "bg-warn/70 border-warn text-warn hover:bg-warn/70"
                : "bg-ok/60 border-ok/40 text-ok hover:bg-ok/60"
            }`}
            style={{
              left: `${clipLeft}px`,
              width: `${clipWidth}px`,
            }}
            title={`Double-click to open Narration Studio\nSpeaker: ${
              narration.speaker || "Narrator"
            }\nReview: ${narration.review_status || "DRAFT"}\nAudio: ${narration.status}`}
          >
            {/* Left: Speaker chip, Emotion tag, & Script text preview */}
            <div className="flex items-center gap-1.5 min-w-0 flex-1 overflow-hidden mr-1">
              <span
                className="px-1 py-0.2 rounded bg-navy border border-edge/80 text-[8px] font-bold text-fg-dim shrink-0"
                title={`Speaker: ${narration.speaker || "Narrator"}`}
              >
                {(narration.speaker || "N").slice(0, 3).toUpperCase()}
              </span>
              {narration.emotion && (
                <span
                  className="px-1 py-0.2 rounded bg-accent/80 border border-accent/50 text-[8px] font-semibold text-info shrink-0 hidden sm:inline-block"
                  title={`Emotion: ${narration.emotion}`}
                >
                  {narration.emotion}
                </span>
              )}
              <span className="truncate text-[10px] font-medium text-ok">
                "{narration.text}"
              </span>
            </div>

            {/* Right: Revision tag, Review status, Audio status dot, Link toggle, Waveform */}
            <div className="flex items-center gap-1 shrink-0 z-10">
              <span
                className="text-[8px] font-mono text-fg-faint hidden md:inline-block"
                title={`Text Revision #${narration.text_revision || 1}`}
              >
                r{narration.text_revision || 1}
              </span>
              {/* Review Status Badge */}
              {narration.review_status === "APPROVED" ? (
                <span
                  className="px-1 py-0.5 rounded bg-ok/20 text-ok text-[8px] font-bold border border-ok/60 flex items-center justify-center"
                  title="Review: Approved"
                >
                  <Icons.Check className="w-2.5 h-2.5" />
                </span>
              ) : narration.review_status === "NEEDS_REVIEW" ? (
                <span
                  className="px-1 py-0.5 rounded bg-warn/20 text-warn text-[8px] font-bold border border-warn/60 flex items-center justify-center"
                  title="Review: Needs Review"
                >
                  <Icons.AlertTriangle className="w-2.5 h-2.5" />
                </span>
              ) : (
                <span
                  className="px-1 py-0.5 rounded bg-navy text-fg-dim text-[8px] font-mono border border-edge"
                  title="Review: Draft"
                >
                  D
                </span>
              )}

              {/* Audio Generation Status */}
              {narration.status === "OUTDATED" ? (
                <span
                  className="px-1 py-0.5 rounded bg-warn/20 text-warn font-bold border border-warn text-[8px] animate-pulse flex items-center justify-center"
                  title="Audio Take Outdated"
                >
                  <Icons.AlertTriangle className="w-2.5 h-2.5 text-warn" />
                </span>
              ) : narration.status === "READY" ? (
                <span
                  className="w-2 h-2 rounded-full bg-ok inline-block shadow-[0_0_6px_rgba(70,214,163,0.8)]"
                  title="Audio Take Ready"
                />
              ) : narration.status === "PROCESSING" ? (
                <span className="text-info flex items-center" title="Audio Generating">
                  <Icons.Rotate className="w-2.5 h-2.5 animate-spin" />
                </span>
              ) : (
                <span className="text-info text-[8px] font-mono" title={narration.status}>
                  Q
                </span>
              )}

              {/* Link / Unlink Button */}
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onToggleNarrationLink(narration.id);
                }}
                className={`p-1 rounded text-[8px] font-bold border transition-colors flex items-center justify-center ${
                  isLinked
                    ? "bg-ok/60 border-ok text-ok"
                    : "bg-flat border-edge text-fg-dim hover:text-white"
                }`}
                aria-label={
                  isLinked
                    ? "Linked to scene (shifts with scene)"
                    : "Unlinked (independent time)"
                }
                title={
                  isLinked
                    ? "Linked to scene (shifts with scene)"
                    : "Unlinked (independent time)"
                }
              >
                {isLinked ? (
                  <Icons.Link className="w-2.5 h-2.5 text-ok" />
                ) : (
                  <Icons.Unlink className="w-2.5 h-2.5 text-fg-dim" />
                )}
              </button>

              <AudioPeaks />
            </div>
          </div>
        );
      })}
    </div>
  );
};
