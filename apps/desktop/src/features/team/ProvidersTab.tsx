import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@panelflow/api-client";
import type { TeamProfile, TeamProvider } from "@panelflow/api-client";
import { Button, Chip, ErrorState, Field, GlassPanel, Input, Select, Skeleton } from "@panelflow/ui-v2";

const errText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong.");
const KINDS = ["openai_compatible", "openrouter", "anthropic", "gemini"];

/** A key is typed here and sent once. It is never read back: the engine only says whether one is stored. */
const AddProvider: React.FC<{ onSaved: () => void }> = ({ onSaved }) => {
  const [id, setId] = React.useState("");
  const [kind, setKind] = React.useState(KINDS[0]);
  const [endpoint, setEndpoint] = React.useState("");
  const [models, setModels] = React.useState("");
  const [local, setLocal] = React.useState(false);
  const [key, setKey] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => api.teamPutProvider(id.trim(), { kind, endpoint: endpoint.trim(), models: models.split(",").map((m) => m.trim()).filter(Boolean), local, api_key: key.trim() || undefined }),
    onSuccess: () => { setKey(""); setId(""); setEndpoint(""); setModels(""); setError(null); onSaved(); },
    onError: (e) => { setKey(""); setError(errText(e)); },
  });
  return (
    <GlassPanel blur={false} className="grid gap-3 p-3">
      <h3 className="font-display text-sm font-semibold text-fg">Add or update a provider</h3>
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="Name (id)"><Input value={id} onChange={(e) => setId(e.target.value)} placeholder="my-gateway" /></Field>
        <Field label="Kind"><Select value={kind} onChange={(e) => setKind(e.target.value)}>{KINDS.map((k) => <option key={k} value={k}>{k}</option>)}</Select></Field>
        <Field label="Endpoint" hint="https://… (a key is only sent over https or to this computer)"><Input value={endpoint} onChange={(e) => setEndpoint(e.target.value)} /></Field>
        <Field label="Models (comma separated)"><Input value={models} onChange={(e) => setModels(e.target.value)} /></Field>
        <Field label="API key" hint="Write-only: stored encrypted on this computer, never shown again.">
          <Input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} />
        </Field>
        <label className="flex items-center gap-2 self-end text-sm text-fg-dim"><input type="checkbox" checked={local} onChange={(e) => setLocal(e.target.checked)} /> This endpoint runs on this computer</label>
      </div>
      <div><Button variant="primary" disabled={save.isPending || !id.trim() || !endpoint.trim()} onClick={() => save.mutate()}>Save provider</Button></div>
      {error && <p role="alert" className="text-sm text-bad">{error}</p>}
    </GlassPanel>
  );
};

const ProviderRow: React.FC<{ p: TeamProvider }> = ({ p }) => {
  const [result, setResult] = React.useState<string | null>(null);
  const test = useMutation({
    mutationFn: () => api.teamTestProvider(p.provider_id),
    onSuccess: (r) => setResult(r.ok ? `Works (${r.latency_ms} ms)` : `Failed: ${r.error ?? "unknown"}`),
    onError: (e) => setResult(errText(e)),
  });
  return (
    <li className="flex flex-wrap items-center gap-2 rounded-ctl border border-edge p-2">
      <span className="text-sm font-medium text-fg">{p.provider_id}</span>
      <Chip>{p.kind}</Chip>
      <Chip tone={p.has_key ? "ok" : "neutral"}>{p.has_key ? "key stored" : "no key"}</Chip>
      {p.local && <Chip>local</Chip>}
      <span className="text-xs text-fg-faint">{p.endpoint} · {p.models.join(", ") || "no models"}</span>
      <Button size="sm" disabled={test.isPending || p.models.length === 0} onClick={() => test.mutate()}>Test</Button>
      {result && <span role="status" className="text-xs text-fg-dim">{result}</span>}
    </li>
  );
};

const RoleBrain: React.FC<{ profile: TeamProfile; providers: TeamProvider[]; onSaved: () => void }> = ({ profile, providers, onSaved }) => {
  const current = profile.targets[0];
  const value = current ? (current.backend === "gateway" ? `gateway|${current.provider_id}|${current.model}` : `${current.backend}|${current.provider_id ?? ""}|${current.model}`) : "";
  const options = [{ v: "ollama||qwen3.5:9b", label: "Local · ollama qwen3.5:9b" }, ...providers.flatMap((p) => p.models.map((m) => ({ v: `gateway|${p.provider_id}|${m}`, label: `${p.local ? "Local" : "Cloud"} · ${p.provider_id} · ${m}` })))];
  if (current && !options.some((o) => o.v === value)) options.push({ v: value, label: `${current.backend} · ${current.model}` });
  const [error, setError] = React.useState<string | null>(null);
  const save = useMutation({
    mutationFn: (v: string) => {
      const [backend, providerId, model] = v.split("|");
      const target = { backend, model, ...(providerId ? { provider_id: providerId } : {}) };
      const cloud = backend === "gateway" && providers.find((p) => p.provider_id === providerId)?.local === false;
      // Cloud use is explicit both ways: a cloud choice turns it on (after a confirmation), a local choice turns it off.
      if (cloud && !window.confirm("This lets this role's prompts leave your computer (rights-gated material never does). Use this cloud brain?")) return Promise.reject(new Error("Cancelled."));
      return api.teamPutProfile({ ...profile, targets: [target], budget_usd: null, allow_cloud: cloud });
    },
    onSuccess: () => { setError(null); onSaved(); },
    onError: (e) => setError(errText(e)),
  });
  return (
    <li className="flex flex-wrap items-center gap-2 text-sm">
      <span className="w-40 text-fg">{profile.agent_id.replace("_", " ")}</span>
      <Select aria-label={`Brain for ${profile.agent_id}`} className="max-w-xs" value={value} onChange={(e) => save.mutate(e.target.value)} disabled={save.isPending}>
        {options.map((o) => <option key={o.v} value={o.v}>{o.label}</option>)}
      </Select>
      {profile.allow_cloud && <Chip tone="warn">may use cloud</Chip>}
      {error && <span role="alert" className="text-xs text-bad">{error}</span>}
    </li>
  );
};

export const ProvidersTab: React.FC = () => {
  const client = useQueryClient();
  const providers = useQuery({ queryKey: ["team", "providers"], queryFn: () => api.teamProviders() });
  const profiles = useQuery({ queryKey: ["team", "profiles"], queryFn: () => api.teamProfiles() });
  const refresh = () => void client.invalidateQueries({ queryKey: ["team"] });
  if (providers.isError || profiles.isError) return <ErrorState title="Couldn't read the brain settings" description={errText(providers.error ?? profiles.error)} onRetry={() => { void providers.refetch(); void profiles.refetch(); }} />;
  if (!providers.data || !profiles.data) return <Skeleton className="h-32" />;
  return (
    <div className="grid gap-4">
      <ul className="grid gap-2" aria-label="Providers">
        {providers.data.length === 0 && <li className="text-sm text-fg-dim">No cloud providers yet. The crew uses the local model (Ollama) until you add one.</li>}
        {providers.data.map((p) => <ProviderRow key={p.provider_id} p={p} />)}
      </ul>
      <AddProvider onSaved={refresh} />
      <GlassPanel blur={false} className="grid gap-2 p-3">
        <h3 className="font-display text-sm font-semibold text-fg">Brain per role</h3>
        <p className="text-xs text-fg-faint">Choosing a cloud provider lets that role's prompts leave this computer. Rights-gated material never goes to a cloud brain.</p>
        <ul className="grid gap-2">{profiles.data.map((p) => <RoleBrain key={p.agent_id} profile={p} providers={providers.data} onSaved={refresh} />)}</ul>
      </GlassPanel>
    </div>
  );
};
