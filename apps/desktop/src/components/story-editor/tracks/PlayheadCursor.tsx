import React from "react";

export interface PlayheadCursorProps {
  playheadSec: number;
  pxPerSec: number;
  formatTimecode: (sec: number) => string;
}

export const PlayheadCursor: React.FC<PlayheadCursorProps> = ({
  playheadSec,
  pxPerSec,
  formatTimecode,
}) => {
  const leftPx = playheadSec * pxPerSec;

  return (
    <div
      data-playhead="true"
      className="absolute top-0 bottom-0 z-40 w-0.5 bg-danger pointer-events-none"
      style={{ left: `${leftPx}px` }}
    >
      <div className="sticky top-0 -ml-8 px-1.5 py-0.5 rounded bg-danger text-white text-[10px] font-mono font-bold shadow-md whitespace-nowrap">
        {formatTimecode(playheadSec)}
      </div>
    </div>
  );
};
