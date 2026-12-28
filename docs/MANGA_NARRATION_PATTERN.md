# Manga Explained Narration Pattern - Measured Reference (2026-12-15)

Measured from the three reference videos below: full auto-caption transcripts
(de-duplicated rolling captions), six 120 s audio samples (start + mid per video,
ffmpeg loudnorm / volumedetect / silencedetect / 50 ms RMS windows), video frames
from a low-resolution section of the first video, and thumbnail/metadata pulls.
Local evidence lives under `review_narr/` (transcripts, samples, `analyze.py`,
`audio.py`) - **do not commit those files** (third-party audio/video); this doc
keeps the numbers so the pattern survives without them.

| Video | ID | Duration | Words (cleaned) | Pace | Sentences mean/median/p90 | <=15w | Questions | Quotes | POV |
|---|---|---|---|---|---|---|---|---|---|
| Everyone Can Only Fuse With One Monster, But I Can Fuse With 10 Million | `0vZ2eg7qnMw` | 7:30:16 | 96,430 | 214 wpm | 11.5 / 10 / 20 | 79.3% | 6.47% | 298 quote chars (~150 spans) | first ("I" starts 395) |
| He Is the World's Evilest Cultivator, Yet as His Lifespan Nears Its Limit, Disciples Betray Him | `oc5GHGQm4Nc` | 4:42:29 | 66,839 | 237 wpm | 10.4 / 10 / 16 | 88.7% | 2.92% | 2 quote chars total | third ("he" 28.6/1000w, hero-name sentence starts 535) |
| I Can Evolve Infinitely Through Training | `Sid-Pw2mUaA` | 8:20:24 | 107,226 | 214 wpm | 12.7 / 11 / 23 | 71.1% | 7.41% | 794 quote chars (~400 spans) | first ("I" starts 654) |

Channel for all three: Manga Explained. Views at measurement: 69,273 / 61,009 / 74,801.

## How they create the narration (the pattern)

1. **Hook = the title contrast restated in line 1 with a number** ("While others
   could only fuse with a single monster, I could fuse with 9.99 million"), or a
   cold open mid-action at peak tension (video 2 opens inside a fight). No
   scene-setting intros. The title promise is paid in the first sentence.
2. **POV follows the source; tense is always present.** First-person sources are
   told as "I" (videos 1, 3), third-person as name + "he" (video 2).
3. **Sentence lock:** median 10-11 words, mean 10.4-12.7, p90 16-23, 71-89% of
   sentences <= 15 words. Short declaratives chained by Then / However / Just
   then / Suddenly / After / But; each unit is event -> consequence.
4. **Numbers carry the telling** (ranks, %, kg, points, months, counts appear
   constantly); vague adjectives are replaced by figures from the source.
5. **Dialogue is paraphrased as story, not performed** (98-100%; video 2 has zero
   direct quotes in 67k words). One narrator voice reads everything.
6. **Questions 3-7% as micro-hooks**, answered by the next line. Exclamations ~0%.
7. **Constant name re-anchoring** for listeners (no picture to resolve pronouns).
8. **No intro/outro/CTA/recap inside the narration.** Transcript-wide search for
   subscribe / next part / thanks for watching / welcome back: zero hits. All
   three end mid-action mid-scene. World rules are compressed into the first
   60-120 s (3-6 short lines), then pure scene telling.
9. **Gapless delivery:** caption gaps > 3 s occur 7 / 3 / 37 times in 4.7-8.3 h;
   pace per 10 min is flat (~210-247 wpm peaks, no intro/outro slowdown).

## Audio measurements (6 x 120 s samples, opus 48 kHz stereo, 89-94 kb/s)

| Video | Sample | Integrated | True peak | LRA | Mean volume | Silences >0.25 s @-45 dB |
|---|---|---|---|---|---|---|
| Fuse | start / mid (2:30 mark) | -14.14 / -14.14 LUFS | +0.97 / +0.79 dBTP | 1.8 / 2.2 | -17.5 dB | 0 / 0 |
| Cultivator | start / mid | -11.79 / -11.92 LUFS | +2.45 / +2.04 dBTP | 1.6 / 1.4 | -15.1 dB | 0 / 0 |
| Evolve | start / mid | -13.98 / -14.26 LUFS | +2.03 / +0.86 dBTP | 2.1 / 2.0 | -17.5 dB | 0 / 0 |

50 ms RMS windows: p1 = -37.2 dBFS (Fuse), -38.4 dBFS (Cultivator); < 0.2% of
windows below -45 dBFS - the track never reaches silence (continuous bed and/or
heavily compressed voice; see Not verified).

## Video measurements (frames at ~12 s / 30 s / 55 s of video 1)

16:9 canvas; the vertical manhua panel is centred (~46% width) over blurred dark
blue night-sky pillarbox carrying a diagonal "Manga Explained" watermark.
Panels are full-bleed colour, sometimes rotated/cropped so speech bubbles are
unreadable; no burned-in captions or lower thirds in the sampled frames. The
narration is fully listen-first: picture is illustration, never required reading.

## PanelFlow mapping (what was improved, 2026-12-15)

Engine (`engine/narration/`), unit-tested (471 narration tests pass):

- `NarratorVoice.pov` (`"third"` default / `"first"`) + `pov_phrase` in
  `artifacts.py`; old saved bibles without the field still validate as third.
- New prompts: `write_scene/v5` (POV, numbers rule, question budget ~1/15 lines
  answered next line, same-pronoun name re-anchoring), `write_candidates/v4`
  (hook = contrast + number / cold open; cliffhanger = stop mid-action, never
  summarise), `repair_line/v3` (POV + keep figures), `critique_voice/v2` (POV).
  Render sites updated: `steps/write.py`, `steps/repair.py`, `review.py`,
  `steps/critique/judges.py`.
- Pace: `WORDS_PER_SECOND` 2.75 -> **3.6** (216 wpm at rate 1.0, directed band
  186-233 wpm) in `steps/perform.py`, `steps/critique/rules.py`, `qa.py`.
  Native Qwen3-TTS pace (~165 wpm) is fitted up by `voice.fit_duration`
  (WSOLA stretch cap 1.40; needs ~1.31 at rate 1.0), still WER-gated per take.
- Pauses (gapless): `marks_to_tts` 200 ms between lines, 450 ms at scene
  turns/reveals (was 250/650); artifact floor `LineMarks.pause_after_ms` 150 -> 120.

OpenCode studio: skill `narration-recap-studio` plus agents `narration-director`,
`narration-writer`, `narration-voice-qa` under the user's global OpenCode config
(`~/.config/opencode/skills|agents`), encoding the thresholds above.

Known remaining gap: `engine/narration` has **no loudnorm master step** - master
assembled chapters to -14 LUFS / TP <= -1.0 dBTP at release (skill spec) until
the engine grows one. Do not copy the references' TP > 0 dBTP masters.

## Not verified (plainly)

- By-ear listening: voice identity/timbre, whether the narrator is human or TTS,
  and the quality of 3.6 wps stretch-fitted takes. Needs a listening A/B on a
  real chapter before trusting pace by ear (transcript pace itself is exact).
- Music bed vs noise floor: RMS proves "never silent", not what fills the gaps.
- Exact panel-change cadence (only 3 frames sampled from 1 of 3 videos).
- Retention/analytics for the hook formulas (no channel analytics access).
- Full end-to-end regeneration of a reference chapter through the new prompts
  (prompt render + unit tests verified; LLM output quality needs a real run).

## Reproduce

```
.venv\Scripts\python.exe -m yt_dlp --skip-download --write-auto-subs --sub-lang en --sub-format vtt -o "review_narr/%(id)s.%(ext)s" <urls>
.venv\Scripts\python.exe -m yt_dlp -f "bestaudio/best" --download-sections "*0-120" --force-keyframes-at-cuts -o "review_narr/audio_%(id)s_start.%(ext)s" <urls>
.venv\Scripts\python.exe review_narr\analyze.py   # transcript stats -> analysis.txt, *.txt
.venv\Scripts\python.exe review_narr\audio.py     # loudnorm/volumedetect/silencedetect per sample
```
