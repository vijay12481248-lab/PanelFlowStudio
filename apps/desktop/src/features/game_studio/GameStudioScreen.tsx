import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@panelflow/api-client";
import type { GamePromptTemplate, GameStudioProject } from "@panelflow/api-client";
import {
  Button,
  Chip,
  EmptyState,
  ErrorState,
  Field,
  GlassPanel,
  Input,
  PageHeader,
  Select,
  Skeleton,
  Tabs,
} from "@panelflow/ui-v2";
import { statusTone } from "../team/teamFormat";

const errText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong.");

const GENRES = ["platformer", "metroidvania", "action_rpg", "roguelike", "puzzle"];
const STYLES = ["fantasy_handpainted", "cel_anime", "pixel_art", "gothic_ink", "watercolor"];

const TABS = [
  { value: "pipeline", label: "Projects & Pipeline" },
  { value: "assets", label: "Asset Review" },
  { value: "prompts", label: "Prompt Vault & Lineage" },
  { value: "preview", label: "Godot Preview & QA" },
  { value: "crew", label: "Company Crew (12)" },
];

const NewGamePanel: React.FC<{ onCreated: (project: GameStudioProject) => void }> = ({ onCreated }) => {
  const [title, setTitle] = React.useState("");
  const [genre, setGenre] = React.useState(GENRES[0]);
  const [stylePreset, setStylePreset] = React.useState(STYLES[0]);
  const [theme, setTheme] = React.useState("");
  const [seedBrief, setSeedBrief] = React.useState("");
  const [targetDir, setTargetDir] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);

  const create = useMutation({
    mutationFn: () =>
      api.gameStudioCreateProject({
        title: title.trim(),
        genre,
        style_preset: stylePreset,
        theme: theme.trim(),
        seed_brief: seedBrief.trim(),
        target_dir: targetDir.trim() || undefined,
      }),
    onSuccess: (p) => {
      setTitle("");
      setTheme("");
      setSeedBrief("");
      setTargetDir("");
      setError(null);
      onCreated(p);
    },
    onError: (e) => setError(errText(e)),
  });

  return (
    <GlassPanel blur={false} className="grid gap-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-display text-sm font-semibold text-fg">New 2D Game Project</h3>
        <Chip>godot-2d-toolkit + Godot 4.7.2</Chip>
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="Game title">
          <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Shadow Hollow" />
        </Field>
        <Field label="Theme / Setting">
          <Input value={theme} onChange={(e) => setTheme(e.target.value)} placeholder="Mossy clockwork ruins" />
        </Field>
        <Field label="Genre">
          <Select value={genre} onChange={(e) => setGenre(e.target.value)}>
            {GENRES.map((g) => <option key={g} value={g}>{g}</option>)}
          </Select>
        </Field>
        <Field label="Visual style preset">
          <Select value={stylePreset} onChange={(e) => setStylePreset(e.target.value)}>
            {STYLES.map((s) => <option key={s} value={s}>{s}</option>)}
          </Select>
        </Field>
      </div>
      <Field label="Seed brief" hint="Core loop, mechanics, Level 1 goal, boss idea, target platforms.">
        <textarea
          rows={3}
          value={seedBrief}
          onChange={(e) => setSeedBrief(e.target.value)}
          placeholder="Tight side-scrolling action platformer with wall-jump, 3-hit combo, and a 3-phase golem boss."
          className="w-full rounded-ctl border border-edge bg-surface px-3 py-2 text-sm text-fg focus:outline-none"
        />
      </Field>
      <Field label="Folder override (optional)" hint="Leave blank to create under PanelFlow app data.">
        <Input value={targetDir} onChange={(e) => setTargetDir(e.target.value)} placeholder="E:\\Games\\ShadowHollow" />
      </Field>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" disabled={create.isPending || !title.trim()} onClick={() => create.mutate()}>
          {create.isPending ? "Bootstrapping..." : "Bootstrap Godot project"}
        </Button>
      </div>
      {error && <p role="alert" className="text-sm text-bad">{error}</p>}
    </GlassPanel>
  );
};

const PipelineTab: React.FC<{ selectedId: string | null; onSelect: (id: string) => void }> = ({ selectedId, onSelect }) => {
  const client = useQueryClient();
  const projects = useQuery({ queryKey: ["game-studio", "projects"], queryFn: () => api.gameStudioProjects(), refetchInterval: 6000 });
  const activeId = selectedId ?? projects.data?.[0]?.id ?? null;
  const detail = useQuery({
    queryKey: ["game-studio", "project", activeId],
    queryFn: () => api.gameStudioProject(activeId as string),
    enabled: Boolean(activeId),
    refetchInterval: 4000,
  });

  const [preferFrontier, setPreferFrontier] = React.useState(true);
  const [statusMsg, setStatusMsg] = React.useState<string | null>(null);

  const launch = useMutation({
    mutationFn: () => api.gameStudioLaunch(activeId as string, { prefer_frontier: preferFrontier, budget_usd: 10 }),
    onSuccess: (r) => {
      setStatusMsg(`Launched 4-stage pipeline (${r.work_order_id}).`);
      void client.invalidateQueries({ queryKey: ["game-studio"] });
    },
    onError: (e) => setStatusMsg(errText(e)),
  });

  const openEditor = useMutation({
    mutationFn: () => api.gameStudioOpenEditor(activeId as string),
    onSuccess: (r) => setStatusMsg(`Godot Editor launched (PID ${r.pid}). Connect godot-ai MCP to manipulate scenes live.`),
    onError: (e) => setStatusMsg(errText(e)),
  });

  const verify = useMutation({
    mutationFn: () => api.gameStudioVerify(activeId as string),
    onSuccess: (r) => setStatusMsg(r.ok ? "Headless parse + GUT tests passed." : "Verification found issues—see QA tab."),
    onError: (e) => setStatusMsg(errText(e)),
  });

  return (
    <div className="grid gap-4">
      <div className="grid gap-4 lg:grid-cols-[minmax(0,24rem)_1fr]">
        <div className="grid content-start gap-3">
          <NewGamePanel
            onCreated={(p) => {
              onSelect(p.id);
              void client.invalidateQueries({ queryKey: ["game-studio"] });
            }}
          />
          <GlassPanel blur={false} className="grid gap-2 p-3">
            <h3 className="font-display text-sm font-semibold text-fg">Game projects</h3>
            {projects.isLoading && <Skeleton className="h-24" />}
            {projects.data && projects.data.length === 0 && (
              <p className="text-xs text-fg-dim">No Godot projects bootstrapped yet.</p>
            )}
            <ul className="grid gap-1">
              {projects.data?.map((p) => (
                <li key={p.id}>
                  <button
                    type="button"
                    onClick={() => onSelect(p.id)}
                    className={`flex w-full items-center justify-between rounded-ctl border px-3 py-2 text-left text-sm ${
                      p.id === activeId ? "border-edge bg-surface text-fg" : "border-transparent text-fg-dim"
                    }`}
                  >
                    <span className="font-medium">{p.title}</span>
                    <Chip>{p.genre}</Chip>
                  </button>
                </li>
              ))}
            </ul>
          </GlassPanel>
        </div>

        <GlassPanel blur={false} className="grid content-start gap-4 p-4">
          {!activeId && <EmptyState title="Pick or bootstrap a game" description="Create a new 2D Godot project on the left to launch the 12-role studio." />}
          {activeId && detail.isError && <ErrorState title="Could not load project" description={errText(detail.error)} onRetry={() => void detail.refetch()} />}
          {activeId && detail.data && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="font-display text-base font-semibold text-fg">{detail.data.project.title}</h3>
                  <p className="text-xs text-fg-faint">{detail.data.project.root_dir}</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Chip>{detail.data.project.style_preset}</Chip>
                  <Chip tone="ok">{detail.data.files.length} workspace files</Chip>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <label className="flex items-center gap-2 text-xs text-fg-dim">
                  <input type="checkbox" checked={preferFrontier} onChange={(e) => setPreferFrontier(e.target.checked)} />
                  Prefer Frontier (Antigravity SDK / Gateway / Web Bridge) with Ollama fallback
                </label>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <Button variant="primary" disabled={launch.isPending} onClick={() => launch.mutate()}>
                  {launch.isPending ? "Launching..." : "Start 4-Stage Company Build"}
                </Button>
                <Button disabled={openEditor.isPending} onClick={() => openEditor.mutate()}>
                  Open in Godot Editor
                </Button>
                <Button disabled={verify.isPending} onClick={() => verify.mutate()}>
                  {verify.isPending ? "Running checks..." : "Run Parse + GUT Verify"}
                </Button>
              </div>
              {statusMsg && <p role="status" className="text-xs text-fg-dim">{statusMsg}</p>}

              {detail.data.work_order ? (
                <div className="grid gap-2">
                  <div className="flex items-center gap-2">
                    <h4 className="text-sm font-semibold text-fg">Stage Board ({detail.data.work_order.id})</h4>
                    <Chip tone={statusTone(detail.data.work_order.status)}>{detail.data.work_order.status}</Chip>
                  </div>
                  <ol className="grid gap-1 md:grid-cols-2" aria-label="Game studio stages">
                    {detail.data.work_order.stages.map((s) => (
                      <li key={s.key} className="flex items-center justify-between gap-2 rounded-ctl border border-edge px-2 py-1 text-xs">
                        <span className="font-medium text-fg">{s.key}</span>
                        <span className="text-fg-faint">{s.role.replace(/_/g, " ")}</span>
                        <Chip tone={statusTone(s.status)}>{s.status}</Chip>
                      </li>
                    ))}
                  </ol>
                </div>
              ) : (
                <p className="text-xs text-fg-dim">No build run started yet. Click Start 4-Stage Company Build to dispatch all 12 roles.</p>
              )}

              {detail.data.messages.length > 0 && (
                <div className="grid gap-1">
                  <h4 className="text-sm font-semibold text-fg">Recent agent handoffs</h4>
                  <ul className="grid max-h-48 gap-1 overflow-y-auto text-xs text-fg-dim">
                    {detail.data.messages.slice(-15).map((m) => (
                      <li key={m.id} className="rounded-ctl border border-edge px-2 py-1">
                        <span className="font-medium text-fg">{m.sender} → {m.recipient}</span> · {m.kind}: {m.subject}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
        </GlassPanel>
      </div>
    </div>
  );
};

const PromptsLineageTab: React.FC<{ projectId: string | null }> = ({ projectId }) => {
  const client = useQueryClient();
  const [search, setSearch] = React.useState("");
  const [category, setCategory] = React.useState("");
  const prompts = useQuery({
    queryKey: ["game-studio", "prompts", search, category],
    queryFn: () => api.gameStudioPrompts({ q: search.trim() || undefined, category: category || undefined }),
  });
  const lineage = useQuery({
    queryKey: ["game-studio", "lineage", projectId],
    queryFn: () => api.gameStudioLineage(projectId ?? undefined),
  });

  const [slug, setSlug] = React.useState("");
  const [title, setTitle] = React.useState("");
  const [newCat, setNewCat] = React.useState("sprite");
  const [promptText, setPromptText] = React.useState("");
  const [selectedSlug, setSelectedSlug] = React.useState<string | null>(null);
  const selected = useQuery({
    queryKey: ["game-studio", "prompt-detail", selectedSlug],
    queryFn: () => api.gameStudioPromptDetail(selectedSlug as string),
    enabled: Boolean(selectedSlug),
  });
  const [err, setErr] = React.useState<string | null>(null);

  const save = useMutation({
    mutationFn: () =>
      api.gameStudioSavePrompt({
        slug: slug.trim(),
        title: title.trim() || slug.trim(),
        category: newCat,
        prompt_text: promptText,
        approved: true,
        activate: true,
      }),
    onSuccess: (t) => {
      setSlug("");
      setTitle("");
      setPromptText("");
      setErr(null);
      setSelectedSlug(t.slug);
      void client.invalidateQueries({ queryKey: ["game-studio"] });
    },
    onError: (e) => setErr(errText(e)),
  });

  const approveVer = useMutation({
    mutationFn: ({ s, v }: { s: string; v: number }) => api.gameStudioApprovePrompt(s, v, true),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["game-studio"] }),
  });

  return (
    <div className="grid gap-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <GlassPanel blur={false} className="grid content-start gap-3 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-display text-sm font-semibold text-fg">Prompt Vault</h3>
            <Chip>{"FTS5 + {{}} variables"}</Chip>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search saved prompts..." />
            <Select value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">All categories</option>
              {prompts.data?.categories.map((c) => <option key={c} value={c}>{c}</option>)}
            </Select>
          </div>
          <ul className="grid max-h-64 gap-1 overflow-y-auto">
            {prompts.data?.templates.map((t: GamePromptTemplate) => (
              <li key={t.id}>
                <button
                  type="button"
                  onClick={() => setSelectedSlug(t.slug)}
                  className="flex w-full items-center justify-between rounded-ctl border border-edge px-3 py-2 text-left text-xs"
                >
                  <div>
                    <p className="font-medium text-fg">{t.title}</p>
                    <p className="text-fg-faint">{t.slug} · v{t.active_version} ({t.version_count} versions)</p>
                  </div>
                  <Chip>{t.category}</Chip>
                </button>
              </li>
            ))}
          </ul>

          {selected.data && (
            <div className="grid gap-2 rounded-ctl border border-edge p-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-fg">{selected.data.title} ({selected.data.slug})</span>
                <Chip tone="ok">active v{selected.data.active_version}</Chip>
              </div>
              <pre className="whitespace-pre-wrap text-fg-dim">{selected.data.active?.prompt_text}</pre>
              {selected.data.versions && selected.data.versions.some((v) => !v.approved) && (
                <div className="grid gap-1">
                  <span className="font-medium text-warn">Pending agent variants:</span>
                  {selected.data.versions
                    .filter((v) => !v.approved)
                    .map((v) => (
                      <div key={v.version} className="flex items-center justify-between gap-2">
                        <span>v{v.version} by {v.created_by}</span>
                        <Button size="sm" onClick={() => approveVer.mutate({ s: selected.data!.slug, v: v.version })}>
                          Approve & Activate
                        </Button>
                      </div>
                    ))}
                </div>
              )}
            </div>
          )}
        </GlassPanel>

        <GlassPanel blur={false} className="grid content-start gap-3 p-4">
          <h3 className="font-display text-sm font-semibold text-fg">Save Reusable Prompt Template</h3>
          <div className="grid gap-2 sm:grid-cols-2">
            <Field label="Slug"><Input value={slug} onChange={(e) => setSlug(e.target.value)} placeholder="sprite.boss.lava" /></Field>
            <Field label="Category">
              <Select value={newCat} onChange={(e) => setNewCat(e.target.value)}>
                {(prompts.data?.categories ?? ["sprite", "tileset", "music", "level", "shader", "role"]).map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </Select>
            </Field>
          </div>
          <Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Lava Golem Boss Sprite" /></Field>
          <Field label="Prompt template" hint="Use {{variable}} placeholders for reusable parameters.">
            <textarea
              rows={4}
              value={promptText}
              onChange={(e) => setPromptText(e.target.value)}
              placeholder="2D side-view {{boss_name}} boss in {{biome}} style on solid chroma green background"
              className="w-full rounded-ctl border border-edge bg-surface px-3 py-2 text-sm text-fg focus:outline-none"
            />
          </Field>
          <Button variant="primary" disabled={save.isPending || !slug.trim() || !promptText.trim()} onClick={() => save.mutate()}>
            Save Prompt Version
          </Button>
          {err && <p role="alert" className="text-xs text-bad">{err}</p>}
        </GlassPanel>
      </div>

      <GlassPanel blur={false} className="grid gap-2 p-4">
        <h3 className="font-display text-sm font-semibold text-fg">Prompt-to-Asset Lineage</h3>
        {!lineage.data || lineage.data.length === 0 ? (
          <p className="text-xs text-fg-dim">No generated sprites, tilesets, or audio lineage recorded yet.</p>
        ) : (
          <ul className="grid gap-2 md:grid-cols-2">
            {lineage.data.map((item) => (
              <li key={item.id} className="grid gap-1 rounded-ctl border border-edge p-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-fg">{item.asset_path}</span>
                  <Chip>{item.asset_kind}</Chip>
                </div>
                <p className="text-fg-faint">{item.backend}:{item.model} · seed {item.seed ?? "n/a"} · role {item.role_id || "manual"}</p>
                <p className="line-clamp-2 text-fg-dim">{item.rendered_prompt}</p>
              </li>
            ))}
          </ul>
        )}
      </GlassPanel>
    </div>
  );
};

const PreviewQaTab: React.FC<{ projectId: string | null }> = ({ projectId }) => {
  const detail = useQuery({
    queryKey: ["game-studio", "project", projectId],
    queryFn: () => api.gameStudioProject(projectId as string),
    enabled: Boolean(projectId),
    refetchInterval: 5000,
  });
  const [verifyOut, setVerifyOut] = React.useState<{ ok: boolean; parse: { stdout: string; stderr: string }; gut: { stdout: string; stderr: string } } | null>(null);
  const runVerify = useMutation({
    mutationFn: () => api.gameStudioVerify(projectId as string),
    onSuccess: (r) => setVerifyOut(r),
  });

  if (!projectId) return <EmptyState title="No project selected" description="Select a Godot game project in Projects & Pipeline." />;
  if (!detail.data) return <Skeleton className="h-40" />;

  return (
    <div className="grid gap-4">
      <GlassPanel blur={false} className="grid gap-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-display text-sm font-semibold text-fg">Captured Godot Screenshots (`editor_screenshot`)</h3>
          <Button disabled={runVerify.isPending} onClick={() => runVerify.mutate()}>
            {runVerify.isPending ? "Verifying..." : "Run Headless Parse & GUT Suite"}
          </Button>
        </div>
        {detail.data.screenshots.length === 0 ? (
          <p className="text-xs text-fg-dim">No Godot viewport/game screenshots captured yet. QA and Dev agents save screenshots here via godot-ai MCP.</p>
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {detail.data.screenshots.map((shot) => (
              <figure key={shot} className="grid gap-1 rounded-ctl border border-edge p-2">
                <img src={api.gameStudioScreenshotUrl(projectId, shot)} alt={shot} className="w-full rounded-ctl object-contain" />
                <figcaption className="text-xs text-fg-faint">{shot}</figcaption>
              </figure>
            ))}
          </div>
        )}
      </GlassPanel>

      {verifyOut && (
        <GlassPanel blur={false} className="grid gap-2 p-4 text-xs">
          <div className="flex items-center gap-2">
            <h4 className="font-semibold text-fg">Verification Output</h4>
            <Chip tone={verifyOut.ok ? "ok" : "bad"}>{verifyOut.ok ? "PASSED" : "FAILED"}</Chip>
          </div>
          <pre className="max-h-48 overflow-auto rounded-ctl border border-edge p-2 text-fg-dim">
            {verifyOut.parse.stdout || verifyOut.parse.stderr || "(no parse output)"}
            {"\n--- GUT ---\n"}
            {verifyOut.gut.stdout || verifyOut.gut.stderr || "(no GUT output)"}
          </pre>
        </GlassPanel>
      )}
    </div>
  );
};

const CrewTab: React.FC = () => {
  const crew = useQuery({ queryKey: ["game-studio", "crew"], queryFn: () => api.gameStudioCrew(), refetchInterval: 10000 });
  if (crew.isError) return <ErrorState title="Could not load Game Studio crew" description={errText(crew.error)} onRetry={() => void crew.refetch()} />;
  if (!crew.data) return <Skeleton className="h-40" />;
  return (
    <ul className="grid gap-3 md:grid-cols-2" aria-label="Game studio crew">
      {crew.data.roles.map((r) => (
        <li key={r.role}>
          <GlassPanel blur={false} className="grid gap-1 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-display text-sm font-semibold text-fg">{r.title}</h3>
              <Chip>{r.tier}</Chip>
              {r.max_steps && <Chip>{r.max_steps} steps</Chip>}
              {r.allow_cloud && <Chip tone="warn">cloud</Chip>}
            </div>
            <p className="text-xs text-fg-dim">{r.job}</p>
            <p className="text-xs text-fg">Brain: {r.brain ? `${r.brain.backend} · ${r.brain.model}` : "default"}</p>
            <p className="text-xs text-fg-faint">Tools: {r.tools.length} · Handoff: {r.handoff_to.join(", ") || "owner gate"}</p>
          </GlassPanel>
        </li>
      ))}
    </ul>
  );
};

const AssetReviewTab: React.FC<{ projectId: string | null }> = ({ projectId }) => {
  const client = useQueryClient();
  const [statusFilter, setStatusFilter] = React.useState("");
  const assets = useQuery({
    queryKey: ["game-studio", "assets", projectId, statusFilter],
    queryFn: () => api.gameStudioAssets(projectId as string, statusFilter || undefined),
    enabled: Boolean(projectId),
    refetchInterval: 6000,
  });

  const [assetKind, setAssetKind] = React.useState<"sprite" | "tileset" | "parallax" | "bgm">("sprite");
  const [targetPath, setTargetPath] = React.useState("assets/sprites/hero.png");
  const [prompt, setPrompt] = React.useState("");
  const [style, setStyle] = React.useState(STYLES[0]);
  const [seed, setSeed] = React.useState("101");
  const [stageErr, setStageErr] = React.useState<string | null>(null);

  const [rejectingId, setRejectingId] = React.useState<string | null>(null);
  const [reason, setReason] = React.useState("");
  const [improvedPrompt, setImprovedPrompt] = React.useState("");
  const [saveSlug, setSaveSlug] = React.useState("");
  const [lastDiag, setLastDiag] = React.useState<{ id: string; findings: string[]; suggestions: string[] } | null>(null);

  const stage = useMutation({
    mutationFn: () =>
      api.gameStudioStageAsset(projectId as string, {
        asset_kind: assetKind,
        prompt: prompt.trim(),
        target_rel_path: targetPath.trim(),
        style,
        seed: Number(seed) || 101,
      }),
    onSuccess: () => {
      setStageErr(null);
      void client.invalidateQueries({ queryKey: ["game-studio"] });
    },
    onError: (e) => setStageErr(errText(e)),
  });

  const decide = useMutation({
    mutationFn: (vars: {
      id: string;
      decision: "accept" | "reject";
      reason?: string;
      improved_prompt?: string;
      save_prompt_slug?: string;
    }) =>
      api.gameStudioDecideAsset(vars.id, {
        decision: vars.decision,
        reason: vars.reason,
        improved_prompt: vars.improved_prompt,
        save_prompt_slug: vars.save_prompt_slug,
        run_diagnosis: true,
      }),
    onSuccess: (res, vars) => {
      if (vars.decision === "reject" && res.diagnosis) {
        setLastDiag({ id: vars.id, findings: res.diagnosis.findings, suggestions: res.diagnosis.suggestions });
      }
      setRejectingId(null);
      setReason("");
      setImprovedPrompt("");
      setSaveSlug("");
      void client.invalidateQueries({ queryKey: ["game-studio"] });
    },
    onError: (e) => setStageErr(errText(e)),
  });

  if (!projectId) return <EmptyState title="No project selected" description="Select or bootstrap a Godot project first to generate and review game assets." />;

  return (
    <div className="grid gap-4">
      <GlassPanel blur={false} className="grid gap-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-display text-sm font-semibold text-fg">Generate Candidate Asset for Review</h3>
          <Chip>Staged before placing in Godot</Chip>
        </div>
        <div className="grid gap-3 md:grid-cols-4">
          <Field label="Kind">
            <Select value={assetKind} onChange={(e) => {
              const k = e.target.value as "sprite" | "tileset" | "parallax" | "bgm";
              setAssetKind(k);
              setTargetPath(k === "bgm" ? "assets/audio/bgm/biome_01.ogg" : k === "tileset" ? "assets/tiles/biome_01.png" : "assets/sprites/hero.png");
            }}>
              <option value="sprite">Sprite (PNG)</option>
              <option value="tileset">Seamless Tileset (PNG)</option>
              <option value="parallax">Parallax Layer (PNG)</option>
              <option value="bgm">Loopable BGM (OGG)</option>
            </Select>
          </Field>
          <Field label="Godot target path">
            <Input value={targetPath} onChange={(e) => setTargetPath(e.target.value)} />
          </Field>
          <Field label="Style preset">
            <Select value={style} onChange={(e) => setStyle(e.target.value)}>
              {STYLES.map((s) => <option key={s} value={s}>{s}</option>)}
            </Select>
          </Field>
          <Field label="Seed">
            <Input value={seed} onChange={(e) => setSeed(e.target.value)} />
          </Field>
        </div>
        <Field label="Asset prompt">
          <textarea
            rows={2}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="armored forest ranger hero with moss cloak and copper lantern, side profile facing right"
            className="w-full rounded-ctl border border-edge bg-surface px-3 py-2 text-sm text-fg focus:outline-none"
          />
        </Field>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary" disabled={stage.isPending || !prompt.trim() || !targetPath.trim()} onClick={() => stage.mutate()}>
            {stage.isPending ? "Generating candidate..." : "Generate Candidate for Review"}
          </Button>
          {stageErr && <span role="alert" className="text-xs text-bad">{stageErr}</span>}
        </div>
      </GlassPanel>

      <GlassPanel blur={false} className="grid gap-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-display text-sm font-semibold text-fg">Asset Review Queue (Accept or Reject & Diagnose)</h3>
          <Select aria-label="Filter asset status" className="max-w-xs" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">All statuses</option>
            <option value="pending">Pending review</option>
            <option value="passed">Accepted in game</option>
            <option value="failed">Rejected / needs fix</option>
          </Select>
        </div>

        {assets.isLoading && <Skeleton className="h-32" />}
        {assets.data && assets.data.length === 0 && (
          <p className="text-xs text-fg-dim">No assets recorded for this project yet. Generate one above or launch the 4-Stage Company Build.</p>
        )}

        <ul className="grid gap-3 md:grid-cols-2">
          {assets.data?.map((a) => {
            const isAudio = a.asset_kind === "bgm" || a.asset_path.endsWith(".ogg") || a.asset_path.endsWith(".wav");
            const previewUrl = api.gameStudioAssetFileUrl(projectId, a.asset_path);
            const diag = (a.params?.diagnosis as { findings?: string[]; suggestions?: string[] } | undefined) ??
              (lastDiag?.id === a.id ? lastDiag : undefined);
            return (
              <li key={a.id} className="grid gap-2 rounded-ctl border border-edge p-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-fg">{a.asset_path}</span>
                  <div className="flex items-center gap-1">
                    <Chip>{a.asset_kind}</Chip>
                    <Chip tone={a.qa_status === "passed" ? "ok" : a.qa_status === "failed" ? "bad" : "warn"}>
                      {a.qa_status}
                    </Chip>
                  </div>
                </div>
                {isAudio ? (
                  <audio controls src={previewUrl} className="w-full" />
                ) : (
                  <img src={previewUrl} alt={a.asset_path} className="max-h-48 w-full rounded-ctl border border-edge object-contain" />
                )}
                <p className="text-fg-faint">{a.backend}:{a.model} · seed {a.seed ?? "n/a"} · role {a.role_id || "owner"}</p>
                <p className="text-fg-dim">{a.rendered_prompt}</p>

                {diag && (
                  <div className="grid gap-1 rounded-ctl border border-edge p-2 text-xs">
                    {diag.findings && diag.findings.length > 0 && (
                      <p className="text-bad">Findings: {diag.findings.join(" · ")}</p>
                    )}
                    {diag.suggestions && diag.suggestions.length > 0 && (
                      <p className="text-warn">Suggestions: {diag.suggestions.join(" · ")}</p>
                    )}
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={decide.isPending || a.approved_by_owner}
                    onClick={() => decide.mutate({ id: a.id, decision: "accept" })}
                  >
                    {a.approved_by_owner ? "Accepted in Game" : "Accept into Game"}
                  </Button>
                  <Button
                    size="sm"
                    disabled={decide.isPending}
                    onClick={() => {
                      setRejectingId(rejectingId === a.id ? null : a.id);
                      setImprovedPrompt(a.rendered_prompt);
                    }}
                  >
                    Reject & Diagnose
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      setAssetKind((a.asset_kind as "sprite" | "tileset" | "parallax" | "bgm") || "sprite");
                      setTargetPath(String(a.params?.target_path || a.asset_path).replace(".panelflow/staged_assets/", ""));
                      setPrompt(String(a.params?.improved_prompt || a.rendered_prompt));
                      setSeed(String((a.seed ?? 100) + 1));
                    }}
                  >
                    Load to Regenerate
                  </Button>
                </div>

                {rejectingId === a.id && (
                  <div className="grid gap-2 rounded-ctl border border-edge p-2">
                    <Field label="What is wrong with this asset?">
                      <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. extra hand, bad chroma green edge, wrong style" />
                    </Field>
                    <Field label="Improved prompt (optional — saved to Prompt Vault if slug is set)">
                      <textarea
                        rows={2}
                        value={improvedPrompt}
                        onChange={(e) => setImprovedPrompt(e.target.value)}
                        className="w-full rounded-ctl border border-edge bg-surface px-2 py-1 text-xs text-fg focus:outline-none"
                      />
                    </Field>
                    <Field label="Save improved prompt slug (optional)">
                      <Input value={saveSlug} onChange={(e) => setSaveSlug(e.target.value)} placeholder="sprite.hero.improved" />
                    </Field>
                    <div className="flex gap-2">
                      <Button
                        size="sm"
                        variant="primary"
                        disabled={decide.isPending}
                        onClick={() =>
                          decide.mutate({
                            id: a.id,
                            decision: "reject",
                            reason,
                            improved_prompt: improvedPrompt,
                            save_prompt_slug: saveSlug,
                          })
                        }
                      >
                        Confirm Reject & Diagnose
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setRejectingId(null)}>Cancel</Button>
                    </div>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      </GlassPanel>
    </div>
  );
};

export const GameStudioScreen: React.FC<{ embedded?: boolean }> = ({ embedded = false }) => {
  const [tab, setTab] = React.useState("pipeline");
  const [selectedProjectId, setSelectedProjectId] = React.useState<string | null>(null);
  const projects = useQuery({ queryKey: ["game-studio", "projects"], queryFn: () => api.gameStudioProjects() });
  const activeProjectId = selectedProjectId ?? projects.data?.[0]?.id ?? null;

  return (
    <div className={embedded ? "grid gap-4" : "grid gap-4 p-4 md:p-6"}>
      {!embedded && (
        <PageHeader
          title="2D Game Studio"
          meta={
            <>
              <span>12-role Godot 4.7+ company of agents, Prompt Vault, and live godot-ai MCP control.</span>
              {activeProjectId && <Chip tone="ok">Project active</Chip>}
            </>
          }
        />
      )}
      <Tabs value={tab} onValueChange={setTab} tabs={TABS}>
        {tab === "pipeline" && <PipelineTab selectedId={activeProjectId} onSelect={setSelectedProjectId} />}
        {tab === "assets" && <AssetReviewTab projectId={activeProjectId} />}
        {tab === "prompts" && <PromptsLineageTab projectId={activeProjectId} />}
        {tab === "preview" && <PreviewQaTab projectId={activeProjectId} />}
        {tab === "crew" && <CrewTab />}
      </Tabs>
    </div>
  );
};
