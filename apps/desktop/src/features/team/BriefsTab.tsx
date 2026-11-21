import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@panelflow/api-client";
import { Button, Chip, EmptyState, ErrorState, Field, GlassPanel, Input, Select, Skeleton } from "@panelflow/ui-v2";
import { statusTone, when } from "./teamFormat";

const errText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong.");

const Board: React.FC<{ id: string }> = ({ id }) => {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["team", "brief", id], queryFn: () => api.teamBrief(id), refetchInterval: 4000 });
  const [message, setMessage] = React.useState<string | null>(null);
  const [confirmUpload, setConfirmUpload] = React.useState(false);
  const upload = useMutation({
    mutationFn: () => api.teamUploadPrivate(id),
    onSuccess: (r) => { setMessage(`Uploaded as PRIVATE (video ${r.video_id ?? "?"}). Nothing is public.`); setConfirmUpload(false); void client.invalidateQueries({ queryKey: ["team"] }); },
    onError: (e) => { setMessage(errText(e)); setConfirmUpload(false); },
  });
  if (query.isError) return <ErrorState title="Couldn't read this brief" description={errText(query.error)} onRetry={() => void query.refetch()} />;
  const b = query.data;
  if (!b) return <Skeleton className="h-32" />;
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-display text-base font-semibold text-fg">{b.topic ?? b.template}</h3>
        <Chip tone={statusTone(b.status)}>{b.status.replace("_", " ")}</Chip>
        <span className="text-xs text-fg-faint">{b.progress} stages done</span>
      </div>
      {b.error && <p className="text-sm text-warn">{b.error}</p>}
      <ol className="grid gap-1" aria-label="Stage board">
        {b.stages.map((s) => (
          <li key={s.key} className="flex flex-wrap items-center gap-2 text-sm">
            <Chip tone={statusTone(s.status)}>{s.status}</Chip>
            <span className="text-fg">{s.key}</span>
            <span className="text-xs text-fg-faint">{s.role.replace("_", " ")}{s.attempts > 1 ? ` · ${s.attempts} tries` : ""}</span>
            {s.error && <span className="text-xs text-bad">{s.error}</span>}
          </li>
        ))}
      </ol>
      {b.cards.length > 0 && <p className="text-xs text-fg-faint">Cards: {b.cards.map((c) => `#${c.id} ${c.kind} (${c.state})`).join(", ")}. Decide them in the Inbox.</p>}
      {b.status === "done" && (
        <div className="flex flex-wrap items-center gap-2">
          {!confirmUpload ? (
            <Button onClick={() => setConfirmUpload(true)}>Upload as private…</Button>
          ) : (
            <>
              <span className="text-sm text-fg">Upload this video to YouTube as PRIVATE? It never goes public from here.</span>
              <Button variant="primary" disabled={upload.isPending} onClick={() => upload.mutate()}>Yes, upload privately</Button>
              <Button variant="ghost" onClick={() => setConfirmUpload(false)}>Cancel</Button>
            </>
          )}
        </div>
      )}
      {message && <p role="status" className="text-sm text-fg-dim">{message}</p>}
    </div>
  );
};

export const BriefsTab: React.FC = () => {
  const client = useQueryClient();
  const [selected, setSelected] = React.useState<string | null>(null);
  const list = useQuery({ queryKey: ["team", "briefs"], queryFn: () => api.teamBriefs(), refetchInterval: 5000 });
  const channels = useQuery({ queryKey: ["team", "channels"], queryFn: () => api.teamChannels() });
  const [channel, setChannel] = React.useState("");
  const [topic, setTopic] = React.useState("");
  const [brief, setBrief] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const channelId = channel || channels.data?.[0]?.id || "";
  const submit = useMutation({
    mutationFn: () => api.teamSubmitBrief({ channel_id: channelId, topic: topic.trim(), brief: brief.trim() || undefined }),
    onSuccess: (r) => { setTopic(""); setBrief(""); setError(null); setSelected(r.id); void client.invalidateQueries({ queryKey: ["team", "briefs"] }); },
    onError: (e) => setError(errText(e)),
  });
  return (
    <div className="grid gap-4 md:grid-cols-[minmax(0,20rem)_1fr]">
      <div className="grid content-start gap-3">
        <GlassPanel blur={false} className="grid gap-3 p-3">
          <h3 className="font-display text-sm font-semibold text-fg">New Short</h3>
          <Field label="Channel">
            <Select value={channelId} onChange={(e) => setChannel(e.target.value)}>
              {(channels.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </Select>
          </Field>
          <Field label="Topic" hint="3 to 200 characters. A funny or touching stick-figure Short of about 25 seconds.">
            <Input value={topic} onChange={(e) => setTopic(e.target.value)} />
          </Field>
          <Field label="Extra direction (optional)">
            <Input value={brief} onChange={(e) => setBrief(e.target.value)} />
          </Field>
          <Button variant="primary" disabled={submit.isPending || !channelId || topic.trim().length < 3} onClick={() => submit.mutate()}>Send to the crew</Button>
          <p className="text-xs text-fg-faint">Nothing is published. Uploads are private and need your approval.</p>
          {error && <p role="alert" className="text-sm text-bad">{error}</p>}
        </GlassPanel>
        {list.isError ? <ErrorState title="Couldn't read the briefs" description={errText(list.error)} onRetry={() => void list.refetch()} /> : !list.data ? <Skeleton className="h-16" /> : list.data.length === 0 ? (
          <EmptyState title="No briefs yet" description="Send the first topic above." />
        ) : (
          <ul className="grid gap-2">
            {list.data.map((b) => (
              <li key={b.id}>
                <button type="button" onClick={() => setSelected(b.id)} aria-current={selected === b.id} className="w-full rounded-ctl border border-edge bg-glass p-2 text-left hover:bg-glass-hi">
                  <span className="flex flex-wrap items-center gap-2"><Chip tone={statusTone(b.status)}>{b.status.replace("_", " ")}</Chip><span className="text-xs text-fg-faint">{b.progress} · {when(b.created_at)}</span></span>
                  <span className="mt-1 block text-sm text-fg">{b.topic ?? b.template}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <GlassPanel blur={false} className="min-h-40 p-4">
        {selected === null ? <p className="text-sm text-fg-dim">Choose a brief to see its stage board.</p> : <Board key={selected} id={selected} />}
      </GlassPanel>
    </div>
  );
};
