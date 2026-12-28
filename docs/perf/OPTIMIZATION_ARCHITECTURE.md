# Optimization Architecture — Gatekeeper Batch Pipeline

Goal: same quality gates (voice QA sim ≥0.98, −16 LUFS master, 214–237 wpm,
flush panels, no cover pages, blurred Nightsup tags), materially less wall
time and energy on one RTX 5060 Ti (16 GB) / Ryzen 9700X / 32 GB machine.

## Principles

1. **Measure, then move.** Every change ships with a before/after number on
   the same chapter (see BENCHMARK_BASELINE.md protocol). No speculative
   parallelism.
2. **One GPU‑compute tenant at a time** (vision XOR TTS decode), enforced by a
   simple coordinator token per workspace run; NVENC encode is exempt (separate
   hardware block) but capped at one concurrent encoder.
3. **Cache by content hash.** Every stage output is keyed by its inputs
   (file hashes + parameters + tool/prompt versions). Rebuilds are
   incremental: changing one script line re‑voices one segment and
   re‑renders only affected sub‑segments.
4. **Overlap disjoint resources only.** CPU/network stages (harvest, blur,
   Whisper QA) may run beside GPU stages; GPU stages never overlap each other
   except the measured TTS dual‑worker case.
5. **Resume is a feature, not an accident.** Per‑stage markers + atomic
   writes (temp file + rename) already exist; extend them to per‑segment
   render outputs with hash manifests.

## Proposed stage DAG (per chapter, with cross‑chapter overlap)

```
harvest+download ─┐ (network/CPU, may overlap anything)
blur ─ strip ─────┤
vision (GPU) ─ script (GPU) ─ voice (GPU, 2 workers) ─┬─ QA per segment (CPU Whisper, overlaps next TTS batch)
                                                      └─ render per segment (CPU filters + NVENC, overlaps QA tail)
frameqa ─ merge (copy)
```

Cross‑chapter: while chapter N is in GPU stages, chapter N+1 runs
harvest/blur/strip (CPU/network). Pipeline depth = 1 chapter lookahead,
bounded queues of 1 — no unbounded buffering.

## GPU resource coordinator

Single‑process token with VRAM budget check (`nvidia-smi` query before spawn):

| Tenant | VRAM (measured/est.) | Rule |
|---|---|---|
| Ollama qwen3.5:9b (vision+script) | ~6.5 GB + KV | unload (`keep_alive=0`) before TTS |
| Qwen3‑TTS worker ×2 | ~3.5 GB each | only after Ollama unload; measured fits 16 GB |
| NVENC encode | small surfaces | ≤1 concurrent encoder |
| Whisper | CPU today | GPU mode only after benchmark (Roadmap P1‑4) |

## Caching / incremental design

Manifest per workspace (`manifest.json`): hash per stage output.

| Stage | Cache key | Stored artifact |
|---|---|---|
| pages | chapter id + URL list hash | `pages/` (exists) |
| blurred pages | page bytes + template version | in‑place pages + `blur_report.json` (exists) |
| strip | blurred pages hash | `strip.png` + bands (exists) |
| crops | strip hash + crop_plan hash | `crops/*.png` (add hash check in editor) |
| analysis | page hash + vision prompt version | `agent_analysis.jsonl` (exists, per‑page resume) |
| script | analysis hash + rules version | `agent_script.json` (exists) |
| voice seg | text hash + voice ref hash + temp + stretch params | `voice_final/sXX.wav` (exists, per‑file resume) |
| QA | wav hash + norm version | `qa_report.json` (add per‑line incremental mode) |
| render subseg | crop hash + wav hash + shot + editor version | `render_segments_ref/*.mp4` (add skip-if-hash-matches) |
| chapter final | segment manifest hash | final mp4 (exists) |

## Rendering redesign (Phase 2, after measuring P1 gains)

- Pre‑compute each sub‑segment's blurred background **still** once
  (single‑frame filter → PNG), then loop it — removes per‑frame `boxblur`.
- Then, if profiling still shows process‑spawn overhead dominating, render a
  chapter in one ffmpeg filtergraph (all sub‑segments as inputs, concat
  filter) instead of ~45–90 spawns. Keep the per‑subsegment path as fallback.
- Encoder: keep current NVENC settings (quality‑approved); benchmark preset
  `p1` vs current only with frame‑quality spot checks (no silent downgrade).

## Reliability

- Atomic writes everywhere (tmp + `os.replace`) — partially present; extend
  to render sub‑segments and finals (merge already writes then probes).
- Stage timeouts + one sequential retry for GPU workers (present in batch
  synth); worker health = output‑file existence + duration sanity check.
- Orphan cleanup: kill process tree on stage timeout; delete `.inv_*` and
  temp wavs (present); sweep stale subsegment partials on resume.

## What deliberately does NOT change

- Voice identity (registered clone read by two workers — same model/params
  as the approved per‑segment path, bit‑comparable QA scores).
- Quality gates (QA sim, loudness, pace, coverage validation).
- Stock editor path (non‑ref) — optimizations land in ref mode first.
