/**
 * PanelFlow Studio — Headless Timeline Engine
 * High-precision, zero-drift playback clock matching the @xzdarcy/timeline-engine API
 * Directly drives the WebGPU viewport and React playhead via requestAnimationFrame
 */

export type TimelinePlayState = "playing" | "paused";

export type TimelineEngineEvent =
  | "play"
  | "paused"
  | "setTimeByTick"
  | "seek"
  | "rateChange"
  | "durationChange";

export type TimelineEngineListener = (payload: {
  time: number;
  engine: TimelineEngine;
}) => void;

export interface TimelineEngineOptions {
  duration?: number;
  fps?: number;
  playRate?: number;
}

const scheduleTick =
  typeof requestAnimationFrame !== "undefined"
    ? requestAnimationFrame
    : (cb: (time: number) => void) =>
        (setTimeout(() => cb(Date.now()), 16) as unknown as number);

const cancelTick =
  typeof cancelAnimationFrame !== "undefined"
    ? cancelAnimationFrame
    : (id: number) => clearTimeout(id);

export class TimelineEngine {
  private _currentTime: number = 0;
  private _duration: number = 0;
  private _fps: number = 30;
  private _playRate: number = 1.0;
  private _playState: TimelinePlayState = "paused";
  private _rafId: number | null = null;
  private _lastTimestamp: number = 0;
  private _listeners: Map<TimelineEngineEvent, Set<TimelineEngineListener>> = new Map();

  constructor(options?: TimelineEngineOptions) {
    if (options?.duration !== undefined) this._duration = Math.max(0, options.duration);
    if (options?.fps !== undefined) this._fps = Math.max(1, options.fps);
    if (options?.playRate !== undefined) this._playRate = Math.max(0.1, options.playRate);
  }

  public get isPlaying(): boolean {
    return this._playState === "playing";
  }

  public get playState(): TimelinePlayState {
    return this._playState;
  }

  public get currentTime(): number {
    return this._currentTime;
  }

  public get duration(): number {
    return this._duration;
  }

  public get fps(): number {
    return this._fps;
  }

  public get playRate(): number {
    return this._playRate;
  }

  public setDuration(duration: number): void {
    const next = Math.max(0, duration);
    if (this._duration !== next) {
      this._duration = next;
      if (this._currentTime > next) {
        this.setTime(next);
      }
      this.emit("durationChange");
    }
  }

  public setPlayRate(rate: number): void {
    const next = Math.max(0.1, Math.min(8.0, rate));
    if (this._playRate !== next) {
      this._playRate = next;
      this.emit("rateChange");
    }
  }

  public setTime(time: number, isSeek: boolean = true): void {
    const clamped = Math.max(0, Math.min(this._duration, time));
    if (Math.abs(this._currentTime - clamped) > 1e-5) {
      this._currentTime = clamped;
      this.emit("setTimeByTick");
      if (isSeek) {
        this.emit("seek");
      }
    }
  }

  public play(): void {
    if (this._playState === "playing") return;
    if (this._currentTime >= this._duration && this._duration > 0) {
      // Loop or restart from beginning if at the end
      this._currentTime = 0;
    }
    this._playState = "playing";
    this._lastTimestamp = (typeof performance !== "undefined" ? performance.now() : Date.now());
    this.emit("play");
    this._startLoop();
  }

  public pause(): void {
    if (this._playState === "paused") return;
    this._playState = "paused";
    this._stopLoop();
    this.emit("paused");
  }

  public toggle(): void {
    if (this.isPlaying) {
      this.pause();
    } else {
      this.play();
    }
  }

  public on(event: TimelineEngineEvent, listener: TimelineEngineListener): () => void {
    if (!this._listeners.has(event)) {
      this._listeners.set(event, new Set());
    }
    this._listeners.get(event)!.add(listener);
    return () => this.off(event, listener);
  }

  public off(event: TimelineEngineEvent, listener: TimelineEngineListener): void {
    this._listeners.get(event)?.delete(listener);
  }

  public dispose(): void {
    this.pause();
    this._listeners.clear();
  }

  private emit(event: TimelineEngineEvent): void {
    const list = this._listeners.get(event);
    if (!list) return;
    for (const listener of list) {
      try {
        listener({ time: this._currentTime, engine: this });
      } catch (e) {
        console.error(`[TimelineEngine] Error in ${event} listener:`, e);
      }
    }
  }

  private _startLoop(): void {
    if (this._rafId !== null) return;

    const tick = (now: number) => {
      if (this._playState !== "playing") {
        this._rafId = null;
        return;
      }

      const deltaSec = ((now - this._lastTimestamp) / 1000.0) * this._playRate;
      this._lastTimestamp = now;

      // Advance clock with rational clamp
      const nextTime = this._currentTime + deltaSec;

      if (nextTime >= this._duration) {
        this._currentTime = this._duration;
        this.emit("setTimeByTick");
        this.pause();
        return;
      }

      this._currentTime = nextTime;
      this.emit("setTimeByTick");

      this._rafId = scheduleTick(tick);
    };

    this._rafId = scheduleTick(tick);
  }

  private _stopLoop(): void {
    if (this._rafId !== null) {
      cancelTick(this._rafId);
      this._rafId = null;
    }
  }
}
