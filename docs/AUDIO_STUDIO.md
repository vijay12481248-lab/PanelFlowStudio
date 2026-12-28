# Audio Studio

Cue-sheet audio for PanelFlow videos: music, sound effects and a loudness-correct mix, each hit placed on its frame, driven by agents (MCP / REST). Design: `docs/superpowers/specs/2026-11-15-audio-studio-design.md`. Plan: `docs/superpowers/plans/2026-11-15-audio-studio-phase1.md`. Agent guide: `.claude/skills/audio-studio-production/SKILL.md`.

## What exists (Phase 1)

| Piece | File |
|---|---|
| Sound plan (cue sheet), versioned JSON store, licence policy | `engine/audio/studio/plan.py`, `licence.py` |
| Onset/peak/level measuring, placement | `measure.py`, `place.py` |
| Sources (the only caller is `AudioEngine`) | `sources/openverse.py` (CC0 clips), `sources/synth.py` (code-made effects), `sources/music.py` (ACE-Step) |
| Engine: Auto / Ask-me sourcing, pick | `engine.py` |
| Spotting: scene cuts -> draft cues | `spot.py` |
| Checks incl. rendered placement error | `qa.py` |
| Mix, ducking, stems premix, loudness master | `mix.py` |
| Export: stems, M&E, cue sheet, credits | `stems.py` |
| REST | `engine/api/routers/audio_studio.py` (`/api/audio/studio/*`) |
| MCP | `engine/mcp/tools/audio_studio_tools.py` (`panelflow_chronoflow_audio_*`, profiles `chronoflow`, `all`) |

Plans live in `<app data>/audio_studio/plans/<plan id>/` (`plan.json`, `takes/`, `renders/`, `exports/v<N>/`). The Audio page (Phase 4) is described below.

## Licences (checked 2026-11-15 from the primary files)

| Source | Licence | Use |
|---|---|---|
| ACE-Step 1.5 | MIT | in use for music |
| Code-made effects | own code, CC0 | in use |
| Openverse clips | per item; engine accepts CC0, CC-BY only when `allow_cc_by` | in use (previews are lossy mp3) |
| Earshot | MIT | Phase 2 |
| Stable Audio 3 / Open Small | Stability Community licence, gated; free commercial below USD 1M annual revenue (secondary reports; text not read) | Phase 3, owner accepts the gate. **Re-check if income nears USD 1M** |
| HunyuanVideo-Foley | Tencent Hunyuan Community; not valid in EU/UK/South Korea (owner is in India); outputs must not train another AI model | Phase 5 |
| MMAudio weights, ThinkSound, Woosh, TangoFlux, AudioLDM 2, MusicGen | non-commercial | never |
| Pedalboard | GPL-3 | do not link; mixing uses ffmpeg |

## Honest limits

- **No listening.** All checks are measurements and rules. The owner must listen to a master before publishing.
- The placement error (ms) compares where a rendered hit lands with its frame using the same onset detector that placed it. It proves the pipeline is exact (about 0.02 ms), not that the detector matches what a person hears.
- Scene detection uses ffmpeg's scene score at 0.3: a hard cut between two similar-brightness colours scored near 0 in a test and was missed. Add hits by hand when a cut is missed.
- ACE-Step defaults to 85 BPM / D Minor unless the cue has `hints`; `engine/audio/providers/ace_step.py` is unchanged.
- The local vision pass that would describe each scene is not built; the calling agent writes the intents.
- `Track.pan` is stored but not applied.

## Measured (Phase 1, 2026-11-15, driven through the MCP tools on real videos)

Run through a router-only server on port 8766 (the owner's live engine on 8765 runs older code and was not restarted).

| | Mosquito reel (66.4 s, 1080x1920, 30 fps) | Dawn Gate draft (565.7 s, 1080p, 24 fps) |
|---|---|---|
| Spotting | 14 picture cuts | 139 cuts in 14 s |
| Cues sourced | 14 whooshes + 1 slap from Openverse CC0 (all `CC0 1.0`, Freesound), music take reused | 10 whooshes + 1 door from Openverse CC0 |
| Placement error (rendered hit vs its frame) | 15 hit cues, **max 6.9 ms, all under 40 ms** | 11 hit cues, max 6.9 ms |
| QA | 0 errors, 3 warnings (takes peaking at -0.3, -0.8, -1.0 dBFS) | 1 error (a failed cue, below), 2 warnings |
| Master | -14.1 LUFS, -1.5 dBTP, LRA 4.7; master, stems and video all 66.37 s | -14.3 LUFS, -1.5 dBTP, LRA 13.1; mix took 25 s |
| Music under narration | ducked by 5.5 dB on average (11.9 dB at most); the narration track had no pauses, so no un-ducked comparison exists | no music |
| Export | stems, M&E, master wav + mp4, cue sheet, credits written | not exported |

Looked at: a spectrogram and waveform of the reel master (speech bursts, one whoosh swell at the 9.4 s cut, no clipping). Not listened to.

What the real runs found (all fixed with a failing test first, see git history): `put_plan` replaced the cue list; the providers report called a missing ACE-Step "ok"; mp3 clips were measured by a different decoder than the mixer used (about 25 ms) and the "peak" of a two-lobed whoosh flipped lobes (about 150 ms, now an energy centroid measured at 48 kHz); Auto gave every cut the same clip (now prefers an unused one); the ducked music stem lost up to 0.16 s of tail.

Not exercised: ACE-Step itself (not installed at `C:\Tools\ACE-Step-1.5`, GPU 15.8/16.3 GB busy; the reel reuses a music take it had made earlier), cue "no match" cases for `mosquito buzz` and `night room tone` (they failed with a stated reason, which is the intended behaviour).

## More limits found

- **Openverse's anonymous API rate-limits.** After roughly a hundred requests in one day it answered HTTP 403 and the cue failed with that reason. A free Openverse API key would raise the limit; creating one is the owner's account action, so it is not wired in yet.
- Auto fetches three candidates per cue, so at most three different library clips exist per intent; vary the intent wording across cues for more variety.
- Two cues in the reel (`buzz`, `night`) found no CC0 match at all; the CC0-only default is strict by design.

## Final review (2026-11-15)

A fresh whole-branch review found no critical issues and five important ones, all fixed with a failing test first: lost updates when two calls changed one plan (per-plan lock, slow work outside it, long runs write back only what they measured); the `peak` anchor could land in silence between two far-apart sounds (now the loudest cluster, merging lobes under 0.5 s apart); the music GPU slot used a private resource manager instead of the shared one the job manager uses; `put_plan` could attach any file with any licence to a cue (server-owned cue fields are now refused); a plan with nothing to mix crashed ffmpeg (now a clear error). A malformed Openverse id can no longer reach a file name. Seven minor findings were deferred (negative t_in gives a 502, hit_t is not clamped, a new cut can reuse a sourced cue id, dialogue-track cues are never mixed, credits have no title, provider error text is shared across threads, take paths are not re-checked in the renderer).

## Audio page (Phase 4, 2026-11-16)

A sixth rail page in the ChronoFlow Video Studio (between Color and Deliver). Files: `engine/chronoflow/static/nle/audio.js` (page), `audio-model.js` (pure logic, `node --test tests/js/audio_model.test.js`), `audio.css`, `data-page="audio"` rules in `layout.css`, a rail button and panels in `index.html`, "Open in Audio" in `library.js`.

- **Open a video**: Media -> select one video -> Open in Audio, or Audio -> Open video... A plan is reused when one exists for that file.
- **Left**: plan switcher, Auto / Ask-me sourcing, CC-BY switch, Spot / Source all / QA, the cue list with status chips (placement error shown), QA findings (click one to jump to its cue).
- **Centre**: the video (muted) with frame-accurate time code and transport (Space, Home/End, `,` `.`).
- **Right**: the selected cue: words, kind, lane, hit time with one-frame nudges, what it lands on (start or swell), gain, fades, sourcing mode, provenance and licence with a link, candidates with audition (play on their own, waveform) and Pick, Source / Delete.
- **Bottom**: ruler with picture cuts, five lanes with waveforms, hit markers and the dialogue waveform in DX; drag a block to move its hit (frame snap, snaps to a cut within 8 px), arrow keys nudge a frame, wheel zooms at the cursor, Shift+wheel scrolls. Mixer: Dialogue / Music / Effects faders, mute and solo, level meters, Preview mix (renders the three stems as m4a), Master (measures LUFS / true peak / LRA), Export.
- **How playback works**: the engine renders dialogue, music and effects (the same code as the export), the page plays them through Web Audio gain nodes in step with the video (re-seeked when more than 60 ms apart). A fader is a live trim relative to the gains the stems were rendered with and is saved on the plan (`tracks[].gain_db`); the preview then reads "out of date" until you press Preview mix again.
- **API added for it**: `GET /plans`, `GET /plans/{id}/video` (Range), `GET /plans/{id}/takes/{id}/peaks`, `GET|POST /plans/{id}/preview`, `plan.cuts` stored by Spot; `put_plan` now upserts tracks like cues.
- **Checks**: `tests/ui/audio_page_check.py <4..8|all>` drives the real page in headless Chromium against an isolated engine on port 8767 (temporary data folder). See its docstring.

Limits: browser playback is not sample accurate (judge the mix by ear, then use Master); the effects fader sets sfx, ambience and foley together; with a dialogue fader move the exact ducking changes only after Preview mix; no loudness meter in the browser (Master measures on the server); no library search box; no live timeline audio in Edit.

Final review of the Audio page (2026-11-16): no critical findings; five important ones fixed with UI checks (`audio_page_check.py 9`): one shared busy flag (now a counter), slow results landing on whichever plan was open (now dropped unless the plan is still open, and the newest plan load wins), "Open in Audio" racing the page's own load, the inspector rebuilding under typed text (now kept, focus follows Tab), and the Effects fader flattening sfx / ambience / foley (now moves them together). Also fixed: seeking while playing resyncs the stems at once, the video is not reloaded when you return to the page, source links are http(s) only. Deferred minors: two simultaneous `POST /preview` calls can collide, held arrow keys lose nudges, a failed drag stays drawn until the next redraw, a cue with both a hit and an end is drawn from `t_in`, shift-wheel can scroll past the end, the meter timer never stops, Space does not play right after clicking a cue row, Delete cue has no undo, the "To" field cannot be cleared, the page layout below 1000 px width is untested.

## Audio Studio: a sound editor, and audio tracks on the timeline (2026-11-16)

Design: `docs/superpowers/specs/2026-11-16-audio-editor-and-timeline-audio-design.md`. The first version of the Audio Studio tab showed the video, a cue sheet and a mixer; the owner
asked for **only the editing of sound** there, with the result going onto the Video Studio timeline. That version was replaced.

- **Audio Studio tab** (`static/nle/sound-editor.js`, REST `/api/audio/library`, MCP `panelflow_audio_library_*`): a library of sounds (voice, music, effects) with **New sound**
  (Speak text: Kokoro / Qwen3-TTS; Make music: ACE-Step; Find an effect: code-made or Openverse CC0, heard before keeping; Import a file or a video's sound; Record from the
  microphone), a large waveform (drag to select, wheel to zoom, Space plays, Delete removes the selection, Ctrl+Z / Ctrl+Y), 20 tools with Preview before Apply (Edit: trim, delete,
  silence, insert silence, repeat, split, duplicate, join; Volume: gain, normalize (loudness or peak), fades; Time and pitch: speed, pitch, reverse; Effects: EQ presets, reverb, echo,
  compressor; Clean up: noise reduction, de-ess, hum, shorten silences), a version list (each edit is a new version, nothing overwritten), licence and source line, rename, kind,
  Delete (to a trash you can restore; emptying it asks), **Send to Video Studio**.
- **Video Studio timeline**: lanes **A2 Voice, A3 Music, A4 Effects** under the clip sound (A1). Drag, trim, split, fades, gain, per-track mute, waveforms, Web Audio playback with the
  music ducked under the voice; the Media Pool **Sounds** bin (+ Add at the playhead, or drag onto a lane); Bake Master Cut and Deliver mix them onto the picture
  (`engine/audio/library/timeline_mix.py` reuses the Sound Plan mixer: ducking, -14 LUFS). Old timelines without `audio` load as before.
- **Quick Audio page** (Video Studio rail) is unchanged and is the helper that places sounds on picture cuts; its new **Send to timeline** puts every ready cue on A2-A4 (and its take,
  with licence, into the library). Sending again replaces the earlier send.
- Narration cues and the review fixes from the first version stay (narration provider, script, fix, `plans/from_timeline`).

Measured (real data): a Kokoro line edited through speed 1.25x (4.175 -> 3.34 s), pitch -3 (length kept), hall reverb, loudness normalize (-15.4 LUFS, peak -1.5), delete 0.6 s;
noise reduction on that line plus white noise at -34 dBFS needed the noise floor set from the sound itself (ffmpeg default removed 0.2 dB, set from the measured floor it removed
12 dB light / 40 dB strong), and the filter's 1200-sample delay is compensated; a timeline export with voice, music and effect put the voice at its second, trimmed the effect to
its part, ducked the music under the voice and landed within 1.5 LU of -14. Checks: pytest 219 (audio library, studio, deliver), node 88, UI checks 4-11 against an isolated engine.

Speak a script (2026-11-16): Audio Studio -> New sound -> "Speak a script". Paste text; each paragraph (or each sentence of a single paragraph) becomes a voice sound named
"Line NN: ..." via `POST /api/audio/library/sounds/script` (`make.make_script`; a failing line stops the run and the error names it, earlier lines stay). Then "Place back to back"
(A2 Voice from the playhead, real lengths + 0.4 s) or "Place one per picture cut" (line i on picture cut i of the timeline; extra lines follow the last). The status line says how
many lines run into the next one. A placed sound whose library sound was edited since shows "Update to latest (vN)" in the inspector (resets the trim to the new take).
Measured: 3 real Kokoro lines placed on a 4-picture timeline at 0 / 2 / 4 s, edit -> update to v2 (UI check 12). Not done: lane marker for out-of-date sounds, Qwen3 voice for scripts untested here.

Not verified: listening to anything (only measurements and spectrograms), ACE-Step inside the editor (no ACE-Step server on the test engine), Qwen3-TTS inside the editor, microphone
recording with a real microphone (the browser path was not exercised headless), Web Audio timing against the picture beyond the meter moving, the Tauri window, drag from the
Media Pool in a real mouse session (Playwright's drag was used). Known limits: sounds on the timeline only play at 1x (shuttle speeds are silent), the timeline stores a sound's
file version (editing the sound later does not change items already placed), speed and pitch use rubberband when ffmpeg has it and a lower-quality fallback otherwise, UI check 11 leaves
a project record in the test engine's data (use a fresh data folder).

## Sound page (2026-12-23)

Design: `docs/superpowers/specs/2026-12-23-sound-page-design.md`. Video Studio -> **Sound** (`static/nle/sound-page.js`): the film on top, every sound on **named rows** under it
(`tl.rows`, rules in `model.js`), the selected sound (volume, fades, start, row) or the sound library on the right. Same timeline, undo and server copy as Edit.
- A timeline with rows exports through `mix_exact` (`engine/audio/library/timeline_mix.py`): the volumes as set, no auto-level, no loudness target, a limiter for peaks.
  Older timelines keep the old mix. The browser preview uses its own limiter, so the very loudest moments can differ a little from the file.
- Checks: `tests/js/nle_model.test.js` (rows), `tests/unit/audio_library/test_timeline_exact.py`, `tests/ui/sound_page_check.py` (drives the real page).
- **Agents** edit the same sounds with `panelflow_chronoflow_sound_get` / `panelflow_chronoflow_sound_edit` (rules: `engine/chronoflow/timeline_sound.py`): one request is one list of
  changes, all or none, one Ctrl+Z, and the page shows a note of what changed. If the owner saves an edit at the same moment it is applied on top of it; an undo stays undone.
  Without the tools: `python -m engine.chronoflow.timeline_sound <job id> '<json list>'` (no list = show the rows and sounds). Tests: `tests/unit/test_chronoflow_timeline_sound.py`.
- **Tools per sound** (`model.js`; the browser plays them in `soundShape`, nle.js; the export makes the same samples in `_shape`, timeline_mix.py): `curve` [[seconds in the file, dB]],
  `pan` -1..1, `tone` {low, high dB; muffle 0..1}. Several sounds at once (Ctrl+click, Shift+drag a box, Ctrl+A for the row), copy / paste / duplicate, swap (the strike keeps its
  moment), strike on a frame (`audio/library/hits.py`), changed copies (`/sounds/{id}/variant`: pitch, speed, room...; the original stays). Solo is for listening only, never exported.
- **Stable Audio 3** (`audio/studio/sources/stable_audio.py`, tab "Make a sound", `panelflow_audio_library_generate`): runs in the local ComfyUI, takes are heard before one is kept.
  Files: `D:/Tools/stable-audio-3`, linked into ComfyUI as `models/checkpoints/stable_audio_3` and `models/text_encoders/stable_audio_3`. ComfyUI keeps a copy of each take in
  `output/panelflow`. Licence: Stability AI Community (free below 1M USD yearly revenue; the owner registers before commercial use).
- Checks: `tests/ui/sound_tools_check.py` (also compares browser and export samples), `tests/unit/audio_library/test_generate.py`. Not verified: how it sounds to a person, the Tauri window.
