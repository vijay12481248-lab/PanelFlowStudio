import React from "react";
import type { NarrationClip } from "@panelflow/shared-types";

export interface SubtitlePillOverlayProps {
  narrationClips?: NarrationClip[];
  playheadSec: number;
  visible?: boolean;
  aspectRatio?: "16:9" | "9:16";
}

export const SubtitlePillOverlay: React.FC<SubtitlePillOverlayProps> = ({
  narrationClips = [],
  playheadSec,
  visible = true,
  aspectRatio = "16:9",
}) => {
  if (!visible || !narrationClips || narrationClips.length === 0) {
    return null;
  }

  // Find clip active at current playhead
  const activeClip = narrationClips.find((clip) => {
    const start = clip.start_time_sec;
    const end = start + Math.max(0.1, clip.duration_sec);
    return playheadSec >= start && playheadSec < end;
  });

  if (!activeClip || !activeClip.text?.trim()) {
    return null;
  }

  const isVertical = aspectRatio === "9:16";
  const speakerName = activeClip.speaker?.trim();
  const showSpeaker = speakerName && speakerName.toLowerCase() !== "narrator";

  return (
    <div
      className={`absolute inset-x-0 pointer-events-none z-40 flex justify-center items-end px-4 transition-all duration-150 ${
        isVertical ? "bottom-[14%]" : "bottom-[8%]"
      }`}
      aria-live="polite"
    >
      <div
        className="max-w-[90%] md:max-w-[80%] bg-black/80 backdrop-blur-md border border-white/20 shadow-2xl px-4 py-2 md:px-5 md:py-2.5 rounded-2xl md:rounded-full flex flex-col md:flex-row items-center gap-1.5 md:gap-2.5 text-center pointer-events-auto transform transition-transform animate-fadeIn"
        data-testid="subtitle-pill"
      >
        {showSpeaker && (
          <span className="text-[11px] font-bold uppercase tracking-wider text-accent shrink-0">
            {speakerName}:
          </span>
        )}
        <p className="text-xs md:text-sm font-medium text-white leading-snug drop-shadow-sm select-none break-words">
          {activeClip.text}
        </p>
      </div>
    </div>
  );
};
