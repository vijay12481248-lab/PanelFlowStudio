# Performance Audit — Gatekeeper 1–20 Chapter Review Pipeline

Date: 2026-12-16. Scope: the local pipeline that turns comix.li chapters 1–20
into per‑chapter recap videos (`tools/gatekeeper_batch.py` driving
`tools/manhua_editor_agent.py --style ref`, `tools/voice_qa_agent.py`,
`tools/blur_scanlator_tags.py`, Ollama `qwen3.5:9b`, Qwen3‑TTS clone runner).
Target: ~60‑minute merged video. Current observed throughput: one finished
chapter video (1.9–4.1 min) per ~10–15 min of processing.

## Hardware snapshot (measured on this machine, 2026-12-16)

| Component | Detected |
|---|---|
| GPU | NVIDIA GeForce RTX 5060 Ti, 16311 MiB |
| CPU | AMD Ryzen 7 9700X (8 cores / 16 threads) |
| RAM | 30.8 GiB total |
| Disk free | C: 104 GB, D: 27 GB (models/live tools), E: 54 GB (this repo) |
| GPU idle sample | 3207 MiB used, 3% util, 44 °C, 12.4 W (between stages — not a load measurement) |

Continuous GPU/CPU/RAM utilisation sampling during runs is **not yet
instrumented**; stage wall‑times below come from the pipeline's own stage logs
(`tools/perf_probe.py` aggregates them). Adding `nvidia-smi dmon` sampling is
in the roadmap (BENCHMARK_BASELINE.md).

## Current architecture (stage graph, per chapter)

```
harvest+download (headed Chrome/Playwright, scroll + in-flight capture)
  -> blur Nightsup tags (Windows OCR normal+inverted, cv2 template, PIL blur)
  -> strip build (PIL paste pages into one tall PNG + bands)
  -> vision analysis (Ollama qwen3.5:9b, one call per page -> panels/texts/kind)
  -> script (Ollama text, 1 call + up to 2 validation retries)
  -> voice synth (Qwen3-TTS runner subprocess, clone voice)
       -> atempo stretch -> loudnorm master -> silence trim (ffmpeg x3)
  -> voice QA (faster-whisper `small`, CPU int8, per line; fix rounds re-synth)
  -> render (editor: per-subsegment ffmpeg spawns; zoompan/boxblur/fade CPU
       filters + NVENC encode; music bed mix; loudnorm master)
  -> frame QA (ffmpeg seeks + loudnorm/silencedetect measurements)
  -> merge (concat demuxer, stream copy — no re-encode)
```

ComfyUI and ACE‑Step are **not** in this pipeline's path (music is an existing
bed track mixed at −18 dB in the editor). No image/video generation models are
used; source panels are the input.

## Measured stage times (executed stages only, from batch logs)

| Stage | n | Avg | Min–Max | Class |
|---|---|---|---|---|
| harvest+download | 18 | 43s | 34–64s | network + CPU (browser) |
| blur | 28* | ~7s | 6–9s | CPU (OCR + cv2 + PIL) |
| strip | 28* | ~2s | 1–3s | CPU/IO |
| analyze (vision) | 13 | 71s | 23–109s | GPU (Ollama) |
| script (LLM) | 13 | 52s | 22–79s | GPU (Ollama) |
| voice | 17 | 379s | 243–521s | GPU model-load + decode |
| qa (Whisper) | 3 | 80s | 25–109s | CPU (int8) |
| render | 3 | 106s | 76–156s | CPU filters + NVENC |
| frameqa | 3 | 3s | 2–4s | CPU/IO |

\* blur/strip counts include resumed runs where the stage was mostly cached.
Clean single‑run chapter totals: ch13 = 625s, ch19 = 660s (stage sums, first
batch log); ch2 ≈ 921s including retries/manual patches.

TTS microbenchmark (6 segments, same texts/voice, measured 2026-12-16):
per‑segment subprocess `synth` = 157.8s; runner `batch` (one load) = 105.6s;
dual concurrent batch workers = 86.7s. The batched path is now implemented.

## Resource observations

- **VRAM:** Ollama `qwen3.5:9b` Q4_K_M ≈ 6.5 GB weights (+KV) stays resident
  between analyze/script calls; Qwen3‑TTS (1.7B bf16) ≈ 3.5 GB per worker.
  Vision and TTS never run concurrently in the current design; the batch
  unloads Ollama (`keep_alive=0`) before TTS workers start.
- **Disk:** finished chapter workspace = 274–455 MB (pages ~10 MB, strip
  34–64 MB PNG, crops, per‑subsegment mp4s/wavs, finals 88–163 MB);
  `gatekeeper_ch1` accumulated 1098 MB across v1–v5 renders and backups.
  Merge output ≈ 0.5–2 GB for 20 chapters at current bitrates.
- **Subprocess sprawl (render):** editor spawns one ffmpeg per sub‑segment
  (~45–90 per chapter) plus concat/mix/loudnorm passes; each re‑decodes its
  PNG inputs and re‑runs identical static‑image filters (blur of the same
  background still) on every frame.
- **Rework waste (first batch):** 9 chapters died on vision JSON parse,
  6 on voice‑QA flags after 3 fix rounds, script stats retries — each retry
  re‑ran whole stages. Resume markers (per‑stage files) prevented re‑doing
  harvest/voice for cached segments.

## What is NOT yet measured

Continuous CPU/GPU utilisation, RAM peak, disk throughput, and energy
(wall‑integrated power) — no sampler is wired into the pipeline yet. The
benchmark protocol in BENCHMARK_BASELINE.md specifies how to collect these
(`nvidia-smi dmon`, psutil sampling in perf_probe) before/after each change.
