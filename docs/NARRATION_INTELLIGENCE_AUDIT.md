# Narration Intelligence — Phase Zero Audit and Root-Cause Report

**Date:** 2026-12-10
**Scope:** the manhwa review narration workflow of PanelFlow Studio (ingest → panels → OCR → understanding → script → voice → sync → review).
**Nature of this document:** audit only. No production code was modified. Every claim below was read from the repository or measured on this machine; measurements are reproducible with the scripts named in §10.

---

## 0. Executive summary

The project is **not** missing a narration pipeline. It already has two of them, and much of the target architecture exists in a more rigorous form than the brief assumes:

| Brief requirement | Reality in the repo |
| --- | --- |
| Manga visual understanding | Exists and is image-based: per-panel vision call with the crop, sequential context (`engine/narration/steps/perceive.py:134-171`), and per-page vision in the story path (`engine/story/narration.py:450,589`) |
| Character registry | Exists and is persistent per series: `series/<key>/bible.json` with appearance cues, relationships, pronouns, versioned history, owner-visible proposals (v6 for *Magic Emperor*) |
| Scene/beat planning | Exists: windowed beat analysis + merge, story panes, reviews (`engine/narration/steps/understand.py`) |
| Continuity | Partly: series bible + `plot_so_far` + `open_threads` + continuity auditor (`engine/story/continuity.py`) |
| Scriptwriting | Exists with 4 judges, repairs and a review queue (`engine/narration/steps/write.py`, `steps/critique/*`) |
| Voice direction | Marks are generated per line (emotion, energy, rate, pause, emphasis, intent) — `performance.json` of a real run |
| TTS | Qwen3-TTS 1.7B wired in three places, plus Chatterbox, edge-TTS and Kokoro fallbacks |
| Audio QA | Exists: WER vs ASR, clipping, silence, duration, timing (`engine/narration/qa.py`) |
| Narration Studio UI | Exists: `apps/desktop/src/components/narration-studio/` (14 components, ~250 KB) opened from the Story Editor |
| Review/regenerate/approve | Exists: durable jobs, per-line regenerate, approve, stop points, readiness gate |

**And yet the output sounds flat and reads like a caption track.** The real run I audited produced:

> *L002 — “Two maids walk under an archway while discussing a factory fire prediction.”*
> *L007 — “She waves cheerfully to the viewer while radiating a joyful and welcoming smile.”*

41 lines. **41 narrator lines, 0 character lines, 1 voice for all of them.**

So the root causes are not “we need agents”. They are **specific, provable breaks in the chain between the analysis the system already produces and the audio it emits**. Ten of them are listed in §3; the three that matter most:

1. **The emotion/pace direction never reaches Qwen3-TTS.** The installed model is the **Base** variant, whose only API is voice cloning with no instruction channel; and the engine's own `rate`/`emotion` values are silently dropped before the runner (`engine/narration/runtime/audio.py:37-70`, `engine/audio/synthesis.py:398-470`, `D:/Tools/Qwen3-TTS/runner.py:154-190`). **Measured:** rate 0.80 → 4.56 s and rate 1.20 → 4.72 s for the same sentence (a 50 % rate change moved duration by 3.5 %).
2. **Character voice identity collapses into one voice.** Only 4 distinct reference clips exist; the resolver assigns by fuzzy keyword (`any("male") → marcus_male`), so every male character, and in the audited run *the narrator itself*, get the same timbre. Measured: all 41 takes are `voice=marcus`.
3. **The critique gate rewards picture description.** Only the `grounded` judge blocks, and it is graded against `panel_facts` — which are themselves descriptions. Style judges that flagged the caption voice (`voice: “descriptive narration rather than plain, vivid recap”`, `flow: “repeats the same scene details”`) are `warn`-only, so the line ships.

Everything else in the brief (multidimensional emotion, voice-direction library, pronunciation dictionary, selective regeneration, emotional timeline, VRAM budgeting) is either partially present or a genuine gap. §5 maps all nine target agents to their current state and the delta.

---

## 1. Method

Read: all of `engine/narration/**`, `engine/story/{narration,service,visual,continuity,balloon_geometry}.py`, `engine/audio/{synthesis,service}.py`, `engine/llm/**`, `engine/characters/**`, `engine/ocr/**`, `engine/jobs/workflow.py`, `engine/api/routers/{narration,audio}.py`, `apps/desktop/src/components/narration-studio/**`, the installed `qwen_tts` package and the Qwen3-TTS model config.

Ran on this machine:

| Check | Result |
| --- | --- |
| `pytest tests/unit/narration` | **410 passed, 2 failed** — both pre-existing, unrelated (`engine/narration/__main__.py:52` passes an `overrides=` kwarg the factory no longer takes) |
| GPU | RTX 5060 Ti 16 GB, CUDA available |
| Ollama | not running at audit time (the audited run used it; its caches are on disk) |
| Installed TTS model | `D:\models\Qwen3-TTS\Qwen3-TTS-12Hz-1.7B-Base`, `config.json`: `tts_model_type: "base"`, `tts_model_size: "1b7"`, `tokenizer_type: qwen3_tts_tokenizer_12hz`, weights 3.86 GB, README licence **apache-2.0** |
| Voice references | 13 clips in `%LOCALAPPDATA%\PanelFlow Studio\voice_references` (aria ×5, marcus ×4, seraphina ×4), i.e. **3 timbres in 4 pitch variants** |
| Real narration run | `projects/beec8932…/narration/20261124T162244-c1996f` — complete: 41 panels, 41 lines, 41 takes, timeline, sync, QA |
| Controlled TTS probe | `probe_rate_emotion.py` (§10) — rate and emotion levers measured against the real adapter |
| Take pitch/loudness probe | `f0_probe.py` (§10) — 41 takes analysed |

---

## 2. Inventory: what exists, where

### 2.1 Ingest, panels, OCR
- Panel detection / ordering / crops: `engine/imaging/panels/{detector,ordering,smart_slicer,strip_detector,classification}.py`; persisted as `PanelRecord.crop_filename`.
- OCR providers: Windows Media OCR, PaddleOCR, **manga-ocr**, vision-LLM, mock (`engine/ocr/providers/`); registry refuses to fall back to mock text (`registry.py:47-55`) — good.
- Text regions carry `raw_text`, `corrected_text`, `speaker_character_id`, `speaker_assignment_method`, `tail_vector` (`TextRegionRecord`).
- Speech-bubble tail geometry exists and is used by the story path: `engine/story/balloon_geometry.py:10-170` (`detect_balloon_tail_vector`, `resolve_speaker_by_geometry`), called from `engine/story/service.py:125-190, 530-560`.

### 2.2 Understanding
- **Narration compiler (the serious one)** — `engine/narration/compiler.py` orchestrates 8 steps with an appended run log, artifact cache and resume:
  `perceive` (vision, per panel, with the previous panel’s summary as context) → `understand` (windowed beats + scenes, merged; uncertain beats become owner stop points) → `write` (per scene, 3 candidates for the first line) → `critique` (deterministic rules + 4 model judges) → `repair` → `perform` (delivery marks) → `voice` (TTS + ASR alignment) → `timeline` (cut each panel 120 ms before its line, measure sync) → `readiness` gate.
- **Story path (the one the UI’s draft button calls)** — `engine/story/narration.py` “3-tier”: page-level vision → panel-level vision → harmonisation pass; job type `NARRATION_DRAFT` (`engine/jobs/workflow.py:360-454`), endpoint `POST /api/audio/projects/{id}/narration/draft-job`.
- **Narrative IR path** — `engine/story/{models,visual,service,continuity,script/*}.py` with grounding validator, continuity auditor, editorial pass.

Three overlapping implementations of the same job. §3 RC-10.

### 2.3 Character identity
- `SeriesBible` (`engine/narration/bible/store.py`): `id, name, aliases, appearance_cues, role, relationships, catchphrases, pronunciation, pronouns`, versioned, atomic, owner-approved — proposals never auto-apply.
- Face verification for *generated* art exists (`engine/characters/face_verify.py`, InsightFace ArcFace ONNX) — but is **not** used to keep manhwa characters consistent in narration.
- Casting: `engine/narration/casting.py` maps character → voice profile; persists `series/<key>/casting.json`; never overwrites an owner assignment. In the audited run it produced exactly one entry: `narrator → marcus`.

### 2.4 Script and direction
- Writer prompt `engine/narration/prompts/write_scene/v3.md` is already good: “never describe the picture for its own sake”, “never mention panels, images, pages, scenes or the viewer”, banned phrases, speaker-id rules.
- `perform` step emits per line: `emotion, energy(low/med/high), rate(0.9/0.95/1.0), pause_after_ms, emphasis_words, intent`. `engine/narration/steps/perform.py:31-48` maps energy/beat function to rate and pause **in code**.
- Emotion vocabulary is open-ended free text: the audited run used `neutral, curious, matter-of-fact, detached, alert, serene, warm, peaceful, confident, melancholic, mysterious, condemnatory, solemn, tense, tragic, shocked, determined, triumphant, proud, smug, wry, polite curiosity, cheerful devotion, unsettling suspense, sudden, casual, nervous, polite, formal, wistful, manic, pensive, bossy` — 34 labels, no taxonomy, no intensity.

### 2.5 Voice
- Three Qwen3-TTS integrations:
  1. `engine/narration/runtime/audio.py:37-70` — `Qwen3Tts.synth(text, voice, rate)`, **one subprocess per line**.
  2. `engine/audio/synthesis.py` — `LocalSpeechSynthesizer.synthesize_batch`, one batch subprocess, content-addressed cache, emotion→sampler params, falls back edge-TTS→Kokoro.
  3. `engine/studio_audio.py` — the Audio Studio path.
- `D:\Tools\Qwen3-TTS\runner.py` batch mode reads only `id, text, target_path, ref_audio, ref_text, language`.

### 2.6 Sync, QA, review, jobs
- Timeline locking: `engine/narration/steps/timeline.py` (`LEAD_CUT=0.120`, hold 1.2–6.0 s), sync report written to `sync.json`.
- QA: `engine/narration/qa.py` — intelligibility (WER ≤ 15 %), pronunciation, duration, clipping, silence, timing.
- Review: `engine/narration/review.py`, per-line accept/edit/fallback/regenerate, approve → continue job; stop points; `readiness.py` gate.
- Jobs: durable `JobManager`, operation factories in `engine/jobs/workflow.py`, GPU-aware queue.
- API: `engine/api/routers/narration.py` (review queue, run inspector, take audio, cast, line actions, approve) and `engine/api/routers/audio.py` (3-tier draft, plan, harmonise, per-segment synth).
- UI: `apps/desktop/src/components/narration-studio/*`, opened from `screens/StoryEditorScreen.tsx:1212-1250`. Calls the real API; falls back to `MOCK_CHAPTER` when no project is selected (`NarrationStudio.tsx:142-149`).

### 2.7 GPU / resources
- `ModelScheduler` keeps one Ollama model group loaded, bounded concurrency, unload-and-retry on OOM (`engine/narration/runtime/scheduler.py`).
- Global coordination of ComfyUI / Ollama / ACE-Step / Qwen3-TTS residency: `engine/system/resources.py:445`.
- `studio_audio.py` declares `QWEN3_TTS_VRAM_MB = 5000` as an estimate.

---

## 3. Root causes (each with evidence)

### RC-1 — **The installed Qwen3-TTS cannot be directed, and nobody checks** *(severity: critical)*
`config.json` says `tts_model_type: "base"`. In `qwen_tts/inference/qwen3_tts_model.py`:

- `generate_voice_clone` raises unless `tts_model_type == "base"` (l.548).
- `generate_voice_design` (natural-language voice/style instruction) raises unless `"voice_design"` (l.686).
- `generate_custom_voice` (preset speaker + optional `instruct`) raises unless `"custom_voice"` (l.788).
- `generate_voice_clone` has **no** `instruct` parameter and no emotion input at all.

The README’s capability table confirms it: *Instruction Control* is a feature of **VoiceDesign** and **CustomVoice**; the **Base** row is blank. So the brief’s question “does the installed variant support natural-language instruction control?” — **no**, and “are emotion presets implemented?” — **no, not in any form**.

The code does not detect this. `run.json` records `"model": "qwen3-tts-1.7b + base"` — and that `base` is the **Whisper** size from `load_stt_config()`, not the TTS variant (`compiler.py:215`). The TTS variant was recorded nowhere, so nothing in the system could refuse or adapt to it.

### RC-2 — **The engine’s own direction values are dropped before synthesis** *(critical)*
Two independent dead ends:

**(a) Narration engine.** `Qwen3Tts.synth(self, text, voice, rate)` accepts `rate` and **never uses it** (`engine/narration/runtime/audio.py:34-70`). All 41 takes in the audited run carry `rate` 0.855–1.0 in `takes.json`; that number influenced nothing.

**(b) Studio path.** `LocalSpeechSynthesizer.synthesize_batch` builds a task dict with `temperature, top_p, repetition_penalty, top_k, emotion, pace` derived from `EMOTION_SETTINGS` (`engine/audio/synthesis.py:57-72, 398-470`), then hands it to the Qwen runner — which reads only `id, text, target_path, ref_audio, ref_text, language` (`runner.py:154-190`). **Every emotion and pace value is discarded.** The `pace` value is not resampled anywhere afterwards either (`postprocess_speech_audio` only trims and peak-normalises).

**Measured proof** (`probe_rate_emotion.py`), same sentence, same voice:

| setting | duration | median F0 |
| --- | --- | --- |
| rate 0.80 | 4.56 s | 170.2 Hz |
| rate 1.20 | 4.72 s | 175.2 Hz |
| emotion `sad`, pace 0.6 | 4.24 s | 196.7 Hz |
| emotion `angry`, pace 0.6 | 5.68 s | 186.0 Hz |

A 50 % rate change moved duration 3.5 %; pace 0.6 produced a *faster* take than the neutral 1.2 run. The residual spread (1.4 s, 26 Hz) is sampling noise, not direction. This is the single largest cause of “flat”.

### RC-3 — **Voice identity collapses to one timbre** *(critical)*
- Reference library: 3 timbres × pitch variants (aria, marcus, seraphina).
- `resolve_voice_reference` (`engine/audio/synthesis.py:196-238`) resolves by substring: `any(k in key for k in ("marcus","male","warrior","zhuo","danqing","valerian","leon","boy")) → marcus_male`; unknown names → `marcus_male`.
- `VOICE_MAP` hardcodes story-specific names (`"zhuo fan"`, `"danqing shen"`, `"luo yunhai"`, `"high priestess"`) — a per-story hack in shared code, against the “generic solutions only” rule.
- Consequence in the audited run: **41/41 takes `voice_profile_id = "marcus"`**, including the narrator.
- Nothing verifies that a character’s take-to-take voice is the same. `f0_probe.py` shows the whole chapter sits at 91–136 Hz median (sd 11 Hz) with 4.1 dB of loudness spread across 41 takes — one speaker, one mood.

### RC-4 — **The gate rewards picture description** *(high)*
- Only `grounded` blocks; `clear/voice/flow` are `warn` (`steps/critique/judges.py:20-24`, with a comment explaining that a 9B judge was too noisy to gate on).
- `grounded` is asked “is this line supported by the panel facts?” — and the panel facts **are descriptions**. A caption is therefore maximally grounded.
- Real evidence: L007 *“She waves cheerfully to the viewer…”* passed `banned_phrase` (the list has “in this panel”, “we see”, “the panel shows” — **not** “the viewer”, although the write prompt forbids it), passed `grounded`, and was flagged only by `voice`/`flow` as `warn`.
- L002 repeats L001 in substance; `flow` caught it (`warn`), the run shipped it.

### RC-5 — **Emotion is a label, not a model** *(high)*
`performance.json` has one string per line and a 3-level energy. There is no taxonomy, no intensity, no secondary emotion, no audience emotion, no emotional progression, and no per-character emotion. `scene`-level emotion does not exist at all: the schema stops at `Beat{function, intensity, what_happens}` (`narration/artifacts.py` `Scene`, `Beat`).

The brief’s `scene_012` example has no home in the current data model.

### RC-6 — **Direction is prose the TTS never sees** *(high)*
There is no voice-direction object. The `intent` field (`“deliver the supernatural reveal with emotional weight”`) is stored in `performance.json` and consumed by **nothing** — not the TTS, not the critic, not the UI’s audio request (`synthesize_narration_segment` passes `text, voice, emotion, intensity, speed` and the synth ignores emotion/intensity/pace per RC-2).

### RC-7 — **Speaker attribution is silence-tolerant** *(medium)*
The narration compiler’s speaker mapping only restricts a model-proposed name to the allowed id set (`steps/factview.py:118`); it never uses bubble-tail geometry, panel position or turn order. If the model says nothing, the line is narrator. In the audited run no line was ever attributed to a character → narration is a monologue by construction. The story path *does* implement geometry (`balloon_geometry.py`), so the capability exists in the repo but is not on the narration path.

### RC-8 — **Character registry lacks the identity fields the brief requires** *(medium)*
`SeriesBible.characters` has no `identity_confidence`, `first_appearance`, `last_confirmed_appearance`, `dialogue_history`, `voice_profile`, `alternative_candidates`. Unknown characters are flattened to `unknown_1..n` with a cue string and never promoted when later evidence appears.

### RC-9 — **Two-to-three parallel narration pipelines** *(medium)*
- `engine/narration/*` (artifacts, cache, judges, takes, timeline, review queue).
- `engine/story/narration.py` (page/panel/harmonise, mock-friendly, writes `story/narration_plan.json`, used by the UI’s draft button and the `NARRATION_DRAFT` job).
- `engine/story/{visual,service}` + `engine/pipeline/narration.py` (Narrative IR → clips).
They disagree on schemas (`proposed_narration_text` vs `ScriptLine.text`), on provider selection (cloud `auto` vs local Ollama), and on whether emotion is consumed. Duplication is why a fix in one place does not improve the video.

### RC-10 — **Per-line subprocess synthesis, no ref-prompt reuse** *(medium, performance)*
`Qwen3Tts.synth` runs `python runner.py synth …` per line: model load per line is avoided only by OS cache luck; `_prompt_cache` is per-process, so the voice-clone prompt is rebuilt every line. Measured: the `voice` step took **813.5 s for 41 lines (19.8 s/line)**. Batch mode exists (`runner.py:154`) but the narration engine does not use it.

Also: both Qwen paths fall back silently to Kokoro/edge-TTS on any exception (`engine/narration/runtime/audio.py:56-60, 84-86`; `engine/audio/synthesis.py:508-520`), which contradicts the owner’s “local-first, never fall back silently” rule and would hide a VRAM failure inside a chapter.

### RC-11 — **DeepSeek cannot see the panels today — and does not need to** *(informational)*
The brief asks to use “DeepSeek V4.1 image understanding when available through the configured endpoint”. It is **not available**:

- `config/cloud_llm_config.json` → `freellmapi` at `localhost:3001`, models `meta-llama/…`, `google/gemini-2.0-flash-exp:free`, `deepseek/deepseek-r1:free`, `qwen/qwen-2.5-vl-72b-instruct:free` — a text router; the DeepSeek entry is a reasoning text model.
- `RoleConfig.provider` only accepts `ollama | gemini` (`runtime/roles.py:22`), so no OpenAI-compatible vision role is selectable for narration at all, even though `openai_compatible.analyze_vision` exists (`llm/providers/openai_compatible.py:199-262`).

The important fact is the opposite of the brief’s fear: **the pipeline already sends the panel image to a real VLM**, per panel, in order, with the previous panel as context. OCR is an aid, not the evidence base. The gap is not “OCR-only”; it is that the *decision layer* above the vision output is weak (RC-4, RC-5) and that no vision-capable provider is selectable beyond local Ollama/Gemini.

### RC-12 — **Casting cannot reach the narrator’s own voice cleanly** *(low)*
`casting.json` recorded `narrator → profile marcus`, because the narrator profile resolved through the voice catalog’s `marcus` entry when the bible had no cast. The narrator’s identity is therefore a cast decision with no pinning, and a chapter-level "narrator voice" is not guaranteed stable across projects.

---

## 4. Measured baseline (the “before” the acceptance test will compare against)

Chapter audited: `fortune-telling-lady`, 41 panels, complete run.

| Metric | Value |
| --- | --- |
| Lines | 41 |
| Character-spoken lines | **0** |
| Distinct voice profiles used | **1** (`marcus`) |
| Mean WER vs ASR | 1.1 % (max 15.4 %, 0 flagged) — pronunciation is *not* the problem |
| Loudness across all takes | −18.8 … −14.7 dBFS (4.1 dB spread) |
| Median F0 across takes | 91.3 … 136.4 Hz (sd 11.0 Hz) |
| Median F0: `angry` / `tragic` / `manic` lines | 114.3 / 107.4 / 103.9 Hz — indistinguishable |
| Per-line duration | 3.5–7.0 s, 8–18 words |
| Voice step time | 813.5 s / 41 lines |
| Perceive / understand / write | 0.17 s / 0.016 s / 0.044 s (all cache hits) → caching works |
| Gate | `pass`, with 1 line awaiting review and 1 QA failure |
| Unit tests | 410 pass / 2 pre-existing failures |

For reference, the same sentence synthesised at rate 0.8 vs 1.2 gave 4.56 s vs 4.72 s — the system’s *entire* expressive range today.

---

## 5. Gap analysis against the nine target agents

| # | Target agent | Exists as | Delta to build |
| --- | --- | --- | --- |
| A | Manga Visual Understanding | `narration/steps/perceive.py` + `story/narration.py` vision passes | Evidence classes (visible / strongly-inferred / unknown) are implicit; add explicit `evidence` blocks, posture/objects, per-panel relationship to neighbours, overlapping context windows (windows exist for beats, not for perception) |
| B | Character Identity & Speaker Tracking | `SeriesBible`, `casting.py`, `balloon_geometry.py` (story path only) | Join geometry into the narration path; add confidence, alternatives, first/last appearance, dialogue history, voice profile, promotion of `unknown_n` → named |
| C | Scene & Emotion Intelligence | `Beat{function,intensity}`, per-line `emotion` string | New scene-emotion artifact: primary/secondary/intensity 1-10, per-character emotions with visual evidence, audience emotion, progression, narrative purpose; irony/sarcasm/hidden-intent flags |
| D | Story Continuity | `plot_so_far`, `open_threads`, `continuity.py`, bible versions | Compact validated context pack per scene (facts, threads, power state, injuries, relationships); contradiction checks before writing; token budget |
| E | Review Scriptwriter | `write_scene v3` + candidates + repair | Storytelling rubric gate (caption ratio, opener variety, transitions, no picture language), genre-aware tone, quotations vs paraphrase discipline |
| F | Voice Director | `perform.py` marks + `intent` | Full `VoiceDirective` object (12 fields), 17-entry direction library, transition field, mapping to *supported* TTS levers |
| G | Qwen3-TTS Synthesis | 3 adapters, runner | **Control channel that actually works** (see §6), per-character voice pins, pronunciation dictionary, batch session, caching, no silent fallback, VRAM lane |
| H | Audio Quality Evaluator | `narration/qa.py` | Emotion-appropriateness, voice-consistency (speaker embedding), pacing, transition smoothness, sync suitability; per-segment score with category routing |
| I | Narration Synchronization | `steps/timeline.py`, `sync.json` | Emotional timeline for the UI; pause/emphasis-aware alignment; per-segment A/B compare |

**Bottom line:** A, B, D, E, I are ~60–80 % done and need extension, not replacement. C and F are the real greenfield. G is a *repair* job, H is a *repair + extension* job.

---

## 6. The honest engineering question about Qwen3-TTS

The brief says: do not replace Qwen3-TTS without measurable evidence. I have measured evidence that **the Base variant cannot be instructed**. That is not a reason to replace the model — it is a reason to stop pretending we can direct it. Two paths, both compatible with keeping Qwen3-TTS:

**Path A (default, no download, no licence decision) — direct what Base *can* do.**
Base controls exactly four things: the reference audio (timbre + the delivery style baked into that recording), the text (punctuation, sentence length, word choice, interjections), the sampler (`temperature, top_p, top_k, repetition_penalty` — real but weak), and everything after generation (pause insertion, pitch-preserving time-stretch, gain automation). Concretely:
1. Pass the sampler parameters the runner already receives to `generate_voice_clone(**kwargs)` (it forwards to `transformers.generate`).
2. Give the Voice Director a **text-shaping renderer**: split long lines at clause boundaries, insert ellipses/commas for hesitation, break after emphasised words, drop to short sentences for tension — deterministic, auditable, measurable in duration and pause counts.
3. **Pace that is real**: render, then time-stretch with a pitch-preserving algorithm (WSOLA/`atempo`) to hit the directed pace within ±5 %, and insert the directed `pause_before/after`.
4. **Emotion via reference variants**: build a small, explicit matrix of reference clips per character per delivery family (calm/tense/grief/anger/warm), each verified to keep speaker identity by the model’s own speaker encoder (`extract_speaker_embedding`, 2048-d @24 kHz), with a minimum inter-clip cosine similarity enforced before a clip is accepted into a family.
5. Voice consistency becomes **measurable**: compare each take’s speaker embedding to its character’s anchor; fail the segment if cosine < threshold.

This gets real, verifiable variation in pace, pause, energy and *some* timbral colour, while identity stays pinned. It does not get true “read this with restrained grief” semantics.

**Path B (needs your approval) — add `Qwen3-TTS-12Hz-1.7B-CustomVoice`.**
Apache-2.0, same 12 Hz tokenizer, ~3.9 GB (comparable to the installed Base), exposes `generate_custom_voice(text, language, speaker, instruct)` — i.e. exactly the “natural-language delivery instruction” the brief wants, with 9 preset timbres and documented control over tone, rate and emotion. It cannot clone your existing voices (that is Base-only), so a hybrid is attractive: Base + reference families for the narrator and recurring characters, CustomVoice where instruction control matters most.

**Recommendation:** implement Path A now (it is required regardless — the plumbing bugs are bugs), verify with the acceptance chapter, and treat Path B as a measured A/B upgrade with your approval on the download. I will not download anything without your explicit sign-off, per your rules.

---

## 7. Target architecture (updated)

```
 panels ──► OCR + text regions (speaker hints, tail vectors)
   │
   ▼
[A] VISUAL UNDERSTANDING ......... per-panel vision, ordered, overlapping windows
   │  PanelEvidence{visible | inferred | unknown}
   ▼
[B] IDENTITY & SPEAKER .......... bible ∩ geometry ∩ continuity → CharacterState
   │  speaker attribution with confidence + alternatives
   ▼
[C] SCENE & EMOTION ............. SceneEmotion{primary, secondary, intensity,
   │                               per-character, audience, progression, purpose}
   ▼
[D] CONTINUITY .................. ContextPack{facts, threads, power, injuries,
   │                               relationships, open mysteries}
   ▼
[E] SCRIPTWRITER ................ storytelling lines + rubric gate
   │  ScriptLine{text, kind, speaker}
   ▼
[F] VOICE DIRECTOR .............. VoiceDirective{12 fields, transition}
   │  ▼─────────────── direction library (17 deliveries)
[G] SYNTHESIS (Qwen3-TTS) ....... resolve levers that exist:
   │   ・sampler params → generate_voice_clone(**kwargs)
   │   ・text shaping (clauses, pauses, emphasis breaks)
   │   ・reference family per character × delivery
   │   ・pitch-preserving tempo + pause insertion
   │   ・one batch session per run, prompt cache, content-addressed wavs
   ▼
[H] AUDIO QA .................... WER, clipping, silence, duration, timing,
   │                               emotion match, speaker-embedding consistency,
   │                               pace vs directive → per-segment score + route
   ▼
[I] SYNC ........................ timeline lock, pause-aware alignment,
   │                               emotional timeline for the UI
   ▼
   Narration Studio: per segment (panel, characters, scene summary, dialogue,
   narration, emotions, voice, directive, audio, QA, approval), emotional
   timeline, A/B, regenerate-failed-only, lock approved
```

Resource discipline is unchanged from today: `ModelScheduler` for the LLM/vision lane, `engine/system/resources.py` for cross-model GPU residency; TTS runs in its own lane, batch-per-run, with the model released before the vision lane resumes.

---

## 8. Agent contracts and schemas (proposed, additive)

All new artifacts are strict pydantic models with `extra="forbid"`, written under the run directory like today, so nothing existing breaks. Sketches:

```python
class EvidenceClass(str, Enum):   visible = "visible"; inferred = "inferred"; unknown = "unknown"

class PanelEvidence(BaseModel):           # A
    panel_id: str; order: int
    visible: list[VisibleClaim]           # character, expression, posture, action, object, setting
    inferred: list[InferredClaim]         # text + basis + confidence ≤ 0.7
    unknown: list[str]                    # what could not be determined, stated plainly
    continuity: NeighbourRelation         # relation to previous/next panel (cause, continuation, cut, reveal)
    dialogue: list[OcrDialogue]           # speaker_id may be None
    confidence: float

class CharacterState(BaseModel):          # B (extends bible rows additively)
    character_id: str; display_name: str; appearance_cues: list[str]
    identity_confidence: float; alternatives: list[AlternativeIdentity]
    first_appearance: str; last_confirmed: str
    dialogue_history: list[DialogueTurn]
    voice_profile: str | None
    status: Literal["confirmed", "provisional", "unknown"]

class SceneEmotion(BaseModel):            # C — mirrors the brief's example
    scene_id: str; primary_emotion: str; secondary_emotion: str | None
    intensity: int                        # 1-10
    character_emotions: list[CharacterEmotion]   # character_id, emotion, intensity, evidence
    audience_emotion: str
    emotional_progression: list[str]
    narrative_purpose: str
    subtext: Literal["honest", "ironic", "sarcastic", "concealed", "contradictory"]

class VoiceDirective(BaseModel):          # F — mirrors the brief's example
    segment_id: str; line_id: str; speaker_id: str; voice_profile: str
    emotion: str; secondary_emotion: str | None; emotion_intensity: int
    energy: Literal["low", "medium", "high"]; pace: float          # 0.7-1.2
    pitch: Literal["lower", "slightly_lower", "neutral", "slightly_higher", "higher"]
    tension: Literal["relaxed", "controlled", "strained", "breaking"]
    loudness: Literal["whisper", "soft", "conversational", "raised", "shout"]
    pause_before_ms: int; pause_after_ms: int
    emphasis: list[str]; delivery: str                             # natural-language instruction
    transition: str                                                # shock_to_grief
    levers: LeverPlan                                              # what synthesis will actually apply

class LeverPlan(BaseModel):               # G — the honest mapping
    shaping: list[TextOp]                 # split, ellipsis, comma, emphasis-break, interjection
    reference: str                        # character × delivery family clip
    sampler: SamplerParams                # temperature, top_p, top_k, repetition_penalty
    target_pace: float; tempo_ratio: float
    pauses: PausePlan; gain_db: float

class SegmentScore(BaseModel):             # H
    line_id: str; pronunciation: float; technical: float; emotion_match: float
    voice_consistency: float; pacing: float; sync_suitability: float
    emotion_evidence: list[str]            # ASR/features used, or "not assessable"
    verdict: Literal["pass", "review", "fail"]; route: Literal["script", "direction", "voice", "qa"]
```

Targets stay configurable and are reported, never asserted as achieved: story fidelity 95, identity 90, emotion 85, pronunciation 90, technical 95.

---

## 9. Implementation plan (incremental, gated)

| Phase | Work | Gate to pass before continuing |
| --- | --- | --- |
| 1 (0.5 d) | Baseline harness: pin the audited run as regression fixture; freeze metric scripts (`f0_probe`, `probe_rate_emotion`, WER/loudness) into `tools/narration/`; fix the 2 pre-existing test failures | reproducible baseline report |
| 2 (1.5 d) | **G repair**: runner accepts + forwards sampler params; batch session per run; prompt cache; remove silent Kokoro/edge fallback from the narration path (fail loudly, keep it as an explicit opt-in provider); VRAM lane declaration | `probe_rate_emotion` shows duration responding to pace; WER unchanged; voice step < 8 s/line |
| 3 (2 d) | **B identity**: join balloon geometry into the narration path; per-character voice pins in `casting.json`; narrator voice pinned per series; speaker-embedding consistency check | 0 fuzzy-resolved characters on the audited chapter; every character has a distinct anchor; cosine report |
| 4 (2 d) | **C + A extension**: `PanelEvidence` with evidence classes; `SceneEmotion`; scene-level emotion for all scenes; irony/subtext flag | every scene has a complete emotion record; reviewer can see it in the run inspector |
| 5 (1.5 d) | **D + E**: `ContextPack` per scene; storytelling rubric (caption ratio, picture-language, opener variety, transitions) as **blocking** rules with a small curated corpus to keep false positives low | audited chapter's caption-style lines drop to ≤ 10 %; no invented names (existing rule) |
| 6 (2 d) | **F voice direction**: 17-entry library, `VoiceDirective` per line, text-shaping renderer, tempo + pause application | directive→audio measurable: pace within ±8 %, pauses within ±80 ms |
| 7 (1.5 d) | **H QA extension**: emotion match (ASR prosody + judge, reported with confidence), voice consistency, pacing, transition checks; failure routing | per-segment report; failed segment regenerates alone |
| 8 (1.5 d) | **I + UI**: emotional timeline in Narration Studio, A/B audio compare, directive editing, regenerate-failed-only, lock | desktop type check + UI tests |
| 9 (1 d) | Acceptance chapter (§11) and before/after report | see §11 |

Total ≈ 13–14 focused days. Each phase ends with tests and a commit; nothing is migrated in one big bang. Path B (CustomVoice) would add ~0.5 d integration + a licence/A-B run, after your approval.

**Explicitly not doing:** replacing Qwen3-TTS, adding a new orchestrator framework, moving artifacts out of the run directory, or changing the DB schema in phase 2–4 (all new data is additive JSON until proven).

---

## 10. Reproducible measurement scripts

- `%TEMP%\opencode\f0_probe.py <run_dir>` — per-take duration, median F0, within-take F0 sd, loudness; chapter spread.
- `%TEMP%\opencode\probe_rate_emotion.py` — runs the real adapter and the real studio batch path at two rates and two emotions; prints the duration/pitch verdict.
- `pytest tests/unit/narration -q` — current baseline 410 pass / 2 pre-existing failures.

(Both will be moved into `tools/narration/` with tests in Phase 1, not left in temp.)

---

## 11. Acceptance test design (Phase 9)

Chapter: a Korean manhwa chapter with ≥ 3 recurring characters, dialogue between them, a fight, a sad beat, a suspenseful reveal, a humorous reaction, and an emotional transition. Candidates already in the library: *Magic Emperor* (bible v6, 6 characters), *My Disciples Are All Big Villains*, *Tales of Demons and Gods*.

Verified by hand against the panels, in this order: identity stability per character → correct speaker per bubble → scene emotion vs what the panel shows → narration text (is it storytelling?) → directive (is it playable?) → audio (does it sound like the directive?). Plus the numbers from §4 recomputed, and a blind A/B against the current run.

Pass criteria: mean WER ≤ 5 %, loudness spread ≥ 8 dB across emotional extremes, per-emotion median-F0 separation ≥ 15 % between calm and high-arousal beats, pace within ±8 % of directive, zero fuzzy-cast voices, zero caption-style lines above the agreed ratio, narrator embedding drift < threshold chapter-wide.

---

## 12. Known limitations / what I did not verify

- **Ollama was down** during this audit; the audited run’s artifacts are real but its LLM calls were not re-executed. All LLM-side claims are from code and stored artifacts, not from a fresh generation.
- I did **not** listen to the audio; pitch/loudness claims are signal measurements, not a listening test. A listening comparison is part of Phase 9.
- The `speaker_encoder` reuse for voice consistency is **not yet proven** on cloned voices here; Phase 3 must validate the cosine threshold empirically before it can gate.
- Emotion “appropriateness” cannot be judged reliably by the local 9B model (documented in `judges.py` and in `AGENTS.md`). The QA plan reports a confidence and defers to the owner; it will not claim precise emotion recognition.
- The 3-tier path (`story/narration.py`) is partly mock-tolerant in its harmonise fallback (`emotion = "Determined" if "!" in ocr else "Sarcastic"` at l.805) — that is a fabrication path for delivery metadata and should be removed when the paths are unified. I have not changed it yet.
- VRAM numbers for Qwen3-TTS remain the estimate in `studio_audio.py` (5000 MB), not a measurement.

---

## 13. Decisions I need from you before Phase 2

1. **Qwen3-TTS route**: Path A only (cheap, no download, honest limits), or Path A now + evaluate Path B (`Qwen3-TTS-12Hz-1.7B-CustomVoice`, Apache-2.0, ~3.9 GB, needs your approval to download)?
2. **Unify or freeze the pipelines**: I propose that `engine/narration/*` becomes the single narration path and the 3-tier `NARRATION_DRAFT` becomes a thin wrapper for the UI’s page-level draft, with the mock delivery fallbacks deleted. Agree?
3. **Acceptance chapter**: which series/chapter should be the Phase 9 target (*Magic Emperor* is the best-instrumented, bible v6)? And may I run it end-to-end on the GPU (≈35–45 min of TTS plus LLM time)?
4. **Ambition on blocking rules**: may the storytelling rubric become *blocking* (which will reject some lines the current pipeline ships), or do you want it warn-only behind a flag until you have seen it on two chapters?

Answer these and I will start Phase 1 (baseline harness, kept inside `tools/narration/`) and Phase 2 (the control-channel repair), which are safe, reversible, and independently valuable regardless of which route you choose for the model.

---

## 14. Progress log

### 2026-12-10 — Phase 1 and Phase 2 done (approved route: Path A, unify on `engine/narration`, Magic Emperor acceptance, blocking on clear violations)

**Shipped (commit `99c9711` plus the batch work):**

- `tools/narration/take_metrics.py` — per-take pitch, loudness, voice and WER; chapter spread. Baseline instrument.
- `tools/narration/tts_control_probe.py` — the control-channel regression probe.
- The two pre-existing CLI test failures fixed (`tests/unit/narration/test_main.py` stubs now accept the `overrides` keyword).
- **Pace is real**: the directed rate is applied after synthesis with ffmpeg `atempo` (WSOLA, pitch-preserving); a missing ffmpeg raises instead of silently shifting pitch.
- **Emotion reaches the model**: the directed delivery selects a documented sampler bias (14 entries, unknown names → neutral), passed to `generate_voice_clone` through `D:\Tools\Qwen3-TTS\runner.py` (edited outside this repo; it now accepts and forwards `temperature/top_p/top_k/repetition_penalty`, in both `synth` and `batch`).
- **No silent engine switch**: `Qwen3Tts.synth` raises `TtsError` with the engine's own message instead of falling back to Kokoro.
- **Delivery is part of the cache key**: a take made for `calm` is not served for `angry`.
- **One engine session per run**: `Qwen3Tts.synth_batch` speaks every pending line in one runner process (model load once, each character's voice-clone prompt built once); a line the runner reports as failed comes back as `None` and is retried alone. `voice_lines` prefetches, deduplicates identical lines, and still reuses every cached take.
- **The variant is visible**: `_audio_model()` labels the run log `qwen3-tts-1.7b (base) + base`, reading `tts_model_type` from the weights’ own `config.json`.

**Measured on this machine (RTX 5060 Ti), same sentence, same voice:**

| setting | before | after |
| --- | --- | --- |
| pace 0.80 | 4.56 s | **6.38 s** |
| pace 1.20 | 4.72 s | **4.07 s** |
| separation for a 50 % pace change | 1.03× (loose sampling noise) | **1.57×** |
| pitch drift while pacing | n/a | 3.2 % (pitch preserved) |

Batch session, 6 lines: **13.8 s/line → 7.4 s/line (1.87×)**. The load is amortised over the chapter, so the audited 41-line voice step (813 s) should land near 210–250 s; that is an extrapolation, to be confirmed on the acceptance run.

Smoke of the production function `voice_lines` with the real model: 2/2 takes written, pace applied per line (0.81 → 5.82 s, 0.99 → 2.86 s), retries only on the lines whose ASR disagreed.

**Tests:** `tests/unit/narration` → **425 passed** (was 410 passed / 2 failed).

**Still flat, by design, until the later phases.** The sampler bias is a weak lever and the reference library is still three timbres. Real emotional differentiation needs Phase 3 (per-character, per-delivery reference families plus the speaker-embedding consistency check), Phase 5 (storytelling rubric so the lines stop being captions) and Phase 6 (the full `VoiceDirective` with text shaping and pause placement).

### 2026-12-10 — Phase 3 done (identity, casting, speaker attribution)

**Casting can no longer lie.** `engine/narration/runtime/voices.py` resolves a voice id strictly to a file: the stem must exist in the reference folder. No substring guessing. `_match_gender` now only offers profiles the configured engine can actually speak (`usable_profiles`), so a preset name like `am_adam` is no longer offered to a Qwen3-TTS run and then silently rendered as Marcus.

- A character assigned a voice the engine cannot speak is reported (`cast_plan.notes`, a readiness warning) and reads with the narrator until re-cast — never with another character's timbre under a wrong label.
- Two characters ending up on one voice is reported as a cast note ("c1, c2 all read with the voice 'marcus'").
- Readiness surfaces both as warn-level voice issues, so they reach the Studio instead of a log line.

**The adapter refuses to substitute.** `Qwen3Tts._reference()` raises `TtsError` naming the available clips when a voice has no clip, in both `synth` and `synth_batch`. The runner's default-reference fallback can no longer swallow an identity error.

**The project's own speaker attributions now reach the narration.** `TextRegionRecord.speaker_character_id` / `speaker_assignment_method` (the owner's pick, or balloon geometry) are carried into `OcrRegionInput` and win over the vision model's guess in `perceive`: confidence 1.0 for `MANUAL`, 0.85 for geometry. An attribution naming a character the bible does not know is flagged `needs_review` and never invented into the bible. This closes RC-7 for the classes of attribution the project already stores; a geometry pass on projects that never ran the story path is still Phase 5 work.

**Voice consistency is now measured.** `runner.py` gained an `embed` command (the model's own 2048-d speaker encoder), `VoiceEmbedder` wraps it, and the voice step writes `voice_anchors.json` + `voice_identity.json` and returns the drifted lines. **Calibration, measured on the real library:** different reference speakers score 0.915–0.931 cosine while one speaker across recordings scores 0.929–1.000 — the encoder ranks but does not separate by a wide absolute gap. So the check is **nearest anchor with a margin** (default 0.005), not a fixed threshold; with fewer than two anchors it reports `unknown` rather than passing on faith. Real run checked: `similarity 0.982, margin 0.049` against the Marcus anchor, `match`.

**Tests:** `tests/unit/narration` → **446 passed**.

### 2026-12-10 — Phase 5 done (the caption gate)

**One phrase list, used by both sides.** `engine/narration/lexicon.py` holds `DEFAULT_BANNED` (picture and medium language: *the viewer, camera, close-up, in this panel, the background, zooms in, we see, …*) and `APPEARANCE` (*hair, wearing, stares, eyes widen, …*). The writer prompt now receives `DEFAULT_BANNED ∪ bible.banned_phrases` — before this, the gate blocked "to the viewer" while the writer had never been told not to write it (the exact line that shipped: *“She waves cheerfully to the viewer…”*).

- `banned_phrase` (blocking) now covers the viewer/camera/medium language, matched on whole words.
- `describes_appearance` (warn) flags appearance-only lines without blocking them, because *“Kai stares at the empty throne, wearing his father's robe”* can carry a real beat.

**Chapter-level style alarm.** Per-line style verdicts are too noisy to block on (documented in `judges.py`), but their *share* is not. `repair.style_alarm()` stops the chapter for the owner when ≥ 50 % of lines are rejected by the `voice` judge, with at least 5 lines (configurable: `PANELFLOW_NARRATION_STYLE_ALARM`, `0` disables). Calibration: the audited chapter shipped with **34 of 41 lines (83 %) rejected as description** — this alarm would have stopped it before spending 200 s of TTS on a caption track.

**Tests:** `tests/unit/narration` → **459 passed**.

### 2026-12-10 — First gate A/B on the real chapter (isolated run, owner's data untouched)

Run: `fortune-telling-lady`, 41 panels, own bible copy in temp, existing artifact cache reused for perceive/understand, `stop_after=write`. Script: `%TEMP%\opencode\probe_gate_ab.py`.

**What the new gate did on the real chapter:**

| | before (2026-11-24 run) | after (this gate) |
| --- | --- | --- |
| Gate | `pass` | `review`, 2 reasons |
| Lines with viewer/camera language | shipped | blocked → 3 lines `needs_review` |
| Caption-share signal | none | "32 of 41 lines read as a description of the picture, not storytelling" |
| Style rewrite pass | none | 12 lines rewritten; most are better (e.g. *“Camilla uses supernatural foresight to predict the count's child's gender”*, *“Two maids discuss the head maid's death with casual concern”*) |
| Fallback text | could copy caption language | picture language is cut from the clause; if nothing story-like remains the line goes to a person instead of shipping a caption |

**Two bugs the A/B found and fixed:** a fallback kept its character speaker (so `speaker 'c_1' does not quote any dialogue` blocked it forever), and the style pass originally ran *after* the blocking rounds, so a rewrite that introduced a grounding fault sat blocked. The style pass now runs first and the blocking rounds catch whatever it breaks (regression test: `test_a_style_rewrite_that_breaks_a_rule_is_repaired_in_the_same_run`).

**What the A/B proved is still missing (not plumbing):**

1. **Decorative panels are forced to become lines.** L017 *“The word HOWEVER appears over a shattered glass effect”*, L020 *“A decorative border with bows and lace frames an empty space”*, L027 *“Ghostly star and flower motifs float across a white background”*, L035 *“A decorative border marks the pause”*. A storyteller **skips** these panels; the writer is contractually obliged to write exactly one line per story panel (`write_scene/v3.md`: “Write exactly $n lines, one per P-number”). Removing that invariant means a panel with no line — the line's audio simply covers the image — which touches the timeline, the ledger, the inspector and their tests. This is the next real design change, and it is the single largest remaining cause of captioning.
2. **The 9B model's ceiling.** Even with the style instruction, ~30 of 41 lines remain descriptions by the judge's reading; the model reliably writes captions for ornament and reaction panels. A stronger writer role (the configured cloud/Gemini role, or DeepSeek V4.1 for text once a key is set) is the lever, not more rules.
3. **Spelling slips reach the script** (*“despished”*). A dictionary check is cheap and belongs in the rules; it is not implemented yet.

**Tests:** `tests/unit/narration` → **461 passed**.

### 2026-12-10 - Render review: what the first watchable file actually showed

Watched `chapter_paced.mp4` frame by frame and measured it. Six real defects, fixed in three commits:

1. **Composition**: a scale-to-fit left 57-78% of every 1080p frame black (manhwa panels are
   1920x1500-4950). `tools/narration/render_chapter.py` now composes each panel over a blurred copy of
   itself (`duplicate_blur`) and a vignette: black share 63-78% -> 2.6%. It reuses an existing
   performance/voice/timeline, so a look change costs seconds.
2. **Non-story panels narrated**: the advisory, a "HOWEVER!" SFX panel, two decorative borders and a
   star-motif panel each got a line. `check_script_ids` now accepts a subsequence (a panel may have no
   line), the writer still owes one line per panel, and repair drops `lexicon.is_ornament_line` lines;
   the timeline already holds an uncited panel silently. Measured 41 -> 35-36 lines, 228.8 -> 203-210 s.
3. **Delivery spec**: was 24 kHz mono, unnormalised. Now 48 kHz stereo, loudnorm to -16 LUFS (measured
   -16.1 LUFS, -4.3 dBTP).
4. **Frozen video bug (introduced and fixed in this round)**: referencing `[0:v]` twice in the blur
   filter made ffmpeg hold the first concat frame for the whole video (audio played, image never
   changed). Fixed with `split=2`; verified frames now differ across the timeline.
5. **Dark panels crushed to black**: a fixed `brightness=-0.24` fill plus a vignette turned a night
   panel (source mean luma 30-36) into 61-65% black. The fill is now adaptive: mean <55 lifts by
   +0.22 with no vignette, mean <95 stays near neutral, bright panels keep the original look. Same
   hold: 61-65% -> 17-27% black, mean luma 17-18 -> 52-55.
6. **Repair was skipped when rendering**: the render tool went straight from `script.json` to
   `perform`, so the ornament cut never applied to the shipped file (L001, the advisory, was still
   voiced). `--repair` now runs critique + repair first, exactly as the compiler does; measured
   36 -> 35 lines with L001 cut and the gate reported as `review` with its reasons.

Not fixed (still open, in the review): 35/35 lines still read as picture description (caption style),
L012 typo "despished", L025/L033 identify characters by look instead of bible names, 0 character
voices, one QA-failed take shipped, and holds of 6-7.5 s from the one-line-per-panel contract.

### 2026-12-10 - Quality round: pacing made real, the writer made pluggable

**Expressive pacing is now audible and measured.** The directed pace is fitted to a **target duration** (`words / (2.75 × rate)`) with a pitch-preserving stretch, not nudged by a rate argument the engine ignores. On the real model, three deliveries of similar-length lines:

| line | emotion | rate | target | actual | error |
| --- | --- | --- | --- | --- | --- |
| grief | 0.86 | 5.50 s | **5.48 s** | −0.4 % |
| tense | 0.97 | 4.50 s | **4.48 s** | −0.4 % |
| action | 1.08 | 3.70 s | **3.68 s** | −0.5 % |

Duration spread across the three: **1.49×**. Before this round the same three directions landed within 3 % of each other, because the band was 0.90–1.00 and the model's own variance was larger than the direction. The wide band (0.86–1.08) only became meaningful once the take is fitted to it. A bug found while measuring: the retry loop was multiplying the target by 0.95 and 0.90, so every take landed 10 % short — a retry is for intelligibility, not pacing.

**The writer role can now be any OpenAI-compatible model.** `RoleConfig` gained `provider: "openai"`, `base_url` and `api_key_env`; `hosted_providers()` builds it once for the CLI, the API and the review jobs. The YAML ships a commented DeepSeek example. This exists because the evidence says the local 9B is the ceiling, not the prompt.

**What did not work, measured:**

- The v4 writer prompt (worked caption→story examples, "event then consequence", explicit ornament rule) moved the caption share **not at all**: 35 of 41 lines still rejected by the style judge, against 32/41 before. The examples are correct and stay, but they are not a fix.
- A new blocking rule (`appearance_identity`: "a man with red hair", "a man in a formal blue suit") caught 2 lines and sent them to review rather than getting them rewritten — the model could not produce a named line even when told why. Correct behaviour, no quality gain.
- Blocking near-duplicate lines was **reverted**: a character-level ratio cannot tell a deliberate rhythm from a repeat, and it fired on templated fixtures.

**The honest conclusion of this round:** every text-level lever now available (prompt, examples, three new rules, a directed rewrite pass) hits the same wall. The remaining quality ceiling is the writer model and the one-line-per-panel contract, in that order. Pacing, identity and the gate are solved and measured; the prose is not.

**Tests:** `tests/unit/narration` → **470 passed**.
