---
id: guide-directing
title: Direct a Short: story, beats, shots, light, sound, pacing, continuity
roles: director
tags: director story script hook beat structure shot framing composition light colour performance sound silence pacing continuity short reel
verified: 2026-11-22
---
Decision: plan the film before writing a word: `director_plan` returns the beat sheet and every craft decision, write the five scenes inside that plan, then check the saved spec with `reel_spec_check` (problems plus directing notes).
- The five-beat spine is hook, setup, escalation, turn, payoff. [src: docs/DIRECTOR.md | The five-beat spine is hook, setup, escalation, turn, payoff.]
- The hook is 3-7 words, present tense, in the viewer's own words, and does not reveal the turn. [src: docs/DIRECTOR.md | The hook is 3-7 words, present tense, in the viewer's own words, and does not reveal the turn.]
- The turn is the shortest line, and it is the only beat that earns silence. [src: docs/DIRECTOR.md | The turn is the shortest line, and it is the only beat that earns silence.]
- The last line pays off the film and carries the comment bait. [src: docs/DIRECTOR.md | The last line pays off the film and carries the comment bait.]
- One character, one place, one time of day, and the same screen direction across cuts. [src: docs/DIRECTOR.md | One character, one place, one time of day, and the same screen direction across cuts.]
- The plan translates every shot into what is seen, because a film term in a picture prompt makes the image model draw a camera. [src: docs/DIRECTOR.md | The plan translates every shot into what is seen, because a film term in a picture prompt makes the image model draw a camera.]
- The H3 clip is a static shot with one action, so the plan directs the still and that one movement, never a camera move it cannot deliver. [src: docs/DIRECTOR.md | The H3 clip is a static shot with one action, so the plan directs the still and that one movement, never a camera move it cannot deliver.]
- The spec keeps the Director's decisions under the `director` key and the directing notes under `director.notes`. [src: docs/DIRECTOR.md | The spec keeps the Director's decisions under the `director` key and the directing notes under `director.notes`.]
- The plan is deterministic: the same brief produces the same beat sheet. [src: docs/DIRECTOR.md | The plan is deterministic: the same brief produces the same beat sheet.]
- Not measured: whether a planned film is liked more than an unplanned one; the owner's rating of finished reels is the honest measure.
