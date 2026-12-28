# Optimization Roadmap — Gatekeeper Batch Pipeline

Ordered by measured impact ÷ risk. "Measured" = benchmarked on this machine;
"est." = engineering estimate to be verified by the BENCHMARK_BASELINE
protocol before adoption.

## P0 — Eliminate waste (low risk, immediate)

| # | Change | Evidence / expected gain |
|---|---|---|
| P0‑1 | **Batched TTS** (1–2 runner workers/chapter, Ollama unload first) | **Measured: 157.8s → 86.7s per 6 segments (1.82× synth).** Implemented. |
| P0‑2 | **Incremental voice QA**: transcribe only changed/flagged lines in fix rounds (per‑line cache keyed by wav hash) | QA rounds currently re‑transcribe all lines (80s avg with rounds). Est. fix‑round QA 80s → ~25s. |
| P0‑3 | **Crop + render‑segment cache** in editor: skip `build_crops`/sub‑segment encodes when strip+plan / segment input hashes are unchanged | Reruns and one‑line fixes currently re‑render everything (~106s). Est. rerun of a fixed chapter: seconds. |
| P0‑4 | **Cross‑chapter overlap**: harvest/blur/strip of chapter N+1 during chapter N's GPU stages | Hides ~1 min/chapter of CPU/network time. No quality risk. |

## P1 — Optimize expensive stages (benchmark first)

| # | Change | Expected gain |
|---|---|---|
| P1‑1 | Pre‑blurred background stills per sub‑segment (blur once, loop still) | Render is 76–156s; per‑frame boxblur of a static image is pure waste. Est. render −20–40% (measure). |
| P1‑2 | Editor: skip writing unused `tmp_seg.srt` in ref mode; reuse decoded crop image across sub‑segments (already in‑memory) audit | Small; bundled with P1‑1. |
| P1‑3 | Vision parallelism: Ollama `OLLAMA_NUM_PARALLEL=2` (server restart) or 2 page‑workers | Analyze 71s → est. 35–50s. Must benchmark VRAM (weights shared, KV grows per slot). |
| P1‑4 | Whisper on GPU (`device=cuda, float16`) with CPU fallback | QA clean pass ~25s → est. <10s. Needs ctranslate2 CUDA check. |
| P1‑5 | Harvest scroll wait 600ms → 300ms with capture‑count verification (existing retry covers misses) | Harvest 43s → ~25s. |

## P2 — Architecture (higher complexity, do after P0/P1 measurements)

| # | Change | Notes |
|---|---|---|
| P2‑1 | Single‑process chapter render (one filtergraph, concat filter) replacing ~45–90 ffmpeg spawns | Biggest render‑side structural win; est. render 106s → 40–60s. Keep per‑subseg fallback. |
| P2‑2 | Per‑segment script generation (LLM per 2‑page chunk, coverage enforced by construction) | Kills whole‑chapter script retries; smaller prompts, parallelisable on GPU coordinator. |
| P2‑3 | **Kokoro voice option** (batch synth in one session) — est. voice stage 5–10× faster | **Changes narrator voice identity.** Only with owner approval + re‑render of finished chapters for consistency. Not assumed. |
| P2‑4 | Persistent TTS worker daemons (no respawn between chapters/fix rounds) | Saves ~10s load ×2 workers ×~25 chapter‑rounds. Small after batching; do with P2‑1 if at all. |

## P3 — Storage & hygiene

| # | Change |
|---|---|
| P3‑1 | Content‑hash manifest per workspace (see OPTIMIZATION_ARCHITECTURE cache table) — enables P0‑3 and safe cleanup. |
| P3‑2 | Post‑verification cleanup: delete strip PNGs, render sub‑segments, raw voice takes; keep pages, finals, scripts, QA reports. Recoverable via re‑harvest. Est. −60–70% workspace disk. |
| P3‑3 | Strip as WebP/lossless‑PNG halves intermediate size; measure decode time before adopting. |

## P4 — Scheduling hardening

- GPU coordinator token (vision XOR TTS; NVENC ≤1) with VRAM pre‑flight check.
- Chapter lookahead depth 1; bounded queues; per‑stage timeouts with
  sequential retry (pattern exists in `_batch_synth`).
- Progress log already structured (`ch{n} [stage] ok Xs`); add per‑segment
  timing lines only where needed (avoid hot‑loop logging).

## P5 — Maintainability (only where it pays for performance)

- Split `gatekeeper_batch.py` stage functions behind the symptom‑free
  interfaces they already have, solely to enable the DAG scheduler in P0‑4
  if hand‑rolled overlap becomes error‑prone. No big‑bang refactor.

## Already implemented with measurements (do not redo)

- Batched + dual‑worker TTS, single‑master finishing (voice): synth 1.82×.
- QA name/number normalization (no more regen loops for ASR variants).
- Vision line‑format fallback + incremental per‑page caching.
- Resume markers per stage/segment (no repeated harvest/voice on reruns).
- Merge by stream‑copy concat (no re‑encode).
