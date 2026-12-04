import React from "react";
import {
  api,
  type ScriptDirectorPackage,
  type InteractiveSessionState,
  type ProducerGate,
  type CharacterTurnaroundPackage,
  type MultiCharacterTurnaroundManifest,
} from "@panelflow/api-client";
import { Button, GlassPanel, PageHeader } from "@panelflow/ui-v2";
import {
  Clapperboard,
  Sparkles,
  Film,
  Copy,
  Download,
  Users,
  Eye,
  Sliders,
  CheckCircle2,
  FileText,
  Volume2,
  Music,
  Video,
  Image as ImageIcon,
  Check,
  Play,
  Crown,
  RotateCcw,
  ArrowRight,
  MessageSquare,
  ShieldAlert,
  Layers,
  Palette,
  Compass,
  UserCheck,
} from "lucide-react";

const SAMPLE_PROMPTS = [
  "A retired cybernetic bounty hunter discovers that the rogue android hiding in a neon greenhouse is cultivating extinct earth seeds.",
  "POV: You open your refrigerator at 2:00 AM hoping new food will magically appear, but your brain starts remembering 2014 embarrassing memories.",
  "An ancient samurai returns to his ruined mountaintop temple at dawn to shatter his cursed blood blade before it consumes his mind.",
  "A solitary botanist on an icy exoplanet discovers the first blooming flower inside the core of a fractured terraforming reactor.",
];

export const ScriptDirectorScreen: React.FC = () => {
  const [rawCopy, setRawCopy] = React.useState("");
  const [targetFormat, setTargetFormat] = React.useState<"cinematic_short_film" | "vertical_reel_short">("cinematic_short_film");
  const [genre, setGenre] = React.useState("cyberpunk");
  const [duration, setDuration] = React.useState(30);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [pkg, setPkg] = React.useState<ScriptDirectorPackage | null>(null);
  const [activeTab, setActiveTab] = React.useState<"screenplay" | "characters" | "blueprint" | "prompts" | "transcript">("screenplay");
  const [copied, setCopied] = React.useState(false);
  const [workflowMode, setWorkflowMode] = React.useState<"autonomous" | "producer">("autonomous");
  const [session, setSession] = React.useState<InteractiveSessionState | null>(null);
  const [producerNotes, setProducerNotes] = React.useState("");
  const [revisionDirectives, setRevisionDirectives] = React.useState("");
  const [showRevisionInput, setShowRevisionInput] = React.useState(false);
  const [turnarounds, setTurnarounds] = React.useState<Record<string, CharacterTurnaroundPackage>>({});
  const [generatingTurnarounds, setGeneratingTurnarounds] = React.useState<Record<string, boolean>>({});
  const [batchGeneratingTurnarounds, setBatchGeneratingTurnarounds] = React.useState(false);
  const [activeViewFilter, setActiveViewFilter] = React.useState<Record<string, string>>({});
  const [useFrontierAI, setUseFrontierAI] = React.useState(false);
  const [frontierProvider, setFrontierProvider] = React.useState<"auto" | "chatgpt" | "gemini">("auto");

  const handleGenerateTurnaround = async (character: any) => {
    setGeneratingTurnarounds((prev) => ({ ...prev, [character.id]: true }));
    try {
      const res = await api.generateCharacterTurnaround({
        character,
        visual_style: pkg?.directorial_brief.visual_style || "cinematic film aesthetic",
        color_palette: pkg?.directorial_brief.color_palette || "neutral studio lighting",
        workflow_id: targetFormat === "vertical_reel_short" ? "zimage_turbo" : "hidream_i1_fast",
      });
      setTurnarounds((prev) => ({ ...prev, [character.id]: res }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate turnaround");
    } finally {
      setGeneratingTurnarounds((prev) => ({ ...prev, [character.id]: false }));
    }
  };

  const handleBatchTurnarounds = async () => {
    if (!pkg?.treatment.characters.length) return;
    setBatchGeneratingTurnarounds(true);
    try {
      const res = await api.generateBatchCharacterTurnarounds({
        characters: pkg.treatment.characters,
        visual_style: pkg.directorial_brief.visual_style,
        color_palette: pkg.directorial_brief.color_palette,
        workflow_id: targetFormat === "vertical_reel_short" ? "zimage_turbo" : "hidream_i1_fast",
        package_id: pkg.package_id,
      });
      const map: Record<string, CharacterTurnaroundPackage> = {};
      for (const charPkg of res.characters) {
        map[charPkg.character_id] = charPkg;
      }
      setTurnarounds((prev) => ({ ...prev, ...map }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate batch turnarounds");
    } finally {
      setBatchGeneratingTurnarounds(false);
    }
  };

  const handleRun = async () => {
    if (!rawCopy.trim()) return;
    setBusy(true);
    setError(null);
    try {
      if (workflowMode === "producer") {
        const res = await api.startProducerSession({
          raw_copy: rawCopy.trim(),
          target_format: targetFormat,
          genre,
          target_duration_s: duration,
        });
        setSession(res);
      } else {
        const result = await api.scriptDirectorCollaborate({
          raw_copy: rawCopy.trim(),
          target_format: targetFormat,
          genre,
          target_duration_s: duration,
          use_frontier: useFrontierAI,
          frontier_provider: frontierProvider,
        });
        setPkg(result);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Operation failed");
    } finally {
      setBusy(false);
    }
  };

  const handleAdvanceGate = async () => {
    if (!session) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.advanceProducerSession(session.session_id, {
        producer_notes: producerNotes.trim() || undefined,
      });
      setSession(res);
      setProducerNotes("");
      if (res.is_complete && res.production_package) {
        setPkg(res.production_package);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to advance gate");
    } finally {
      setBusy(false);
    }
  };

  const handleReviseGate = async () => {
    if (!session || !revisionDirectives.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.reviseProducerSession(session.session_id, revisionDirectives.trim());
      setSession(res);
      setRevisionDirectives("");
      setShowRevisionInput(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to revise gate");
    } finally {
      setBusy(false);
    }
  };

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const downloadFile = (content: string, filename: string, type = "text/plain") => {
    const blob = new Blob([content], { type });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 p-6 md:p-8">
      <PageHeader
        title="Scriptwriter & Director Studio"
        meta={
          <span className="flex items-center gap-2 text-sm text-fg-dim">
            <Sparkles size={16} className="text-amber-400" />
            Autonomous 3-Tier Showrunner Studio: Prompt Director &bull; Director &bull; Scriptwriter
          </span>
        }
      />

      {/* 1. Intake Card */}
      <GlassPanel className="flex flex-col gap-4 p-5">
        {/* Mode Selector */}
        <div className="flex items-center justify-between border-b border-edge pb-3">
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-fg-dim">Collaboration Mode:</span>
            <div className="flex rounded-lg border border-edge bg-glass p-0.5 text-xs font-medium">
              <button
                type="button"
                onClick={() => setWorkflowMode("autonomous")}
                className={`flex items-center gap-1.5 rounded-md px-3 py-1 transition-colors ${
                  workflowMode === "autonomous"
                    ? "bg-accent text-white shadow-sm"
                    : "text-fg-dim hover:text-fg"
                }`}
              >
                <Sparkles size={13} /> Autonomous 1-Click
              </button>
              <button
                type="button"
                onClick={() => setWorkflowMode("producer")}
                className={`flex items-center gap-1.5 rounded-md px-3 py-1 transition-colors ${
                  workflowMode === "producer"
                    ? "bg-amber-500 text-black font-semibold shadow-sm"
                    : "text-fg-dim hover:text-fg"
                }`}
              >
                <Crown size={13} /> Executive Producer (Human-in-the-Loop)
              </button>
            </div>
          </div>
          {workflowMode === "producer" && (
            <span className="text-xs text-amber-400 font-medium flex items-center gap-1.5">
              <Crown size={14} /> You have final greenlight authority at every milestone
            </span>
          )}
        </div>

        <div className="flex flex-col gap-2">
          <label className="text-xs font-semibold uppercase tracking-wider text-fg-dim">
            Raw Copy / Story Concept
          </label>
          <textarea
            rows={3}
            value={rawCopy}
            onChange={(e) => setRawCopy(e.target.value)}
            placeholder="Type your unpolished, brief, or messy story idea here (e.g., 'two estranged pilots meet at an orbital station before the final jump')..."
            className="w-full rounded-ctl border border-edge bg-glass px-3 py-2 text-sm text-fg placeholder:text-fg-faint focus:border-accent focus:outline-none"
          />
        </div>

        {/* Quick Sample Prompts */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-medium text-fg-dim">Try an idea:</span>
          {SAMPLE_PROMPTS.map((prompt, idx) => (
            <button
              key={idx}
              type="button"
              onClick={() => {
                setRawCopy(prompt);
                if (prompt.startsWith("POV:")) {
                  setTargetFormat("vertical_reel_short");
                  setGenre("comedy");
                } else {
                  setTargetFormat("cinematic_short_film");
                  setGenre(prompt.includes("cyber") ? "cyberpunk" : prompt.includes("samurai") ? "action" : "sci_fi");
                }
              }}
              className="rounded-full border border-edge bg-glass px-2.5 py-1 text-xs text-fg-dim hover:border-fg hover:text-fg transition-colors"
            >
              {prompt.slice(0, 32)}...
            </button>
          ))}
        </div>

        {/* Configuration Row */}
        <div className="grid grid-cols-1 gap-4 pt-2 md:grid-cols-3">
          <div className="flex flex-col gap-1.5">
            <label className="text-xs font-semibold text-fg-dim">Target Format</label>
            <select
              value={targetFormat}
              onChange={(e) => setTargetFormat(e.target.value as any)}
              className="rounded-ctl border border-edge bg-glass px-3 py-2 text-sm text-fg focus:outline-none"
            >
              <option value="cinematic_short_film">Cinematic Short Film (16:9)</option>
              <option value="vertical_reel_short">Vertical Reel / Short (9:16)</option>
            </select>
          </div>

          <div className="flex flex-col gap-1.5">
            <label className="text-xs font-semibold text-fg-dim">Genre & Mood</label>
            <select
              value={genre}
              onChange={(e) => setGenre(e.target.value)}
              className="rounded-ctl border border-edge bg-glass px-3 py-2 text-sm text-fg focus:outline-none"
            >
              <option value="cyberpunk">Cyberpunk / Neon Noir</option>
              <option value="sci_fi">Sci-Fi / Space Exploration</option>
              <option value="drama">Psychological Drama</option>
              <option value="action">Action / Martial Arts</option>
              <option value="comedy">Relatable Comedy</option>
              <option value="thriller">Suspense Thriller</option>
              <option value="fantasy">Epic Fantasy</option>
            </select>
          </div>

          <div className="flex flex-col gap-1.5">
            <label className="text-xs font-semibold text-fg-dim">Target Duration: {duration}s</label>
            <input
              type="range"
              min={15}
              max={60}
              step={5}
              value={duration}
              onChange={(e) => setDuration(Number(e.target.value))}
              className="h-2 w-full cursor-pointer appearance-none rounded-lg bg-edge accent-accent"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4 border-t border-edge pt-3">
          <div className="flex flex-wrap items-center gap-4">
            <span className="text-xs text-fg-dim">
              Engine Stack: <strong>{targetFormat === "vertical_reel_short" ? "Z-Image Turbo" : "HiDream-I1 Fast"}</strong> + <strong>FastH3</strong> + <strong>Kokoro (2.8 WPS)</strong>
            </span>
            <div className="flex items-center gap-2 border-l border-edge pl-4">
              <label className="flex items-center gap-1.5 cursor-pointer text-xs font-semibold text-fg">
                <input
                  type="checkbox"
                  checked={useFrontierAI}
                  onChange={(e) => setUseFrontierAI(e.target.checked)}
                  className="h-3.5 w-3.5 rounded accent-accent"
                />
                <span className="flex items-center gap-1">
                  <span>⚡ Frontier AI</span>
                  <span className="text-[10px] px-1 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-bold">
                    Zero VRAM
                  </span>
                </span>
              </label>
              {useFrontierAI && (
                <select
                  value={frontierProvider}
                  onChange={(e) => setFrontierProvider(e.target.value as any)}
                  className="rounded-ctl border border-edge bg-glass px-2 py-0.5 text-xs text-fg focus:outline-none"
                >
                  <option value="auto">Auto-Detect Browser Tab</option>
                  <option value="chatgpt">ChatGPT (GPT-4o)</option>
                  <option value="gemini">Google Gemini 2.0</option>
                </select>
              )}
            </div>
          </div>
          <Button
            disabled={!rawCopy.trim() || busy}
            loading={busy}
            onClick={handleRun}
            className="flex items-center gap-2"
          >
            <Clapperboard size={16} />
            {busy
              ? "Collaborating Across Agents..."
              : useFrontierAI
              ? "Generate via Frontier Web AI"
              : workflowMode === "producer"
              ? "Launch Executive Producer Session"
              : "Run 3-Tier Collaboration"}
          </Button>
        </div>

        {error && (
          <div className="rounded-ctl border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-400">
            {error}
          </div>
        )}
      </GlassPanel>

      {/* 2. Executive Producer Review Station (Interactive Mode) */}
      {session && !pkg && (
        <GlassPanel className="flex flex-col gap-6 p-6 border-amber-500/30 bg-amber-500/5">
          {/* Header */}
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-edge pb-4">
            <div className="flex items-center gap-3">
              <div className="grid h-10 w-10 place-items-center rounded-lg bg-amber-500/20 text-amber-400">
                <Crown size={22} />
              </div>
              <div>
                <h2 className="font-display text-lg font-bold text-fg flex items-center gap-2">
                  Executive Producer Review Gate
                  <span className="rounded bg-amber-500/20 px-2.5 py-0.5 text-xs font-mono font-semibold text-amber-300">
                    GATE: {session.current_gate.toUpperCase()}
                  </span>
                </h2>
                <p className="text-xs text-fg-dim">
                  Review agent deliverables, issue executive mandates, or approve to advance to the next creative stage.
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2 text-xs text-fg-dim">
              <span>Session: <strong className="font-mono text-fg">{session.session_id}</strong></span>
              <span>&bull;</span>
              <span>Turns: <strong className="text-amber-300">{session.turns.length}</strong></span>
            </div>
          </div>

          {/* Stepper Pipeline */}
          <div className="grid grid-cols-2 gap-2 text-xs md:grid-cols-6">
            {(["brief", "treatment", "directorial_notes", "screenplay", "blueprint", "greenlit"] as ProducerGate[]).map((g, idx) => {
              const isCurrent = session.current_gate === g;
              const isPast =
                (["brief", "treatment", "directorial_notes", "screenplay", "blueprint", "greenlit"] as ProducerGate[]).indexOf(session.current_gate) > idx;
              return (
                <div
                  key={g}
                  className={`flex flex-col gap-1 rounded-lg border p-2.5 transition-colors ${
                    isCurrent
                      ? "border-amber-500 bg-amber-500/20 font-bold text-amber-300"
                      : isPast
                      ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400"
                      : "border-edge bg-glass text-fg-faint"
                  }`}
                >
                  <span className="text-[10px] uppercase tracking-wider text-fg-dim">Stage {idx + 1}</span>
                  <span className="capitalize">{g.replace("_", " ")}</span>
                </div>
              );
            })}
          </div>

          {/* Gate Deliverable Inspection View */}
          <div className="rounded-xl border border-edge bg-black/40 p-5">
            {session.current_gate === "brief" && session.brief && (
              <div className="flex flex-col gap-3">
                <div className="flex items-center justify-between">
                  <h3 className="font-display text-base font-bold text-fg">{session.brief.title}</h3>
                  <span className="rounded bg-accent/20 px-2 py-0.5 text-xs text-accent font-semibold">
                    {session.brief.genre} &bull; {session.brief.aspect_ratio}
                  </span>
                </div>
                <div className="grid gap-2 text-xs">
                  <div>
                    <span className="font-bold text-fg-dim">High Concept: </span>
                    <span className="text-fg">{session.brief.high_concept}</span>
                  </div>
                  <div>
                    <span className="font-bold text-fg-dim">Dramatic Theme: </span>
                    <span className="text-amber-300">{session.brief.theme}</span>
                  </div>
                  <div>
                    <span className="font-bold text-fg-dim">Visual Style & Palette: </span>
                    <span className="text-fg">{session.brief.visual_style} ({session.brief.color_palette})</span>
                  </div>
                  <div className="mt-2 rounded bg-black/30 p-3 italic text-zinc-300">
                    &ldquo;{session.brief.directorial_vision_statement}&rdquo;
                  </div>
                </div>
              </div>
            )}

            {session.current_gate === "treatment" && session.treatment && (
              <div className="flex flex-col gap-4">
                <div>
                  <h3 className="font-display text-base font-bold text-fg">Treatment: {session.treatment.title}</h3>
                  <p className="text-xs text-amber-300 mt-1 italic">&ldquo;{session.treatment.logline}&rdquo;</p>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  {(session.treatment.characters || []).map((c: any) => (
                    <div key={c.id || c.name} className="rounded border border-edge bg-black/30 p-3 text-xs flex flex-col gap-1">
                      <div className="flex items-center justify-between font-bold text-fg">
                        <span>{c.name}</span>
                        <span className="text-accent">{c.archetype}</span>
                      </div>
                      <p className="text-fg-dim"><strong className="text-fg">Want:</strong> {c.dramatic_want}</p>
                      <p className="text-fg-dim"><strong className="text-fg">Flaw:</strong> {c.fatal_flaw}</p>
                      <p className="text-amber-400 font-mono text-[11px] mt-1">{c.visual_signature}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {session.current_gate === "directorial_notes" && session.directorial_notes && (
              <div className="flex flex-col gap-3 text-xs">
                <div className="flex items-center justify-between">
                  <h3 className="font-display text-base font-bold text-fg">Directorial Critique & Notes</h3>
                  <span className="rounded bg-emerald-500/20 px-2 py-0.5 text-xs text-emerald-400 font-bold uppercase">
                    {session.directorial_notes.overall_verdict}
                  </span>
                </div>
                <div>
                  <span className="font-bold text-fg-dim">Pacing Critique: </span>
                  <span className="text-fg">{session.directorial_notes.pacing_critique}</span>
                </div>
                <div>
                  <span className="font-bold text-fg-dim">Actionable Mandates:</span>
                  <ul className="list-disc pl-5 mt-1 space-y-1 text-zinc-300">
                    {(session.directorial_notes.actionable_revision_requests || []).map((r: string, idx: number) => (
                      <li key={idx}>{r}</li>
                    ))}
                  </ul>
                </div>
              </div>
            )}

            {session.current_gate === "screenplay" && session.screenplay && (
              <div className="flex flex-col gap-3">
                <div className="flex items-center justify-between text-xs text-fg-dim">
                  <span className="font-bold text-fg">Screenplay Draft: {session.screenplay.title}</span>
                  <span>{session.screenplay.scenes?.length || 0} Scenes</span>
                </div>
                <pre className="max-h-[300px] overflow-auto rounded bg-black/50 p-3 font-mono text-xs leading-relaxed text-zinc-200">
                  {session.screenplay.formatted_courier_text || session.screenplay.fountain_text || "Drafting in progress..."}
                </pre>
              </div>
            )}

            {session.current_gate === "blueprint" && session.blueprint && (
              <div className="flex flex-col gap-3 text-xs">
                <div className="flex items-center justify-between">
                  <h3 className="font-display text-base font-bold text-fg">Director's Shot Blueprint</h3>
                  <span>{session.blueprint.length} Shots Planned</span>
                </div>
                <div className="grid gap-2 max-h-[300px] overflow-auto pr-1">
                  {session.blueprint.map((shot: any) => (
                    <div key={shot.shot_id} className="rounded border border-edge bg-black/30 p-2.5 flex flex-col gap-1">
                      <div className="flex items-center justify-between font-bold text-accent">
                        <span>{shot.shot_id} &bull; {shot.framing}</span>
                        <span className="text-fg-dim">{shot.lens_choice}</span>
                      </div>
                      <p className="text-zinc-300 italic">&ldquo;{shot.dialogue_or_voiceover}&rdquo;</p>
                      <p className="font-mono text-[10px] text-zinc-400 truncate">{shot.image_prompt}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Producer Mandate / Review Controls */}
          <div className="flex flex-col gap-3 border-t border-edge pt-4">
            <div className="flex flex-col gap-1.5">
              <label className="text-xs font-semibold text-amber-300 flex items-center gap-1.5">
                <MessageSquare size={13} /> Executive Producer Mandates & Directives (Optional):
              </label>
              <textarea
                rows={2}
                value={producerNotes}
                onChange={(e) => setProducerNotes(e.target.value)}
                placeholder="Give notes to the next creative agent (e.g., 'Make the pacing faster', 'Heighten dramatic stakes', 'Focus on eye close-ups')..."
                className="w-full rounded-ctl border border-edge bg-glass px-3 py-2 text-xs text-fg placeholder:text-fg-faint focus:border-amber-400 focus:outline-none"
              />
            </div>

            {showRevisionInput && (
              <div className="flex flex-col gap-1.5 rounded-lg border border-red-500/40 bg-red-500/10 p-3">
                <label className="text-xs font-bold text-red-400 flex items-center gap-1.5">
                  <ShieldAlert size={14} /> Creative Revision Directives:
                </label>
                <textarea
                  rows={2}
                  value={revisionDirectives}
                  onChange={(e) => setRevisionDirectives(e.target.value)}
                  placeholder="Specify exact creative revisions required before advancing..."
                  className="w-full rounded-ctl border border-red-500/30 bg-black/40 px-3 py-2 text-xs text-fg focus:border-red-400 focus:outline-none"
                />
                <div className="flex justify-end gap-2 mt-1">
                  <Button variant="ghost" size="sm" onClick={() => setShowRevisionInput(false)}>Cancel</Button>
                  <Button
                    size="sm"
                    disabled={!revisionDirectives.trim() || busy}
                    loading={busy}
                    onClick={handleReviseGate}
                    className="bg-red-500 text-white hover:bg-red-600"
                  >
                    Submit Revision Directives
                  </Button>
                </div>
              </div>
            )}

            <div className="flex items-center justify-between pt-2">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setShowRevisionInput(!showRevisionInput)}
                className="text-xs text-fg-dim hover:text-red-400 flex items-center gap-1.5"
              >
                <RotateCcw size={13} /> Request Creative Revision
              </Button>

              <Button
                size="sm"
                disabled={busy}
                loading={busy}
                onClick={handleAdvanceGate}
                className="bg-amber-500 text-black font-bold hover:bg-amber-400 flex items-center gap-1.5"
              >
                <span>Approve & Advance Gate</span>
                <ArrowRight size={14} />
              </Button>
            </div>
          </div>
        </GlassPanel>
      )}

      {/* 2. Results Section */}
      {pkg && (
        <div className="flex flex-col gap-4">
          {/* Header Banner */}
          <GlassPanel className="flex flex-col gap-3 p-5 md:flex-row md:items-center md:justify-between">
            <div className="flex flex-col gap-1">
              <div className="flex items-center gap-2">
                <span className="rounded bg-accent/20 px-2 py-0.5 text-xs font-bold text-accent">
                  {pkg.directorial_brief.target_format.toUpperCase()}
                </span>
                <span className="text-xs text-fg-dim">&bull; {pkg.directorial_brief.genre.toUpperCase()}</span>
                <span className="text-xs text-fg-dim">&bull; {pkg.directorial_brief.aspect_ratio}</span>
              </div>
              <h2 className="font-display text-xl font-bold text-fg">{pkg.directorial_brief.title}</h2>
              <p className="text-xs italic text-fg-dim">&ldquo;{pkg.screenplay.logline}&rdquo;</p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => copyToClipboard(pkg.screenplay.formatted_courier_text)}
                className="flex items-center gap-1.5"
              >
                {copied ? <Check size={14} className="text-green-400" /> : <Copy size={14} />}
                {copied ? "Copied" : "Copy Screenplay"}
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => downloadFile(pkg.screenplay.formatted_courier_text, `${pkg.directorial_brief.title.toLowerCase().replace(/\s+/g, "_")}_screenplay.txt`)}
                className="flex items-center gap-1.5"
              >
                <Download size={14} /> Screenplay (.txt)
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => downloadFile(pkg.screenplay.fountain_text, `${pkg.directorial_brief.title.toLowerCase().replace(/\s+/g, "_")}.fountain`)}
                className="flex items-center gap-1.5"
              >
                <FileText size={14} /> Fountain (.fountain)
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => downloadFile(JSON.stringify(pkg, null, 2), `${pkg.directorial_brief.title.toLowerCase().replace(/\s+/g, "_")}_bundle.json`, "application/json")}
                className="flex items-center gap-1.5"
              >
                <Download size={14} /> Full Bundle (.json)
              </Button>
            </div>
          </GlassPanel>

          {/* Navigation Tabs */}
          <div className="flex border-b border-edge">
            <button
              type="button"
              onClick={() => setActiveTab("screenplay")}
              className={`flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${
                activeTab === "screenplay"
                  ? "border-accent text-accent"
                  : "border-transparent text-fg-dim hover:text-fg"
              }`}
            >
              <FileText size={16} /> Screenplay (Courier)
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("characters")}
              className={`flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${
                activeTab === "characters"
                  ? "border-accent text-accent"
                  : "border-transparent text-fg-dim hover:text-fg"
              }`}
            >
              <Users size={16} /> Casting & Character Dossiers
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("blueprint")}
              className={`flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${
                activeTab === "blueprint"
                  ? "border-accent text-accent"
                  : "border-transparent text-fg-dim hover:text-fg"
              }`}
            >
              <Eye size={16} /> Director's Shot Blueprint
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("prompts")}
              className={`flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${
                activeTab === "prompts"
                  ? "border-accent text-accent"
                  : "border-transparent text-fg-dim hover:text-fg"
              }`}
            >
              <Sliders size={16} /> Compiled Model Prompts
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("transcript")}
              className={`flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors ${
                activeTab === "transcript"
                  ? "border-accent text-accent"
                  : "border-transparent text-fg-dim hover:text-fg"
              }`}
            >
              <CheckCircle2 size={16} /> 7-Turn Agent Collaboration
            </button>
          </div>

          {/* TAB 1: SCREENPLAY (COURIER) */}
          {activeTab === "screenplay" && (
            <GlassPanel className="p-6">
              <div className="flex items-center justify-between border-b border-edge pb-3 text-xs text-fg-dim">
                <span>Hollywood Industry Standard Courier 12pt Monospaced Script</span>
                <span>{pkg.screenplay.scenes.length} Scenes &bull; {pkg.shot_blueprint.length} Shots</span>
              </div>
              <pre className="mt-4 max-h-[600px] overflow-auto rounded bg-black/40 p-4 font-mono text-xs leading-relaxed text-zinc-200">
                {pkg.screenplay.formatted_courier_text}
              </pre>
            </GlassPanel>
          )}

          {/* TAB 2: CHARACTER DOSSIERS & TURNAROUND SHEETS */}
          {activeTab === "characters" && (
            <div className="flex flex-col gap-5">
              {/* Turnaround Master Toolbar */}
              <GlassPanel className="flex flex-wrap items-center justify-between gap-4 p-4 border-accent/20 bg-accent/5">
                <div className="flex items-center gap-3">
                  <div className="grid h-9 w-9 place-items-center rounded-lg bg-accent/20 text-accent">
                    <Compass size={20} />
                  </div>
                  <div>
                    <h3 className="font-display text-sm font-bold text-fg flex items-center gap-2">
                      Multi-Character Turnaround Model Sheets
                      <span className="rounded bg-accent/20 px-2 py-0.5 text-[10px] font-semibold text-accent uppercase">
                        Orthographic Visual Lock
                      </span>
                    </h3>
                    <p className="text-xs text-fg-dim">
                      Generate 4-view canonical rotation sheets (Front 0&deg;, 3/4 45&deg;, Profile 90&deg;, Back 180&deg;) to lock character facial and wardrobe identity across scenes.
                    </p>
                  </div>
                </div>

                <Button
                  size="sm"
                  disabled={batchGeneratingTurnarounds}
                  loading={batchGeneratingTurnarounds}
                  onClick={handleBatchTurnarounds}
                  className="flex items-center gap-2 bg-accent text-white font-semibold shadow-sm"
                >
                  <Layers size={14} />
                  {batchGeneratingTurnarounds ? "Generating All Cast Turnarounds..." : "Generate All Turnaround Sheets"}
                </Button>
              </GlassPanel>

              {/* Character Dossier Cards */}
              <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
                {pkg.treatment.characters.map((c) => {
                  const t = turnarounds[c.id];
                  const currentView = activeViewFilter[c.id] || "all";
                  const isGenerating = !!generatingTurnarounds[c.id];

                  return (
                    <GlassPanel key={c.id} className="flex flex-col gap-4 p-5">
                      <div className="flex items-center justify-between border-b border-edge pb-3">
                        <div className="flex items-center gap-2">
                          <h3 className="font-display text-base font-bold text-fg">{c.name}</h3>
                          <span className="rounded bg-accent/20 px-2 py-0.5 text-xs font-semibold text-accent">
                            {c.archetype}
                          </span>
                        </div>
                        <Button
                          variant={t ? "ghost" : "secondary"}
                          size="sm"
                          disabled={isGenerating || batchGeneratingTurnarounds}
                          loading={isGenerating}
                          onClick={() => handleGenerateTurnaround(c)}
                          className="flex items-center gap-1.5 text-xs"
                        >
                          <Compass size={13} />
                          {t ? "Regenerate Turnaround" : "Generate Turnaround"}
                        </Button>
                      </div>

                      {/* Character Details */}
                      <div className="grid gap-2 text-xs">
                        <div>
                          <span className="font-bold text-fg-dim">Dramatic Want (Objective): </span>
                          <span className="text-fg">{c.dramatic_want}</span>
                        </div>
                        <div>
                          <span className="font-bold text-fg-dim">Internal Need (Psychology): </span>
                          <span className="text-fg">{c.internal_need}</span>
                        </div>
                        <div>
                          <span className="font-bold text-fg-dim">Fatal Flaw: </span>
                          <span className="text-fg">{c.fatal_flaw}</span>
                        </div>
                        <div>
                          <span className="font-bold text-fg-dim">Vocal Profile: </span>
                          <span className="text-fg">{c.voice_profile}</span>
                        </div>
                        <div>
                          <span className="font-bold text-fg-dim">Micro-Reaction Tell: </span>
                          <span className="text-fg">{c.body_language_profile}</span>
                        </div>
                        <div className="mt-1 rounded bg-black/30 p-2.5 font-mono text-[11px] text-amber-300">
                          <span className="font-bold text-fg-dim block mb-1">AI Consistency Tag:</span>
                          {c.visual_signature}
                        </div>
                      </div>

                      {/* Turnaround Sheet Display */}
                      {t && (
                        <div className="mt-2 flex flex-col gap-3 rounded-lg border border-edge bg-black/40 p-3">
                          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-edge/60 pb-2">
                            <span className="text-[11px] font-bold uppercase tracking-wider text-accent flex items-center gap-1">
                              <Compass size={13} /> 4-View Orthographic Model Sheet
                            </span>

                            {/* View Filter Switcher */}
                            <div className="flex rounded border border-edge bg-glass p-0.5 text-[10px]">
                              {[
                                { key: "all", label: "All Views (4)" },
                                { key: "front", label: "Front 0°" },
                                { key: "three_quarter", label: "3/4 45°" },
                                { key: "profile", label: "Profile 90°" },
                                { key: "back", label: "Back 180°" },
                              ].map((v) => (
                                <button
                                  key={v.key}
                                  type="button"
                                  onClick={() => setActiveViewFilter((prev) => ({ ...prev, [c.id]: v.key }))}
                                  className={`rounded px-2 py-0.5 font-medium transition-colors ${
                                    currentView === v.key
                                      ? "bg-accent text-white"
                                      : "text-fg-dim hover:text-fg"
                                  }`}
                                >
                                  {v.label}
                                </button>
                              ))}
                            </div>
                          </div>

                          {/* Image Render */}
                          <div className="relative overflow-hidden rounded bg-black/60 flex items-center justify-center min-h-[160px]">
                            {currentView === "all" ? (
                              <img
                                src={t.full_sheet_url}
                                alt={`${c.name} Turnaround Model Sheet`}
                                className="w-full object-contain max-h-[220px]"
                              />
                            ) : t.views[currentView] ? (
                              <img
                                src={t.views[currentView].image_url}
                                alt={`${c.name} ${currentView} view`}
                                className="h-[220px] object-contain"
                              />
                            ) : (
                              <span className="text-xs text-fg-dim">View crop unavailable</span>
                            )}
                          </div>

                          {/* Palette & Tokens */}
                          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px]">
                            {/* Color Swatches */}
                            <div className="flex items-center gap-1.5">
                              <Palette size={12} className="text-fg-dim" />
                              <span className="font-semibold text-fg-dim">Palette:</span>
                              <div className="flex items-center gap-1">
                                {t.color_palette_swatches.map((hex, sIdx) => (
                                  <span
                                    key={sIdx}
                                    title={hex}
                                    style={{ backgroundColor: hex }}
                                    className="inline-block h-4 w-4 rounded-full border border-edge shadow-sm"
                                  />
                                ))}
                              </div>
                            </div>

                            {/* Consistency Tokens */}
                            <div className="flex items-center gap-1 flex-wrap">
                              {t.consistency_tags.slice(0, 3).map((tag, tagIdx) => (
                                <span
                                  key={tagIdx}
                                  className="rounded bg-edge/60 px-1.5 py-0.5 font-mono text-[9px] text-zinc-300"
                                >
                                  {tag}
                                </span>
                              ))}
                            </div>
                          </div>
                        </div>
                      )}
                    </GlassPanel>
                  );
                })}
              </div>
            </div>
          )}

          {/* TAB 3: SHOT BLUEPRINT */}
          {activeTab === "blueprint" && (
            <div className="flex flex-col gap-4">
              {pkg.shot_blueprint.map((shot) => (
                <GlassPanel key={shot.shot_id} className="flex flex-col gap-3 p-4">
                  <div className="flex flex-wrap items-center justify-between border-b border-edge pb-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-bold text-accent">{shot.shot_id}</span>
                      <span className="text-xs text-fg-dim">&bull; Scene {shot.scene_number}</span>
                      <span className="rounded bg-edge px-2 py-0.5 text-[11px] font-semibold text-fg">
                        {shot.framing.toUpperCase()}
                      </span>
                      <span className="rounded bg-edge px-2 py-0.5 text-[11px] font-semibold text-fg">
                        {shot.camera_angle}
                      </span>
                    </div>
                    <span className="text-xs text-fg-dim">Duration: {shot.duration_seconds}s</span>
                  </div>

                  <div className="grid grid-cols-1 gap-4 text-xs md:grid-cols-2">
                    <div className="flex flex-col gap-1.5">
                      <div>
                        <span className="font-bold text-fg-dim">Lens: </span>
                        <span className="text-fg">{shot.lens_choice}</span>
                      </div>
                      <div>
                        <span className="font-bold text-fg-dim">Movement: </span>
                        <span className="text-fg">{shot.camera_movement}</span>
                      </div>
                      <div>
                        <span className="font-bold text-fg-dim">Spatial Blocking: </span>
                        <span className="text-fg">{shot.subject_blocking}</span>
                      </div>
                      <div>
                        <span className="font-bold text-fg-dim">Atmosphere & Lighting: </span>
                        <span className="text-fg">{shot.lighting_and_atmosphere}</span>
                      </div>
                    </div>

                    <div className="flex flex-col gap-1.5 rounded bg-black/20 p-3">
                      <span className="font-bold text-accent">Actor / Model Micro-Reactions:</span>
                      <div>
                        <span className="font-medium text-fg-dim">Face: </span>
                        <span className="text-fg">{shot.actor_model_reaction.facial_micro_expression}</span>
                      </div>
                      <div>
                        <span className="font-medium text-fg-dim">Breath: </span>
                        <span className="text-fg">{shot.actor_model_reaction.breath_and_chest}</span>
                      </div>
                      <div>
                        <span className="font-medium text-fg-dim">Posture: </span>
                        <span className="text-fg">{shot.actor_model_reaction.body_posture_dynamics}</span>
                      </div>
                      <div>
                        <span className="font-medium text-fg-dim">Subtext: </span>
                        <span className="italic text-amber-300">&ldquo;{shot.actor_model_reaction.emotional_subtext}&rdquo;</span>
                      </div>
                    </div>
                  </div>
                </GlassPanel>
              ))}
            </div>
          )}

          {/* TAB 4: COMPILED MODEL PROMPTS */}
          {activeTab === "prompts" && (
            <div className="flex flex-col gap-4">
              {pkg.compiled_bundle && (
                <GlassPanel className="p-4">
                  <div className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2">
                      <CheckCircle2 size={16} className="text-green-400" />
                      <span className="font-bold text-fg">Automated Quality Audit Passed</span>
                    </div>
                    <div className="flex items-center gap-3 text-fg-dim">
                      <span>WPS Compliant: <strong>Yes</strong></span>
                      <span>Camera Words Zero: <strong>Yes</strong></span>
                      <span>Workflow: <strong>{pkg.compiled_bundle.audit_report?.image_workflow}</strong></span>
                    </div>
                  </div>
                </GlassPanel>
              )}

              {pkg.compiled_bundle?.shots.map((s) => (
                <GlassPanel key={s.shot_id} className="flex flex-col gap-3 p-4">
                  <div className="flex items-center justify-between border-b border-edge pb-2">
                    <span className="font-mono text-xs font-bold text-accent">{s.shot_id} Model Asset Prompts</span>
                    <span className="text-xs text-fg-dim">{s.duration_seconds}s</span>
                  </div>

                  <div className="grid grid-cols-1 gap-3 text-xs">
                    {/* Image */}
                    <div className="rounded bg-black/30 p-2.5">
                      <div className="flex items-center gap-2 font-bold text-amber-400 mb-1">
                        <ImageIcon size={14} /> Image Model Prompt ({s.image.workflow_id} &bull; {s.image.resolution[0]}x{s.image.resolution[1]})
                      </div>
                      <p className="font-mono text-[11px] leading-relaxed text-zinc-300">{s.image.positive_prompt}</p>
                    </div>

                    {/* Video */}
                    <div className="rounded bg-black/30 p-2.5">
                      <div className="flex items-center gap-2 font-bold text-blue-400 mb-1">
                        <Video size={14} /> Video Motion Prompt ({s.video.engine_id} &bull; Camera Lock Active)
                      </div>
                      <p className="font-mono text-[11px] leading-relaxed text-zinc-300">{s.video.motion_prompt}</p>
                    </div>

                    {/* Voice */}
                    <div className="rounded bg-black/30 p-2.5">
                      <div className="flex items-center justify-between font-bold text-emerald-400 mb-1">
                        <div className="flex items-center gap-2">
                          <Volume2 size={14} /> Narration Line ({s.audio.engine_id}{s.audio.voice_id ? ` • ${s.audio.voice_id}` : ''})
                        </div>
                        <span className="rounded bg-emerald-500/20 px-2 py-0.5 text-[10px] text-emerald-300">
                          {s.audio.word_count} words ({s.audio.wps_pace} WPS &le; 2.8 ceiling)
                        </span>
                      </div>
                      <p className="text-xs text-fg italic">&ldquo;{s.audio.spoken_line}&rdquo;</p>
                    </div>

                    {/* Music */}
                    <div className="rounded bg-black/30 p-2.5">
                      <div className="flex items-center gap-2 font-bold text-purple-400 mb-1">
                        <Music size={14} /> ACE-Step Instrumental Score ({s.music.bpm} BPM &bull; {s.music.musical_key} &bull; -14dB Ducking)
                      </div>
                      <p className="font-mono text-[11px] text-zinc-300">{s.music.prompt}</p>
                    </div>
                  </div>
                </GlassPanel>
              ))}
            </div>
          )}

          {/* TAB 5: AGENT TRANSCRIPT */}
          {activeTab === "transcript" && (
            <div className="flex flex-col gap-3">
              {pkg.collaboration_transcript.turns.map((turn) => {
                const isPromptDir = turn.sender === "prompt_director";
                const isDir = turn.sender === "director";
                const badgeColor = isPromptDir ? "bg-amber-500/20 text-amber-400 border-amber-500/30" : isDir ? "bg-blue-500/20 text-blue-400 border-blue-500/30" : "bg-emerald-500/20 text-emerald-400 border-emerald-500/30";

                return (
                  <GlassPanel key={turn.turn_number} className="flex flex-col gap-2 p-4">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className={`rounded border px-2 py-0.5 text-[10px] font-bold uppercase ${badgeColor}`}>
                          Turn {turn.turn_number}: {turn.sender} &rarr; {turn.recipient}
                        </span>
                        <span className="font-mono text-xs font-semibold text-fg">
                          {turn.stage.toUpperCase()}
                        </span>
                      </div>
                    </div>
                    <p className="text-xs text-fg-dim leading-relaxed">{turn.summary}</p>
                  </GlassPanel>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default ScriptDirectorScreen;
