import React from "react";
import { Button, Chip, ErrorState, Field, GlassPanel, Input, Select, Skeleton } from "@panelflow/ui-v2";
import { CloudProviderForm } from "./CloudProviderForm";
import { RoutingForm } from "./RoutingForm";
import { providerOptions } from "./settingsModels";
import { useCloudLLM, useGlobalLLM, useLLMProviders } from "./settingsQueries";

interface AiStudioSettingsSnap {
  agy_enabled: boolean;
  agy_model: string;
  opencode_enabled: boolean;
  opencode_model: string;
  opencode_has_key?: boolean;
  sdk_has_key: boolean;
  unified_has_key: boolean;
  unified_preset: string;
  antigravity_cli?: { installed?: boolean; signed_in_profile?: boolean; models?: { id: string; label?: string }[] };
  opencode_cli?: { installed?: boolean; auth_configured?: boolean; models?: { id: string; label?: string }[] };
}

const SubscriptionsAndUnifiedKeyPanel: React.FC = () => {
  const [snap, setSnap] = React.useState<AiStudioSettingsSnap | null>(null);
  const [sdkKey, setSdkKey] = React.useState("");
  const [opencodeKey, setOpencodeKey] = React.useState("");
  const [unifiedKey, setUnifiedKey] = React.useState("");
  const [unifiedPreset, setUnifiedPreset] = React.useState("freellmapi_local");
  const [statusMsg, setStatusMsg] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  const load = React.useCallback(async () => {
    try {
      const r = await fetch("/api/ai-studio/settings");
      if (!r.ok) return;
      const d = (await r.json()) as AiStudioSettingsSnap;
      setSnap(d);
      if (d.unified_preset) setUnifiedPreset(d.unified_preset);
    } catch {
      // Engine offline or mocked in unit test harness
    }
  }, []);

  React.useEffect(() => { void load(); }, [load]);

  const autoConfigure = async () => {
    setBusy(true);
    setStatusMsg("Detecting installed CLI subscriptions & gateways...");
    try {
      const r = await fetch("/api/ai-studio/auto-configure", { method: "POST" });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const d = await r.json();
      if (d.settings) setSnap(d.settings);
      const changes = Array.isArray(d.summary?.changes) ? d.summary.changes : [];
      setStatusMsg(changes.length ? `Configured: ${changes.join(", ")}` : "All detected subscriptions & providers are ready.");
    } catch (e) {
      setStatusMsg(e instanceof Error ? e.message : "Auto-configure failed.");
    } finally {
      setBusy(false);
    }
  };

  const saveAll = async () => {
    setBusy(true);
    setStatusMsg(null);
    try {
      const body: Record<string, unknown> = {
        agy_enabled: Boolean(snap?.agy_enabled),
        agy_model: snap?.agy_model || "gemini-4-hydrogen-high",
        opencode_enabled: Boolean(snap?.opencode_enabled),
        opencode_model: snap?.opencode_model || "freellmapi/auto",
        unified_preset: unifiedPreset,
      };
      if (sdkKey.trim()) body.sdk_key = sdkKey.trim();
      if (opencodeKey.trim()) body.opencode_key = opencodeKey.trim();
      if (unifiedKey.trim()) body.unified_key = unifiedKey.trim();
      const r = await fetch("/api/ai-studio/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const upd = (await r.json()) as AiStudioSettingsSnap;
      setSnap(upd);
      setSdkKey("");
      setOpencodeKey("");
      setUnifiedKey("");
      setStatusMsg("Saved Antigravity, OpenCode, SDK & Unified Key settings.");
    } catch (e) {
      setStatusMsg(e instanceof Error ? e.message : "Failed to save settings.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <GlassPanel blur={false} className="grid grid-cols-1 gap-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="font-display text-sm font-semibold text-fg">Subscriptions, OpenCode, SDK &amp; Unified Key</h2>
          <p className="text-xs text-fg-dim">Connect your Antigravity subscription, OpenCode CLI/Zen, Gemini SDK, and Unified Free LLM API key for AI Studio &amp; Crew agents.</p>
        </div>
        <Button variant="secondary" size="sm" disabled={busy} onClick={() => void autoConfigure()}>Auto-Detect Subscriptions</Button>
      </div>

      {snap && (
        <div className="flex flex-wrap gap-2">
          <Chip tone={snap.agy_enabled && snap.antigravity_cli?.installed ? "ok" : "neutral"}>
            Antigravity CLI: {snap.antigravity_cli?.installed ? (snap.agy_enabled ? "Enabled" : "Installed (Off)") : "Not found"}
          </Chip>
          <Chip tone={snap.opencode_enabled && snap.opencode_cli?.installed ? "ok" : "neutral"}>
            OpenCode CLI: {snap.opencode_cli?.installed ? (snap.opencode_enabled ? "Enabled" : "Installed (Off)") : "Not found"}
          </Chip>
          <Chip tone={snap.opencode_has_key ? "ok" : "neutral"}>OpenCode Key: {snap.opencode_has_key ? "Stored" : "None"}</Chip>
          <Chip tone={snap.sdk_has_key ? "ok" : "neutral"}>SDK Key: {snap.sdk_has_key ? "Stored" : "None"}</Chip>
          <Chip tone={snap.unified_has_key ? "ok" : "neutral"}>Unified Key: {snap.unified_has_key ? "Stored" : "None"}</Chip>
        </div>
      )}

      {snap && (
        <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
          <label className="flex items-center gap-2 text-sm text-fg">
            <input type="checkbox" checked={snap.agy_enabled} onChange={(e) => setSnap({ ...snap, agy_enabled: e.target.checked })} />
            Enable Antigravity Subscription (`agy`)
          </label>
          <label className="flex items-center gap-2 text-sm text-fg">
            <input type="checkbox" checked={snap.opencode_enabled} onChange={(e) => setSnap({ ...snap, opencode_enabled: e.target.checked })} />
            Enable OpenCode Subscription (`opencode`)
          </label>
        </div>
      )}

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Field label="Unified API preset">
          <Select value={unifiedPreset} onChange={(e) => setUnifiedPreset(e.target.value)}>
            <option value="freellmapi_local">Free LLM API (Local :3001)</option>
            <option value="openrouter_free">OpenRouter (475+ Models)</option>
            <option value="opencode_go">OpenCode Go (opencode.ai/zen/go/v1)</option>
            <option value="groq_free">Groq (Fast Free Tier)</option>
            <option value="opencode_zen">OpenCode Zen Gateway</option>
            <option value="custom_openai">Custom OpenAI-Compatible</option>
          </Select>
        </Field>
        <Field label="Unified API key" hint="Write-only encrypted master key synced to Free LLM / Gateway & Cloud config.">
          <Input type="password" autoComplete="off" value={unifiedKey} onChange={(e) => setUnifiedKey(e.target.value)} placeholder="sk-... / FreeLLMAPI key" />
        </Field>
        <Field label="OpenCode API key" hint="Write-only DPAPI key passed as OPENCODE_API_KEY to OpenCode CLI / Zen.">
          <Input type="password" autoComplete="off" value={opencodeKey} onChange={(e) => setOpencodeKey(e.target.value)} placeholder="opencode-... / Zen API key" />
        </Field>
        <Field label="Gemini SDK key" hint="Write-only DPAPI key for google.antigravity SDK (optional when Antigravity Sub is enabled).">
          <Input type="password" autoComplete="off" value={sdkKey} onChange={(e) => setSdkKey(e.target.value)} placeholder="AIza..." />
        </Field>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button variant="primary" size="sm" disabled={busy} onClick={() => void saveAll()}>Save Subscriptions &amp; Keys</Button>
        {statusMsg && <span role="status" className="text-xs text-fg-dim">{statusMsg}</span>}
      </div>
    </GlassPanel>
  );
};

export const ProvidersSection: React.FC = () => {
  const global = useGlobalLLM();
  const info = useLLMProviders();
  const cloud = useCloudLLM();
  const options = global.data ? providerOptions(global.data, info.data ?? []) : [];

  return (
    <div className="grid grid-cols-1 gap-5">
      <SubscriptionsAndUnifiedKeyPanel />

      <GlassPanel blur={false} className="grid grid-cols-1 gap-3 p-4">
        <h2 className="font-display text-sm font-semibold text-fg">Providers</h2>
        {global.isError ? null : !global.data ? <Skeleton className="h-16" /> : (
          <ul className="grid grid-cols-1 gap-2">
            {options.map((option) => (
              <li key={option.id} className="flex items-center gap-3 rounded-ctl border border-edge p-3">
                <span className="min-w-0 flex-1 truncate text-sm font-medium text-fg">{option.name}</span>
                <Chip>{option.local ? "Local" : "Cloud"}</Chip>
                <Chip tone={option.ready ? "ok" : "warn"}>{option.ready ? "Ready" : "Not ready"}</Chip>
              </li>
            ))}
          </ul>
        )}
        {info.isError && <p className="text-xs text-warn">Couldn't load the full provider list, so only configured providers are shown.</p>}
      </GlassPanel>

      {global.isError ? (
        <ErrorState title="Couldn't load routing settings" description="Check that the engine is running, then try again." onRetry={() => void global.refetch()} />
      ) : global.data ? (
        <RoutingForm key={JSON.stringify(global.data)} settings={global.data} options={options} />
      ) : null}

      {cloud.isError ? (
        <ErrorState title="Couldn't load the cloud provider" description="Check that the engine is running, then try again." onRetry={() => void cloud.refetch()} />
      ) : cloud.data ? (
        <CloudProviderForm key={`${cloud.data.provider_type}|${cloud.data.endpoint_url}|${cloud.data.model_name}|${cloud.data.has_api_key}`} config={cloud.data} />
      ) : (
        <Skeleton className="h-48" />
      )}
    </div>
  );
};
