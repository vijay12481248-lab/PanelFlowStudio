import React from "react";

export interface AudioPeaksProps {
  peaks?: number[];
}

/**
 * Never synthesize a waveform: only measured audio amplitudes carry bars.
 */
export const AudioPeaks: React.FC<AudioPeaksProps> = ({ peaks }) => {
  const measured = Boolean(peaks?.length && peaks.every(Number.isFinite));
  return measured ? (
    <span
      data-waveform="measured"
      role="img"
      aria-label="Measured audio waveform"
      className="pf-timeline-waveform"
    >
      {peaks!.map((peak, idx) => (
        <span
          key={idx}
          style={{ height: `${Math.max(1, Math.min(1, Math.abs(peak)) * 18)}px` }}
        />
      ))}
    </span>
  ) : (
    <span
      data-waveform="unmeasured"
      role="img"
      aria-label="Audio waveform not measured"
      title="Waveform not measured"
      className="pf-timeline-audio-bar"
    />
  );
};
