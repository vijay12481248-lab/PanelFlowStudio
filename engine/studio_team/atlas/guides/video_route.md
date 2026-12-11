---
id: guide-video-route
title: Which video route - animate a still, talking shot, action, long continuity
roles: animator, director
tags: video animate still picture image-to-video i2va fl2va h3 fastvideo clip chain long continuity talking dialogue voice walking camera static wan
verified: 2026-12-11
calls: workflow id wan22_14b_i2v_fast (a still that should move); workflow id wan22_14b_flf2v_fast (between two pictures); workflow id wan_animate_2 (motion transfer from a driving clip); engine.original.clip_eval.evaluate (judge a clip)
---
Decision: a single still that should move -> `wan22_14b_i2v_fast`, one clip = one shot, one action, up to about 5 s, static camera. A move between two checked pictures -> `wan22_14b_flf2v_fast`. A spoken shot -> a silent clip with the line's voice mixed over it (no lip sync). Longer takes -> several shots.

- One clip is at most 81 frames at 16 fps; a longer request is refused and must be split. [src: engine/comfyui/wan_video.py | 16 fps, 4k+1 frames, at most 81]
- Every clip carries a silent audio track; voices, music and effects are added afterwards. [src: engine/comfyui/wan_video.py | Every clip carries a silent audio track]
- A last-picture-only clip is made with the first-to-last graph without a start picture. [src: engine/comfyui/wan_video.py | first + last picture, or the last picture only]
- Frames are rendered at 480p; larger requests are scaled down with their shape kept. [src: engine/comfyui/wan_video.py | A 16 GB card renders Wan 2.2 14B at 480p]
- Spoken shots: the film master lays each line over its clip. [src: engine/original/film.py | each line's wav is mixed over its silent clip]
- Never call a clip good or fixed from the prompt or from a VLM alone: run `engine.original.clip_eval.evaluate` and look at the contact sheet. [src: engine/original/clip_loop.py | def improve_clip]
- Not measured: clip quality, timing and identity drift for the Wan 2.2 workflows on this machine.
