# Scriptwriter & Master Director Agentic Collaboration System

An autonomous, bilateral agent collaboration framework for PanelFlow Studio that transforms raw, unpolished user copy into **billion-dollar cinema-grade screenplays**, **director's shot blueprints**, and **generative AI production assets**.

---

## 1. Executive Overview

When a major cinema studio (Pixar, Warner Bros, A24) develops a project, the script is never written in a vacuum. It is forged through an intense, iterative dialogue between the **Scriptwriter** (story, psychology, subtext, character voice, dialogue) and the **Director** (visual grammar, camera motivation, pacing, actor/model performance, spatial blocking, and generative execution constraints).

This system replicates that collaborative relationship autonomously:

```
[Raw User Copy] 
       │
       ▼
[Turn 1: Prompt Director] ──► Sets Showrunner Technical Bounding Box (VRAM, WPS limits, Model Stack)
       │
       ▼
[Turn 2: Director] ─────────► Issues Directorial Brief (High Concept, Dramatic Question, Visual Rules)
       │
       ▼
[Turn 3: Scriptwriter] ─────► Formulates Treatment & Character Dossiers (Wants, Needs, Fatal Flaws)
       │
       ▼
[Turn 4: Director] ─────────► Directorial Review & Critique (Show-Don't-Tell, Model Reactions, Safety)
       │
       ▼
[Turn 5: Scriptwriter] ─────► Produces Master Screenplay (Courier layout, Fountain, Reaction Choreography)
       │
       ▼
[Turn 6: Director] ─────────► Assembles Shot Blueprint (Lenses, Lighting, Blocking, Cues)
       │
       ▼
[Turn 7: Prompt Director] ──► Compiles Master Production Asset Bundle (HiDream/Z-Image, FastH3, Kokoro, ACE-Step)
       │
       ▼
[Packaging] ────────────────► Produces Executive Pitch Bible & Pipeline Adapters (Reel Spec, OriginalStory)
```

---

## 2. Roles & Responsibilities

### The Prompt Director (Showrunner & AI Technical Director) (`engine/script_director/prompt_director.py`)
- **Upstream Showrunner Guardrails**: Establishes strict technical bounds before creative generation begins (format matching, VRAM budget, words-per-second speech ceiling, aspect ratio, resolution).
- **Downstream Model Compilers**:
  - **ComfyUI Image Compiler**: Compiles 4-tier invariant style anchors ($\text{Medium} + \text{Line Geometry} + \text{Palette} + \text{Lighting Physics}$), applies character unnaming to prevent celebrity drift, strips literal camera words, and enforces positive-only phrasing (crucial for HiDream CFG 1).
  - **Video Motion Compiler (FastH3/MiniMax)**: Enforces camera-lock static shot prompts to eliminate uncontrolled 38% zoom drift, isolating a single dominant kinetic motion vector.
  - **Voice / Narration Compiler (Kokoro/Qwen3-TTS)**: Audits words-per-second against the 2.8 WPS ceiling, auto-condensing over-budget lines so speech never freezes video clips.
  - **Music & Foley Compiler (ACE-Step)**: Maps narrative mood to exact BPM, musical key, instrument stems, and volume ducking curves (-14 dB).

### The Billion-Dollar Cinema Scriptwriter Agent (`engine/script_director/scriptwriter.py`)
- **Subtext Over Exposition**: Characters never speak their internal emotional states directly; dialogue is barbed, layered, and rhythmic.
- **Show, Don't Tell**: Action lines translate psychological conflict into physical behavior, breath patterns, and interactions with objects.
- **Deep Character Architecture**: Every character has:
  - An external, conscious **Dramatic Want**.
  - A subconscious, psychological **Internal Need**.
  - A **Fatal Flaw** that creates friction.
  - An **AI Visual Consistency Tag** for reproducible generation.
  - Distinct vocal cadence and involuntary body language stress tells.
- **Industry Standards**: Outputs both industry-standard **Courier 12pt monospaced screenplay text** and **Fountain (.fountain)** markup.

### The Master Director Agent (`engine/script_director/director.py`)
- **Auteur Visual Vision**: Translates abstract ideas into a defined aesthetic (e.g. 35mm anamorphic, volumetric neon diffusion, Rembrandt chiaroscuro).
- **Directorial Review & Notes**: Evaluates treatments with uncompromising standards—cutting on-the-nose dialogue, enforcing pauses, and demanding physical reaction directives.
- **Model / Actor Performance Direction**: Specifies precise physical cues:
  - Facial micro-expressions (pupil dilation, masseter jaw clench, mouth tension).
  - Eye lines and gaze vectors.
  - Breath cadence and chest movement.
  - Body posture dynamics and kinetic weight shifts.
  - Hand, finger, and grip tensions.

---

## 3. Screenplay & Presentation Formats

### 1. Hollywood Monospaced Courier Format (`_screenplay.txt`)
Approximates traditional 65-column monospaced industry layout:
- Scene headings in ALL CAPS on left margin.
- Action lines wrapped cleanly at 60 characters.
- Character cues centered and indented 24 spaces.
- Parentheticals indented 18 spaces with embedded micro-expressions.
- Dialogue indented 12 spaces (max width 38 characters).
- Transitions indented 48 spaces (e.g. `CUT TO:`, `FADE OUT.`).

### 2. Fountain Standard Script (`.fountain`)
Plain text markup fully compatible with industry screenwriting software:
- Highland 2, Final Draft, Slugline, Fade In, WriterDuet.

### 3. Executive Pitch Bible & Presentation (`_presentation.md`)
Rich GitHub-flavored markdown document featuring:
- High-concept premise & thematic foundation.
- Character casting cards with visual prompt anchors.
- Bilateral Agent Dialogue Transcript (the recorded conversation between Director and Writer).
- Directorial Critique & Revision Log.
- Complete Production Screenplay.
- Director's Technical Shot Breakdown Table with model performance directives and AI prompts.

---

## 4. Pipeline Integration & Adapters

The collaborative outputs seamlessly feed into PanelFlow Studio's existing execution engines:

| Output Artifact | Target Pipeline | Consumer Module |
|---|---|---|
| `reel_spec` | YouTube Shorts / Instagram Reels (9:16) | `tools/reels/make_reel.py`, `engine/studio_team/shorts/` |
| `original_story` | Long-form Video / Storyboard Chains | `engine/original/models.py`, `film.py`, `chain.py` |
| `shot_blueprint` | High-fidelity Single Scenes / ComfyUI | `engine/original/scene_planner.py`, `scene_run.py` |

---

## 5. API Reference (`engine/api/routers/script_director.py`)

All endpoints are registered under `/api/script-director`:

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/script-director/collaborate` | Full autonomous pipeline: turns raw copy into a complete production package |
| `POST` | `/api/script-director/brief` | Director evaluates raw copy and generates `DirectorialBrief` |
| `POST` | `/api/script-director/pitch` | Scriptwriter crafts `ScriptTreatment` from the brief |
| `POST` | `/api/script-director/critique` | Director reviews treatment and issues `DirectorialNotes` |
| `POST` | `/api/script-director/screenplay` | Scriptwriter writes `Screenplay` incorporating notes |
| `POST` | `/api/script-director/blueprint` | Director creates cinematographic `ShotBlueprint` |
| `GET` | `/api/script-director/formats` | Returns supported formats, genres, and sample prompts |

### Sample Request:
```bash
curl -X POST http://127.0.0.1:8765/api/script-director/collaborate \
  -H "Content-Type: application/json" \
  -d '{
    "raw_copy": "A cybernetic detective tracks an illegal memory dealer into a rain-soaked fish market.",
    "target_format": "cinematic_short_film",
    "genre": "cyberpunk",
    "target_duration_s": 35.0
  }'
```

---

## 6. CLI Usage (`tools/script_director/create_script.py`)

You can run the collaboration directly from the command line:

```powershell
.venv\Scripts\python.exe tools/script_director/create_script.py `
  --input "A rogue android in a neon greenhouse cultivates extinct earth seeds while evading a bounty hunter" `
  --format cinematic_short_film `
  --genre cyberpunk `
  --out output/scripts/neon_greenhouse
```

Generated files:
- `output/scripts/neon_greenhouse/<slug>_screenplay.txt`
- `output/scripts/neon_greenhouse/<slug>.fountain`
- `output/scripts/neon_greenhouse/<slug>_presentation.md`
- `output/scripts/neon_greenhouse/<slug>_blueprint.json`
- `output/scripts/neon_greenhouse/<slug>_transcript.json`
- `output/scripts/neon_greenhouse/<slug>_package.json`

---

## 7. Verification & Invariants

Verified on Python 3.14 with RTX 5060 Ti host PC:
- 11/11 unit tests passing in `tests/unit/test_script_director.py`.
- 37/37 Studio Team API tests passing in `tests/unit/studio_team/test_team_api.py`.
- Camera-word sanitization verified: literal camera terms (`close-up`, `camera`, `wide shot`) stripped from image prompts while preserving photographic lighting descriptions.
- Character consistency verified: visual tags pinned across all scenes and shots.
- Model performance directions verified: micro-expressions, breathing rates, and body posture dynamics specified for every scene.
