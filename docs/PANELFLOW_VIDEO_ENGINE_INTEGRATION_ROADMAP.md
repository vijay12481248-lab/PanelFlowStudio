# PanelFlow Studio — Video Engine Integration Roadmap

**Document ID:** `PF-RDM-005`  
**Version:** 1.1.0 (Updated with Approved Architecture Decisions)  
**Date:** 2026-11-21  
**Status:** Approved Implementation Roadmap  
**Authors:** Lead Agent, Architect Agent, Engineer Agent, QA Agent  
**Target Application:** PanelFlow Studio (Tauri 2 + React + Python FastAPI + SQLite-WAL)

---

## 1. Roadmap Overview & Strategic Objectives

This document establishes the updated seven-milestone engineering roadmap incorporating all three approved architectural decisions:
1. **Single Preview Engine:** Exclusively commit to **In-WebView2 WebGPU Canvas** (zero IPC lag, no airspace issues, sample-accurate frame sync with React timeline).
2. **100% Export/Preview Parity:** A **Unified GPU Motion Compositor** executes identical WGSL shaders for both preview and export. FFmpeg `zoompan` is discarded; FFmpeg is strictly relegated to hardware encoding (`h264_nvenc`) and audio mixdown.
3. **Core Focus First:** **OpenTimelineIO (OTIO) is deferred** to Phase 2, keeping the core roadmap focused strictly on the timeline, preview, and export loop.

```
+-----------------------------------------------------------------------------------+
|                        UPDATED IMPLEMENTATION TIMELINE                            |
|                                                                                   |
|  [M1: WebGPU PoC & Contracts] ---> [M2: Timeline Modernization] ---> [M3: WebGPU] |
|                                                                         │         |
|  [M6: AI Non-Destructive] <--- [M5: GPU NVENC Export]  <--- [M4: Motion & Audio]  |
|            │                                                                      |
|            └─────────────────> [M7: Hardening & Production Release]               |
|                                                                                   |
|  * Note: OpenTimelineIO (OTIO) is deferred to Phase 2 (post-release).            |
+-----------------------------------------------------------------------------------+
```

---

## 2. Phased Implementation Milestones

### Milestone 1: Proof of Concept — WebGPU Canvas & Unified WGSL Ken Burns Shader (Weeks 1–2)

**Goal:** Validate WebGPU hardware acceleration inside Tauri's Microsoft Edge WebView2 on Windows 11 and establish the unified WGSL Ken Burns camera shader.

#### Engineering Deliverables:
1. **WebGPU Viewport Proof of Concept (`apps/desktop/src/components/preview/poc/`):**
   - Initialize a Direct3D 12-backed WebGPU `<canvas>` inside Tauri WebView2.
   - Load high-resolution manga panel textures ($2048 \times 3072$) onto the GPU.
2. **Unified WGSL Motion Shader (`kenburns.wgsl`):**
   - Implement continuous subpixel affine transformations (center X, center Y, zoom $z \ge 1.0$, rotation).
   - Implement smooth easing curves (`SMOOTHSTEP`, `EASE_IN_OUT`, `LINEAR`).
   - Implement bicubic/Lanczos texture filtering to guarantee zero subpixel stepping jitter during slow pans.
3. **Tauri Rust Audio Waveform Helper (`apps/desktop/src-tauri/src/media/waveform.rs`):**
   - Port Clypra's native Rust Peak+RMS audio waveform generator into `src-tauri`.
   - Expose Tauri IPC command: `cmd_generate_waveform_peaks(path: String, bins: u32) -> Result<Vec<f32>, String>`.

#### Acceptance Criteria & QA Gate:
- [ ] WebGPU initializes cleanly on the RTX 5060 Ti via WebView2 without console warnings or fallback to software rendering.
- [ ] Ken Burns pan across a 4K manga panel runs at constant 60 FPS in the preview canvas with **zero visible stepping or jitter**.
- [ ] Clypra-derived Rust waveform extractor generates 1,000 peak bins for a 2-minute dialogue WAV in $<30\text{ ms}$.

---

### Milestone 2: Timeline Modernization & Headless Engine Binding (Weeks 3–4)

**Goal:** Modularize PanelFlow's 2,615-line `StoryEditorTimeline.tsx` into a high-performance multi-track timeline component using `@xzdarcy/react-timeline-editor` bound to the WebGPU viewport.

#### Engineering Deliverables:
1. **Headless Engine Integration:**
   - Integrate `@xzdarcy/timeline-engine` to control the playhead cursor, time scrubbing, and playback loop.
   - Connect engine tick events directly to the WebGPU viewport's `requestAnimationFrame` loop.
2. **Modular Track Sub-Components (`apps/desktop/src/components/story-editor/tracks/`):**
   - `VisualTrack.tsx`: Illustrated manga panels, crop regions, and still-image layer strips.
   - `Layer2Track.tsx`: Speech balloons, character cutouts, and visual stickers.
   - `NarrationTrack.tsx`: Authoritative speech intervals with linked script segment IDs.
   - `MotionFXTrack.tsx`: Camera pan/zoom indicators, Ken Burns presets, and transition badges.
   - `MusicTrack.tsx`: Background music loop bed with visual $-8\text{ dB}$ ducking envelopes.
   - `SfxTrack.tsx`: Impact stingers and atmospheric sound effect cues.
3. **Timeline Interactions:**
   - Frame-accurate snapping, trimming, splitting at playhead, ripple deletion, and multi-track drag-and-drop.
   - Full Undo/Redo integration via PanelFlow's `@panelflow/history` package.

#### Acceptance Criteria & QA Gate:
- [ ] 500+ timeline clips render smoothly at 60 FPS during horizontal zoom and rapid scroll.
- [ ] Scrubbing the timeline slider updates the WebGPU preview canvas in the **exact same animation frame tick with zero IPC latency**.
- [ ] Monolithic `StoryEditorTimeline.tsx` reduced from 2,615 lines to $<400$ lines of high-level orchestrator code.

---

### Milestone 3: Full In-WebView2 WebGPU Interactive Preview Engine (Weeks 5–6)

**Goal:** Implement the complete real-time preview pipeline inside the desktop webview, supporting background canvas fills, transitions, and contrast subtitle pills.

#### Engineering Deliverables:
1. **Background Fill Shaders (`backdrop.wgsl`):**
   - Real-time Gaussian duplicate-blur shader (CSS-equivalent sigma normalized to canvas height).
   - Edge-stretch and multi-stop linear gradient fills.
2. **Transition Shaders:**
   - Real-time WGSL transitions: `CROSS_DISSOLVE`, `FADE_TO_BLACK`, `FADE_FROM_BLACK`, and `SLIDE_IN`.
3. **Contrast Dialogue Subtitle Pills (`pill.wgsl`):**
   - Live rendering of safe-area dialogue text inside semi-transparent dark rounded pills.
4. **Camera Bounds Validator:**
   - Subpixel bounding-box checks preventing empty canvas margins or letterbox bleed during pan/zoom.

#### Acceptance Criteria & QA Gate:
- [ ] Real-time playback achieves steady 60 FPS at 1080p preview resolution on the RTX 5060 Ti.
- [ ] All React UI elements (inspection tooltips, layer drag handles, dropdowns) overlay the WebGPU canvas without Z-order clipping or airspace flicker.
- [ ] Zero memory leaks during 30 minutes of continuous playback and rapid timeline seeking.

---

### Milestone 4: Audio Synchronization & Real-Time Preview Ducking (Weeks 7–8)

**Goal:** Synchronize multi-track audio playback with the WebGPU preview canvas and implement real-time dialogue ducking.

#### Engineering Deliverables:
1. **Web Audio Preview Mixer (`useAudioPreviewMixer.ts`):**
   - Multi-track Web Audio API mixer playing narration, background music, and sound effects.
   - Real-time speech-triggered $-8\text{ dB}$ music ducking matching PanelFlow's backend `AudioMixer` ($0.25\text{s}$ attack, $0.40\text{s}$ release).
2. **Narration-to-Scene Alignment:**
   - Synchronize Whisper-transcribed audio timestamps with visual scene cuts.
   - Dynamic ripple editing: adjusting dialogue length automatically shifts downstream scene boundaries.
3. **Keyframe Motion Inspector:**
   - Interactive bezier curve inspector for fine-tuning camera easing and layer opacity.

#### Acceptance Criteria & QA Gate:
- [ ] Background music ducks by exactly $8\text{ dB}$ whenever dialogue is active during preview.
- [ ] Audio and video maintain sample-accurate sync across a 10-minute continuous playback test.
- [ ] Zero audio pops or clicks during scrubbing or rapid playhead seeking.

---

### Milestone 5: Unified GPU Export Compositor & FFmpeg NVENC Pipe (Weeks 9–10)

**Goal:** Achieve 100% export/preview parity and $>5\text{x}$ real-time rendering speed by running the identical WGSL shader pipeline for offscreen export, piping frames to FFmpeg NVENC.

#### Engineering Deliverables:
1. **Offscreen GPU Export Rasterizer:**
   - Render engine executes the **identical WGSL shader suite** on an offscreen render target at full export resolution (1080p or 4K).
   - Deterministic rational clock stepping: iterates through frames $f = 0, 1, \dots, N-1$ with rational interval $\Delta t = 1/\text{fps}$.
2. **Streaming Frame Pipe to FFmpeg:**
   - Streams raw uncompressed RGB byte buffers directly into `ffmpeg.exe` via `stdin` pipe:
     ```bash
     ffmpeg.exe -y -f rawvideo -vcodec rawvideo -s 1920x1080 -pix_fmt rgb24 -r 30 -i - \
                -i mixed_audio.wav \
                -c:v h264_nvenc -preset p6 -tune hq -cq 19 -pix_fmt yuv420p \
                -c:a aac -b:a 192k -shortest -movflags +faststart \
                output.mp4
     ```
3. **Complete Elimination of FFmpeg `zoompan`:**
   - FFmpeg performs zero visual filtering; all compositing, pan/zoom, and transitions are rendered by the GPU motion compositor.
4. **Vertical Shorts / Reels Preset (9:16):**
   - 1080x1920 export mode with smart pan-and-scan and dynamic subtitle scaling.

#### Acceptance Criteria & QA Gate:
- [ ] **100% Export/Preview Parity Verified:** Multi-point frame comparison proves exported MP4 frames are visually identical to the WebGPU preview canvas.
- [ ] Export speed exceeds $>5\text{x}$ real-time on the RTX 5060 Ti (a 10-minute 1080p video renders in $<120\text{ seconds}$).
- [ ] Post-render audit (`RenderValidator`) confirms zero pure-black frames, exact frame count, and perfect A/V sync.

---

### Milestone 6: AI-Assisted Programmatic Editing & Non-Destructive Reconciliation (Weeks 11–12)

**Goal:** Empower AI agents to assemble, edit, and restyle complete timelines without destroying manual human adjustments.

#### Engineering Deliverables:
1. **Programmatic Editing API (`engine/api/routers/timeline_ai.py`):**
   - Endpoints allowing AI agents to auto-sequence panels, apply intelligent Ken Burns motion to character faces/speech bubbles, and align narration.
2. **Three-Way Non-Destructive Reconciliation:**
   - Detects manual human edits (custom crop, trimmed clip, custom volume).
   - When an AI agent restyles or updates a script beat, downstream timestamps ripple while human keyframes and layer overrides remain intact.
3. **Core Stabilization:**
   - OpenTimelineIO (OTIO) is formally deferred to Phase 2, keeping all engineering effort focused on optimizing the core loop.

#### Acceptance Criteria & QA Gate:
- [ ] An AI agent can generate a full 3-minute motion-comic timeline from raw panels and script in $<5\text{ seconds}$.
- [ ] Updating narration audio for Scene 2 ripples Scene 3–10 timings without overwriting manual Ken Burns keyframes on Scene 2.
- [ ] Full project serializes and reloads cleanly from SQLite without data loss.

---

### Milestone 7: Automated QA, Stress Testing & Production Hardening (Weeks 13–14)

**Goal:** Comprehensive end-to-end testing, memory leak profiling, installer packaging, and licensing compliance auditing.

#### Engineering Deliverables:
1. **End-to-End Playwright Desktop Test Suite:**
   - Automated UI tests validating timeline drag-and-drop, playhead scrubbing, scene splitting, and export triggering.
2. **Long-Running Stress & Memory Profiling:**
   - Continuous 24-hour test rendering 50 consecutive 15-minute 1080p episodes.
   - Verify GPU VRAM remains stable without leaking when ComfyUI, Ollama, and FFmpeg NVENC run concurrently.
3. **Packaging & Licensing Compliance Verification:**
   - Package standalone Windows installer via Tauri 2 (`.msi`).
   - Audit bundled third-party notices ensuring 100% compliance with MIT and LGPL process-isolation requirements.

#### Acceptance Criteria & QA Gate:
- [ ] 0 memory leaks across 50 consecutive render cycles (VRAM and RAM return to baseline).
- [ ] Windows 11 installer packages cleanly without external manual dependency downloads.
- [ ] Full test suite passes 100% on clean Windows 11 test machine.

---

## 3. Implementation Risk Management Matrix

| Risk Description | Impact | Probability | Mitigation Strategy |
|---|---|---|---|
| **WebGPU Direct3D 12 Context Loss** | WebView2 canvas crashes on driver update or GPU reset. | Low | Implement WebGPU `device.lost` event listener that re-creates textures and restores shader pipelines seamlessly. |
| **High-Resolution Manga Texture Memory** | 100+ uncompressed manga panels in a project exhaust GPU VRAM. | Medium | Implement an LRU GPU texture cache: only panels within a $\pm 10\text{ second}$ window of the playhead remain resident in VRAM. |
| **Simultaneous VRAM Contention** | ComfyUI, Ollama, and NVENC contend for the 16 GB VRAM on the RTX 5060 Ti. | Medium | PanelFlow's durable `JobManager` enforces GPU job gates: hold export jobs until AI generation models release VRAM. |
| **Offscreen Frame Pipe Throughput** | Reading 1080p/4K frames from WebGPU offscreen canvas throttles export. | Low | Use double-buffered GPU readback (`createBufferMapped`) to overlap GPU rasterization with stdin pipe writes. |

---

## 4. Next Steps for Milestone 1 Execution

With all three architectural adjustments approved and integrated:
- **Milestone 1 is ready for execution**:
  1. Initialize WebGPU `<canvas>` inside Tauri WebView2.
  2. Implement the subpixel `kenburns.wgsl` motion shader.
  3. Port Clypra's Rust Peak+RMS audio waveform generator into `src-tauri`.
  4. Establish bidirectional data contracts between `VisualTimeline` JSON and the frontend state.
