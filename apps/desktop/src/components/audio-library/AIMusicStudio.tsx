import React, { useState, useEffect, useRef } from "react";
import type {
  MusicDirectionPlan,
  MusicCuePlan,
  MusicTakeRecord,
  MusicGenerationRequest,
  SFXCapabilityReport,
} from "@panelflow/shared-types";
import type { AudioToTimelineContract, AudioAsset } from "./AudioLibrary.types.ts";
import { api } from "@panelflow/api-client";

interface AIMusicStudioProps {
  projectId?: string;
  onSendToTimeline?: (contract: AudioToTimelineContract) => void;
  onSaveToLibrary?: (asset: AudioAsset) => void;
}

const KEY_OPTIONS = [
  "C Major", "G Major", "D Major", "F Major", "A Minor", "D Minor",
  "E Minor", "F# Minor", "C# Minor", "D Dorian", "A Phrygian",
];

export const AIMusicStudio: React.FC<AIMusicStudioProps> = ({
  projectId = "68711176-90f5-4a68-8520-78d6e183bf65",
  onSendToTimeline,
  onSaveToLibrary,
}) => {
  const [plan, setPlan] = useState<MusicDirectionPlan | null>(null);
  const [selectedCueId, setSelectedCueId] = useState<string | null>(null);
  const [selectedTakeId, setSelectedTakeId] = useState<string | null>(null);
  const [loadingPlan, setLoadingPlan] = useState<boolean>(true);
  const [planError, setPlanError] = useState<string | null>(null);

  // Real ACE-Step editable parameters
  const [prompt, setPrompt] = useState<string>("");
  const [negativePrompt, setNegativePrompt] = useState<string>("vocals, singing, harsh distortion, abrupt ending");
  const [bpm, setBpm] = useState<number>(96);
  const [keyScale, setKeyScale] = useState<string>("D Minor");
  const [timeSignature, setTimeSignature] = useState<string>("4/4");
  const [durationSec, setDurationSec] = useState<number>(60.0);
  const [modelId, setModelId] = useState<string>("acestep-v15-sft");
  const [thinking, setThinking] = useState<boolean>(true);
  const [taskType, setTaskType] = useState<"text2music" | "cover" | "repaint">("text2music");
  const [inferenceSteps, setInferenceSteps] = useState<number>(50);
  const [guidanceScale, setGuidanceScale] = useState<number>(7.5);
  const [loraProfile, setLoraProfile] = useState<string>("auto");
  const [loraScale, setLoraScale] = useState<number>(0.75);
  const [batchSize, setBatchSize] = useState<number>(1);
  const [trimSilence, setTrimSilence] = useState<boolean>(true);
  const [seamlessLoop, setSeamlessLoop] = useState<boolean>(true);
  const [loopCrossfadeSec, setLoopCrossfadeSec] = useState<number>(1.5);
  const [loopOnTimeline, setLoopOnTimeline] = useState<boolean>(true);
  const [seed, setSeed] = useState<number>(88102);
  const [useRandomSeed, setUseRandomSeed] = useState<boolean>(true);
  const [showAdvanced, setShowAdvanced] = useState<boolean>(false);

  // Generation & health status
  const [serviceHealth, setServiceHealth] = useState<{ available: boolean; label: string }>({
    available: false,
    label: "Checking ACE-Step...",
  });
  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [isLoopProcessing, setIsLoopProcessing] = useState<boolean>(false);
  const [generationStatusText, setGenerationStatusText] = useState<string>("");
  const [generationError, setGenerationError] = useState<string | null>(null);
  const [elapsedSec, setElapsedSec] = useState<number>(0);

  // Audio Playback
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [playbackTime, setPlaybackTime] = useState<number>(0);
  const [audioDuration, setAudioDuration] = useState<number>(0);
  const [previewLoop, setPreviewLoop] = useState<boolean>(true);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const [sfxReport, setSfxReport] = useState<SFXCapabilityReport | null>(null);

  useEffect(() => {
    let isMounted = true;
    async function loadData() {
      try {
        setLoadingPlan(true);
        const [planData, sfxData, healthData] = await Promise.all([
          api.getProjectMusicPlan(projectId),
          api.getSFXCapabilityReport().catch(() => null),
          api.getMusicServiceHealth().catch(() => null),
        ]);
        if (!isMounted) return;
        setPlan(planData);
        setSfxReport(sfxData);
        if (healthData?.health?.available) {
          setServiceHealth({
            available: true,
            label: `${healthData.health.loaded_model || "ACE-Step 1.5"} Online`,
          });
        } else {
          setServiceHealth({
            available: false,
            label: "ACE-Step Offline (auto-starts on generate)",
          });
        }
        if (planData.cues.length > 0) {
          const firstCue = planData.cues[0];
          setSelectedCueId(firstCue.cue_id);
          setPrompt(firstCue.editable_prompt);
          setBpm(firstCue.tempo_bpm);
          setKeyScale(firstCue.tonal_center);
          setTimeSignature(firstCue.time_signature || "4/4");
          setDurationSec(Math.max(15.0, firstCue.duration_sec));
          if (firstCue.takes.length > 0) {
            const activeTake = firstCue.selected_take_id
              ? firstCue.takes.find((t) => t.take_id === firstCue.selected_take_id) || firstCue.takes[0]
              : firstCue.takes[0];
            setSelectedTakeId(activeTake.take_id);
          }
        }
        setPlanError(null);
      } catch (err: any) {
        if (isMounted) setPlanError(err?.message || "Failed to load music plan");
      } finally {
        if (isMounted) setLoadingPlan(false);
      }
    }
    loadData();
    return () => {
      isMounted = false;
    };
  }, [projectId]);

  useEffect(() => {
    const audio = new Audio();
    audio.loop = previewLoop;
    audioRef.current = audio;
    audio.ontimeupdate = () => setPlaybackTime(audio.currentTime);
    audio.onloadedmetadata = () => setAudioDuration(audio.duration || 0);
    audio.onended = () => {
      if (!audio.loop) {
        setIsPlaying(false);
        setPlaybackTime(0);
      }
    };
    audio.onerror = () => setIsPlaying(false);
    return () => {
      audio.pause();
      audio.src = "";
    };
  }, []);

  useEffect(() => {
    if (audioRef.current) {
      audioRef.current.loop = previewLoop;
    }
  }, [previewLoop]);

  const selectedCue: MusicCuePlan | null =
    plan?.cues.find((c) => c.cue_id === selectedCueId) || null;

  const currentTake: MusicTakeRecord | null =
    selectedCue?.takes.find((t) => t.take_id === selectedTakeId) ||
    (selectedCue?.takes.length ? selectedCue.takes[0] : null);

  const resolveMediaUrl = (uri: string): string => {
    if (uri.startsWith("http")) return uri;
    const anyApi = api as unknown as { resourceUrl?: (u: string) => string };
    return typeof anyApi.resourceUrl === "function" ? anyApi.resourceUrl(uri) : `http://127.0.0.1:8765${uri}`;
  };

  const loadAudioSource = (uri: string) => {
    if (!audioRef.current) return;
    audioRef.current.src = resolveMediaUrl(uri);
    audioRef.current.load();
    setIsPlaying(false);
    setPlaybackTime(0);
  };

  const handleSelectCue = (cue: MusicCuePlan) => {
    setSelectedCueId(cue.cue_id);
    setPrompt(cue.editable_prompt);
    setBpm(cue.tempo_bpm);
    setKeyScale(cue.tonal_center);
    setTimeSignature(cue.time_signature || "4/4");
    setDurationSec(Math.max(15.0, cue.duration_sec));

    if (cue.takes.length > 0) {
      const activeTake = cue.selected_take_id
        ? cue.takes.find((t) => t.take_id === cue.selected_take_id) || cue.takes[0]
        : cue.takes[0];
      setSelectedTakeId(activeTake.take_id);
      loadAudioSource(activeTake.audio_file_uri);
    } else {
      setSelectedTakeId(null);
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current.src = "";
      }
      setIsPlaying(false);
    }
  };

  const handleSelectTake = async (take: MusicTakeRecord) => {
    setSelectedTakeId(take.take_id);
    loadAudioSource(take.audio_file_uri);
    if (selectedCueId) {
      try {
        await api.selectMusicTake(projectId, selectedCueId, take.take_id);
      } catch {
        // non-fatal preview switch
      }
    }
  };

  const togglePlay = () => {
    if (!audioRef.current || !currentTake) return;
    if (isPlaying) {
      audioRef.current.pause();
      setIsPlaying(false);
    } else {
      if (!audioRef.current.src) loadAudioSource(currentTake.audio_file_uri);
      audioRef.current.play().catch(() => {});
      setIsPlaying(true);
    }
  };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const width = canvas.width;
    const height = canvas.height;
    ctx.clearRect(0, 0, width, height);
    const peaks = currentTake?.waveform_peaks || [];
    const count = peaks.length > 0 ? peaks.length : 60;
    const barWidth = width / count;
    const progressFrac = audioDuration > 0 ? playbackTime / audioDuration : 0;
    for (let i = 0; i < count; i++) {
      const val = peaks[i] !== undefined ? peaks[i] : 0.1;
      const barHeight = Math.max(2, val * (height * 0.88));
      const x = i * barWidth;
      const y = (height - barHeight) / 2;
      ctx.fillStyle = i / count <= progressFrac ? "#7aa2ff" : "#26346a";
      ctx.fillRect(x + 1, y, Math.max(1, barWidth - 2), barHeight);
    }
  }, [currentTake, playbackTime, audioDuration]);

  const handleGenerate = async () => {
    if (!selectedCueId) return;
    setIsGenerating(true);
    setGenerationError(null);
    setElapsedSec(0);
    setGenerationStatusText(`Synthesizing (${modelId}, thinking=${thinking ? "on" : "off"}, batch=${batchSize})...`);

    const timer = setInterval(() => setElapsedSec((prev) => prev + 1), 1000);
    try {
      await api.updateCuePrompt(projectId, selectedCueId, prompt.trim(), bpm).catch(() => {});

      const req: MusicGenerationRequest = {
        cue_id: selectedCueId,
        prompt: prompt.trim(),
        audio_duration: durationSec,
        bpm,
        key_scale: keyScale,
        time_signature: timeSignature,
        seed: useRandomSeed ? undefined : seed,
        use_random_seed: useRandomSeed,
        inference_steps: inferenceSteps,
        guidance_scale: guidanceScale,
        model: modelId,
        thinking,
        task_type: taskType,
        lm_negative_prompt: negativePrompt.trim(),
        batch_size: batchSize,
        use_adg: modelId === "acestep-v15-sft",
        shift: modelId === "acestep-v15-sft" ? 1.0 : 3.0,
        trim_silence: trimSilence,
        seamless_loop: seamlessLoop,
        loop_crossfade_sec: loopCrossfadeSec,
        lora_profile: loraProfile,
        lora_scale: loraScale,
      };

      const takeRecord = await api.generateMusic(projectId, req);
      const updatedPlan = await api.getProjectMusicPlan(projectId);
      setPlan(updatedPlan);
      setSelectedTakeId(takeRecord.take_id);
      loadAudioSource(takeRecord.audio_file_uri);
      setServiceHealth({ available: true, label: `${modelId} Online` });
      setGenerationStatusText(`Ready in ${takeRecord.generation_time_sec}s`);
    } catch (err: any) {
      setGenerationError(err?.message || "Generation failed. Verify ACE-Step server.");
    } finally {
      clearInterval(timer);
      setIsGenerating(false);
    }
  };

  const handleCreateSeamlessLoop = async () => {
    if (!currentTake || !selectedCueId) return;
    setIsLoopProcessing(true);
    setGenerationError(null);
    try {
      const loopedTake = await api.makeTakeSeamlessLoop(
        projectId,
        currentTake.take_id,
        selectedCueId,
        loopCrossfadeSec,
        true
      );
      const updatedPlan = await api.getProjectMusicPlan(projectId);
      setPlan(updatedPlan);
      setSelectedTakeId(loopedTake.take_id);
      loadAudioSource(loopedTake.audio_file_uri);
    } catch (err: any) {
      setGenerationError(err?.message || "Failed to build seamless loop.");
    } finally {
      setIsLoopProcessing(false);
    }
  };

  const handleSendToTimeline = () => {
    if (!currentTake || !selectedCue) return;
    const contract: AudioToTimelineContract = {
      schema_version: "6A-v1",
      exported_at: new Date().toISOString(),
      reference: {
        asset_id: currentTake.take_id,
        name: `${selectedCue.title} (Take ${currentTake.take_index})`,
        type: "music",
        category: "background_music",
        duration_sec: currentTake.duration_sec,
        file_url: resolveMediaUrl(currentTake.audio_file_uri),
        target_track: "BGM",
        volume: 0.8,
        loop: loopOnTimeline,
        fade_in_sec: 1.0,
        fade_out_sec: 1.5,
        bpm: currentTake.bpm,
        key: currentTake.key_scale,
      },
    };
    onSendToTimeline?.(contract);
  };

  const handleSaveToLibrary = () => {
    if (!currentTake || !selectedCue || !onSaveToLibrary) return;
    const newAsset: AudioAsset = {
      id: currentTake.take_id,
      name: `${selectedCue.title} (Take ${currentTake.take_index})`,
      type: "music",
      category: "background_music",
      duration_sec: currentTake.duration_sec,
      file_format: "wav",
      file_url: resolveMediaUrl(currentTake.audio_file_uri),
      file_size_bytes: currentTake.file_size_bytes,
      sample_rate_hz: currentTake.sample_rate,
      channels: currentTake.channels === 1 ? "Mono" : "Stereo",
      tags: ["AI Generated", currentTake.model_id, currentTake.key_scale, `${currentTake.bpm} BPM`],
      availability: "AVAILABLE",
      is_favorite: true,
      description: currentTake.prompt,
      bpm: currentTake.bpm,
      key: currentTake.key_scale,
      loopable: Boolean(currentTake.is_loopable),
      license: {
        license_type: "Custom Commercial License",
        author_or_source: `PanelFlow Studio / ${currentTake.model_id}`,
        attribution_required: false,
        commercial_use_allowed: true,
        notes: `Seed: ${currentTake.seed}, Peak: ${currentTake.measured_peak_dbfs} dBFS`,
      },
      recommended_timeline_track: "BGM",
      measured_peaks: currentTake.waveform_peaks,
      created_at: new Date(currentTake.created_at * 1000).toISOString(),
    };
    onSaveToLibrary(newAsset);
  };

  if (loadingPlan) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-12 text-fg-dim gap-3">
        <div className="w-8 h-8 border-2 border-accent border-t-transparent rounded-full animate-spin" />
        <span className="text-sm">Loading soundtrack direction plan...</span>
      </div>
    );
  }

  if (planError || !plan) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-12 text-bad gap-3">
        <span className="text-sm font-semibold">{planError || "Failed to load music plan"}</span>
        <button
          onClick={() => window.location.reload()}
          className="px-3 py-1.5 rounded bg-flat text-fg text-xs hover:bg-glass-hi"
        >
          Retry
        </button>
      </div>
    );
  }

  const qa = currentTake?.qa_metrics;

  return (
    <div className="flex-1 flex flex-col min-h-0 bg-ink text-fg overflow-hidden">
      {/* Top Banner */}
      <div className="px-6 py-3 border-b border-edge bg-navy/60 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="px-2.5 py-1 rounded bg-accent/20 border border-accent/40 text-info text-xs font-mono font-semibold">
            {plan.harmonic_key}
          </div>
          <div>
            <div className="text-xs font-semibold text-fg">{plan.overall_musical_theme}</div>
            <div className="text-[11px] text-fg-dim">
              Score Span: <span className="font-mono text-fg">{plan.total_score_duration_sec}s</span> | Cues:{" "}
              <span className="font-mono text-fg">{plan.cues.length}</span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3 text-xs">
          <div
            className={`flex items-center gap-1.5 px-2.5 py-1 rounded border ${
              serviceHealth.available
                ? "bg-ok/20 border-ok/50 text-ok"
                : "bg-flat border-edge text-fg-dim"
            }`}
          >
            <span className={`w-2 h-2 rounded-full ${serviceHealth.available ? "bg-ok animate-pulse" : "bg-fg-faint"}`} />
            <span>{serviceHealth.label}</span>
          </div>
        </div>
      </div>

      {/* Main Studio Body */}
      <div className="flex-1 flex min-h-0 divide-x divide-edge overflow-hidden">
        {/* Pane 1: Cues */}
        <div className="w-64 flex-shrink-0 flex flex-col bg-navy/30 overflow-y-auto">
          <div className="p-3 border-b border-edge/80 text-[11px] font-semibold text-fg-dim uppercase tracking-wider">
            Musical Cues
          </div>
          <div className="p-2 space-y-1.5">
            {plan.cues.map((cue, idx) => {
              const isSelected = cue.cue_id === selectedCueId;
              const hasTakes = cue.takes.length > 0;
              return (
                <button
                  key={cue.cue_id}
                  onClick={() => handleSelectCue(cue)}
                  className={`w-full text-left p-2.5 rounded-lg border transition-all ${
                    isSelected
                      ? "bg-accent/50 border-accent/60 text-white"
                      : "bg-navy/50 border-edge/60 text-fg-dim hover:bg-flat/60 hover:text-white"
                  }`}
                >
                  <div className="flex items-center justify-between text-xs font-semibold mb-1">
                    <span className="truncate">{idx + 1}. {cue.title}</span>
                    <span className="font-mono text-[10px] text-info">{cue.duration_sec}s</span>
                  </div>
                  <div className="flex items-center justify-between text-[10px] text-fg-dim">
                    <span>{cue.tempo_bpm} BPM · {cue.tonal_center}</span>
                    <span className={`px-1.5 py-0.5 rounded text-[9px] font-mono ${hasTakes ? "bg-ok/20 text-ok" : "bg-flat text-fg-dim"}`}>
                      {hasTakes ? `${cue.takes.length} takes` : "Empty"}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
          {sfxReport && (
            <div className="mt-auto p-3 m-2 rounded-lg bg-navy border border-edge text-[10px] text-fg-dim">
              <div className="font-semibold text-fg mb-1">Procedural Foley + QA</div>
              <div className="leading-relaxed">{sfxReport.notes}</div>
            </div>
          )}
        </div>

        {/* Pane 2: Composition & ACE-Step Controls */}
        <div className="flex-1 flex flex-col p-5 overflow-y-auto min-w-[340px]">
          {selectedCue ? (
            <div className="max-w-2xl space-y-4">
              <div className="grid grid-cols-4 gap-2.5 p-3 rounded-lg bg-navy border border-edge text-xs">
                <div>
                  <label className="text-[10px] text-fg-dim block uppercase font-mono mb-1">Key / Scale</label>
                  <select
                    value={keyScale}
                    onChange={(e) => setKeyScale(e.target.value)}
                    className="w-full bg-flat border border-edge rounded px-2 py-1 text-xs text-fg"
                  >
                    {KEY_OPTIONS.map((k) => (
                      <option key={k} value={k}>{k}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="text-[10px] text-fg-dim block uppercase font-mono mb-1">BPM</label>
                  <input
                    type="number"
                    min={40}
                    max={220}
                    value={bpm}
                    onChange={(e) => setBpm(Number(e.target.value))}
                    className="w-full bg-flat border border-edge rounded px-2 py-1 text-xs text-fg"
                  />
                </div>
                <div>
                  <label className="text-[10px] text-fg-dim block uppercase font-mono mb-1">Duration (s)</label>
                  <input
                    type="number"
                    min={5}
                    max={360}
                    value={durationSec}
                    onChange={(e) => setDurationSec(Number(e.target.value))}
                    className="w-full bg-flat border border-edge rounded px-2 py-1 text-xs text-fg"
                  />
                </div>
                <div>
                  <label className="text-[10px] text-fg-dim block uppercase font-mono mb-1">Meter</label>
                  <select
                    value={timeSignature}
                    onChange={(e) => setTimeSignature(e.target.value)}
                    className="w-full bg-flat border border-edge rounded px-2 py-1 text-xs text-fg"
                  >
                    <option value="4/4">4/4</option>
                    <option value="3/4">3/4</option>
                    <option value="6/8">6/8</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="text-xs font-semibold text-fg-dim block mb-1.5">Musical Prompt (Instrumental)</label>
                <textarea
                  value={prompt}
                  onChange={(e) => setPrompt(e.target.value)}
                  rows={3}
                  className="w-full text-xs p-3 rounded-lg bg-navy border border-edge text-fg focus:outline-none focus:border-accent resize-none"
                />
              </div>

              <div className="grid grid-cols-2 gap-3 text-xs">
                <label className="flex items-center gap-2 p-2.5 rounded-lg bg-navy border border-edge cursor-pointer">
                  <input type="checkbox" checked={thinking} onChange={(e) => setThinking(e.target.checked)} />
                  <div>
                    <div className="font-semibold text-fg">5Hz LM Structure Planning</div>
                    <div className="text-[10px] text-fg-dim">Natural multi-section phrasing</div>
                  </div>
                </label>
                <label className="flex items-center gap-2 p-2.5 rounded-lg bg-navy border border-edge cursor-pointer">
                  <input type="checkbox" checked={seamlessLoop} onChange={(e) => setSeamlessLoop(e.target.checked)} />
                  <div>
                    <div className="font-semibold text-fg">Seamless Beat-Aligned Loop</div>
                    <div className="text-[10px] text-fg-dim">Trims dead silence + equal-power splice</div>
                  </div>
                </label>
              </div>

              <div className="grid grid-cols-2 gap-3 p-3 rounded-lg bg-navy border border-edge text-xs">
                <div>
                  <label className="text-[10px] text-fg-dim block uppercase font-mono mb-1">Game Audio LoRA</label>
                  <select
                    value={loraProfile}
                    onChange={(e) => {
                      const next = e.target.value;
                      setLoraProfile(next);
                      if (next === "gamedev_sfx") {
                        setLoraScale(0.95);
                        setSeamlessLoop(false);
                      } else if (next === "gamedev_music") {
                        setLoraScale(0.75);
                      }
                    }}
                    className="w-full bg-flat border border-edge rounded px-2 py-1 text-xs text-fg"
                  >
                    <option value="auto">Auto (Music / SFX by Cue)</option>
                    <option value="gamedev_music">Game Music & Ambience (SFT LoRA)</option>
                    <option value="gamedev_sfx">Game SFX & Foley (SFT LoRA)</option>
                    <option value="none">Base SFT (No LoRA)</option>
                  </select>
                </div>
                <div>
                  <div className="flex items-center justify-between text-[10px] text-fg-dim uppercase font-mono mb-1">
                    <span>LoRA Strength</span>
                    <span className="text-fg">{loraProfile === "none" ? "OFF" : loraScale.toFixed(2)}</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step={0.05}
                    disabled={loraProfile === "none" || modelId !== "acestep-v15-sft"}
                    value={loraScale}
                    onChange={(e) => setLoraScale(Number(e.target.value))}
                    className="w-full accent-accent"
                  />
                </div>
              </div>

              <div>
                <button
                  type="button"
                  onClick={() => setShowAdvanced(!showAdvanced)}
                  className="text-xs text-info font-semibold"
                >
                  {showAdvanced ? "▾ Hide Diffusion & Candidate Settings" : "▸ Show Diffusion & Candidate Settings"}
                </button>
                {showAdvanced && (
                  <div className="mt-2 p-3 rounded-lg bg-navy border border-edge space-y-3 text-xs">
                    <div className="grid grid-cols-3 gap-2.5">
                      <div>
                        <label className="text-[10px] text-fg-dim block mb-1">Model</label>
                        <select
                          value={modelId}
                          onChange={(e) => {
                            const nextModel = e.target.value;
                            setModelId(nextModel);
                            setInferenceSteps(nextModel === "acestep-v15-sft" ? 50 : 8);
                          }}
                          className="w-full bg-flat border border-edge rounded px-2 py-1 text-xs"
                        >
                          <option value="acestep-v15-sft">acestep-v15-sft (Studio Quality)</option>
                          <option value="acestep-v15-turbo">acestep-v15-turbo (Fast Draft)</option>
                        </select>
                      </div>
                      <div>
                        <label className="text-[10px] text-fg-dim block mb-1">Task Mode</label>
                        <select
                          value={taskType}
                          onChange={(e) => setTaskType(e.target.value as any)}
                          className="w-full bg-flat border border-edge rounded px-2 py-1 text-xs"
                        >
                          <option value="text2music">text2music</option>
                          <option value="cover">cover (variation)</option>
                          <option value="repaint">repaint (bridge)</option>
                        </select>
                      </div>
                      <div>
                        <label className="text-[10px] text-fg-dim block mb-1">Candidates (Batch)</label>
                        <input
                          type="number"
                          min={1}
                          max={4}
                          value={batchSize}
                          onChange={(e) => setBatchSize(Math.max(1, Math.min(4, Number(e.target.value))))}
                          className="w-full bg-flat border border-edge rounded px-2 py-1 text-xs"
                        />
                      </div>
                    </div>

                    <div className="grid grid-cols-3 gap-2.5">
                      <div>
                        <label className="text-[10px] text-fg-dim block mb-1">Steps</label>
                        <input
                          type="number"
                          min={4}
                          max={50}
                          value={inferenceSteps}
                          onChange={(e) => setInferenceSteps(Number(e.target.value))}
                          className="w-full bg-flat border border-edge rounded px-2 py-1 text-xs"
                        />
                      </div>
                      <div>
                        <label className="text-[10px] text-fg-dim block mb-1">Guidance</label>
                        <input
                          type="number"
                          step={0.5}
                          min={1}
                          max={15}
                          value={guidanceScale}
                          onChange={(e) => setGuidanceScale(Number(e.target.value))}
                          className="w-full bg-flat border border-edge rounded px-2 py-1 text-xs"
                        />
                      </div>
                      <div>
                        <label className="text-[10px] text-fg-dim block mb-1">Loop Crossfade (s)</label>
                        <input
                          type="number"
                          step={0.1}
                          min={0.2}
                          max={6.0}
                          value={loopCrossfadeSec}
                          onChange={(e) => setLoopCrossfadeSec(Number(e.target.value))}
                          className="w-full bg-flat border border-edge rounded px-2 py-1 text-xs"
                        />
                      </div>
                    </div>

                    <div>
                      <label className="text-[10px] text-fg-dim block mb-1">LM Negative Prompt</label>
                      <input
                        type="text"
                        value={negativePrompt}
                        onChange={(e) => setNegativePrompt(e.target.value)}
                        className="w-full bg-flat border border-edge rounded px-2 py-1 text-xs"
                      />
                    </div>

                    <div className="flex items-center gap-4">
                      <label className="flex items-center gap-1.5">
                        <input type="checkbox" checked={trimSilence} onChange={(e) => setTrimSilence(e.target.checked)} />
                        <span>Trim Dead Silence</span>
                      </label>
                      <label className="flex items-center gap-1.5">
                        <input type="checkbox" checked={useRandomSeed} onChange={(e) => setUseRandomSeed(e.target.checked)} />
                        <span>Random Seed</span>
                      </label>
                      {!useRandomSeed && (
                        <input
                          type="number"
                          value={seed}
                          onChange={(e) => setSeed(Number(e.target.value))}
                          className="w-28 bg-flat border border-edge rounded px-2 py-1 text-xs font-mono"
                        />
                      )}
                    </div>
                  </div>
                )}
              </div>

              <button
                type="button"
                onClick={handleGenerate}
                disabled={isGenerating}
                className="w-full py-2.5 px-4 rounded-lg bg-accent hover:bg-accent/90 disabled:opacity-50 text-white font-semibold text-xs flex items-center justify-center gap-2"
              >
                {isGenerating ? (
                  <>
                    <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                    <span>{generationStatusText} ({elapsedSec}s)</span>
                  </>
                ) : (
                  <span>Generate {batchSize > 1 ? `${batchSize} Candidates` : "Music Take"} (ACE-Step 1.5)</span>
                )}
              </button>

              {generationError && (
                <div className="p-3 rounded bg-bad/30 border border-bad/60 text-bad text-xs">{generationError}</div>
              )}
            </div>
          ) : (
            <div className="flex-1 flex items-center justify-center text-fg-faint text-xs">
              Select a musical cue to configure generation.
            </div>
          )}
        </div>

        {/* Pane 3: Audition, QA Metrics & Loop Export */}
        <div className="w-80 flex-shrink-0 flex flex-col p-4 bg-navy/40 overflow-y-auto">
          <div className="text-[11px] font-semibold text-fg-dim uppercase tracking-wider mb-3">
            Candidate Audition & QA
          </div>

          {selectedCue && selectedCue.takes.length > 0 ? (
            <div className="space-y-3">
              <div className="flex gap-1.5 p-1 bg-navy rounded-lg border border-edge overflow-x-auto">
                {selectedCue.takes.map((take) => (
                  <button
                    key={take.take_id}
                    onClick={() => handleSelectTake(take)}
                    className={`px-2.5 py-1 rounded text-xs font-semibold whitespace-nowrap ${
                      take.take_id === selectedTakeId ? "bg-accent text-white" : "text-fg-dim hover:text-fg hover:bg-flat"
                    }`}
                  >
                    Take {take.take_index}{take.is_loopable ? " (Loop)" : ""}
                  </button>
                ))}
              </div>

              {currentTake && (
                <div className="space-y-3">
                  <div className="p-3 rounded-lg bg-navy border border-edge space-y-2">
                    <canvas
                      ref={canvasRef}
                      width={280}
                      height={50}
                      className="w-full h-12 rounded bg-ink cursor-pointer"
                      onClick={(e) => {
                        const rect = e.currentTarget.getBoundingClientRect();
                        const frac = (e.clientX - rect.left) / rect.width;
                        if (audioRef.current && audioDuration > 0) {
                          audioRef.current.currentTime = frac * audioDuration;
                        }
                      }}
                    />
                    <div className="flex items-center justify-between text-xs">
                      <button
                        type="button"
                        onClick={togglePlay}
                        className="px-3 py-1 rounded bg-flat hover:bg-glass-hi text-fg font-semibold"
                      >
                        {isPlaying ? "Pause" : "Play"}
                      </button>
                      <label className="flex items-center gap-1 text-[11px] text-fg-dim">
                        <input type="checkbox" checked={previewLoop} onChange={(e) => setPreviewLoop(e.target.checked)} />
                        <span>Loop Audition</span>
                      </label>
                      <span className="font-mono text-fg-dim text-[11px]">
                        {playbackTime.toFixed(1)}s / {currentTake.duration_sec}s
                      </span>
                    </div>
                  </div>

                  {/* Real Measured Specs & QA */}
                  <div className="p-3 rounded-lg bg-navy/60 border border-edge text-[11px] space-y-1">
                    <div className="flex justify-between">
                      <span className="text-fg-dim">Format:</span>
                      <span className="font-mono text-fg">
                        {currentTake.sample_rate} Hz {currentTake.channels === 1 ? "Mono" : "Stereo"} {currentTake.format.toUpperCase()}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-fg-dim">Peak / RMS:</span>
                      <span className="font-mono text-fg">{currentTake.measured_peak_dbfs} / {currentTake.measured_rms_dbfs} dBFS</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-fg-dim">Model / Seed:</span>
                      <span className="font-mono text-fg">{currentTake.model_id} · {currentTake.seed}</span>
                    </div>
                    {qa && (
                      <>
                        <div className="flex justify-between">
                          <span className="text-fg-dim">Trailing Silence:</span>
                          <span className="font-mono text-fg">{qa.trailing_silence_ms ?? 0} ms</span>
                        </div>
                        <div className="flex justify-between">
                          <span className="text-fg-dim">Loop Seam Jump:</span>
                          <span className="font-mono text-fg">{qa.loop_seam_jump ?? 0}</span>
                        </div>
                        <div className="flex justify-between">
                          <span className="text-fg-dim">QA Status:</span>
                          <span className={`font-mono font-semibold ${qa.passed ? "text-ok" : "text-warn"}`}>
                            {qa.passed ? "PASSED" : `${qa.warnings?.length || 1} Warning(s)`}
                          </span>
                        </div>
                      </>
                    )}
                  </div>

                  {!currentTake.is_loopable && (
                    <button
                      type="button"
                      onClick={handleCreateSeamlessLoop}
                      disabled={isLoopProcessing}
                      className="w-full py-2 px-3 rounded-lg bg-flat hover:bg-glass-hi text-info font-semibold text-xs border border-accent/40"
                    >
                      {isLoopProcessing ? "Building Seamless Loop..." : "Convert Take to Seamless Loop"}
                    </button>
                  )}

                  <label className="flex items-center gap-2 text-xs text-fg-dim">
                    <input type="checkbox" checked={loopOnTimeline} onChange={(e) => setLoopOnTimeline(e.target.checked)} />
                    <span>Loop when added to Timeline</span>
                  </label>

                  <button
                    type="button"
                    onClick={handleSendToTimeline}
                    className="w-full py-2.5 px-3 rounded-lg bg-ok text-white font-semibold text-xs"
                  >
                    Add Take to Timeline (BGM Track)
                  </button>
                  <button
                    type="button"
                    onClick={handleSaveToLibrary}
                    className="w-full py-2 px-3 rounded-lg bg-flat hover:bg-glass-hi text-fg font-semibold text-xs"
                  >
                    Save to Library Catalog
                  </button>
                </div>
              )}
            </div>
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center text-center p-6 text-fg-faint text-xs border border-dashed border-edge rounded-lg">
              <span>No takes generated yet for this cue.</span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
