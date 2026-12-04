import React, { useState, useEffect, useRef, useCallback } from "react";
import { api, type QwenVoiceProfile, type VoiceTestResponse } from "@panelflow/api-client";
import { Icons } from "@panelflow/ui";
import type { AudioAsset, AudioToTimelineContract } from "./AudioLibrary.types.ts";

export interface QwenVoiceCloneStudioProps {
  projectId?: string;
  onSendToTimeline?: (contract: AudioToTimelineContract) => void;
  onSaveToLibrary?: (asset: AudioAsset) => void;
}

const PRESET_PROMPTS = [
  {
    label: "Astral Prince",
    text: "I will never yield! As long as the Celestial Spire stands, the primordial eclipse dragon will obey my command!",
  },
  {
    label: "Arch-Inquisitor",
    text: "You thought the starlight belonged to you? Look into the void, Prince. Nothing remains of your dynasty.",
  },
  {
    label: "Celestial Scout",
    text: "The crystalline wards are fracturing! We have less than three minutes before the inquisitors breach the sanctum.",
  },
  {
    label: "Epic Narrator",
    text: "Across the shattered skies of Aetheria, ancient crystal monoliths hummed with forgotten starlight.",
  },
];

export const QwenVoiceCloneStudio: React.FC<QwenVoiceCloneStudioProps> = ({
  projectId = "68711176-90f5-4a68-8520-78d6e183bf65",
  onSendToTimeline,
  onSaveToLibrary,
}) => {
  // Profiles state
  const [profiles, setProfiles] = useState<QwenVoiceProfile[]>([]);
  const [loadingProfiles, setLoadingProfiles] = useState<boolean>(true);
  const [profilesError, setProfilesError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [filterTab, setFilterTab] = useState<"all" | "builtin" | "custom">("all");

  // Reference Audio Playback state
  const [playingRefId, setPlayingRefId] = useState<string | null>(null);
  const refAudioRef = useRef<HTMLAudioElement | null>(null);

  // New Voice Clone Upload Form state
  const [cloneName, setCloneName] = useState<string>("");
  const [cloneTranscript, setCloneTranscript] = useState<string>("");
  const [cloneGender, setCloneGender] = useState<string>("Neutral");
  const [cloneDescription, setCloneDescription] = useState<string>("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isDraggingFile, setIsDraggingFile] = useState<boolean>(false);
  const [isCloning, setIsCloning] = useState<boolean>(false);
  const [cloneError, setCloneError] = useState<string | null>(null);
  const [cloneSuccess, setCloneSuccess] = useState<string | null>(null);
  const uploadInputRef = useRef<HTMLInputElement>(null);

  // Live Synthesis Tester state
  const [testVoice, setTestVoice] = useState<string>("");
  const [testText, setTestText] = useState<string>(PRESET_PROMPTS[0].text);
  const [testLanguage, setTestLanguage] = useState<string>("English");
  const [isSynthesizing, setIsSynthesizing] = useState<boolean>(false);
  const [synthesisElapsed, setSynthesisElapsed] = useState<number>(0);
  const [synthesisResult, setSynthesisResult] = useState<VoiceTestResponse | null>(null);
  const [synthesisError, setSynthesisError] = useState<string | null>(null);

  // Tester Audio Playback
  const [isTesterPlaying, setIsTesterPlaying] = useState<boolean>(false);
  const [testerPlaybackTime, setTesterPlaybackTime] = useState<number>(0);
  const [testerAudioDuration, setTesterAudioDuration] = useState<number>(0);
  const testerAudioRef = useRef<HTMLAudioElement | null>(null);

  // Delete Voice Confirmation Modal
  const [deletingVoiceId, setDeletingVoiceId] = useState<string | null>(null);
  const [isDeleting, setIsDeleting] = useState<boolean>(false);

  // Fetch Voice Profiles
  const loadProfiles = useCallback(async () => {
    try {
      setLoadingProfiles(true);
      const data = await api.getQwenVoiceProfiles();
      setProfiles(data);
      if (data.length > 0 && !testVoice) {
        setTestVoice(data[0].id);
      }
      setProfilesError(null);
    } catch (err: any) {
      setProfilesError(err?.message || "Failed to load voice profiles from backend engine");
    } finally {
      setLoadingProfiles(false);
    }
  }, [testVoice]);

  useEffect(() => {
    loadProfiles();
  }, [loadProfiles]);

  // Setup Reference Audio Element
  useEffect(() => {
    const audio = new Audio();
    refAudioRef.current = audio;

    audio.onended = () => {
      setPlayingRefId(null);
    };
    audio.onerror = () => {
      setPlayingRefId(null);
    };

    return () => {
      audio.pause();
      audio.src = "";
    };
  }, []);

  // Setup Tester Audio Element
  useEffect(() => {
    const audio = new Audio();
    testerAudioRef.current = audio;

    audio.ontimeupdate = () => {
      setTesterPlaybackTime(audio.currentTime);
    };
    audio.onloadedmetadata = () => {
      setTesterAudioDuration(audio.duration || 0);
    };
    audio.onended = () => {
      setIsTesterPlaying(false);
      setTesterPlaybackTime(0);
    };
    audio.onerror = () => {
      setIsTesterPlaying(false);
    };

    return () => {
      audio.pause();
      audio.src = "";
    };
  }, []);

  // Timer for synthesis
  useEffect(() => {
    let timer: any = null;
    if (isSynthesizing) {
      setSynthesisElapsed(0);
      timer = setInterval(() => {
        setSynthesisElapsed((prev) => +(prev + 0.1).toFixed(1));
      }, 100);
    }
    return () => {
      if (timer) clearInterval(timer);
    };
  }, [isSynthesizing]);

  // Toggle reference audio playback
  const handleTogglePlayRef = (profile: QwenVoiceProfile) => {
    if (!refAudioRef.current) return;
    const audio = refAudioRef.current;

    if (playingRefId === profile.id) {
      audio.pause();
      setPlayingRefId(null);
    } else {
      const fullUrl = profile.sample_url.startsWith("http")
        ? profile.sample_url
        : api.resourceUrl(profile.sample_url);
      audio.src = fullUrl;
      audio.currentTime = 0;
      audio.play().then(() => {
        setPlayingRefId(profile.id);
      }).catch((e) => {
        console.error("Playback error:", e);
        setPlayingRefId(null);
      });
    }
  };

  // Toggle tester playback
  const handleTogglePlayTester = () => {
    if (!testerAudioRef.current || !synthesisResult) return;
    const audio = testerAudioRef.current;

    if (isTesterPlaying) {
      audio.pause();
      setIsTesterPlaying(false);
    } else {
      const fullUrl = synthesisResult.file_url.startsWith("http")
        ? synthesisResult.file_url
        : api.resourceUrl(synthesisResult.file_url);
      if (audio.src !== fullUrl) {
        audio.src = fullUrl;
      }
      audio.play().then(() => {
        setIsTesterPlaying(true);
      }).catch((e) => {
        console.error("Tester audio playback failed:", e);
        setIsTesterPlaying(false);
      });
    }
  };

  // Handle clone voice upload
  const handleCloneSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      setCloneError("Please choose or drop an audio reference file (.wav or .mp3).");
      return;
    }
    if (!cloneName.trim()) {
      setCloneError("Please provide a name for this cloned voice.");
      return;
    }

    try {
      setIsCloning(true);
      setCloneError(null);
      setCloneSuccess(null);

      const registered = await api.cloneVoice({
        file: selectedFile,
        name: cloneName.trim(),
        transcript: cloneTranscript.trim(),
        gender: cloneGender,
        description: cloneDescription.trim(),
      });

      setCloneSuccess(`Voice "${registered.name}" cloned and registered successfully!`);
      setCloneName("");
      setCloneTranscript("");
      setCloneDescription("");
      setSelectedFile(null);
      if (uploadInputRef.current) uploadInputRef.current.value = "";

      // Refresh list & select cloned voice
      await loadProfiles();
      setTestVoice(registered.id);
    } catch (err: any) {
      setCloneError(err?.message || "Failed to clone voice reference");
    } finally {
      setIsCloning(false);
    }
  };

  // Handle live test synthesis
  const handleTestSynthesis = async () => {
    if (!testVoice) {
      setSynthesisError("Please select a voice profile first.");
      return;
    }
    if (!testText.trim()) {
      setSynthesisError("Please enter text to synthesize.");
      return;
    }

    try {
      setIsSynthesizing(true);
      setSynthesisError(null);
      if (testerAudioRef.current) {
        testerAudioRef.current.pause();
      }
      setIsTesterPlaying(false);

      const result = await api.testVoiceSynthesis({
        voice: testVoice,
        text: testText.trim(),
        language: testLanguage,
      });

      setSynthesisResult(result);

      // Auto-load into tester audio element
      if (testerAudioRef.current) {
        const fullUrl = result.file_url.startsWith("http")
          ? result.file_url
          : api.resourceUrl(result.file_url);
        testerAudioRef.current.src = fullUrl;
        testerAudioRef.current.load();
      }
    } catch (err: any) {
      setSynthesisError(err?.message || "Qwen3-TTS synthesis failed");
    } finally {
      setIsSynthesizing(false);
    }
  };

  // Handle delete custom voice
  const handleDeleteVoice = async (voiceId: string) => {
    try {
      setIsDeleting(true);
      await api.deleteVoiceClone(voiceId);
      setDeletingVoiceId(null);
      await loadProfiles();
      if (testVoice === voiceId) {
        setTestVoice(profiles.find((p) => p.id !== voiceId)?.id || "");
      }
    } catch (err: any) {
      alert(`Failed to delete voice: ${err?.message || err}`);
    } finally {
      setIsDeleting(false);
    }
  };

  // Save generated sample to sound library
  const handleSaveToSoundLibrary = () => {
    if (!synthesisResult) return;
    const voiceObj = profiles.find((p) => p.id === synthesisResult.voice);
    const voiceDisplayName = voiceObj?.name || synthesisResult.voice;

    const newAsset: AudioAsset = {
      id: `qwen_speech_${Date.now()}`,
      name: `${voiceDisplayName}: ${synthesisResult.text.slice(0, 32)}...`,
      type: "sfx",
      category: "character",
      duration_sec: synthesisResult.duration_s || 3.0,
      file_format: "wav",
      file_url: synthesisResult.file_url.startsWith("http")
        ? synthesisResult.file_url
        : api.resourceUrl(synthesisResult.file_url),
      sample_rate_hz: synthesisResult.sample_rate || 24000,
      channels: "Mono",
      tags: ["Speech", "Voice Clone", "Qwen3-TTS", voiceDisplayName],
      availability: "AVAILABLE",
      is_favorite: false,
      description: `Synthesized speech (${synthesisResult.voice}): "${synthesisResult.text}"`,
      license: {
        license_type: "User-Supplied",
        author_or_source: `Qwen3-TTS Cloned Voice (${voiceDisplayName})`,
        attribution_required: false,
        commercial_use_allowed: true,
      },
      recommended_timeline_track: "SFX",
      created_at: new Date().toISOString(),
    };

    if (onSaveToLibrary) {
      onSaveToLibrary(newAsset);
    }

    alert(`Saved "${newAsset.name}" to Audio Library!`);
  };

  // Send synthesized sample to timeline
  const handleSendSampleToTimeline = () => {
    if (!synthesisResult || !onSendToTimeline) return;
    const voiceObj = profiles.find((p) => p.id === synthesisResult.voice);
    const voiceDisplayName = voiceObj?.name || synthesisResult.voice;

    const fullUrl = synthesisResult.file_url.startsWith("http")
      ? synthesisResult.file_url
      : api.resourceUrl(synthesisResult.file_url);

    const contract: AudioToTimelineContract = {
      schema_version: "6A-v1",
      exported_at: new Date().toISOString(),
      reference: {
        asset_id: `qwen_take_${Date.now()}`,
        name: `${voiceDisplayName} Line`,
        type: "sfx",
        category: "character",
        duration_sec: synthesisResult.duration_s || 3.0,
        file_url: fullUrl,
        target_track: "SFX",
        volume: 0.95,
        loop: false,
        fade_in_sec: 0.05,
        fade_out_sec: 0.1,
      },
    };

    onSendToTimeline(contract);
  };

  // Filtered voice profiles
  const filteredProfiles = profiles.filter((p) => {
    if (filterTab === "builtin" && p.is_custom) return false;
    if (filterTab === "custom" && !p.is_custom) return false;
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      return (
        p.name.toLowerCase().includes(q) ||
        p.id.toLowerCase().includes(q) ||
        p.timbre.toLowerCase().includes(q) ||
        p.ref_text.toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <div className="flex-1 flex flex-col min-h-0 bg-ink text-fg overflow-hidden">
      {/* Studio Header Banner */}
      <div className="px-6 py-4 border-b border-edge bg-gradient-to-r from-navy via-navy/90 to-ink flex items-center justify-between shrink-0">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-purple-500/20 text-purple-400 border border-purple-500/40 flex items-center justify-center shadow-lg shadow-purple-950/40">
            <Icons.Mic className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-bold text-white tracking-tight">Qwen3-TTS Voice Studio</h2>
              <span className="px-2 py-0.5 text-[10px] font-mono font-semibold rounded-full bg-purple-500/20 text-purple-300 border border-purple-500/40">
                Zero-Shot Cloning
              </span>
              <span className="px-2 py-0.5 text-[10px] font-mono rounded bg-navy text-fg-dim border border-edge">
                12Hz 1.7B Base • Local GPU
              </span>
            </div>
            <p className="text-xs text-fg-dim mt-0.5">
              Clone character voices from 3–15s audio clips. Providing the exact reference transcript unlocks full prosody and emotional cadence conditioning.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={loadProfiles}
            disabled={loadingProfiles}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg bg-navy hover:bg-flat border border-edge text-fg transition-colors disabled:opacity-50"
            title="Refresh voice reference list"
          >
            <Icons.Refresh className={`w-3.5 h-3.5 ${loadingProfiles ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* Main Two-Column Workspace */}
      <div className="flex-1 flex min-h-0 overflow-hidden">
        {/* Left Column: Voice Reference Catalog (45% width) */}
        <div className="w-[45%] flex flex-col border-r border-edge bg-navy/30 min-h-0">
          {/* Search & Filter Header */}
          <div className="p-3 border-b border-edge flex flex-col gap-2 shrink-0">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center bg-navy border border-edge rounded-lg p-0.5 text-xs">
                <button
                  type="button"
                  onClick={() => setFilterTab("all")}
                  className={`px-2.5 py-1 rounded-md font-medium transition-colors ${
                    filterTab === "all" ? "bg-flat text-white" : "text-fg-dim hover:text-fg"
                  }`}
                >
                  All ({profiles.length})
                </button>
                <button
                  type="button"
                  onClick={() => setFilterTab("builtin")}
                  className={`px-2.5 py-1 rounded-md font-medium transition-colors ${
                    filterTab === "builtin" ? "bg-flat text-white" : "text-fg-dim hover:text-fg"
                  }`}
                >
                  Built-in ({profiles.filter((p) => !p.is_custom).length})
                </button>
                <button
                  type="button"
                  onClick={() => setFilterTab("custom")}
                  className={`px-2.5 py-1 rounded-md font-medium transition-colors ${
                    filterTab === "custom" ? "bg-flat text-white" : "text-fg-dim hover:text-fg"
                  }`}
                >
                  Cloned ({profiles.filter((p) => p.is_custom).length})
                </button>
              </div>

              <span className="text-[11px] font-mono text-fg-dim">
                {filteredProfiles.length} profiles
              </span>
            </div>

            {/* Search Input */}
            <div className="relative">
              <Icons.Search className="w-3.5 h-3.5 text-fg-dim absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search voices by name, timbre, transcript..."
                className="w-full bg-navy/90 border border-edge rounded-lg pl-8 pr-3 py-1.5 text-xs text-white placeholder-fg-dim/60 focus:outline-none focus:border-purple-500/60"
              />
            </div>
          </div>

          {/* Voices List */}
          <div className="flex-1 overflow-y-auto p-3 space-y-2.5 min-h-0">
            {loadingProfiles && profiles.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-48 text-fg-dim gap-2">
                <Icons.Refresh className="w-5 h-5 animate-spin text-purple-400" />
                <span className="text-xs">Loading voice reference registry...</span>
              </div>
            ) : profilesError ? (
              <div className="p-4 rounded-xl bg-danger/10 border border-danger/30 text-danger text-xs">
                {profilesError}
              </div>
            ) : filteredProfiles.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-48 text-fg-dim gap-2">
                <Icons.Mic className="w-6 h-6 opacity-40" />
                <span className="text-xs">No voices match your search query</span>
              </div>
            ) : (
              filteredProfiles.map((p) => {
                const isSelectedForTest = testVoice === p.id;
                const isPlayingThis = playingRefId === p.id;

                return (
                  <div
                    key={p.id}
                    className={`group relative rounded-xl border p-3.5 transition-all ${
                      isSelectedForTest
                        ? "bg-purple-950/20 border-purple-500/60 ring-1 ring-purple-500/30"
                        : "bg-navy/60 hover:bg-navy border-edge/80 hover:border-edge"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-start gap-2.5 min-w-0">
                        {/* Play Reference Button */}
                        <button
                          type="button"
                          onClick={() => handleTogglePlayRef(p)}
                          className={`w-9 h-9 rounded-lg flex items-center justify-center shrink-0 transition-colors shadow-sm ${
                            isPlayingThis
                              ? "bg-purple-500 text-white animate-pulse"
                              : "bg-navy hover:bg-flat text-purple-400 border border-edge"
                          }`}
                          title={isPlayingThis ? "Pause reference audio" : "Listen to reference voice"}
                        >
                          {isPlayingThis ? (
                            <Icons.Pause className="w-4 h-4" />
                          ) : (
                            <Icons.Play className="w-4 h-4 ml-0.5" />
                          )}
                        </button>

                        <div className="min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <h3 className="text-xs font-bold text-white tracking-tight truncate">
                              {p.name}
                            </h3>
                            {p.is_custom ? (
                              <span className="px-1.5 py-0.5 text-[9px] font-semibold rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                                Cloned
                              </span>
                            ) : (
                              <span className="px-1.5 py-0.5 text-[9px] font-semibold rounded bg-blue-500/10 text-blue-400 border border-blue-500/20">
                                Built-in
                              </span>
                            )}
                            <span className="px-1.5 py-0.5 text-[9px] font-mono rounded bg-navy text-fg-dim border border-edge">
                              {p.gender}
                            </span>
                            {p.duration_s && (
                              <span className="text-[10px] font-mono text-fg-dim">
                                {p.duration_s}s
                              </span>
                            )}
                          </div>

                          <p className="text-[11px] text-fg-dim mt-1 line-clamp-1">
                            {p.timbre}
                          </p>
                        </div>
                      </div>

                      {/* Right actions */}
                      <div className="flex items-center gap-1 shrink-0">
                        {/* Load in tester button */}
                        <button
                          type="button"
                          onClick={() => setTestVoice(p.id)}
                          className={`px-2.5 py-1 text-[11px] font-medium rounded-lg transition-colors ${
                            isSelectedForTest
                              ? "bg-purple-500 text-white font-semibold"
                              : "bg-navy hover:bg-flat border border-edge text-fg-dim hover:text-white"
                          }`}
                        >
                          {isSelectedForTest ? "Active" : "Select"}
                        </button>

                        {/* Delete button (custom voices only) */}
                        {p.is_custom && (
                          <button
                            type="button"
                            onClick={() => setDeletingVoiceId(p.id)}
                            className="p-1 rounded-md hover:bg-danger/20 text-fg-dim hover:text-danger transition-colors"
                            title={`Delete cloned voice ${p.name}`}
                          >
                            <Icons.Trash className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </div>

                    {/* Reference transcript banner if available */}
                    {p.ref_text && (
                      <div className="mt-2.5 pt-2 border-t border-edge/40 text-[10px] font-mono text-fg-dim/80 bg-ink/40 p-2 rounded-lg">
                        <span className="text-purple-300 font-semibold mr-1">Ref Transcript:</span>
                        <span className="italic">"{p.ref_text}"</span>
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Right Column: Voice Clone Upload & Live Voice Tester (55% width) */}
        <div className="flex-1 flex flex-col overflow-y-auto p-5 space-y-6 min-h-0 bg-ink">
          {/* Card 1: Register New Voice Clone */}
          <div className="rounded-xl border border-edge bg-navy/40 p-4 shadow-sm">
            <div className="flex items-center justify-between pb-3 mb-3 border-b border-edge">
              <div className="flex items-center gap-2">
                <div className="w-6 h-6 rounded-md bg-accent/20 text-accent flex items-center justify-center">
                  <Icons.Plus className="w-3.5 h-3.5" />
                </div>
                <h3 className="text-xs font-bold text-white uppercase tracking-wider">
                  Clone New Voice Profile
                </h3>
              </div>
              <span className="text-[10px] font-mono text-fg-dim">
                Zero-Shot Prompt Conditioning
              </span>
            </div>

            <form onSubmit={handleCloneSubmit} className="space-y-3.5">
              {/* Dropzone for Reference Audio */}
              <div>
                <label className="block text-[11px] font-semibold text-fg-dim uppercase tracking-wider mb-1.5">
                  Reference Audio Sample (3–15 Seconds)
                </label>
                <div
                  onDragOver={(e) => {
                    e.preventDefault();
                    setIsDraggingFile(true);
                  }}
                  onDragLeave={() => setIsDraggingFile(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setIsDraggingFile(false);
                    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
                      setSelectedFile(e.dataTransfer.files[0]);
                      if (!cloneName) {
                        const base = e.dataTransfer.files[0].name.replace(/\.[^/.]+$/, "").replace(/_/g, " ");
                        setCloneName(base.replace(/\b\w/g, (c) => c.toUpperCase()));
                      }
                    }
                  }}
                  onClick={() => uploadInputRef.current?.click()}
                  className={`border-2 border-dashed rounded-xl p-4 flex flex-col items-center justify-center cursor-pointer transition-colors ${
                    isDraggingFile
                      ? "border-purple-400 bg-purple-950/30"
                      : selectedFile
                      ? "border-emerald-500/60 bg-emerald-950/10"
                      : "border-edge hover:border-purple-500/50 bg-navy/60"
                  }`}
                >
                  <input
                    ref={uploadInputRef}
                    type="file"
                    accept=".wav,.mp3,.flac,.ogg,.m4a"
                    className="hidden"
                    onChange={(e) => {
                      if (e.target.files && e.target.files[0]) {
                        setSelectedFile(e.target.files[0]);
                        if (!cloneName) {
                          const base = e.target.files[0].name.replace(/\.[^/.]+$/, "").replace(/_/g, " ");
                          setCloneName(base.replace(/\b\w/g, (c) => c.toUpperCase()));
                        }
                      }
                    }}
                  />
                  {selectedFile ? (
                    <div className="flex items-center gap-2 text-emerald-400">
                      <Icons.CheckCircle className="w-5 h-5 shrink-0" />
                      <div className="text-left">
                        <div className="text-xs font-semibold text-white truncate max-w-xs">
                          {selectedFile.name}
                        </div>
                        <div className="text-[10px] text-fg-dim font-mono">
                          {(selectedFile.size / 1024).toFixed(1)} KB • Ready to convert to 24kHz mono WAV
                        </div>
                      </div>
                    </div>
                  ) : (
                    <>
                      <Icons.Mic className="w-6 h-6 text-purple-400 mb-1.5 opacity-80" />
                      <p className="text-xs font-medium text-white">
                        Click or drag & drop speech reference audio
                      </p>
                      <p className="text-[10px] text-fg-dim font-mono mt-0.5">
                        Clean voice with minimal background noise (.wav, .mp3)
                      </p>
                    </>
                  )}
                </div>
              </div>

              {/* Name & Gender Fields */}
              <div className="grid grid-cols-3 gap-3">
                <div className="col-span-2">
                  <label className="block text-[11px] font-semibold text-fg-dim mb-1">
                    Voice Name <span className="text-accent">*</span>
                  </label>
                  <input
                    type="text"
                    value={cloneName}
                    onChange={(e) => setCloneName(e.target.value)}
                    placeholder="e.g., Astral Prince Ren, Lyra Scout"
                    className="w-full bg-navy border border-edge rounded-lg px-3 py-1.5 text-xs text-white focus:outline-none focus:border-purple-500/60"
                    required
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-fg-dim mb-1">
                    Gender
                  </label>
                  <select
                    value={cloneGender}
                    onChange={(e) => setCloneGender(e.target.value)}
                    className="w-full bg-navy border border-edge rounded-lg px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-purple-500/60"
                  >
                    <option value="Neutral">Neutral</option>
                    <option value="Male">Male</option>
                    <option value="Female">Female</option>
                  </select>
                </div>
              </div>

              {/* Reference Transcript (Crucial for Qwen3-TTS prosody conditioning) */}
              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-[11px] font-semibold text-fg-dim">
                    Reference Audio Transcript (Highly Recommended)
                  </label>
                  <span className="text-[10px] text-purple-300 font-mono">
                    Enables prosody + cadence match
                  </span>
                </div>
                <textarea
                  rows={2}
                  value={cloneTranscript}
                  onChange={(e) => setCloneTranscript(e.target.value)}
                  placeholder="Enter the exact words spoken in the reference audio clip. When provided, Qwen3-TTS uses full prompt conditioning instead of timbre-only embedding."
                  className="w-full bg-navy border border-edge rounded-lg p-2.5 text-xs text-white placeholder-fg-dim/50 focus:outline-none focus:border-purple-500/60 resize-none font-sans"
                />
              </div>

              {/* Description */}
              <div>
                <label className="block text-[11px] font-semibold text-fg-dim mb-1">
                  Timbre Description & Role Notes
                </label>
                <input
                  type="text"
                  value={cloneDescription}
                  onChange={(e) => setCloneDescription(e.target.value)}
                  placeholder="e.g. Resonant young warrior, determined and wounded"
                  className="w-full bg-navy border border-edge rounded-lg px-3 py-1.5 text-xs text-white focus:outline-none focus:border-purple-500/60"
                />
              </div>

              {/* Error / Success Feedback */}
              {cloneError && (
                <div className="p-2.5 rounded-lg bg-danger/10 border border-danger/30 text-danger text-xs flex items-center gap-2">
                  <Icons.AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>{cloneError}</span>
                </div>
              )}
              {cloneSuccess && (
                <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-xs flex items-center gap-2">
                  <Icons.CheckCircle className="w-4 h-4 shrink-0" />
                  <span>{cloneSuccess}</span>
                </div>
              )}

              {/* Submit Button */}
              <button
                type="submit"
                disabled={isCloning || !selectedFile || !cloneName.trim()}
                className="w-full py-2 px-4 rounded-lg bg-purple-600 hover:bg-purple-500 text-white font-semibold text-xs shadow-md shadow-purple-950/40 transition-colors flex items-center justify-center gap-2 disabled:opacity-50"
              >
                {isCloning ? (
                  <>
                    <Icons.Refresh className="w-4 h-4 animate-spin" />
                    <span>Processing 24kHz Audio & Registering Profile...</span>
                  </>
                ) : (
                  <>
                    <Icons.Sparkles className="w-4 h-4" />
                    <span>Register Cloned Voice Profile</span>
                  </>
                )}
              </button>
            </form>
          </div>

          {/* Card 2: Live Voice Synthesis Tester */}
          <div className="rounded-xl border border-edge bg-navy/40 p-4 shadow-sm space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-edge">
              <div className="flex items-center gap-2">
                <div className="w-6 h-6 rounded-md bg-purple-500/20 text-purple-400 flex items-center justify-center">
                  <Icons.Zap className="w-3.5 h-3.5" />
                </div>
                <h3 className="text-xs font-bold text-white uppercase tracking-wider">
                  Live Voice Synthesis Tester
                </h3>
              </div>
              <span className="text-[10px] font-mono text-fg-dim">
                Direct Inference on RTX 5060 Ti
              </span>
            </div>

            {/* Target Voice & Language Bar */}
            <div className="grid grid-cols-3 gap-3">
              <div className="col-span-2">
                <label className="block text-[11px] font-semibold text-fg-dim mb-1">
                  Active Voice Clone Target
                </label>
                <select
                  value={testVoice}
                  onChange={(e) => setTestVoice(e.target.value)}
                  className="w-full bg-navy border border-edge rounded-lg px-3 py-1.5 text-xs text-white font-semibold focus:outline-none focus:border-purple-500/60"
                >
                  {profiles.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.is_custom ? "Cloned" : "Built-in"} • {p.gender})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-fg-dim mb-1">
                  Language
                </label>
                <select
                  value={testLanguage}
                  onChange={(e) => setTestLanguage(e.target.value)}
                  className="w-full bg-navy border border-edge rounded-lg px-2.5 py-1.5 text-xs text-white focus:outline-none focus:border-purple-500/60"
                >
                  <option value="English">English</option>
                  <option value="Japanese">Japanese</option>
                  <option value="Chinese">Chinese</option>
                  <option value="Korean">Korean</option>
                </select>
              </div>
            </div>

            {/* Presets Bar */}
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-[11px] font-semibold text-fg-dim">Test Script Presets:</span>
              </div>
              <div className="flex items-center gap-1.5 flex-wrap">
                {PRESET_PROMPTS.map((pr) => (
                  <button
                    key={pr.label}
                    type="button"
                    onClick={() => setTestText(pr.text)}
                    className="px-2.5 py-1 rounded-md bg-navy hover:bg-flat border border-edge text-[11px] text-fg-dim hover:text-white transition-colors"
                  >
                    {pr.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Text Area */}
            <div>
              <textarea
                rows={3}
                value={testText}
                onChange={(e) => setTestText(e.target.value)}
                placeholder="Enter monologue, dialogue cue or narration text to synthesize with Qwen3-TTS..."
                className="w-full bg-navy border border-edge rounded-lg p-3 text-xs text-white placeholder-fg-dim/50 focus:outline-none focus:border-purple-500/60 font-sans resize-none"
              />
            </div>

            {/* Synthesis Trigger Button */}
            <button
              type="button"
              onClick={handleTestSynthesis}
              disabled={isSynthesizing || !testVoice || !testText.trim()}
              className="w-full py-2.5 px-4 rounded-lg bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-500 hover:to-indigo-500 text-white font-bold text-xs shadow-lg shadow-purple-950/40 transition-all flex items-center justify-center gap-2 disabled:opacity-50"
            >
              {isSynthesizing ? (
                <>
                  <Icons.Refresh className="w-4 h-4 animate-spin" />
                  <span>Synthesizing with Qwen3-TTS ({synthesisElapsed}s elapsed)...</span>
                </>
              ) : (
                <>
                  <Icons.Mic className="w-4 h-4" />
                  <span>Synthesize with Qwen3-TTS</span>
                </>
              )}
            </button>

            {/* Synthesis Error */}
            {synthesisError && (
              <div className="p-3 rounded-lg bg-danger/10 border border-danger/30 text-danger text-xs flex items-center gap-2">
                <Icons.AlertTriangle className="w-4 h-4 shrink-0" />
                <span>{synthesisError}</span>
              </div>
            )}

            {/* Synthesis Result Player Card */}
            {synthesisResult && (
              <div className="rounded-xl border border-purple-500/40 bg-purple-950/20 p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={handleTogglePlayTester}
                      className="w-10 h-10 rounded-xl bg-purple-500 hover:bg-purple-400 text-white flex items-center justify-center shadow-md transition-colors"
                    >
                      {isTesterPlaying ? (
                        <Icons.Pause className="w-5 h-5" />
                      ) : (
                        <Icons.Play className="w-5 h-5 ml-0.5" />
                      )}
                    </button>
                    <div>
                      <h4 className="text-xs font-bold text-white">
                        Synthesized Output ({synthesisResult.duration_s}s)
                      </h4>
                      <p className="text-[10px] text-fg-dim font-mono">
                        Voice: {synthesisResult.voice} • 24,000 Hz PCM WAV
                      </p>
                    </div>
                  </div>

                  <span className="text-xs font-mono text-purple-300">
                    {testerPlaybackTime.toFixed(1)}s / {synthesisResult.duration_s}s
                  </span>
                </div>

                {/* Progress bar */}
                <div
                  className="w-full bg-navy/80 h-2 rounded-full overflow-hidden cursor-pointer"
                  onClick={(e) => {
                    if (testerAudioRef.current && synthesisResult.duration_s) {
                      const rect = e.currentTarget.getBoundingClientRect();
                      const ratio = (e.clientX - rect.left) / rect.width;
                      testerAudioRef.current.currentTime = ratio * synthesisResult.duration_s;
                    }
                  }}
                >
                  <div
                    className="h-full bg-purple-500 rounded-full transition-all"
                    style={{
                      width: `${synthesisResult.duration_s ? Math.min(100, (testerPlaybackTime / synthesisResult.duration_s) * 100) : 0}%`,
                    }}
                  />
                </div>

                {/* Action Buttons: Add to Library & Timeline */}
                <div className="flex items-center justify-end gap-2 pt-2 border-t border-purple-500/20">
                  <button
                    type="button"
                    onClick={handleSaveToSoundLibrary}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-navy hover:bg-flat border border-edge text-xs font-semibold text-white transition-colors"
                  >
                    <Icons.Download className="w-3.5 h-3.5 text-accent" />
                    <span>Add to Sound Library</span>
                  </button>

                  {onSendToTimeline && (
                    <button
                      type="button"
                      onClick={handleSendSampleToTimeline}
                      className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-purple-600 hover:bg-purple-500 text-xs font-semibold text-white transition-colors shadow-sm"
                    >
                      <Icons.Film className="w-3.5 h-3.5" />
                      <span>Send to Timeline</span>
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Delete Confirmation Modal */}
      {deletingVoiceId && (
        <div className="fixed inset-0 z-50 bg-ink/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="w-full max-w-sm rounded-xl border border-edge bg-navy p-5 shadow-2xl space-y-4">
            <div className="flex items-center gap-3 text-danger">
              <Icons.AlertTriangle className="w-6 h-6 shrink-0" />
              <h3 className="text-sm font-bold text-white">Delete Cloned Voice?</h3>
            </div>
            <p className="text-xs text-fg-dim">
              Are you sure you want to delete the cloned voice reference{" "}
              <span className="text-white font-mono font-semibold">"{deletingVoiceId}"</span>?
              This removes the reference audio from disk.
            </p>
            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setDeletingVoiceId(null)}
                disabled={isDeleting}
                className="px-3 py-1.5 text-xs font-semibold rounded-lg bg-navy hover:bg-flat border border-edge text-fg transition-colors"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => handleDeleteVoice(deletingVoiceId)}
                disabled={isDeleting}
                className="px-3 py-1.5 text-xs font-semibold rounded-lg bg-danger hover:bg-danger/80 text-white transition-colors flex items-center gap-1.5"
              >
                {isDeleting ? <Icons.Refresh className="w-3.5 h-3.5 animate-spin" /> : <Icons.Trash className="w-3.5 h-3.5" />}
                <span>Delete Voice</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
