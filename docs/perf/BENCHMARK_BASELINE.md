# Benchmark Baseline — Gatekeeper Batch Pipeline

All numbers measured on the target machine (below) from real batch logs and
microbenchmarks run 2026‑12‑16. No synthetic inputs.

## Test configuration

| Item | Value |
|---|---|
| GPU | NVIDIA RTX 5060 Ti, 16311 MiB |
| CPU / RAM | AMD Ryzen 7 9700X (8c/16t) / 30.8 GiB |
| Vision + script model | Ollama `qwen3.5:9b` (Q4_K_M) on :11434 |
| TTS model | Qwen3‑TTS 12Hz‑1.7B‑Base via `D:\Tools\Qwen3-TTS\runner.py`, clone ref `vijay_american.wav` |
| Whisper | faster-whisper `small`, int8, CPU |
| OCR (tag blur) | Windows Media OCR (hardware) + cv2 template |
| Render | `manhua_editor_agent.py --style ref`, NVENC (editor `video_encoder()`), 1920×1080@30 |
| Workload | Gatekeeper chapters 1–20 from comix.li (28–50 pages/chapter) |

## Baseline stage timings (executed stages, `tools/perf_probe.py`)

| Stage | n | Avg | Range |
|---|---|---|---|
| harvest+download | 18 | 43s | 34–64s |
| blur | 28* | 7s | 6–9s |
| strip | 28* | 2s | 1–3s |
| analyze | 13 | 71s | 23–109s |
| script | 13 | 52s | 22–79s |
| voice | 17 | 379s | 243–521s |
| qa | 3 | 80s | 25–109s (incl. fix rounds) |
| render | 3 | 106s | 76–156s |
| frameqa | 3 | 3s | 2–4s |

\* blur/strip n includes resumed runs. Clean single‑run chapter totals
(stage sums): ch13 = 625s, ch19 = 660s (first‑batch log); ch2 ≈ 921s
including retries and manual patches. Extrapolated 20‑chapter programme at
baseline settings: **≈3.5–5 h** for ~60 min of finished video.

## TTS microbenchmark (6 segments, ch11 texts, temp 0.7, measured)

| Mode | Wall time | Notes |
|---|---|---|
| Per‑segment `synth` subprocess (model reload ×6) | 157.8s | baseline |
| Runner `batch` (one load) | 105.6s | 1.49× |
| Dual concurrent batch workers (Ollama unloaded first) | 86.7s | **1.82×** vs baseline |

## Quality baseline (must not regress)

- Voice QA: every shipped line sim ≥ 0.98 after normalization (most 1.00)
- Delivered pace: 212–219 wpm; final master −16.0 to −16.1 LUFS, TP ≤ −6.3 dBTP, LRA ≤ 2.0
- Silence: max gap 0.54s (two TTS breaths per affected chapter), avg ~0.38s
- Frames: no cover/title/credit segments, no top/bottom margins (1080 fill),
  no legible Nightsup tags (17 regions blurred ch1, 19 ch2 by OCR+template)

## Reproduce the baseline

```powershell
# Stage timings + finals inventory + workspace disk (read-only)
.venv\Scripts\python.exe tools\perf_probe.py

# TTS batching benchmark (6 segments, ~5 min incl. both modes)
.venv\Scripts\python.exe gatekeeper_batch\bench_tts.py    # old vs single-batch
.venv\Scripts\python.exe gatekeeper_batch\bench_tts2.py   # dual-worker
```

## After‑optimization protocol (per change)

1. Pick one representative chapter (default: ch13 — shortest clean run,
   existing final for frame comparison).
2. Run the changed stage(s) 3× on identical inputs; report **median**.
3. Sample resources during the run: `nvidia-smi dmon -s pucvmet -d 1`
   (GPU util, VRAM, power) — integrate power over time for energy/video;
   record peak RAM via `perf_probe` extension or Task Manager counters.
4. Quality gate: voice QA sims, loudnorm numbers, and frame spot‑checks must
   match baseline tolerances above; any encoder/preset change needs a
   side‑by‑side frame check before adoption.
5. Record: baseline → optimized, absolute saving, % reduction, speedup,
   peak VRAM delta, energy/video delta. No claim without all five.

## Not yet instrumented (honest gaps)

- Continuous CPU/GPU utilisation and RAM peaks during full runs
- Disk read/write throughput (only final workspace sizes are inventoried)
- Energy per finished video (power sampling protocol defined above, not yet run)
- Per‑subsegment render timing inside the editor (whole‑render stage only)
