# Studio Team Plan E: the gates (lean mode)

Branch `studio-team`. Spec sections 8 and 12.4. Roadmap row E. No UI, no model for the loudness/watch/sync rules (T0).
Package `engine/studio_team/gates/`. Tests `tests/unit/studio_team/test_team_gates_*.py`.

## Global constraints
- Never git stash/checkout/reset/push/merge; stage only own files, check `git diff --cached --stat`; trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Do not touch `engine/comfyui/art.py`.
- A gate that cannot run is `not_verified`, never `pass`. A gate never grades by guessing; it lists what it did not check.
- Gates only measure. They never decide an approval. Agents cannot approve or override (reuses `approvals._check_source` + `acting_agent`).
- Reuse: `engine.audio.studio.master.get_standard_spec` (YouTube -14 LUFS, -1 dBTP), `engine.inspector.ImageInspector`, `engine.original.anatomy.text_check.has_stray_text`, `engine.narration.runtime.audio.WhisperStt` (offline, never downloads), `ApprovalStore`.
- Policy text is fetched live and cited (url, fetch date, quote under 15 words); no fetch = `not_verified`. No licence/policy claims from memory.
- Thresholds that are ours (not YouTube's) are named in code as `OUR_*` and in the evidence.

## Files
`schema.py` (GateResult, Redo, `combine`), `loudness.py`, `watch.py`, `sync.py`, `policy.py`, `aggregate.py`, `__init__.py`; small additions to `approvals.py` (`record_override`, ready guard in `decide`).

## Tasks
1. **Schema.** `GateResult(gate_id, status, summary, evidence: dict, redo: list[Redo], not_verified: list[str])`, `Redo(role, what)`, `STATUSES=("pass","fail","not_verified")`, `derive_status(checks)` (fail > not_verified > pass), `to_dict`. Tests: `test_team_gates_schema.py::{test_fail_beats_not_verified, test_empty_checks_is_not_verified, test_roundtrip_dict, test_unknown_status_refused}`.
2. **Loudness.** `measure_audio(path)->dict` (ffmpeg ebur128 I/LRA/true peak, clipped runs via f32 decode), `ducking_depth(voice, music)->dict` (stems), `run_loudness_gate(media, *, voice_stem=None, music_stem=None, has_music=False, tolerance_lu=1.5)->GateResult`. Fail: integrated outside target+-tol, true peak above -1.0, clipped runs. Redo role: `voice_audio`. Ducking needs stems; music without stems = not_verified. Tests `test_team_gates_loudness.py`: good tone passes, loud/clipped fails with numbers, silent not_verified/fail, no audio stream, ducking measured on synthetic stems, music without stems not_verified.
3. **Final watch.** `probe(path)`, `run_watch_gate(video, *, profile, frames=6, workdir, picture_check=None, burned_in_captions=True)->GateResult`. ffprobe (size, duration, fps, audio stream, A/V gap vs `RenderProfile`), `blackdetect`, `freezedetect`, `silencedetect`, N full-resolution frames, injected `picture_check(frames)->list[PictureVerdict]` (default: ImageInspector per frame; text check only when captions are not burned in). Tests `test_team_gates_watch.py`: profile mismatch, black, frozen, silent, clean synthetic passes with fake picture checker, picture defect fails, picture checker error not_verified.
4. **Sync + captions.** `parse_srt`, `run_sync_gate(video_duration, *, srt, script=None, scenes=None, asr=None)->GateResult`. SRT rules (ordered, no overlap, within duration, reading speed), caption text vs script word similarity, scene timing (voice start/end inside picture window), ASR text + start offsets when an ASR callable is given (default `WhisperStt` via `default_asr`, any failure = not_verified). Tests `test_team_gates_sync.py`.
5. **Policy.** `CHECKLIST` (4 items, needle regexes), `fetch_policy(items, *, fetcher, cache_path, now, ttl)`, `run_policy_gate(declarations, *, fetcher=...)->GateResult`. Item pass needs a cited live page AND the declaration; either missing = not_verified; a declaration that says no = fail. Snippet max 12 words. Tests `test_team_gates_policy.py`: fetch failure, needle missing, cache hit, declaration cases, snippet length.
6. **Aggregator + approval card.** `GateReport`, `run_gates(spec, *, runners)`, `submit_for_approval(report, *, store, channel_id, work_order_id)` creating a `finished_video` item with `ready` flag (all gates pass or overridden), `ApprovalStore.record_override(id, gate_ids, reason, source)` (owner source only, reason >= 10 chars, pending only, recomputes `ready`), `decide(approved)` refuses a not-ready finished_video. Tests `test_team_gates_aggregate.py`: any not_verified = not ready, override flips it, agent cannot override, approving not-ready refused, redo/reject still allowed, existing payloads without `ready` unaffected.

## Review focus
Can any path mark ready or approve without owner? Does an unrun check ever read as pass? Are thresholds labelled ours? Policy snippets under 15 words with url + date? Payload size cap on the card.
