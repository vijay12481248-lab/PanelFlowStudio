import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@panelflow/api-client";
import { Button, Chip, EmptyState, ErrorState, Field, GlassPanel, Input, Select, Skeleton } from "@panelflow/ui-v2";
import { statusTone, when } from "./teamFormat";

const errText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong.");

const DialogueBoard: React.FC<{ id: string }> = ({ id }) => {
  const q = useQuery({ queryKey: ["team", "autonomous", "dialogue", id], queryFn: () => api.teamViralDialogue(id), refetchInterval: 3500 });
  if (q.isError) return <ErrorState title="Couldn't load crew dialogue" description={errText(q.error)} onRetry={() => void q.refetch()} />;
  const d = q.data;
  if (!d) return <Skeleton className="h-40" />;
  const tc = d.trending_concept;
  const preEval = d.concept_summary;
  const revEval = d.review_summary?.viral_evaluation;

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-display text-base font-semibold text-fg">{d.prompt ?? d.spec_slug ?? d.work_order_id}</h3>
        <Chip tone={statusTone(d.status)}>{d.status.replace("_", " ")}</Chip>
        <Chip tone={d.prefer_frontier ? "ok" : "neutral"}>{d.prefer_frontier ? "Frontier-first -> GPU fallback" : "Local GPU only"}</Chip>
      </div>
      {d.error && <p className="text-sm text-bad">{d.error}</p>}

      {tc && (
        <GlassPanel blur={false} className="grid gap-1 p-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-fg">Trending Concept & Hook</span>
            {tc.brain_used && <Chip tone="ok">{String(tc.brain_used)}</Chip>}
            {tc.fallback_from && <Chip tone="warn">fallback from {String(tc.fallback_from)}</Chip>}
          </div>
          <p className="text-sm text-fg">{String(tc.refined_topic ?? "")}</p>
          <p className="text-xs text-fg-dim">Hook: <strong>{String(tc.chosen_hook ?? "")}</strong> · Format: {String(tc.presentation_format ?? "")}</p>
          {Array.isArray(tc.enjoyable_factors) && tc.enjoyable_factors.length > 0 && (
            <p className="text-xs text-fg-faint">Enjoyable factors: {tc.enjoyable_factors.join(" · ")}</p>
          )}
        </GlassPanel>
      )}

      {(preEval || revEval) && (
        <GlassPanel blur={false} className="grid gap-1 p-3">
          <span className="text-sm font-semibold text-fg">Viral & Watchability Evaluation</span>
          {preEval && preEval.viral_pre_score != null && (
            <p className="text-xs text-fg-dim">
              Pre-production score: <strong>{String(preEval.viral_pre_score)}/10</strong> · Fun & watchable: {String(preEval.is_fun_and_watchable)}
              {preEval.brain_used ? ` · ${String(preEval.brain_used)}` : ""}
            </p>
          )}
          {revEval && revEval.overall_score != null && (
            <p className="text-xs text-fg-dim">
              Final video audit: <strong>{String(revEval.overall_score)}/10</strong> (Hook {String(revEval.hook_score)}, Fun {String(revEval.enjoyable_score)}, Watch {String(revEval.watchability_score)}) · {String(revEval.verdict)}
            </p>
          )}
        </GlassPanel>
      )}

      <div>
        <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-fg-faint">Production Stages</h4>
        <ol className="grid gap-1">
          {d.stages.map((s) => (
            <li key={s.key} className="flex flex-wrap items-center gap-2 text-sm">
              <Chip tone={statusTone(s.status)}>{s.status}</Chip>
              <span className="text-fg">{s.key.replace("_", " ")}</span>
              <span className="text-xs text-fg-faint">{s.role.replace("_", " ")}{s.attempts > 1 ? ` · ${s.attempts} tries` : ""}</span>
              {s.error && <span className="text-xs text-bad">{s.error}</span>}
            </li>
          ))}
        </ol>
      </div>

      <div>
        <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-fg-faint">Agent-to-Agent Communication ({d.messages.length})</h4>
        {d.messages.length === 0 ? (
          <p className="text-xs text-fg-faint">No messages recorded yet.</p>
        ) : (
          <ul className="grid max-h-72 gap-2 overflow-y-auto pr-1">
            {d.messages.map((m) => (
              <li key={m.id} className="rounded-ctl border border-edge p-2 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <Chip>{m.kind}</Chip>
                  <span className="font-medium text-fg">{m.sender} → {m.recipient}</span>
                  {m.stage_key && <span className="text-fg-faint">[{m.stage_key}]</span>}
                  <span className="ml-auto text-fg-faint">{when(m.ts)}</span>
                </div>
                <p className="mt-1 text-fg-dim">{m.subject}</p>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
};

export const AutonomousTab: React.FC = () => {
  const client = useQueryClient();
  const status = useQuery({ queryKey: ["team", "autonomous", "status"], queryFn: () => api.teamFrontierStatus(), refetchInterval: 8000 });
  const briefs = useQuery({ queryKey: ["team", "briefs"], queryFn: () => api.teamBriefs(), refetchInterval: 5000 });
  const channels = useQuery({ queryKey: ["team", "channels"], queryFn: () => api.teamChannels() });

  const [prompt, setPrompt] = React.useState("");
  const [channelId, setChannelId] = React.useState("auto");
  const [formatMode, setFormatMode] = React.useState<"reel" | "full" | "both">("both");
  const [visualStyle, setVisualStyle] = React.useState("auto");
  const [preferFrontier, setPreferFrontier] = React.useState(true);
  const [useFrontierMedia, setUseFrontierMedia] = React.useState(true);
  const [avoidLocalGpu, setAvoidLocalGpu] = React.useState(true);
  const [selectedId, setSelectedId] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);

  const launch = useMutation({
    mutationFn: () => api.teamProduceViral({
      prompt: prompt.trim(),
      channel_id: channelId,
      format_mode: formatMode,
      visual_style: visualStyle,
      prefer_frontier: preferFrontier,
      use_frontier_media: useFrontierMedia,
      avoid_local_gpu: avoidLocalGpu,
    }),
    onSuccess: (r) => {
      setPrompt("");
      setError(null);
      setSelectedId(r.id);
      void client.invalidateQueries({ queryKey: ["team"] });
    },
    onError: (e) => setError(errText(e)),
  });

  const viralBriefs = (briefs.data ?? []).filter((b) => b.template.startsWith("viral_"));

  return (
    <div className="grid gap-4 md:grid-cols-[minmax(0,22rem)_1fr]">
      <div className="grid content-start gap-3">
        <GlassPanel blur={false} className="grid gap-3 p-3">
          <h3 className="font-display text-sm font-semibold text-fg">Autonomous Viral Crew</h3>
          {status.data && (
            <div className="flex flex-wrap gap-1.5 text-xs">
              <Chip tone={status.data.frontier.ready ? "ok" : "warn"}>
                Frontier: {status.data.frontier.ready ? (status.data.frontier.open_web_portals.join(", ") || "configured") : "offline (will fallback)"}
              </Chip>
              <Chip tone={status.data.local_gpu.ready ? "ok" : "bad"}>
                Local GPU: {status.data.local_gpu.model}
              </Chip>
            </div>
          )}
          <Field label="Abstract Topic or Sentence" hint="Give any topic; the crew researches trending angles, critiques hooks & fun factor, produces and reviews the video.">
            <Input value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="Make a viral video on why AI coding agents surprise devs..." />
          </Field>
          <div className="grid grid-cols-3 gap-2">
            <Field label="Format">
              <Select value={formatMode} onChange={(e) => setFormatMode(e.target.value as "reel" | "full" | "both")}>
                <option value="both">Reel + Full</option>
                <option value="reel">Reel (9:16)</option>
                <option value="full">Full (16:9)</option>
              </Select>
            </Field>
            <Field label="Channel">
              <Select value={channelId} onChange={(e) => setChannelId(e.target.value)}>
                <option value="auto">Auto (default)</option>
                {(channels.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </Select>
            </Field>
            <Field label="Style">
              <Select value={visualStyle} onChange={(e) => setVisualStyle(e.target.value)}>
                <option value="auto">Auto</option>
                <option value="stickman">Stickman</option>
                <option value="cinematic">Cinematic</option>
                <option value="anime">2D Anime</option>
                <option value="comic">Graphic Novel</option>
              </Select>
            </Field>
          </div>
          <label className="flex items-center gap-2 text-xs text-fg-dim">
            <input type="checkbox" checked={preferFrontier} onChange={(e) => setPreferFrontier(e.target.checked)} />
            Priority 1: Frontier AI (auto-fallback to Local GPU on failure)
          </label>
          <label className="flex items-center gap-2 text-xs text-fg-dim">
            <input type="checkbox" checked={useFrontierMedia} onChange={(e) => setUseFrontierMedia(e.target.checked)} />
            Use Chrome Browser Bridge for Frontier images/video
          </label>
          <label className="flex items-center gap-2 text-xs text-fg-dim">
            <input type="checkbox" checked={avoidLocalGpu} onChange={(e) => setAvoidLocalGpu(e.target.checked)} />
            Avoid heavy local GPU rendering (use CPU Kokoro + FFmpeg motion)
          </label>
          <Button variant="primary" disabled={launch.isPending || prompt.trim().length < 3} onClick={() => launch.mutate()}>
            Launch Autonomous Crew
          </Button>
          {error && <p role="alert" className="text-sm text-bad">{error}</p>}
        </GlassPanel>

        {!briefs.data ? <Skeleton className="h-16" /> : viralBriefs.length === 0 ? (
          <EmptyState title="No autonomous viral runs yet" description="Describe any topic above to start the crew." />
        ) : (
          <ul className="grid gap-2">
            {viralBriefs.map((b) => (
              <li key={b.id}>
                <button type="button" onClick={() => setSelectedId(b.id)} aria-current={selectedId === b.id} className="w-full rounded-ctl border border-edge bg-glass p-2 text-left hover:bg-glass-hi">
                  <span className="flex flex-wrap items-center gap-2"><Chip tone={statusTone(b.status)}>{b.status.replace("_", " ")}</Chip><span className="text-xs text-fg-faint">{b.progress} · {when(b.created_at)}</span></span>
                  <span className="mt-1 block text-sm text-fg">{b.topic ?? b.template}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <GlassPanel blur={false} className="min-h-48 p-4">
        {selectedId === null ? (
          <p className="text-sm text-fg-dim">Launch a viral topic or pick a run on the left to watch agents collaborate in real time.</p>
        ) : (
          <DialogueBoard key={selectedId} id={selectedId} />
        )}
      </GlassPanel>
    </div>
  );
};
