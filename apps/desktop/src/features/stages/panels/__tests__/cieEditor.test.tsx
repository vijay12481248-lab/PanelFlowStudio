import { mountPage } from "../../../__tests__/pageHarness"; // first: installs jsdom before Radix loads
import React from "react";
import test from "node:test";
import assert from "node:assert/strict";
import { api } from "@panelflow/api-client";
import type { Project } from "@panelflow/shared-types";
import { PanelsStage } from "../PanelsStage";

const project = { id: "p1", title: "Dawn Gate", current_stage: "NORMALIZED", rights_status: "AUTHORIZED_WEB", stale_stages: [] } as unknown as Project;
const page = { id: "pg1", project_id: "p1", sequence: 1, filename: "1.jpg", status: "READY", width: 1920, height: 22000, byte_size: 1000, error_message: null };
const polygon: [number, number][] = [[40, 40], [900, 40], [880, 700], [40, 690]];
const panel = {
  id: "a", project_id: "p1", page_id: "pg1", sequence: 1, page_sequence: 1,
  x: 40, y: 40, width: 860, height: 660, status: "DETECTED", panel_type: "STANDARD",
  confidence: 0.93, detection_method: "CIE_CLASSICAL", reading_direction: "vertical",
  polygon_json: JSON.stringify(polygon), crop_filename: "cie_a.png",
};
const qa = {
  panel_id: "a", state: "AUTO_APPROVE", detection_confidence: 0.93, boundary_quality: 0.95,
  completeness: 0.98, neighbor_contamination: 0, bubble_integrity: 1, duplicate: false,
  order_confidence: 0.98, tile_continuity: 1, reasons: ["pixel checks passed"],
};
const analysis = {
  page: { id: "pg1", sequence: 1, width: 1920, height: 22000, filename: "1.jpg" },
  engine: "cie-1.0", detector: "classical", order: ["a"],
  qa: { page_id: "pg1", state: "REVIEW", panels: [qa], duplicates: [], metrics: { panel_count: 1, auto_approve: 1, review: 0, order_confidence: 0.98, mean_completeness: 0.98, uncovered_content: 0, duplicates: 0 }, notes: [] },
  warnings: [], panels: [{ ...panel, bbox: [40, 40, 860, 660], polygon, crop_mode: "polygon", qa }],
};

const history = { scope: "project", revision: 0, undoCount: 0, redoCount: 0, undoLabel: null, redoLabel: null, canUndo: false, canRedo: false, busy: false, recoveryRequired: false, conflicted: false, fingerprint: "f", error: null };
const text = (d: Document) => d.body.textContent ?? "";
async function until(cond: () => boolean, ms = 4000) { for (let i = 0; i < ms / 25 && !cond(); i++) await new Promise((r) => setTimeout(r, 25)); }

test("CIE mode draws the polygon, shows QA and approves auto candidates through the engine", async () => {
  const approvals: string[] = [];
  Object.assign(api as any, {
    listPages: async () => [page],
    listPanels: async () => [panel],
    listProjectJobs: async () => [],
    getJob: async () => ({ job_id: "j", status: "SUCCEEDED", job_type: "PANEL_DETECTION", progress: 1 }),
    getCachedProjectHistory: () => history,
    getNormalizedPageImageUrl: () => "/page/1.png",
    getPanelImageUrl: () => "/panel/a.png",
    getCiePage: async () => analysis,
    listCieAssets: async () => ({ assets: [], count: 0 }),
    approveCiePanel: async (_project: string, panelId: string) => { approvals.push(panelId); return { panel_id: panelId, status: "APPROVED" }; },
  });

  const view = await mountPage(<PanelsStage project={project} onConfirmed={() => {}} onContinue={() => {}} onOpenStoryEditor={() => {}} />);
  await view.settle();
  await until(() => view.document.querySelectorAll("[data-box-id]").length > 0);

  const toggle = view.document.querySelector('[role="switch"]') as HTMLElement | null;
  assert.ok(toggle, "the Comic Intelligence switch is present");
  await view.click(toggle!);
  await until(() => text(view.document).includes("Auto approved") && view.document.querySelectorAll("[data-polygon-id]").length > 0);

  assert.equal(view.document.querySelectorAll("[data-polygon-id]").length, 1, "the polygon boundary is drawn");
  const select = [...view.document.querySelectorAll("button")].find((button) => (button.getAttribute("aria-label") ?? "").startsWith("Select panel 1"));
  assert.ok(select, "the panel list can select the panel");
  await view.click(select!);
  await until(() => view.document.querySelectorAll("[data-polygon-vertex]").length > 0);
  assert.equal(view.document.querySelectorAll("[data-polygon-vertex]").length, 4, "its vertices are editable handles");
  assert.ok(text(view.document).includes("Comic Intelligence"));
  assert.ok(text(view.document).includes("98%"), "completeness is shown");

  const approve = [...view.document.querySelectorAll("button")].find((button) => button.textContent?.includes("Approve auto candidates"))!;
  await view.click(approve);
  await until(() => approvals.length === 1);
  assert.deepEqual(approvals, ["a"]);
  await view.cleanup();
});
