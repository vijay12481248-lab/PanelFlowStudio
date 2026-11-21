import React from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@panelflow/api-client";
import { Chip, ErrorState, GlassPanel, Skeleton } from "@panelflow/ui-v2";
import { percent, when } from "./teamFormat";

const errText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong.");

export const AgentsTab: React.FC = () => {
  const query = useQuery({ queryKey: ["team", "agents"], queryFn: () => api.teamAgents(), refetchInterval: 8000 });
  if (query.isError) return <ErrorState title="Couldn't read the crew" description={errText(query.error)} onRetry={() => void query.refetch()} />;
  if (!query.data) return <Skeleton className="h-32" />;
  return (
    <ul className="grid gap-2 md:grid-cols-2" aria-label="Crew">
      {query.data.map((a) => (
        <li key={a.role}>
          <GlassPanel blur={false} className="grid gap-1 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-display text-sm font-semibold text-fg">{a.title}</h3>
              <Chip>{a.tier}</Chip>
              {a.allow_cloud && <Chip tone="warn">may use cloud</Chip>}
            </div>
            <p className="text-xs text-fg-dim">{a.job}</p>
            <p className="text-sm text-fg">Brain: {a.brain ? `${a.brain.backend} · ${a.brain.model}` : "none"}</p>
            <p className="text-xs text-fg-faint">{a.calls} calls · {a.tokens.toLocaleString()} tokens · ${a.cost_usd} · last active {when(a.last_activity)}</p>
          </GlassPanel>
        </li>
      ))}
    </ul>
  );
};

export const BudgetTab: React.FC = () => {
  const query = useQuery({ queryKey: ["team", "budget"], queryFn: () => api.teamBudget(), refetchInterval: 10000 });
  if (query.isError) return <ErrorState title="Couldn't read the budget" description={errText(query.error)} onRetry={() => void query.refetch()} />;
  const b = query.data;
  if (!b) return <Skeleton className="h-32" />;
  const roles = Object.entries(b.by_role).sort((x, y) => y[1].tokens - x[1].tokens);
  return (
    <div className="grid gap-3">
      <GlassPanel blur={false} className="grid gap-1 p-3">
        <p className="text-sm text-fg">{b.summary.calls} brain calls · {(b.summary.tokens_in + b.summary.tokens_out).toLocaleString()} tokens · ${b.summary.cost_usd}</p>
        <p className="text-sm text-fg">Frontier share (cloud, top tier): {percent(b.summary.frontier_share)}</p>
        <p className="text-sm text-fg">Finished videos: {b.finished_videos}{b.tokens_per_finished_video !== null ? ` · ${b.tokens_per_finished_video.toLocaleString()} tokens per finished video` : ""}</p>
        <p className="text-xs text-fg-faint">Baseline ({b.baseline.status}): {typeof b.baseline.tokens_per_video === "number" ? `${b.baseline.tokens_per_video.toLocaleString()} frontier tokens per video the old way` : "not recorded"}. Dollar budgets are not enforced yet: no backend reports prices.</p>
      </GlassPanel>
      <ul className="grid gap-1" aria-label="Tokens per role">
        {roles.length === 0 && <li className="text-sm text-fg-dim">No brain calls recorded yet.</li>}
        {roles.map(([role, r]) => <li key={role} className="text-sm text-fg-dim">{role.replace("_", " ")}: {r.tokens.toLocaleString()} tokens in {r.calls} calls</li>)}
      </ul>
    </div>
  );
};
