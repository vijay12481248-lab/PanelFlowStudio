import { mountPage } from "../../__tests__/pageHarness"; // first: installs jsdom before Radix loads
import React from "react";
import test from "node:test";
import assert from "node:assert/strict";
import { api } from "@panelflow/api-client";
import { GameStudioScreen } from "../GameStudioScreen";

const text = (d: Document) => d.body.textContent ?? "";
const button = (d: Document, label: string) =>
  [...d.querySelectorAll("button")].find((b) => b.textContent?.trim() === label) as HTMLButtonElement | undefined;

test("GameStudioScreen bootstraps a Godot project and launches the 4-stage pipeline", async () => {
  const created: any[] = [];
  const launched: any[] = [];
  const projects = [
    {
      id: "gp1",
      title: "Shadow Hollow",
      slug: "shadow-hollow",
      root_dir: "E:/Games/ShadowHollow",
      genre: "platformer",
      theme: "mossy ruins",
      style_preset: "fantasy_handpainted",
      platforms: ["windows", "web"],
      monetization: "premium_demo",
      toolkit_source: "E:/GameDevelopment/godot-2d-toolkit",
      seed_brief: "Tight platformer",
      latest_work_order_id: null,
      status: "bootstrapped",
      created_at: 1,
      updated_at: 1,
    },
  ];
  const A = api as any;
  A.gameStudioProjects = async () => projects;
  A.gameStudioCreateProject = async (body: any) => {
    created.push(body);
    return { ...projects[0], id: "gp2", title: body.title };
  };
  A.gameStudioProject = async () => ({
    project: projects[0],
    files: ["project.godot", "src/player.gd"],
    screenshots: [],
    work_order: {
      id: "wo_1",
      status: "running",
      error: null,
      stages: [{ key: "s1_vision", role: "game_director", status: "done", attempts: 1, error: null, result: {} }],
    },
    messages: [],
    stage_reports: {},
  });
  A.gameStudioLaunch = async (id: string, body: any) => {
    launched.push([id, body]);
    return { work_order_id: "wo_2", job_id: "j2", project_id: id, template: "game_build_2d" };
  };

  const view = await mountPage(<GameStudioScreen />);
  await view.settle();
  const body = text(view.document);
  assert.ok(body.includes("2D Game Studio"));
  assert.ok(body.includes("Shadow Hollow"));
  assert.ok(body.includes("s1_vision"));

  await view.click(button(view.document, "Start 4-Stage Company Build")!);
  await view.settle();
  assert.equal(launched.length, 1);
  assert.equal(launched[0][0], "gp1");
  await view.cleanup();
});
