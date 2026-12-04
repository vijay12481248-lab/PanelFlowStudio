import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { SubtitlePillOverlay } from "../SubtitlePillOverlay";
import type { NarrationClip } from "@panelflow/shared-types";

test("SubtitlePillOverlay - returns null when invisible or no clips", () => {
  const htmlInvisible = renderToStaticMarkup(
    <SubtitlePillOverlay narrationClips={[]} playheadSec={1.0} visible={false} />
  );
  assert.equal(htmlInvisible, "");

  const dummyClip: NarrationClip = {
    id: "c1",
    speaker: "Hero",
    text: "Wait! Who goes there?",
    emotion: "NEUTRAL",
    speed: 1,
    status: "READY",
    start_time_sec: 1.0,
    duration_sec: 2.0,
  };

  const htmlNoMatch = renderToStaticMarkup(
    <SubtitlePillOverlay narrationClips={[dummyClip]} playheadSec={0.5} visible={true} />
  );
  assert.equal(htmlNoMatch, "");
});

test("SubtitlePillOverlay - renders dialogue pill when playhead matches clip window", () => {
  const dummyClip: NarrationClip = {
    id: "c1",
    speaker: "Hero",
    text: "Wait! Who goes there?",
    emotion: "ALERT",
    speed: 1,
    status: "READY",
    start_time_sec: 2.0,
    duration_sec: 3.0,
  };

  const html = renderToStaticMarkup(
    <SubtitlePillOverlay narrationClips={[dummyClip]} playheadSec={3.5} visible={true} />
  );

  assert.ok(html.includes("Wait! Who goes there?"), "Dialogue text should be rendered");
  assert.ok(html.includes("Hero:"), "Speaker prefix should be rendered");
  assert.ok(html.includes("data-testid=\"subtitle-pill\""), "Pill container should be present");
});

test("SubtitlePillOverlay - suppresses generic narrator speaker badge", () => {
  const dummyClip: NarrationClip = {
    id: "c2",
    speaker: "Narrator",
    text: "The storm was gathering on the horizon.",
    emotion: "NEUTRAL",
    speed: 1,
    status: "READY",
    start_time_sec: 0.0,
    duration_sec: 5.0,
  };

  const html = renderToStaticMarkup(
    <SubtitlePillOverlay narrationClips={[dummyClip]} playheadSec={1.0} visible={true} />
  );

  assert.ok(html.includes("The storm was gathering on the horizon."));
  assert.ok(!html.includes("Narrator:"), "Generic narrator prefix should be omitted for clean comic caption feel");
});
