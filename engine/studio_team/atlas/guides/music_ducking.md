---
id: guide-music-ducking
title: Add background music with ducking, then master
roles: voice_audio, editor
tags: music background ducking duck narration voice mix master loudness lufs stems sfx cue sheet ace-step audio
verified: 2026-11-20
calls: MCP panelflow_chronoflow_audio_providers; MCP panelflow_chronoflow_audio_create_plan; MCP panelflow_chronoflow_audio_spot; MCP panelflow_chronoflow_audio_put_plan; MCP panelflow_chronoflow_audio_source_cue; MCP panelflow_chronoflow_audio_qa; MCP panelflow_chronoflow_audio_mix; MCP panelflow_chronoflow_audio_master; MCP panelflow_chronoflow_audio_export
---
Decision: put the music in a sound plan as a `music` cue and let the Audio Studio mixer duck it under the dialogue; do not also turn it down by hand. Order: providers, create_plan, spot, put_plan (write the music cue with `t_in`, `t_out` and optional `hints`), source_cue, qa, mix, master, export.

- The order of work: `providers` (what works now), `create_plan {video_path}` (the video's own audio is the dialogue unless you pass `dialogue_path`), `spot`, write cues with `put_plan`, `source_cue`, `qa`, `mix`, `export`. [src: .claude/skills/audio-studio-production/SKILL.md | `create_plan {video_path}` - probes fps and duration] [src: .claude/skills/audio-studio-production/SKILL.md | `mix` - preview master (dialogue + music ducked under it + effects, limiter, loudness)]
- Music cue: `t_in`, `t_out`, optional `hints: {bpm, key_scale}`; without hints ACE-Step falls back to 85 BPM, D Minor. Keep the prompt wording soft ("soft pads, no lead melody") when narration is on top. [src: .claude/skills/audio-studio-production/SKILL.md | Without hints ACE-Step falls back to its defaults (85 BPM, D Minor)]
- Music already ducks under dialogue; do not also turn it down by hand without a reason. [src: .claude/skills/audio-studio-production/SKILL.md | Music already ducks under dialogue; do not also turn it down by hand without a reason.]
- Measured on a real 66.4 s reel: music ducked by 5.5 dB on average (11.9 dB at most); master -14.1 LUFS, -1.5 dBTP, LRA 4.7. [src: docs/AUDIO_STUDIO.md | ducked by 5.5 dB on average (11.9 dB at most)] [src: docs/AUDIO_STUDIO.md | -14.1 LUFS, -1.5 dBTP, LRA 4.7]
- That narration track had no pauses, so no un-ducked comparison exists. [src: docs/AUDIO_STUDIO.md | the narration track had no pauses, so no un-ducked comparison exists]
- On the Video Studio timeline the same mixer is reused (ducking, -14 LUFS) when you Bake Master Cut or Deliver. [src: docs/AUDIO_STUDIO.md | `engine/audio/library/timeline_mix.py` reuses the Sound Plan mixer: ducking, -14 LUFS]
- Master tool: normalises to -14 LUFS (YouTube/Streaming) or -23 LUFS (EBU R128) with a true-peak ceiling of -1.0 dBFS. [src: engine/mcp/tools/audio_studio_tools.py | -14 LUFS (YouTube/Streaming)]
- H3 film pipeline only: music is mixed about 27 dB under the voices; at 17 dB it buried quiet lines (WER 6.6% vs 1.7%). [src: .claude/skills/minimax-h3-video-production/references/audio-and-dialogue.md | at 17 dB it buried quiet lines (WER 6.6% vs 1.7%)]
- Licence: ACE-Step 1.5 is MIT (in use for music); Openverse clips are accepted only when CC0 unless `allow_cc_by`; CC-NC and unknown licences are refused by the engine. [src: docs/AUDIO_STUDIO.md | ACE-Step 1.5 | MIT] [src: .claude/skills/audio-studio-production/SKILL.md | CC-NC and unknown licences are refused by the engine]
- There is no listening in any check: all checks are measurements and rules, so the owner must listen to a master before publishing. [src: docs/AUDIO_STUDIO.md | All checks are measurements and rules]
- Limits: music generation is slow and holds the single GPU audio slot; `export` refuses while any cue is draft, needs_pick or failed. [src: .claude/skills/audio-studio-production/SKILL.md | it holds the single GPU audio slot]
- Not measured: a listening test of any mix, and the ducking depth against narration that has pauses.
