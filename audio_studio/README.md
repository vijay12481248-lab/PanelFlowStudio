# PanelFlow Audio Studio (`panotour-audio-mcp`)

AI-first, local-first audio creation & manipulation studio for PanelFlow Studio, built to
`~/Downloads/panotour_audio_studio_agent_spec.md`. Commercial-safe dependencies only
(MIT / Apache-2.0 / BSD / ISC / CC0), non-destructive versioning, and closed-loop acoustic QA.

## Quick start

macOS/Linux (this repo's `.venv`):

```bash
uv pip install --python .venv/bin/python 'mcp[cli]>=1.0,<2' pyloudnorm imageio-ffmpeg
.venv/bin/python -m pytest audio_studio/tests -q          # 17 tests, CPU only, no GPU
.venv/bin/python scripts/run_audio_mcp_server.py          # MCP over stdio (default)
.venv/bin/python scripts/run_audio_mcp_server.py --transport streamable-http --port 8766
```

Windows (owner's PC, PowerShell): same commands with `.venv\Scripts\python.exe`.

## MCP tools (11)

`inspect_project_audio`, `generate_sfx`, `generate_music`, `generate_voice`,
`edit_voice_expression`, `separate_stems`, `edit_audio_clip`, `layer_and_mix`,
`master_and_export`, `evaluate_audio_qc`, `update_audio_asset` — see
`mcp_server/server.py` docstrings for parameters. All errors use the spec §4 contract:
`{error_code, message, recoverable, suggested_action}`.

## Layout (spec §3)

| Spec path | Here |
|---|---|
| `config/models.yaml`, `qa_profiles.yaml` | `config/` (MPS detected on this Mac; ACE-Step = `acestep-v15-sft`, 50 steps — PanelFlow default) |
| `schemas/*.json` | `schemas/` + `manifest.py` validation |
| `mcp_server/` (server + 4 tool modules) | `mcp_server/` (+ `helpers.py`) |
| `engines/` (base + 5 adapters) | `engines/`; ACE-Step wraps PanelFlow's existing provider; others are path-gated |
| `dsp/` cleaner/processor/mixer/looper/master | `dsp/` (+ `io.py`) |
| `qa/` acoustic + CLAP | `qa/` |
| `workspace/` raw/stems/mastered + manifest | `workspace/` (generated audio git-ignored; manifest tracked) |
| `tests/` | `tests/` (DSP pipeline, QA gates, MCP contract) |

## Implementation choices / deviations (honest notes)

- **PyDub & Librosa are not used.** Their roles (trim/fade/gain, loop/zero-crossing analysis)
  are implemented directly with NumPy/SciPy — fewer dependencies, same deterministic behavior.
- **No weights are ever downloaded.** Generation engines report `MODEL_NOT_FOUND`
  (recoverable) until `config/models.yaml` points at a local install/daemon. There is no
  silent mock fallback. Optional extras: `pip install demucs` / `laion-clap` + local checkpoints
  (`[stems]` / `[clap]` in `pyproject.toml`) enable stem separation and CLAP scoring.
- **Stable Audio Open** stays disabled until the owner opts in via
  `engines.stable_audio.enable_stability_community_license` (Stability Community registration).
- **ffmpeg**: export (ogg/mp3) runs the `imageio-ffmpeg` binary as a **separate process**,
  never linked into this code. ⚠️ The bundled binary is a GPLv3 build — before commercial
  *distribution*, verify/replace it with an LGPL-only build (spec Phase 0). WAV I/O (the
  primary path) needs no ffmpeg.
- **Pitch shift** is varispeed resampling (pitch+length change together), labelled as such.
- Spectrogram/QA: LUFS + LRA + 4×-oversampled true peak via PyLoudNorm/NumPy.

## Status vs spec phases

- ✅ Phase 0 — audit done (`config/models.yaml`: MPS Mac; CUDA on owner's RTX PC via same file)
- ✅ Phase 1 — schemas, manifest store, MCP skeleton (stdio + streamable-http), 11 tools
- ✅ Phase 2 — headless DSP, layering, mastering, QA gates (CPU-first, tests pass)
- 🟡 Phase 3 — ACE-Step adapter wired to PanelFlow's provider; Ming-Omni/Voicebox/Step-Audio-EditX/
  Stable-Audio adapters are config-gated (enable when a local install exists)
- 🟡 Phase 4 — composite workflow available by chaining tools; an agent can run
  generate → edit → mix → master → QC → manifest today once an engine is enabled
- ⬜ Phase 5 — browser audition panel (not built; manifest + tools are the same contract it would use)

## License audit

`licensing.py` enforces the allowlist and blocklist (Pedalboard, Audacity, TangoFlux,
ThinkSound, MMAudio weights, HunyuanVideo-Foley, SongGeneration). Every manifest source
must declare an allowlisted license or `update_audio_asset` fails with `LICENSE_BLOCKED`.
