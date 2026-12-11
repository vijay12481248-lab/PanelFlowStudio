import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@panelflow/api-client";
import type { CiePageAnalysis, Panel, Project } from "@panelflow/shared-types";
import { Button, Chip, GlassPanel, Select, useToast } from "@panelflow/ui-v2";
import { refusal } from "../kit/engineReason";

export const cieKeys = {
  page: (projectId: string, pageId: string) => ["cie", "page", projectId, pageId] as const,
  assets: (projectId: string) => ["cie", "assets", projectId] as const,
};

export function useCiePage(projectId: string, pageId: string, enabled: boolean) {
  return useQuery<CiePageAnalysis>({
    queryKey: cieKeys.page(projectId, pageId),
    queryFn: () => api.getCiePage(projectId, pageId),
    enabled: enabled && Boolean(pageId),
    retry: 0,
  });
}

export interface CieReviewProps {
  project: Project;
  pageId: string;
  panels: Panel[];
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onChanged: () => void;
  onOpenTimeline: () => void;
}

const STATE_TONE: Record<string, "ok" | "warn" | "bad" | "neutral"> = {
  AUTO_APPROVE: "ok", REVIEW: "warn", FAILED: "bad", APPROVED: "ok", CONFIRMED: "ok", NEEDS_REVIEW: "warn",
};

/**
 * QA and actions for one page: the engine's per-panel evidence, approval,
 * dual extraction and the route to the timeline. Everything here is additive to
 * the existing panel stage; the classic controls keep working.
 */
export const CieReviewPanel: React.FC<CieReviewProps> = ({ project, pageId, panels, selectedId, onSelect, onChanged, onOpenTimeline }) => {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [error, setError] = React.useState<string | null>(null);
  const [notice, setNotice] = React.useState<string | null>(null);
  const analysis = useCiePage(project.id, pageId, true);
  const assets = useQuery({ queryKey: cieKeys.assets(project.id), queryFn: () => api.listCieAssets(project.id), retry: 0 });

  const refresh = React.useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: cieKeys.page(project.id, pageId) });
    void queryClient.invalidateQueries({ queryKey: cieKeys.assets(project.id) });
    onChanged();
  }, [onChanged, pageId, project.id, queryClient]);

  const approveCandidates = useMutation({
    mutationFn: async () => {
      const qa = analysis.data?.qa;
      if (!qa) return 0;
      const candidates = qa.panels.filter((row) => row.state === "AUTO_APPROVE").map((row) => row.panel_id);
      for (const panelId of candidates) await api.approveCiePanel(project.id, panelId, "APPROVED");
      return candidates.length;
    },
    onSuccess: (count) => { setNotice(`${count} panel${count === 1 ? "" : "s"} approved.`); refresh(); },
    onError: (err) => setError(refusal("Couldn't approve the panels.", err)),
  });

  const approveOne = useMutation({
    mutationFn: (panelId: string) => api.approveCiePanel(project.id, panelId, "APPROVED"),
    onSuccess: () => { setNotice("Panel approved."); refresh(); },
    onError: (err) => setError(refusal("Couldn't approve the panel.", err)),
  });

  const rejectPanel = useMutation({
    mutationFn: (panelId: string) => api.approveCiePanel(project.id, panelId, "REJECTED"),
    onSuccess: () => { refresh(); },
    onError: (err) => setError(refusal("Couldn't reject the panel.", err)),
  });

  const validate = useMutation({
    mutationFn: () => api.validateCiePage(project.id, pageId, "classical"),
    onSuccess: () => { setNotice("Pixel checks re-run."); void analysis.refetch(); },
    onError: (err) => setError(refusal("Couldn't run the pixel checks.", err)),
  });

  const extract = useMutation({
    mutationFn: () => api.extractCiePanels(project.id, pageId, { include_canvas: false }),
    onSuccess: (result) => {
      const count = result.panels.filter((entry) => Object.keys(entry.extracts).length > 0).length;
      setNotice(`Extracted ${count} panel${count === 1 ? "" : "s"} as lossless PNG (rectangle + polygon).`);
    },
    onError: (err) => setError(refusal("Couldn't extract the panels.", err)),
  });

  const setCropMode = useMutation({
    mutationFn: async ({ panel, mode }: { panel: Panel; mode: "rect" | "polygon" }) => {
      let polygon = panel.polygon_json ?? null;
      if (mode === "rect") polygon = null;
      if (mode === "polygon" && !polygon) {
        const page = analysis.data;
        if (!page) throw new Error("Detect the panels first.");
      }
      return api.updatePanelShape(project.id, panel.id, {
        x: panel.x, y: panel.y, width: panel.width, height: panel.height,
        polygon_json: polygon, panel_type: panel.panel_type ?? "STANDARD",
      });
    },
    onSuccess: () => { refresh(); },
    onError: (err) => setError(refusal("Couldn't change the crop type.", err)),
  });

  const qa = analysis.data?.qa;
  const order = analysis.data?.order ?? panels.map((panel) => panel.id);
  const byId = new Map(analysis.data?.panels.map((panel) => [panel.id, panel]) ?? []);
  const selected = panels.find((panel) => panel.id === selectedId) ?? null;

  const move = async (index: number, delta: -1 | 1) => {
    const next = [...order];
    const target = index + delta;
    if (target < 0 || target >= next.length) return;
    [next[index], next[target]] = [next[target], next[index]];
    const pageOrder = panels.map((panel) => panel.id);
    const globally = await api.listPanels(project.id);
    const queue = [...next];
    const ids = globally.map((panel) => (panel.page_id === pageId ? (queue.shift() ?? panel.id) : panel.id));
    // reorder is journaled; refresh happens through the parent
    await api.reorderPanels(project.id, ids);
    refresh();
  };

  return (
    <GlassPanel blur={false} className="grid gap-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h3 className="font-display text-sm font-semibold text-fg">Comic Intelligence</h3>
          {qa ? <Chip tone={STATE_TONE[qa.state] ?? "neutral"}>{qa.state.replace("_", " ")}</Chip> : <Chip>Not analysed</Chip>}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" loading={validate.isPending} onClick={() => { setError(null); validate.mutate(); }}>Re-run pixel checks</Button>
          <Button size="sm" variant="secondary" loading={extract.isPending} disabled={panels.length === 0} onClick={() => { setError(null); extract.mutate(); }}>Extract rect + polygon</Button>
          <Button size="sm" variant="primary" loading={approveCandidates.isPending} disabled={!qa} onClick={() => { setError(null); approveCandidates.mutate(); }}>Approve auto candidates</Button>
          <Button size="sm" variant="secondary" onClick={onOpenTimeline}>{assets.data?.count ? `Open timeline (${assets.data.count})` : "Open timeline"}</Button>
        </div>
      </div>

      {analysis.isError && <p role="alert" className="text-sm text-bad">{refusal("Couldn't read the page analysis.", analysis.error)}</p>}
      {error && <p role="alert" className="text-sm text-bad">{error}</p>}
      {notice && <p role="status" className="text-sm text-fg-dim">{notice}</p>}

      {qa && (
        <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
          <Metric label="Panels" value={String(qa.metrics.panel_count ?? panels.length)} />
          <Metric label="Auto approved" value={String(qa.metrics.auto_approve ?? 0)} />
          <Metric label="Need review" value={String(qa.metrics.review ?? 0)} />
          <Metric label="Order confidence" value={`${Math.round((qa.metrics.order_confidence ?? 0) * 100)}%`} />
          <Metric label="Completeness" value={`${Math.round((qa.metrics.mean_completeness ?? 0) * 100)}%`} />
          <Metric label="Uncovered art" value={`${((qa.metrics.uncovered_content ?? 0) * 100).toFixed(1)}%`} />
          <Metric label="Duplicates" value={String(qa.metrics.duplicates ?? 0)} />
          <Metric label="Detector" value={analysis.data?.detector ?? "—"} />
        </div>
      )}
      {qa?.notes.map((note) => <p key={note} className="text-xs text-warn">{note}</p>)}

      {selected && (
        <div className="grid gap-2 rounded-ctl border border-edge p-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium text-fg">Panel {selected.page_sequence}</span>
            {byId.get(selected.id)?.qa && <Chip tone={STATE_TONE[byId.get(selected.id)!.qa!.state] ?? "neutral"}>{byId.get(selected.id)!.qa!.state.replace("_", " ")}</Chip>}
            <label className="ml-auto flex items-center gap-2 text-xs text-fg-dim">
              Crop
              <Select className="h-8 w-28 text-xs" value={selected.polygon_json ? "polygon" : "rect"} onChange={(e) => setCropMode.mutate({ panel: selected, mode: e.target.value as "rect" | "polygon" })}>
                <option value="rect">Rectangle</option>
                <option value="polygon">Polygon</option>
              </Select>
            </label>
            <Button size="sm" variant="secondary" onClick={() => approveOne.mutate(selected.id)}>Approve</Button>
            <Button size="sm" variant="ghost" onClick={() => rejectPanel.mutate(selected.id)}>Reject</Button>
          </div>
          {byId.get(selected.id)?.qa?.reasons.length ? (
            <ul className="list-disc pl-5 text-xs text-warn">
              {byId.get(selected.id)!.qa!.reasons.map((reason) => <li key={reason}>{reason}</li>)}
            </ul>
          ) : <p className="text-xs text-fg-dim">Pixel checks passed for this panel.</p>}
          <CieCompare projectId={project.id} pageId={pageId} page={analysis.data?.page ?? null} panel={selected} />
          <div className="flex flex-wrap gap-2 text-xs text-fg-dim">
            <span>Boundary {Math.round((byId.get(selected.id)?.qa?.boundary_quality ?? 0) * 100)}%</span>
            <span>Completeness {Math.round((byId.get(selected.id)?.qa?.completeness ?? 0) * 100)}%</span>
            <span>Neighbour overlap {Math.round((byId.get(selected.id)?.qa?.neighbor_contamination ?? 0) * 100)}%</span>
            <span>Bubbles {Math.round((byId.get(selected.id)?.qa?.bubble_integrity ?? 0) * 100)}%</span>
          </div>
        </div>
      )}

      <div className="grid max-h-64 gap-1 overflow-auto pr-1">
        {order.map((id, index) => {
          const panel = panels.find((entry) => entry.id === id);
          if (!panel) return null;
          const row = byId.get(id)?.qa;
          return (
            <div key={id} className={`flex items-center gap-2 rounded-ctl border px-2 py-1 text-xs ${id === selectedId ? "border-accent bg-accent/10" : "border-edge"}`}>
              <button className="min-w-0 flex-1 truncate text-left" onClick={() => onSelect(id)}>
                <span className="font-data text-fg-faint">#{index + 1}</span>{" "}
                <span className="text-fg">Panel {panel.page_sequence}</span>{" "}
                <span className="text-fg-dim">{panel.crop_filename}</span>
              </button>
              {row && <Chip tone={STATE_TONE[row.state] ?? "neutral"}>{row.state.replace("_", " ")}</Chip>}
              <Button size="sm" variant="ghost" aria-label={`Move panel ${panel.page_sequence} earlier`} disabled={index === 0} onClick={() => void move(index, -1)}>↑</Button>
              <Button size="sm" variant="ghost" aria-label={`Move panel ${panel.page_sequence} later`} disabled={index === order.length - 1} onClick={() => void move(index, 1)}>↓</Button>
            </div>
          );
        })}
        {order.length === 0 && <p className="text-xs text-fg-dim">No panels yet. Use “Detect with CIE” above.</p>}
      </div>
      {assets.data && assets.data.count > 0 && (
        <p className="text-xs text-fg-dim">{assets.data.count} approved panel{assets.data.count === 1 ? "" : "s"} ready for the video timeline; the timeline consumes these crops without re-cropping the page.</p>
      )}
    </GlassPanel>
  );
};

const CieCompare: React.FC<{ projectId: string; pageId: string; page: CiePageAnalysis["page"] | null; panel: Panel }> = ({ projectId, pageId, page, panel }) => {
  const [open, setOpen] = React.useState(false);
  const width = page?.width ?? 1;
  const height = page?.height ?? 1;
  return (
    <div className="grid gap-2">
      <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen((value) => !value)}>{open ? "Hide comparison" : "Compare page and crop"}</Button>
      {open && (
        <div className="grid gap-2 sm:grid-cols-2">
          <div className="relative overflow-hidden rounded-ctl border border-edge bg-ink">
            <img src={api.getNormalizedPageImageUrl(projectId, pageId)} alt="Original page" className="block w-full" />
            <div
              className="pointer-events-none absolute border-2 border-accent bg-accent/20"
              style={{
                left: `${(panel.x / width) * 100}%`,
                top: `${(panel.y / height) * 100}%`,
                width: `${(panel.width / width) * 100}%`,
                height: `${(panel.height / height) * 100}%`,
              }}
            />
          </div>
          <div className="grid content-start gap-1 rounded-ctl border border-edge bg-ink p-2">
            <img src={api.getPanelImageUrl(projectId, panel.id)} alt="Extracted crop" className="max-h-56 w-full object-contain" />
            <span className="text-xs text-fg-dim">{panel.polygon_json ? "Polygon boundary (alpha outside)" : "Rectangle boundary"}</span>
          </div>
        </div>
      )}
    </div>
  );
};

const Metric: React.FC<{ label: string; value: string }> = ({ label, value }) => (
  <div className="rounded-ctl border border-edge px-2 py-1">
    <div className="text-[10px] uppercase tracking-wide text-fg-faint">{label}</div>
    <div className="font-data text-sm text-fg">{value}</div>
  </div>
);
