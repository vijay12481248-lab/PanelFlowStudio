# Sound page: edit a film's sounds under its picture (step 1)

**Why.** The owner wants one window where the film plays and every sound can be faded, made louder or quieter, added or deleted by hand (and, later, by an agent).
The parts existed but apart: three fixed lanes on Edit, a cue sheet on Audio, one sound at a time in the Audio Studio.

**Approaches.** (a) More lanes on the Edit page: too crowded. (b) A separate app: rebuilds player, library and export. (c) **Chosen by the owner 2026-12-23: a new Video Studio
page over the same timeline**, so Edit, Sound, export, undo and the server copy stay one thing.

**Step 1 (this change).** Named rows (`tl.rows`: id, name, type, gain_db, mute; a sound names its row in `a.row`), overlapping sounds stacked, volume and fades per sound, volume
and mute per row, move between rows, trim, split, add from the library or a file, delete, undo. Rows are only written once the owner edits on this page, so older timelines are unchanged.

**What you hear is what you export.** A timeline with rows exports through `mix_exact`: the sounds at their own levels, no auto-levelling, no loudness target, only a limiter for
peaks. Timelines without rows keep the old mix (auto-level, -14 LUFS).

**Done 2026-12-23** (details in `docs/AUDIO_STUDIO.md`). Step 2: sound operations for agents in `timeline_ops`. Step 3: volume curves, solo, copy, multi-select, swap, pan, snap a hit to a frame, tone tools, Stable Audio 3.
