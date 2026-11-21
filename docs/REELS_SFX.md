# Reel sound effects: why they did not match, and how they are made now

Code: `tools/reels/sfx_plan.py` (planner, check, mixer, report), `tools/reels/sound_pass.py` (narration / dialogue reels), `tools/reels/cine.py` (cinematic reels call the planner),
`tools/reels/sfx_audit.py` (re-creates the old behaviour on a finished reel). Tests: `tests/unit/test_reels_sfx_plan.py`. Measured 2026-11-21 on r11 and r12; sounds are code-made (nothing to license).

## What was wrong (measured, not guessed)
Only the cinematic reels (r11 mosquito, r12 samosa) had effects; the GTA 6 reels r19-r28 and the Studio Team crew's reels have none (voice + ducked music only).
In the cinematic path (`cine.py`, before 2026-11-21):

1. **Times were typed by hand before the voice existed.** `sfx=[("whistle", 2.2)]` means "2.2 s into the shot". After text-to-speech and the beat grid, 2.2 s is whichever word is being spoken.
   r11 shot 5: the slap plays at 14.86 s, on the word "Lights"; "slap your own face" is spoken at 17.97 s (3.1 s early). r12 shot 4: the whistle blows on "spoon", the line says "referee" 1.5 s later.
2. **Effects were chosen as comic punctuation, not from the picture.** r12: a crowd under "Ladies and gentlemen" (no crowd drawn), a `ding` while the boy points at a window, a whistle in the shot where the grandma winks, a stinger,
   boom, tada. `tools/reels/sfx_audit.py` counts them: r12 30 effects in 56 s, 24 with no source in their shot; r11 37 in 66 s, 17 with no source.
3. **Automatic hits on every transition and camera punch** (boom on flash, thud on punch, zap on glitch) whether or not anything happened; they stacked on top of the hand-written ones (r11 shot 11: slap + boom + boom + thud on one frame; 7 stacked hits in r11).
4. **Nothing checked and nothing was written down.** r11's last buzz was scheduled 0.07 s after the video ended; the owner could not see which sound plays under which picture.
5. The dialogue-reel script `tools/reels/sfx.py` repeats the problem (a hand-typed `CUES[slug]` list per reel, scene + seconds, only for r18_phone_thief); it is not used by the new path.

## The rules now (`sfx_plan.py`)
- A sound needs its **source in the shot's own text** (`img` + `act`): "phone" + "rings", "whistle" + "blows", "thermometer"... Figures of speech are removed first ("sweat drop", "jaws dropped").
- The **moment** comes from the real timing: the spoken word that names the action (Whisper times), else the strongest sudden movement in the shot's video (`motion`), else the first speech-free gap (long sounds such as a ring), else the shot start, which the report labels a GUESS.
- A sound with no physical source (stinger, rimshot, riser, scratch, tada) is allowed only when the spec names the shot's story beat: `beat="punchline" | "reveal" | "twist" | "win" | "build" | "replay"`.
- Hand-written `sfx=[...]` entries still work but go through the same source check, and a time derived from the shot replaces the typed one. A source named only in the spoken line (an off-screen buzz) is accepted and marked.
- Hits within 80 ms collapse into one; at most three sounds per shot; nothing outside the video; effects duck under speech by a per-rule amount (impacts 3 dB, sustained sounds 6-10 dB).
- A whip pan gets a whoosh and a zoom cut a swoosh (the motion is visible); a flash cut or camera punch gets nothing unless the picture itself has an impact.
- **Report next to every video**: `cue_report.md` and `cue_report.json` (time, effect, shot, evidence, how the time was found, the words playing, refused cues with the reason, mix numbers).

## Use
```
.venv\Scripts\python.exe tools/reels/sound_pass.py <slug | module:VAR>      # after make_reel.py assemble: plans, mixes, re-burns the mp4, writes the report
.venv\Scripts\python.exe tools/reels/sound_pass.py <slug> --plan-only       # the report only
.venv\Scripts\python.exe tools/reels/sfx_audit.py spec_samosa:SAMOSA r12_last_samosa   # the old behaviour against the words
```
Cinematic reels get the planner automatically (`cine.py` writes `cue_report.md` in the reel folder). To add a sound: a rule in `RULES` (effect, action regex, source regex, optional spoken-word regex) and, if new, a synth in `OWN`.

## Not verified
Nobody has listened to the result (agents cannot hear); the numbers show where each sound lands and how loud it is against the voice, not how it sounds. The synths (phone ring, alarm, tick, controller mash, knock, thermometer beep) are simple code-made sounds.
Rule coverage is as wide as the vocabulary in `RULES`: a shot whose sound is not covered gets no effect (reported as "shots with no effect"), which is the safe failure.
