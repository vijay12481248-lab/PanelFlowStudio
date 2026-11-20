---
id: guide-inpaint-vs-redraw
title: Inpaint or redraw a picture with a defect
roles: image_artist, quality_reviewer
tags: inpaint redraw repair defect extra hands anatomy picture fix inspector publishable seed mask
verified: 2026-11-20
calls: engine.original.anatomy.draw.draw_picture(check=True) (redraw loop); POST /api/inspector/repair/image (inpaint repair); POST /api/inspector/image (check only); MCP panelflow_anatomy_flag; MCP panelflow_anatomy_stats
---
Decision: REDRAW first. The anatomy loop redraws with a new seed while a defect is confirmed and delivers the cleanest picture with its report. Inpaint repair runs end to end but its result was not production quality on the only two real pictures tried, so an inpainted picture always goes to the owner before it is used.

- Redraw loop: `generate_checked(...)` draws, reviews, and redraws with seed + 7919 while a defect is confirmed (default 4 attempts, 240 s). [src: docs/ANATOMY_REVIEW.md | `generate_checked(...)` draws, reviews, and redraws with seed + 7919 while a defect is confirmed]
- Redraw measured on real klein pictures: both four-hand seeds (101, 103) were caught as confirmed `extra_hands` and redrawn clean on the second attempt; about 75 s for a picture that is clean at once and 150 s with one redraw; seed 102 needed three attempts. [src: docs/ANATOMY_REVIEW.md | About 75 s for a picture that is clean at once and 150 s with one redraw] [src: docs/ANATOMY_REVIEW.md | redrawn clean on the second attempt] [src: docs/ANATOMY_REVIEW.md | seed 102 needed three attempts]
- Calibration gate on 29 agent-labelled pictures (14 with a known defect, 15 clean): recall 4/4 and 0 confirmed false alarms in 15 clean pictures (extra hands and doubled objects only). [src: docs/ANATOMY_REVIEW.md | 0 confirmed false alarms in 15 clean pictures] [src: docs/ANATOMY_REVIEW.md | 29 pictures: all 14 with a known defect and a fixed sample of 15 clean ones]
- A defect is only redrawn when confirmed (both judges, or one judge from two views); a suspected flag never counts as a detection and never triggers a repair. [src: docs/quality_inspector/AUDIT_2026-11-20.md | a suspected flag never counts as a detection]
- Inpaint measured (klein cross-legged 101 and 103, Animagine XL inpaint): the extra hands went, 62 s for two passes (0.65 then 0.78 denoise) on one picture, but the knees became doll-like joints and by eye neither picture is publishable. [src: docs/quality_inspector/AUDIT_2026-11-20.md | inpaint, 2 passes (0.65 then 0.78 denoise), 62 s] [src: docs/quality_inspector/AUDIT_2026-11-20.md | knees became doll-like joints] [src: docs/quality_inspector/AUDIT_2026-11-20.md | neither is publishable]
- Cause found: the mask is the whole lower third (full width), and the inpaint model is not matched to the art style. [src: docs/quality_inspector/AUDIT_2026-11-20.md | the mask is the whole lower third (full width)]
- The inspector still said PASS 94.8 for both: it is too generous after a repair because it does not see the new artefacts. [src: docs/quality_inspector/AUDIT_2026-11-20.md | too generous (it does not see the new artefacts)]
- Rule in code: an inpainted picture is not publishable until the owner has looked at it (`RepairResult.publishable`). [src: docs/quality_inspector/AUDIT_2026-11-20.md | an inpainted picture is not publishable until the owner has looked at it]
- The registry's `qwen_image_21_inpaint` is retired (licence), so do not choose it. [src: docs/quality_inspector/AUDIT_2026-11-20.md | The registry has `qwen_image_21_inpaint` but that model is retired (licence)]
- Blind spots: extra feet and legs are not checked; pose checks and merged bodies are not trustworthy yet and are never redrawn on unless both judges agree. [src: docs/ANATOMY_REVIEW.md | Extra feet and legs are not checked] [src: docs/ANATOMY_REVIEW.md | pose checks and merged bodies]
- Never judge anatomy from thumbnails: count hands at 380 px or larger, and make the judge list each hand rather than give a number. [src: AGENTS.md | asking a judge for a NUMBER of arms is wrong]
- Not measured: inpaint with a style-matched model or a tight mask, any picture other than the two above, and video repair (no defective video exists).
