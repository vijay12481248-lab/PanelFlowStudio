import { useState, useEffect } from "react";

export interface WaveformResult {
  peaks: number[];
  rms: number[];
  durationSeconds: number;
  loading: boolean;
  error: string | null;
}

const waveformCache = new Map<string, { peaks: number[]; rms: number[]; durationSeconds: number }>();

/**
 * React hook connecting to Clypra-derived native Rust Peak+RMS audio waveform extractor in Tauri.
 */
export function useNativeAudioWaveform(
  audioPath: string | null | undefined,
  bins: number = 200
): WaveformResult {
  const [data, setData] = useState<WaveformResult>(() => {
    if (audioPath && waveformCache.has(audioPath)) {
      const cached = waveformCache.get(audioPath)!;
      return {
        peaks: cached.peaks,
        rms: cached.rms,
        durationSeconds: cached.durationSeconds,
        loading: false,
        error: null,
      };
    }
    return {
      peaks: [],
      rms: [],
      durationSeconds: 0,
      loading: Boolean(audioPath),
      error: null,
    };
  });

  useEffect(() => {
    if (!audioPath) {
      setData({ peaks: [], rms: [], durationSeconds: 0, loading: false, error: null });
      return;
    }

    if (waveformCache.has(audioPath)) {
      const cached = waveformCache.get(audioPath)!;
      setData({
        peaks: cached.peaks,
        rms: cached.rms,
        durationSeconds: cached.durationSeconds,
        loading: false,
        error: null,
      });
      return;
    }

    let active = true;
    setData((prev) => ({ ...prev, loading: true, error: null }));

    async function loadWaveform() {
      try {
        if (typeof window !== "undefined" && ("__TAURI__" in window || "__TAURI_INTERNALS__" in window)) {
          const { invoke } = await import("@tauri-apps/api/core");
          const result = await invoke<{
            peaks: number[];
            rms: number[];
            duration_seconds: number;
          }>("extract_audio_waveform_cmd", {
            path: audioPath,
            bins,
          });

          if (!active) return;

          const payload = {
            peaks: result.peaks,
            rms: result.rms,
            durationSeconds: result.duration_seconds,
          };

          waveformCache.set(audioPath!, payload);
          setData({
            ...payload,
            loading: false,
            error: null,
          });
        } else {
          // Web / test fallback
          if (!active) return;
          setData({
            peaks: [],
            rms: [],
            durationSeconds: 0,
            loading: false,
            error: null,
          });
        }
      } catch (err: any) {
        if (!active) return;
        setData({
          peaks: [],
          rms: [],
          durationSeconds: 0,
          loading: false,
          error: err.message || String(err),
        });
      }
    }

    loadWaveform();

    return () => {
      active = false;
    };
  }, [audioPath, bins]);

  return data;
}
