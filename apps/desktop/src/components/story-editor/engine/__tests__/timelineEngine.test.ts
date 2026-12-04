import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { TimelineEngine } from "../timelineEngine.ts";

describe("TimelineEngine Headless Playback Controller", () => {
  it("initializes with correct defaults and clamped bounds", () => {
    const engine = new TimelineEngine({ duration: 15.0, fps: 30, playRate: 1.0 });
    assert.equal(engine.duration, 15.0);
    assert.equal(engine.fps, 30);
    assert.equal(engine.playRate, 1.0);
    assert.equal(engine.currentTime, 0.0);
    assert.equal(engine.isPlaying, false);

    // Seeking within bounds
    engine.setTime(7.5);
    assert.equal(engine.currentTime, 7.5);

    // Seeking beyond bounds clamps to duration
    engine.setTime(25.0);
    assert.equal(engine.currentTime, 15.0);

    // Seeking below zero clamps to 0
    engine.setTime(-5.0);
    assert.equal(engine.currentTime, 0.0);
  });

  it("subscribes and emits events on time updates", () => {
    const engine = new TimelineEngine({ duration: 10.0 });
    let tickCount = 0;
    let lastTime = -1;

    const unsubscribe = engine.on("setTimeByTick", ({ time }) => {
      tickCount++;
      lastTime = time;
    });

    engine.setTime(3.2);
    assert.equal(tickCount, 1);
    assert.equal(lastTime, 3.2);

    engine.setTime(5.0);
    assert.equal(tickCount, 2);
    assert.equal(lastTime, 5.0);

    unsubscribe();
    engine.setTime(8.0);
    // Should not trigger after unsubscribe
    assert.equal(tickCount, 2);
    assert.equal(lastTime, 5.0);
  });

  it("handles play, pause, toggle and duration changes", () => {
    const engine = new TimelineEngine({ duration: 20.0 });
    let played = false;
    let paused = false;

    engine.on("play", () => { played = true; });
    engine.on("paused", () => { paused = true; });

    engine.play();
    assert.equal(engine.isPlaying, true);
    assert.equal(played, true);

    engine.pause();
    assert.equal(engine.isPlaying, false);
    assert.equal(paused, true);

    engine.toggle();
    assert.equal(engine.isPlaying, true);

    engine.setDuration(12.0);
    assert.equal(engine.duration, 12.0);

    engine.dispose();
    assert.equal(engine.isPlaying, false);
  });
});
