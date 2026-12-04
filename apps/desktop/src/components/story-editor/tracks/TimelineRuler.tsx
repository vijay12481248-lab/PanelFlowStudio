import React from "react";

export interface TimelineRulerProps {
  totalDurationSec: number;
  pxPerSec: number;
  tickIntervalSec: number;
  ticksCount: number;
  formatRulerTime: (sec: number) => string;
  panelInsertIndex: number | null;
  panelInsertLeftPx?: number;
}

export const TimelineRuler: React.FC<TimelineRulerProps> = ({
  pxPerSec,
  tickIntervalSec,
  ticksCount,
  formatRulerTime,
  panelInsertIndex,
  panelInsertLeftPx,
}) => {
  return (
    <>
      {panelInsertIndex !== null && panelInsertLeftPx !== undefined && (
        <div
          aria-label="Panel insertion position"
          className="absolute top-0 bottom-0 z-50 w-0.5 bg-info pointer-events-none"
          style={{ left: `${panelInsertLeftPx}px` }}
        >
          <span className="absolute top-0 left-1 whitespace-nowrap rounded bg-info/20 px-2 text-[10px] text-info">
            Insert panels
          </span>
        </div>
      )}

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
    </>
  );
};
