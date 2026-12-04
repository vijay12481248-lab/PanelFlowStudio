import { mountPage } from "../../__tests__/pageHarness"; // first: installs jsdom before Radix loads
import React from "react";
import test from "node:test";
import assert from "node:assert/strict";
import { api } from "@panelflow/api-client";
import { InboxTab } from "../InboxTab";
import { AutonomousTab } from "../AutonomousTab";
import { BriefsTab } from "../BriefsTab";
import { ProvidersTab } from "../ProvidersTab";
import { TeamScreen } from "../TeamScreen";

const text = (d: Document) => d.body.textContent ?? "";
const button = (d: Document, label: string) => [...d.querySelectorAll("button")].find((b) => b.textContent?.trim() === label) as HTMLButtonElement | undefined;
const A = api as any;

const summary = (over: Record<string, unknown> = {}) => ({ id: 1, kind: "finished_video", title: "Finished video (failed): r.mp4", state: "pending", work_order_id: "w1", requires_human_prompt: false,
  requested_by: "quality_reviewer", created_at: Date.now() / 1000, decision_source: null, blockers: [], ready_effective: true, ...over });
const card = (over: Record<string, unknown> = {}) => ({ ...summary(), payload: { gates: [{ gate_id: "loudness", status: "fail", summary: "-15.9 LUFS, target -14", redo: [{ role: "voice_audio", what: "raise the level" }] }], overrides: [] }, owner_statement: null, note: null, ...over });

function fakeInbox(cards: ReturnType<typeof card>[], decided: unknown[] = []) {
  A.teamInbox = async () => cards.map(({ payload, ...s }) => s);
  A.teamCard = async (id: number) => cards.find((c) => c.id === id);
  A.teamDecide = async (...args: unknown[]) => { decided.push(args); return { ...cards[0], state: "approved" }; };
  A.teamOverride = async () => cards[0];
}

test("the inbox shows a card's gate evidence and keeps Approve off while blocked", async () => {
  fakeInbox([card({ ready_effective: false, blockers: ["quality gates not all passed (override each open gate with a reason)"] })]);
  const view = await mountPage(<InboxTab />);
  await view.settle();
  await view.click(view.document.querySelector("ul button") as Element);
  await view.settle();
  const t = text(view.document);
  assert.ok(t.includes("-15.9 LUFS, target -14") && t.includes("Redo (voice_audio): raise the level") && t.includes("Blocked: quality gates"));
  assert.equal(button(view.document, "Approve")!.disabled, true);
  await view.cleanup();
});

test("a made-for-kids card needs the owner's own words before either answer", async () => {
  const decided: unknown[] = [];
  fakeInbox([card({ id: 7, kind: "made_for_kids", title: "Is r made for kids?", requires_human_prompt: true, payload: { question: "Approve = made for kids. Reject = not." } })], decided);
  const view = await mountPage(<InboxTab />);
  await view.settle();
  await view.click(view.document.querySelector("ul button") as Element);
  await view.settle();
  assert.equal(button(view.document, "Approve")!.disabled, true);
  assert.equal(button(view.document, "Reject")!.disabled, true);
  await view.setValue(view.document.querySelector('input[type="text"], input:not([type])') as HTMLInputElement, "This video is for adults, not kids.");
  assert.equal(button(view.document, "Reject")!.disabled, false);
  await view.click(button(view.document, "Reject")!);
  await view.settle();
  assert.deepEqual(decided[0], [7, "rejected", "This video is for adults, not kids."]);
  await view.cleanup();
});

test("the key field is write-only: password input, cleared after saving, never shown in the list", async () => {
  const saved: any[] = [];
  let provider = { provider_id: "gw", kind: "openai_compatible", endpoint: "https://gw.example.test/v1", models: ["m1"], local: false, has_key: false };
  A.teamProviders = async () => [provider];
  A.teamProfiles = async () => [{ agent_id: "director", tier: 2, targets: [{ backend: "ollama", model: "qwen3.5:9b" }], escalation: [], allow_cloud: false, max_tokens: 2048, budget_usd: null }];
  A.teamPutProvider = async (id: string, body: any) => { saved.push([id, body]); provider = { ...provider, has_key: true }; return provider; };
  const view = await mountPage(<ProvidersTab />);
  await view.settle();
  const key = view.document.querySelector('input[type="password"]') as HTMLInputElement;
  assert.ok(key && key.autocomplete === "off");
  const inputs = [...view.document.querySelectorAll('input:not([type="password"]):not([type="checkbox"])')] as HTMLInputElement[];
  await view.setValue(inputs[0], "gw");
  await view.setValue(inputs[1], "https://gw.example.test/v1");
  await view.setValue(key, "sk-SECRET-VALUE-123");
  await view.click(button(view.document, "Save provider")!);
  await view.settle();
  assert.equal(saved[0][1].api_key, "sk-SECRET-VALUE-123");
  assert.equal((view.document.querySelector('input[type="password"]') as HTMLInputElement).value, "");
  assert.ok(!text(view.document).includes("sk-SECRET-VALUE-123"));
  assert.ok(text(view.document).includes("key stored"));
  assert.ok(view.document.querySelector('select[aria-label="Brain for director"]'));
  await view.cleanup();
});

test("a brief goes to the crew with the chosen channel and topic", async () => {
  const sent: any[] = [];
  A.teamBriefs = async () => [];
  A.teamChannels = async () => [{ id: "c1", name: "My channel", connected: true, configured: true, profile: { look: "stickman", format_targets: ["short_stickman"], default_privacy: "private" } }];
  A.teamSubmitBrief = async (body: any) => { sent.push(body); return { id: "b1", status: "planned", job_id: "j" }; };
  A.teamBrief = async () => ({ id: "b1", channel_id: "c1", template: "short_stickman", status: "planned", error: null, topic: "Lost socks", spec_slug: "x", progress: "0/8", budget_usd: 0, stages: [{ key: "concept", role: "director", status: "pending", attempts: 0, error: null, result: null }], cards: [] });
  const view = await mountPage(<BriefsTab />);
  await view.settle();
  const submit = button(view.document, "Send to the crew")!;
  assert.equal(submit.disabled, true);
  await view.setValue(view.document.querySelector('input:not([type])') as HTMLInputElement, "Lost socks");
  await view.click(button(view.document, "Send to the crew")!);
  await view.settle();
  assert.equal(sent[0].channel_id, "c1");
  assert.equal(sent[0].topic, "Lost socks");
  assert.ok(text(view.document).includes("concept"));
  assert.equal(button(view.document, "Upload as private…"), undefined); // only a finished brief offers it
  await view.cleanup();
});

test("the Team screen opens on the inbox and says how many cards wait", async () => {
  fakeInbox([card()]);
  const view = await mountPage(<TeamScreen />);
  await view.settle();
  assert.ok(text(view.document).includes("1 waiting for you"));
  assert.ok(text(view.document).includes("Finished video"));
  await view.cleanup();
});

test("AutonomousTab launches a single-sentence viral brief and renders agent dialogue", async () => {
  const launched: any[] = [];
  A.teamFrontierStatus = async () => ({
    frontier: { browser_bridge_active: true, open_web_portals: ["chatgpt"], cloud_gateways: [], sdk_configured: false, agy_enabled: false, ready: true },
    local_gpu: { backend: "ollama", model: "qwen3.5:9b", ready: true },
  });
  A.teamBriefs = async () => [];
  A.teamChannels = async () => [];
  A.teamProduceViral = async (body: any) => {
    launched.push(body);
    return { id: "v1", channel_id: "local_studio", spec_slug: "bv1_ai", job_id: "j1", template: "viral_short", prefer_frontier: true, status: "planned" };
  };
  A.teamViralDialogue = async () => ({
    work_order_id: "v1", channel_id: "local_studio", template: "viral_short", status: "running", error: null,
    prompt: "Trending AI coding tools", spec_slug: "bv1_ai", prefer_frontier: true,
    stages: [{ key: "trend_research", role: "producer", status: "done", attempts: 1, error: null, result: null }],
    messages: [{ id: 1, ts: Date.now() / 1000, kind: "task", sender: "producer", recipient: "director", stage_key: "trend_research", subject: "Research trending angles", body: {} }],
    trending_concept: { refined_topic: "AI coding tools at 3AM", chosen_hook: "AI SAID TRUST ME", presentation_format: "relatable_comedy", enjoyable_factors: ["Relatable dev panic"], brain_used: "web_bridge:chatgpt", fallback_from: null },
    concept_summary: { viral_pre_score: 8.8, is_fun_and_watchable: true, brain_used: "web_bridge:chatgpt" },
    review_summary: null, packaging_summary: null,
  });

  const view = await mountPage(<AutonomousTab />);
  await view.settle();
  assert.ok(text(view.document).includes("Frontier: chatgpt"));
  await view.setValue(view.document.querySelector('input:not([type="checkbox"])') as HTMLInputElement, "Trending AI coding tools");
  await view.click(button(view.document, "Launch Autonomous Crew")!);
  await view.settle();
  assert.equal(launched[0].prompt, "Trending AI coding tools");
  assert.equal(launched[0].prefer_frontier, true);
  assert.ok(text(view.document).includes("AI SAID TRUST ME"));
  assert.ok(text(view.document).includes("producer → director"));
  await view.cleanup();
});
