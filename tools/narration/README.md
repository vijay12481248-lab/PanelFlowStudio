# Narration measurement tools

Two instruments used by the narration work. Both are read-only: they write only temporary
files and print measurements. They exist so that "the narration sounds flat" and "the pace
works now" are numbers, not opinions.

## `take_metrics.py <run_dir> [--json]`

Reads a finished run directory (`<workspace>/narration/<run_id>/`) and reports, per take:
duration, median F0, within-take F0 spread, loudness, the voice profile and the WER. Then
summarises the chapter:

- **median F0 range** across takes — a chapter told by one voice in one mood sits in a
  narrow band;
- **loudness spread** — real emotional range moves the level, a flat read does not;
- **voices / providers** — more than one voice means casting is reaching the engine;
- **emotion F0** — the mean pitch per directed emotion, which is where "angry" and
  "tragic" should visibly separate.

Example (the pre-repair baseline, 41 takes):

```
takes 41 | voices marcus | providers qwen3-tts-1.7b
median F0 110.4 Hz (sd 11.0, range 91.3-136.4)
loudness spread 4.1 dB | mean WER 0.011
```

## `tts_control_probe.py`

Synthesises one sentence at two paces (and two emotions through the studio batch path) and
prints whether the direction arrives. This is the regression test for the control channel:

- pace 0.80 vs 1.20 must differ in duration by ≥ 1.35×; before the repair it differed by
  1.03× (the pace was dropped before synthesis);
- pitch must stay within ~10 % between the two, because the tempo change is a
  pitch-preserving stretch.

Uses the installed Qwen3-TTS model and the GPU; one run takes a couple of minutes.
