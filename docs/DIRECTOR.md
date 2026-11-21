# Director

The Director is the Studio Team role that owns a film from the owner's brief to the cut. A real director does not
only write lines: they find the story and its theme, choose the structure and the beats, cast and block the actors,
choose the shot size, angle, composition, light and colour, direct the performance, plan the sound and the silences,
set the cut rhythm and the loop, keep continuity, and then review the cut against the plan. This document says how
each of those jobs is carried out in PanelFlow, what is deterministic, what the local model writes, and what is not
yet measured.

Code: `engine/studio_team/shorts/director_craft.py` (the craft and the plan), `engine/studio_team/shorts/director.py`
(the spec writer and its validation), `engine/studio_team/shorts/tools.py` (`director_plan`, `reel_spec_check`),
`engine/studio_team/agents.py` (the role), `engine/studio_team/atlas/guides/directing.md` (the Atlas recipe).
The pipeline the spec feeds: `tools/reels/make_reel.py`; the format rules: `.claude/skills/shorts-reels-production/`.

## What the Director owns

| Aspect | The decision | Where it lives |
|---|---|---|
| Story and theme | the dramatic question, the one idea, the stakes | `Format.dramatic_question`, `build_plan` |
| Structure | which beat does what, in which order | `Format.structure`, `structure_for` |
| Script | the hook, the line per beat, the word budget | `Beat.line_intent`, `words_for`, the model |
| Casting and performance | one look sheet, one clear action per scene, exaggeration or restraint | `Direction.performance`, `_TONE` |
| Staging and blocking | where the body is, what it faces, screen direction | `Direction.composition`, `CONTINUITY` |
| Cinematography | shot size, angle, depth, what fills the frame | `Direction.shot`, `Direction.picture` |
| Lighting and colour | key direction, contrast, time of day, palette | `Direction.lighting`, `Format.palettes` |
| Production design | place, props, the object that carries the story | `CONTINUITY`, `Beat.picture` |
| Sound | music, BPM, key, silence, physical effects, the button | `Format.music/bpm/key`, `Direction.sound`, `beat_marker` |
| Editing and pacing | seconds per beat, cut on action, hard cuts, the loop | `split_seconds`, `Direction.transition` |
| Continuity | same character, prop, place, light side, direction | `CONTINUITY` |
| Review | the twelve questions the cut must survive | `CHECKLIST` |

## The plan

The five-beat spine is hook, setup, escalation, turn, payoff. A format may replace a beat with one that fits its
kind of film (a warm story has a complication, an explainer has a mechanism, a list has items), but the first beat
always stops the swipe and the last always lands the film.

The hook is 3-7 words, present tense, in the viewer's own words, and does not reveal the turn. It is a picture, a
sound and a line at the same time; the picture must already contain the problem.

The turn is the shortest line, and it is the only beat that earns silence. It is a small physical change (a blink, a
step back, a hand let go), not a big gesture, because the audience reads the smallest change as the true one.

The last line pays off the film and carries the comment bait. The last picture can return to the first: the loop is
the rewatch.

One character, one place, one time of day, and the same screen direction across cuts. A second character is allowed
only when the story needs one; a change of side is a reversal, and it is used once.

The plan is deterministic: the same brief produces the same beat sheet. The palette variant is chosen from a stable
hash of the topic so two briefs do not look the same, but a re-run of one brief does.

### Shot grammar, translated

The plan translates every shot into what is seen, because a film term in a picture prompt makes the image model draw
a camera. A close shot becomes "the face fills the frame"; a wide shot becomes "full body, small in a big space"; an
insert becomes "only the object, large in the frame". The film term is kept in the stored plan for the crew, never in
the text that reaches the picture model.

The H3 clip is a static shot with one action, so the plan directs the still and that one movement, never a camera
move it cannot deliver. A push-in or a pan would have to come from the clip model, and the measured result of asking
for one is drift, not cinema.

### Sound

Music carries the film's tone: comedy is bright and rhythmic, a warm story is slow and soft, an explainer is steady
and unobtrusive. The BPM and key are part of the plan, not an afterthought. The turn drops the music for one beat.
The payoff resolves it and leaves one button. Physical sounds come from what the picture shows; a sound with no
physical source is allowed only on a beat that names itself (turn, twist, payoff), which the spec records in the
scene's `beat` field for the sound planner.

## The contract

The Director writes a reel spec: `title`, `hook`, `mood`, `narrator`, `palette`, `chars`, `tags`, and exactly five
scenes of `img`, `act`, `line`. With a plan, each scene may also carry `beat` (the story beat the sound planner may
use) and the spec carries the Director's decisions.

The spec keeps the Director's decisions under the `director` key and the directing notes under `director.notes`.
Those notes are what a director would send back: a line that is too long, a repeated line, a missing comment bait, a
line that does not talk about its own picture, a film term that survived, text asked for in a picture, an act with
two actions, a thin character sheet. They never block a spec that the pipeline itself accepts; they are stored and
shown, not hidden.

Hard failures are the pipeline's own: missing keys, the wrong number of scenes, an over-long line, an empty picture.
A hard failure is retried once, with the plan and the exact reason the first answer was refused.

## How to use it

| What | Where |
|---|---|
| Plan a film before writing | agent tool `director_plan(topic, brief?, length_s?, scenes?)` |
| Check a saved spec | agent tool `reel_spec_check(slug)` (problems plus directing notes) |
| Judge the finished cut | the quality gate report carries `director_intent` and `directing_notes`; the reviewer also has `reel_spec_check` |
| Write the spec | the `concept` stage of `short_stickman` (`engine/studio_team/shorts/director.py`) |
| The Atlas recipe | `engine/studio_team/atlas/guides/directing.md` |

The Director agent starts with `director_plan`, writes the five scenes inside it, and checks the result with
`reel_spec_check` before handing off to the image artist and the voice designer. The Quality Reviewer reads the
Director's intent and notes from the gate report, so the cut is judged against the plan and not only against the
generic gates.

## Honest limits

- The model is still the writer of the concrete pictures and lines. The plan constrains it; it does not make a 9B
  model funny. The directing notes surface the weak spots, and the owner's review is the judge.
- The five-scene, 20-32 s format is the only one the Shorts pipeline renders today. The plan can stretch to other
  scene counts, but the spec writer asks for five.
- The H3 clip is static; the plan never promises a camera move. Colour, light and composition are directed in the
  still, and the clip carries one action.
- No listening test, no audience test, and no measured link between plan compliance and the owner's rating yet.
- The plan's palette variety is deterministic per topic, not learned from what performed.

Not measured: whether a planned film is liked more than an unplanned one. The honest measure is the owner's rating
of finished reels, and it has not been collected for this change.
