# Pipeline Bottleneck Report — Gatekeeper Chapters 1–20

Evidence: batch stage logs aggregated by `tools/perf_probe.py` (executed
stages only), TTS microbenchmarks (2026-12-16), and code inspection of
`tools/gatekeeper_batch.py`, `tools/manhua_editor_agent.py`,
`tools/voice_qa_agent.py`, `tools/blur_scanlator_tags.py`.

## Ranked bottlenecks

### B1 — Voice synthesis subprocess churn (was ~55% of chapter time) · MODEL‑LOAD + GPU decode
Per‑segment `runner.py synth` spawned a fresh Python process that imported
torch and reloaded the 1.7B model for every ~10s line. Measured: 157.8s/6
segments. The runner already supports `batch` with a cached clone prompt;
dual concurrent batch workers measured 86.7s/6 (1.82×). **Status: fixed**
(batched + dual‑split + Ollama unload in `_batch_synth`). Residual floor:
autoregressive decode ≈14s per 14s of audio (RTF ≈1.0) — further gains need
a different voice model (owner quality decision, see Roadmap P2‑3).

### B2 — Voice QA fix rounds re‑transcribe everything, re‑synth one‑by‑one
Each QA round re‑ran Whisper over all lines (~25s clean, up to ~109s with
rounds), and each candidate re‑spawning the TTS runner. Fix rounds burned
minutes on name‑ASR variants (Shen/Feichuan/Xuemu spellings, digit↔word
numbers) that are now canonicalised in `norm_words`. Remaining waste:
full‑chapter re‑transcription after a one‑line fix. → Roadmap P0‑2
(incremental QA: only changed lines).

### B3 — Render: per‑subsegment ffmpeg spawns + per‑frame static filters
Editor spawns one ffmpeg per sub‑segment (~3 per script segment, 45–90 per
chapter). The background is a *static* blurred still, yet `boxblur` runs on
every looped frame; `zoompan` re‑scales every frame; each spawn re‑decodes
inputs. Render measured 76–156s/chapter. → Roadmap P1‑2 (pre‑blurred bg
stills cached per segment), P2‑1 (single‑process chapter render).

### B4 — No crop/render caching: full re‑work on every rerun
`build_crops` re‑decodes the 34–64 MB strip PNG and re‑writes every crop on
every editor run, even when strip + crop_plan are unchanged. Render stages
re‑encode unchanged sub‑segments. A one‑line script fix costs a full
re‑render (~2 min) instead of one segment (~5s). → Roadmap P0‑3 (content‑hash
segment/crop cache).

### B5 — Vision analysis strictly sequential per page
71s avg/chapter, one Ollama request at a time. The server serialises
inference by default; parallel slots (`OLLAMA_NUM_PARALLEL`) are untested on
this machine and need a VRAM/throughput benchmark before adoption. → P1‑3.

### B6 — Stage barriers: chapter pipeline is fully sequential
Harvest (network/CPU) waits for the previous chapter's render (GPU), QA
(CPU Whisper) waits for all TTS, render waits for all voice. ~2–3 min/chapter
of disjoint‑resource time is exposed serially. → Roadmap P0‑4 (overlap next
chapter's harvest/blur/strip with current chapter's GPU stages; QA of a
segment while TTS continues).

### B7 — Script LLM retries re‑run the full chapter prompt
Validation failures (coverage/stats) re‑ask with the entire evidence dump
(up to 3× ~30–80s). Mitigated by better prompts; structural fix is
per‑segment generation with coverage enforced by construction. → Roadmap P2‑2.

### B8 — Harvest polling
Headed‑Chrome scroll at 600ms steps: 43s avg. Bounded by lazy‑load capture
verification; tunable to ~300ms with the existing count check. Low priority
(≤20s/chapter saving).

### B9 — Disk intermediates retained forever
Per chapter: pages (~10 MB) + strip PNG (34–64 MB) + crops + ~50–90
subsegment mp4s + voice variants; completed workspaces measured 274–455 MB,
ch1 accumulated 1098 MB over v1–v5. Finals themselves are 88–163 MB at the
current encoder settings. Cleanup policy (keep finals + pages + manifests;
delete strip/subsegments after verification) is P3‑2. No speed impact on the
critical path; protects the 54 GB free on E:.

## Non‑bottlenecks (already efficient)

- Merge: concat demuxer stream‑copy, zero re‑encode.
- Blur: 7s/chapter (OCR is hardware‑accelerated Windows OCR; template pass
  only on OCR misses).
- Strip build: 2s.
- Frame QA: 3s.
- Script/vision model loads: Ollama keeps `qwen3.5:9b` resident across calls.

## Failure‑driven waste (first batch, measured)

16/18 chapters failed first pass: 9× vision JSON parse (fixed: line‑format
fallback + salvage), 6× voice‑QA flags after fix rounds (fixed: QA
normalization + batched candidates), 1× pages‑range unpack (fixed:
normalization). Each failure class wasted the stage time before it — the
resume/marker design prevented full restarts, which is why total programme
time stayed ~5h instead of doubling.
