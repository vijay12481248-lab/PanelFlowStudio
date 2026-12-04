import { useRef, useEffect, useCallback, useState } from "react";
import type { StoryEditorState } from "@panelflow/shared-types";
import { computeBgmDuckingMultiplier } from "../audioAdapter";

export interface AudioMixerChannelState {
  volume: number; // 0.0 .. 1.0
  muted: boolean;
  solo: boolean;
}

export interface AudioPreviewMixerState {
  master: { volume: number; muted: boolean };
  narration: AudioMixerChannelState;
  music: AudioMixerChannelState;
  sfx: AudioMixerChannelState;
}

export interface UseAudioPreviewMixerReturn {
  mixerState: AudioPreviewMixerState;
  setMasterVolume: (vol: number) => void;
  setChannelVolume: (channel: "narration" | "music" | "sfx", vol: number) => void;
  toggleChannelMute: (channel: "narration" | "music" | "sfx") => void;
  toggleMasterMute: () => void;
  currentDuckingMultiplier: number;
}

/**
 * High-performance Web Audio API preview mixer hook with real-time speech ducking
 */
export function useAudioPreviewMixer(
  state: StoryEditorState,
  duckingDb: number = -8,
  attackSec: number = 0.25,
  releaseSec: number = 0.40
): UseAudioPreviewMixerReturn {
  const [mixerState, setMixerState] = useState<AudioPreviewMixerState>({
    master: { volume: 1.0, muted: false },
    narration: { volume: 1.0, muted: false, solo: false },
    music: { volume: 0.8, muted: false, solo: false },
    sfx: { volume: 0.85, muted: false, solo: false },
  });

  // Calculate real-time ducking multiplier
  const isDuckingActive = state.bgm_tracks.some((b) => b.ducking_enabled !== false);
  const currentDuckingMultiplier = isDuckingActive
    ? computeBgmDuckingMultiplier(
        state.playhead_sec,
        state.narration_clips,
        true,
        duckingDb,
        attackSec,
        releaseSec
      )
    : 1.0;

  // Web Audio Context Graph references (persisted across renders)
  const audioCtxRef = useRef<AudioContext | null>(null);
  const nodesRef = useRef<{
    masterGain: GainNode;
    narrationGain: GainNode;
    musicGain: GainNode;
    duckingGain: GainNode;
    sfxGain: GainNode;
  } | null>(null);

  // Initialize Web Audio graph
  useEffect(() => {
    try {
      const AudioCtxClass = window.AudioContext || (window as any).webkitAudioContext;
      if (!AudioCtxClass) return;

      const ctx = new AudioCtxClass();
      audioCtxRef.current = ctx;

      const masterGain = ctx.createGain();
      const narrationGain = ctx.createGain();
      const musicGain = ctx.createGain();
      const duckingGain = ctx.createGain();
      const sfxGain = ctx.createGain();

      // Connect graph:
      // narrationGain -> masterGain
      // musicGain -> duckingGain -> masterGain
      // sfxGain -> masterGain
      // masterGain -> destination
      narrationGain.connect(masterGain);
      musicGain.connect(duckingGain);
      duckingGain.connect(masterGain);
      sfxGain.connect(masterGain);
      masterGain.connect(ctx.destination);

      nodesRef.current = {
        masterGain,
        narrationGain,
        musicGain,
        duckingGain,
        sfxGain,
      };

      return () => {
        void ctx.close().catch(() => {});
      };
    } catch {
      // AudioContext unavailable or blocked by autoplay
    }
  }, []);

  // Synchronize ducking node gain on playhead updates
  useEffect(() => {
    const nodes = nodesRef.current;
    const ctx = audioCtxRef.current;
    if (!nodes || !ctx) return;

    // Apply smooth linear ramp to prevent popping
    const now = ctx.currentTime;
    nodes.duckingGain.gain.setValueAtTime(nodes.duckingGain.gain.value, now);
    nodes.duckingGain.gain.linearRampToValueAtTime(currentDuckingMultiplier, now + 0.05);
  }, [currentDuckingMultiplier]);

  const setMasterVolume = useCallback((vol: number) => {
    const clamped = Math.max(0, Math.min(1, vol));
    setMixerState((prev) => ({
      ...prev,
      master: { ...prev.master, volume: clamped },
    }));
    if (nodesRef.current && audioCtxRef.current) {
      nodesRef.current.masterGain.gain.value = clamped;
    }
  }, []);

  const setChannelVolume = useCallback((channel: "narration" | "music" | "sfx", vol: number) => {
    const clamped = Math.max(0, Math.min(1, vol));
    setMixerState((prev) => ({
      ...prev,
      [channel]: { ...prev[channel], volume: clamped },
    }));
    if (nodesRef.current) {
      const targetNode =
        channel === "narration"
          ? nodesRef.current.narrationGain
          : channel === "music"
          ? nodesRef.current.musicGain
          : nodesRef.current.sfxGain;
      targetNode.gain.value = clamped;
    }
  }, []);

  const toggleChannelMute = useCallback((channel: "narration" | "music" | "sfx") => {
    setMixerState((prev) => {
      const nextMuted = !prev[channel].muted;
      if (nodesRef.current) {
        const targetNode =
          channel === "narration"
            ? nodesRef.current.narrationGain
            : channel === "music"
            ? nodesRef.current.musicGain
            : nodesRef.current.sfxGain;
        targetNode.gain.value = nextMuted ? 0 : prev[channel].volume;
      }
      return {
        ...prev,
        [channel]: { ...prev[channel], muted: nextMuted },
      };
    });
  }, []);

  const toggleMasterMute = useCallback(() => {
    setMixerState((prev) => {
      const nextMuted = !prev.master.muted;
      if (nodesRef.current) {
        nodesRef.current.masterGain.gain.value = nextMuted ? 0 : prev.master.volume;
      }
      return {
        ...prev,
        master: { ...prev.master, muted: nextMuted },
      };
    });
  }, []);

  return {
    mixerState,
    setMasterVolume,
    setChannelVolume,
    toggleChannelMute,
    toggleMasterMute,
    currentDuckingMultiplier,
  };
}
