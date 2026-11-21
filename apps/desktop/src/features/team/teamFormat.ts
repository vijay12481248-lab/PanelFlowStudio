import type { Tone } from "@panelflow/ui-v2";

/** Kinds whose answer needs the owner's own words (the engine refuses without them). */
export const NEEDS_STATEMENT: Record<string, string> = {
  public_publish: "approving",
  licence_question: "approving",
  made_for_kids: "either answer",
};

export const KIND_LABEL: Record<string, string> = {
  finished_video: "Finished video",
  model_download: "Model download",
  code_fix: "Code fix",
  spend_over_budget: "Spend over budget",
  public_publish: "Public release",
  made_for_kids: "Made for kids?",
  licence_question: "Licence question",
  stuck_stage: "Stuck stage",
};

export function statusTone(status: string): Tone {
  if (["pass", "done", "approved", "ready"].includes(status)) return "ok";
  if (["fail", "failed", "rejected"].includes(status)) return "bad";
  if (["running", "waiting_manager", "not_verified", "pending", "planned"].includes(status)) return "warn";
  return "neutral";
}

export function when(ts: number | null | undefined): string {
  if (!ts) return "never";
  const s = Math.max(0, Math.floor(Date.now() / 1000 - ts));
  if (s < 120) return `${s}s ago`;
  if (s < 7200) return `${Math.floor(s / 60)}m ago`;
  return `${Math.floor(s / 3600)}h ago`;
}

export function percent(x: number): string {
  return `${(x * 100).toFixed(1)}%`;
}

export const STAGE_KEYS = ["concept", "narration", "pictures", "music", "animation", "assembly", "review", "packaging"] as const;
