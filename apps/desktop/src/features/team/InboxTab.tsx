import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@panelflow/api-client";
import type { TeamCard } from "@panelflow/api-client";
import { Button, Chip, EmptyState, ErrorState, Field, GlassPanel, Input, Skeleton } from "@panelflow/ui-v2";
import { KIND_LABEL, NEEDS_STATEMENT, STAGE_KEYS, statusTone, when } from "./teamFormat";

const errText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong.");

const GateList: React.FC<{ card: TeamCard; onOverride: (gate: string, reason: string) => void; busy: boolean }> = ({ card, onOverride, busy }) => {
  const [reasons, setReasons] = React.useState<Record<string, string>>({});
  const overridden = new Set((card.payload.overrides ?? []).map((o) => o.gate_id));
  return (
    <ul className="grid gap-2" aria-label="Quality gates">
      {(card.payload.gates ?? []).map((g) => (
        <li key={g.gate_id} className="rounded-ctl border border-edge p-2">
          <div className="flex flex-wrap items-center gap-2">
            <Chip tone={statusTone(g.status)}>{g.status.replace("_", " ")}</Chip>
            <span className="text-sm font-medium text-fg">{g.gate_id}</span>
            {overridden.has(g.gate_id) && <Chip tone="warn">overridden</Chip>}
          </div>
          <p className="mt-1 text-sm text-fg-dim">{g.summary}</p>
          {(g.redo ?? []).map((r, i) => <p key={i} className="text-xs text-fg-faint">Redo ({r.role}): {r.what}</p>)}
          {(g.not_verified ?? []).map((n, i) => <p key={i} className="text-xs text-warn">Not verified: {n}</p>)}
          {g.status !== "pass" && !overridden.has(g.gate_id) && card.state === "pending" && (
            <div className="mt-2 flex flex-wrap items-end gap-2">
              <Field label={`Why accept "${g.gate_id}" as it is?`} hint="Saved with the decision (source: desktop). At least 10 characters.">
                <Input value={reasons[g.gate_id] ?? ""} onChange={(e) => setReasons({ ...reasons, [g.gate_id]: e.target.value })} />
              </Field>
              <Button size="sm" disabled={busy || (reasons[g.gate_id] ?? "").trim().length < 10} onClick={() => onOverride(g.gate_id, reasons[g.gate_id].trim())}>Accept this gate</Button>
            </div>
          )}
        </li>
      ))}
    </ul>
  );
};

const CardDetail: React.FC<{ id: number; onChanged: () => void }> = ({ id, onChanged }) => {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["team", "card", id], queryFn: () => api.teamCard(id) });
  const [statement, setStatement] = React.useState("");
  const [stage, setStage] = React.useState<string>("assembly");
  const [message, setMessage] = React.useState<string | null>(null);
  const refresh = () => { void client.invalidateQueries({ queryKey: ["team"] }); onChanged(); };
  const decide = useMutation({
    mutationFn: (d: "approved" | "rejected") => api.teamDecide(id, d, statement.trim() || undefined),
    onSuccess: (c) => { setMessage(`Recorded: ${c.state}.`); refresh(); },
    onError: (e) => setMessage(errText(e)),
  });
  const redo = useMutation({
    mutationFn: async () => {
      const card = query.data!;
      if (!card.work_order_id) throw new Error("This card belongs to no brief.");
      await api.teamDecide(id, "redo", undefined, `redo from ${stage}`);
      return api.teamRedo(card.work_order_id, stage);
    },
    onSuccess: () => { setMessage("Queued again from that stage."); refresh(); },
    onError: (e) => setMessage(errText(e)),
  });
  const override = useMutation({
    mutationFn: ({ gate, reason }: { gate: string; reason: string }) => api.teamOverride(id, [gate], reason),
    onSuccess: () => { setMessage("Override recorded."); refresh(); },
    onError: (e) => setMessage(errText(e)),
  });
  if (query.isError) return <ErrorState title="Couldn't open this card" description={errText(query.error)} onRetry={() => void query.refetch()} />;
  const card = query.data;
  if (!card) return <Skeleton className="h-32" />;
  const needs = NEEDS_STATEMENT[card.kind];
  const pending = card.state === "pending";
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-display text-base font-semibold text-fg">{card.title}</h3>
        <Chip tone={statusTone(card.state)}>{card.state}</Chip>
        {card.requires_human_prompt && <Chip tone="warn">needs your own decision</Chip>}
      </div>
      <p className="text-xs text-fg-faint">{KIND_LABEL[card.kind] ?? card.kind} · from {card.requested_by} · {when(card.created_at)}{card.decision_source ? ` · decided via ${card.decision_source}` : ""}</p>
      {card.payload.question && <p className="text-sm text-fg">{card.payload.question}</p>}
      {card.blockers.map((b) => <p key={b} className="text-sm text-warn">Blocked: {b}</p>)}
      {card.payload.gates && <GateList card={card} busy={override.isPending} onOverride={(gate, reason) => override.mutate({ gate, reason })} />}
      {card.payload.models && (
        <ul className="grid gap-1" aria-label="Models and licences">
          {card.payload.models.map((m) => (
            <li key={m.model_id} className="text-sm text-fg-dim"><Chip tone="warn">{m.status.replace(/_/g, " ")}</Chip> {m.name}: {m.note}</li>
          ))}
        </ul>
      )}
      {!card.payload.gates && !card.payload.models && !card.payload.question && (
        <pre className="max-h-48 overflow-auto rounded-ctl border border-edge p-2 font-data text-xs text-fg-dim">{JSON.stringify(card.payload, null, 2)}</pre>
      )}
      {pending && (
        <GlassPanel blur={false} className="grid gap-3 p-3">
          {needs && (
            <Field label="Your own words" hint={`Required for ${needs}: write the answer yourself (at least 10 characters). It is saved with the decision.`}>
              <Input value={statement} onChange={(e) => setStatement(e.target.value)} />
            </Field>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="primary" disabled={decide.isPending || (card.kind === "finished_video" && !card.ready_effective) || (Boolean(needs) && statement.trim().length < 10)} onClick={() => decide.mutate("approved")}>Approve</Button>
            <Button disabled={decide.isPending || (card.kind === "made_for_kids" && statement.trim().length < 10)} onClick={() => decide.mutate("rejected")}>Reject</Button>
            {card.kind === "finished_video" && card.work_order_id && (
              <>
                <label className="text-sm text-fg-dim" htmlFor={`redo-${id}`}>Redo from</label>
                <select id={`redo-${id}`} className="h-8 rounded-ctl border border-edge bg-glass px-2 text-sm text-fg" value={stage} onChange={(e) => setStage(e.target.value)}>
                  {STAGE_KEYS.map((k) => <option key={k} value={k}>{k}</option>)}
                </select>
                <Button disabled={redo.isPending} onClick={() => redo.mutate()}>Redo</Button>
              </>
            )}
          </div>
        </GlassPanel>
      )}
      {message && <p role="status" className="text-sm text-fg-dim">{message}</p>}
    </div>
  );
};

export const InboxTab: React.FC = () => {
  const [selected, setSelected] = React.useState<number | null>(null);
  const [all, setAll] = React.useState(false);
  const list = useQuery({ queryKey: ["team", "inbox", all], queryFn: () => api.teamInbox(all ? "all" : "pending"), refetchInterval: 5000 });
  if (list.isError) return <ErrorState title="Couldn't read the inbox" description={errText(list.error)} onRetry={() => void list.refetch()} />;
  if (!list.data) return <Skeleton className="h-24" />;
  return (
    <div className="grid gap-4 md:grid-cols-[minmax(0,18rem)_1fr]">
      <div className="grid content-start gap-2">
        <label className="flex items-center gap-2 text-sm text-fg-dim"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> Show decided cards too</label>
        {list.data.length === 0 ? (
          <EmptyState title="Nothing waiting for you" description="Cards appear here when the crew needs a decision: a finished video, a licence, a stuck stage." />
        ) : (
          <ul className="grid gap-2">
            {list.data.map((c) => (
              <li key={c.id}>
                <button type="button" onClick={() => setSelected(c.id)} aria-current={selected === c.id} className="w-full rounded-ctl border border-edge bg-glass p-2 text-left hover:bg-glass-hi">
                  <span className="flex flex-wrap items-center gap-2"><Chip tone={statusTone(c.state)}>{c.state}</Chip><span className="text-xs text-fg-faint">{KIND_LABEL[c.kind] ?? c.kind}</span></span>
                  <span className="mt-1 block text-sm text-fg">{c.title}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <GlassPanel blur={false} className="min-h-40 p-4">
        {selected === null ? <p className="text-sm text-fg-dim">Choose a card to read its evidence.</p> : <CardDetail key={selected} id={selected} onChanged={() => void list.refetch()} />}
      </GlassPanel>
    </div>
  );
};
