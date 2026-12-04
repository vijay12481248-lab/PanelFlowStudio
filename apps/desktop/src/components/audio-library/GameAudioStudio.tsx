import React, { useState, useRef } from "react";
import { api } from "@panelflow/api-client";

const SFX_KINDS = [
  { id: "footstep", label: "Footsteps" },
  { id: "jump", label: "Jump" },
  { id: "land", label: "Landing" },
  { id: "slash", label: "Blade Slash" },
  { id: "parry", label: "Parry Clang" },
  { id: "blade_clash", label: "Sword Clash" },
  { id: "heavy_impact", label: "Heavy Impact" },
  { id: "explosion", label: "Explosion" },
  { id: "whoosh", label: "Dash / Whoosh" },
  { id: "magic_chime", label: "Magic / Relic Chime" },
  { id: "portal", label: "Portal Shimmer" },
  { id: "ui_click", label: "UI Click" },
  { id: "ui_hover", label: "UI Hover" },
  { id: "wind", label: "Ambience: Cliff Wind" },
  { id: "cavern_water", label: "Ambience: Cavern Water" },
  { id: "forge_ambience", label: "Ambience: Obsidian Forge" },
  { id: "astral_wind", label: "Ambience: Astral Wind" },
];

const SURFACES = ["stone", "wood", "grass", "water", "metal", "crystal"];

export const GameAudioStudio: React.FC = () => {
  const [gameName, setGameName] = useState("Helios Drift");
  const [world, setWorld] = useState("Windmill Cliffs");
  const [stage, setStage] = useState("b1_l1_windgate");
  const [category, setCategory] = useState("player");
  const [eventId, setEventId] = useState("step_stone");
  const [kind, setKind] = useState("footstep");
  const [surface, setSurface] = useState("stone");
  const [durationSec, setDurationSec] = useState(0.24);
  const [intensity, setIntensity] = useState(0.75);
  const [variations, setVariations] = useState(4);
  const [outDir, setOutDir] = useState("E:\\GameDevelopment\\HeliosDrift\\game\\assets\\audio\\sfx");

  const [candidates, setCandidates] = useState<any[]>([]);
  const [auditReport, setAuditReport] = useState<any | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const previewCandidate = (cid: string) => {
    const anyApi = api as unknown as { resourceUrl?: (u: string) => string };
    const uri = `/api/audio/library/effects/candidates/${cid}/file`;
    const url = typeof anyApi.resourceUrl === "function" ? anyApi.resourceUrl(uri) : `http://127.0.0.1:8765${uri}`;
    if (!audioRef.current) audioRef.current = new Audio();
    audioRef.current.src = url;
    audioRef.current.play().catch(() => {});
  };

  const handlePreviewVariations = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.findAudioEffects({
        description: `${world} ${stage} ${eventId} on ${surface}`,
        kind,
        limit: variations,
        surface,
        duration_sec: durationSec,
        intensity,
      });
      setCandidates(res.candidates || []);
    } catch (e: any) {
      setError(e?.message || "Failed to synthesize effect variations");
    } finally {
      setBusy(false);
    }
  };

  const handleExportToGame = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.generateGameSfx({
        game_name: gameName,
        out_dir: outDir,
        items: [
          {
            event_id: eventId,
            category,
            kind,
            surface,
            world,
            stage,
            duration_sec: durationSec,
            intensity,
            variations,
          },
        ],
      });
      setAuditReport({
        total: res.count,
        passed: (res.assets || []).filter((a: any) => a.qa?.passed).length,
        failed: (res.assets || []).filter((a: any) => !a.qa?.passed).length,
        reports: (res.assets || []).map((a: any) => ({ file: a.path, ...a.qa })),
      });
    } catch (e: any) {
      setError(e?.message || "Game audio export failed");
    } finally {
      setBusy(false);
    }
  };

  const handleAuditFolder = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.auditGameAudio(outDir);
      setAuditReport(res);
    } catch (e: any) {
      setError(e?.message || "Audio QA scan failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex-1 flex min-h-0 bg-ink text-fg divide-x divide-edge overflow-hidden">
      <div className="w-96 p-5 overflow-y-auto space-y-3 text-xs">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-info">
          Game Audio Production Mode
        </div>
        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <label className="text-[10px] text-fg-dim block mb-1">Game</label>
            <input value={gameName} onChange={(e) => setGameName(e.target.value)} className="w-full bg-navy border border-edge rounded px-2 py-1" />
          </div>
          <div>
            <label className="text-[10px] text-fg-dim block mb-1">World / Biome</label>
            <input value={world} onChange={(e) => setWorld(e.target.value)} className="w-full bg-navy border border-edge rounded px-2 py-1" />
          </div>
          <div>
            <label className="text-[10px] text-fg-dim block mb-1">Stage</label>
            <input value={stage} onChange={(e) => setStage(e.target.value)} className="w-full bg-navy border border-edge rounded px-2 py-1" />
          </div>
          <div>
            <label className="text-[10px] text-fg-dim block mb-1">Category Folder</label>
            <input value={category} onChange={(e) => setCategory(e.target.value)} className="w-full bg-navy border border-edge rounded px-2 py-1" />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2.5">
          <div>
            <label className="text-[10px] text-fg-dim block mb-1">Sound Type</label>
            <select value={kind} onChange={(e) => setKind(e.target.value)} className="w-full bg-navy border border-edge rounded px-2 py-1">
              {SFX_KINDS.map((k) => (
                <option key={k.id} value={k.id}>{k.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="text-[10px] text-fg-dim block mb-1">Surface / Material</label>
            <select value={surface} onChange={(e) => setSurface(e.target.value)} className="w-full bg-navy border border-edge rounded px-2 py-1">
              {SURFACES.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-3 gap-2">
          <div>
            <label className="text-[10px] text-fg-dim block mb-1">Event ID</label>
            <input value={eventId} onChange={(e) => setEventId(e.target.value)} className="w-full bg-navy border border-edge rounded px-2 py-1 font-mono" />
          </div>
          <div>
            <label className="text-[10px] text-fg-dim block mb-1">Duration (s)</label>
            <input type="number" step={0.05} min={0.05} max={30} value={durationSec} onChange={(e) => setDurationSec(Number(e.target.value))} className="w-full bg-navy border border-edge rounded px-2 py-1" />
          </div>
          <div>
            <label className="text-[10px] text-fg-dim block mb-1">Variations</label>
            <input type="number" min={1} max={8} value={variations} onChange={(e) => setVariations(Number(e.target.value))} className="w-full bg-navy border border-edge rounded px-2 py-1" />
          </div>
        </div>

        <div>
          <label className="text-[10px] text-fg-dim block mb-1">Intensity ({Math.round(intensity * 100)}%)</label>
          <input type="range" min={0.2} max={1.0} step={0.05} value={intensity} onChange={(e) => setIntensity(Number(e.target.value))} className="w-full" />
        </div>

        <div>
          <label className="text-[10px] text-fg-dim block mb-1">Target Game Audio Directory</label>
          <input value={outDir} onChange={(e) => setOutDir(e.target.value)} className="w-full bg-navy border border-edge rounded px-2 py-1 font-mono text-[11px]" />
        </div>

        <div className="flex flex-col gap-2 pt-2">
          <button type="button" disabled={busy} onClick={handlePreviewVariations} className="w-full py-2 rounded bg-accent text-white font-semibold">
            Preview Variations ({variations})
          </button>
          <button type="button" disabled={busy} onClick={handleExportToGame} className="w-full py-2 rounded bg-ok text-white font-semibold">
            Generate & Export to Game Folder
          </button>
          <button type="button" disabled={busy} onClick={handleAuditFolder} className="w-full py-2 rounded bg-flat border border-edge text-fg font-semibold">
            Run Acoustic QA Audit on Folder
          </button>
        </div>
        {error && <div className="p-2 rounded bg-bad/30 border border-bad text-bad">{error}</div>}
      </div>

      {/* Right Pane: Candidate Preview + QA Report */}
      <div className="flex-1 p-5 overflow-y-auto space-y-4 text-xs">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-fg-dim mb-2">
            Generated Variations ({candidates.length})
          </h3>
          {candidates.length === 0 ? (
            <div className="p-4 rounded border border-dashed border-edge text-fg-faint">
              Click "Preview Variations" to synthesize deterministic zero-click takes and inspect their acoustic QA.
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2.5">
              {candidates.map((c) => (
                <div key={c.id} className="p-3 rounded-lg bg-navy border border-edge flex items-center justify-between gap-2">
                  <div>
                    <div className="font-semibold text-fg">{c.label}</div>
                    <div className="text-[10px] text-fg-dim font-mono">
                      {c.duration_s ?? "?"}s · Peak {c.qa?.peak_dbfs ?? "?"} dBFS · Jump {c.qa?.loop_seam_jump ?? "?"}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => previewCandidate(c.id)}
                    className="px-2.5 py-1 rounded bg-flat hover:bg-glass-hi font-semibold"
                  >
                    Play
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {auditReport && (
          <div>
            <div className="flex items-center justify-between mb-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-fg-dim">
                Acoustic QA Report ({auditReport.passed}/{auditReport.total} Passed)
              </h3>
            </div>
            <div className="space-y-1.5 max-h-96 overflow-y-auto">
              {(auditReport.reports || []).map((r: any, i: number) => (
                <div key={i} className="p-2.5 rounded bg-navy border border-edge flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="font-mono text-[11px] truncate text-fg">{r.file}</div>
                    <div className="text-[10px] text-fg-dim">
                      {r.duration_s}s · {r.sample_rate}Hz · Peak {r.peak_dbfs}dB · RMS {r.rms_dbfs}dB · TailSil {r.trailing_silence_ms}ms · SeamJump {r.loop_seam_jump}
                    </div>
                    {r.warnings?.length > 0 && (
                      <div className="text-[10px] text-warn mt-0.5">{r.warnings.join(" | ")}</div>
                    )}
                  </div>
                  <span className={`px-2 py-0.5 rounded font-mono text-[10px] ${r.passed ? "bg-ok/20 text-ok" : "bg-bad/20 text-bad"}`}>
                    {r.passed ? "PASS" : "WARN"}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
