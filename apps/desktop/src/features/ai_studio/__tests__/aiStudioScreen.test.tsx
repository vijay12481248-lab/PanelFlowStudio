import { mountPage } from "../../__tests__/pageHarness"; // first: installs jsdom before Radix loads
import React from "react";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { matchRoutes } from "react-router";
import { appRoutes } from "../../../app/router";

test("AI Studio route loads the original unified-chat UI while Team and Game Studio stay separate", async () => {
  const aiRoute = matchRoutes(appRoutes, "/ai-studio")!.at(-1)!.route;
  const legacyChatRoute = matchRoutes(appRoutes, "/create/unified-chat")!.at(-1)!.route;
  const teamRoute = matchRoutes(appRoutes, "/team")!.at(-1)!.route;
  const gameRoute = matchRoutes(appRoutes, "/create/game-studio")!.at(-1)!.route;

  assert.ok(aiRoute && legacyChatRoute && teamRoute && gameRoute);
  const { TeamScreen } = await import("../../team/TeamScreen");
  const { GameStudioScreen } = await import("../../game_studio/GameStudioScreen");
  assert.equal((await (teamRoute.lazy!() as any)).Component, TeamScreen);
  assert.equal((await (gameRoute.lazy!() as any)).Component, GameStudioScreen);

  // LegacyScreens imports ChronoFlowScreen (which imports CSS), so verify standalone=1 + panelflow_navigate wiring in source
  const legacySrc = readFileSync(new URL("../../legacy/LegacyScreens.tsx", import.meta.url), "utf8");
  assert.ok(legacySrc.includes('tab="unified-chat"'));
  assert.ok(legacySrc.includes("standalone"));
  assert.ok(legacySrc.includes("onNavigate"));

  const cfSrc = readFileSync(new URL("../../../screens/ChronoFlowScreen.tsx", import.meta.url), "utf8");
  assert.ok(cfSrc.includes("panelflow_navigate"));
  assert.ok(cfSrc.includes("standalone=1"));
});

test("unified_chat.js supports profile switching, isolated chat scope, and agent extension navigation", async () => {
  const ucSrc = readFileSync(
    new URL("../../../../../../engine/chronoflow/static/unified_chat.js", import.meta.url),
    "utf8",
  );
  assert.ok(ucSrc.includes("/api/ai-studio/profiles"));
  assert.ok(ucSrc.includes("ucSwitchProfile"));
  assert.ok(ucSrc.includes("chat_scope_id"));
  assert.ok(ucSrc.includes("_tryHandleAgentExtensionCommand"));
  assert.ok(ucSrc.includes("/create/game-studio"));
  assert.ok(ucSrc.includes('type: "panelflow_navigate"'));

  const htmlSrc = readFileSync(
    new URL("../../../../../../engine/chronoflow/static/index.html", import.meta.url),
    "utf8",
  );
  assert.ok(!htmlSrc.includes('data-tab="unified-chat"'), "AI Studio removed from Video/Image/Audio Studio top bar");
  assert.ok(htmlSrc.includes('id="ucHeaderProfiles"'), "Profile switcher pills present in unified top header");
  assert.ok(htmlSrc.includes('id="ucOpenExtBtn"'), "Extension launch pill present in unified top header");
  assert.ok(htmlSrc.includes("header .nav-tabs:not(#ucHeaderProfiles)") && htmlSrc.includes("header .header-status"), "Standalone AI Studio hides Video/Image/Audio tabs and New video button");

  const shellSrc = readFileSync(new URL("../../../app/AppShell.tsx", import.meta.url), "utf8");
  assert.ok(shellSrc.includes('pathname.startsWith("/ai-studio")'), "AI Studio hides bottom dock via isImmersive");
});
