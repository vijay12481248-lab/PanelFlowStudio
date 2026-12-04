"""tools/reels/lipsync.py + lip_check.py: who speaks in a shot, mouth state vs audio, real-duration alignment (r40 'lip sync and narration not matching')."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "reels"))
import lip_check as L  # noqa: E402
import lipsync  # noqa: E402
import make_reel as mr  # noqa: E402
import sfx_plan as sp  # noqa: E402
import spec_gta6_fever_v2 as v2  # noqa: E402
import spec_gta6_fever_v3 as v3  # noqa: E402

REEL = dict(slug="t", voice="boy", on_screen_voice="boy", min_scene=2.8, lipsync=True,
            scenes=[dict(line="hello there", voice="boy"), dict(line="why are you late", voice="boss"), dict(line="voice over", voice="boy", voiceover=True),
                    dict(line="", voice="boy"), dict(line="forced", voice="boss", mouth="speak")])


def test_speaker_rule():
    modes = [L.speaker_mode(s, REEL) for s in REEL["scenes"]]
    assert modes == ["speak", "closed", "closed", "closed", "speak"]   # own voice speaks; other voice, voice-over, no line stay closed; override wins


def test_default_on_screen_voice_is_the_reel_voice():
    assert L.speaker_mode(dict(line="x"), dict(voice="a")) == "speak"
    assert L.speaker_mode(dict(line="x", voice="b"), dict(voice="a")) == "closed"


def test_r41_spec_is_clean_and_r40_scene4_is_rejected_before_any_gpu_time():
    assert mr.check_spec(v3.FEVER_V3) == []
    assert [L.speaker_mode(s, v3.FEVER_V3) for s in v3.FEVER_V3["scenes"]] == ["speak", "speak", "closed", "speak", "closed", "speak"]
    old = dict(v2.FEVER_V2, lipsync=True)          # r40: a thermometer sticks out of the mouth of the boy who speaks scene 4
    bad = L.spec_problems(old)
    assert len(bad) == 1 and "scene 4" in bad[0] and "mouth is occupied" in bad[0]


def test_closed_shot_whose_action_says_he_speaks_is_rejected():
    reel = dict(voice="boy", lipsync=True, scenes=[dict(img="x", act="he shouts into the phone", line="boss line", voice="boss")])
    assert any("action says he speaks" in p for p in L.spec_problems(reel))


def test_frame_grid_and_padded_voice():
    for sec in (0.3, 2.2, 5.9, 6.4, 7.0):
        assert (lipsync.snap_frames(sec) - 5) % 17 == 0 and lipsync.snap_frames(sec) / 24 >= sec
    sr = 48000
    raw = np.ones(int(1.76 * sr), dtype=np.float32) * 0.5
    wav, frames = lipsync.padded_wav(raw, sr, floor_seconds=2.8)
    assert wav.size == round(frames / 24 * sr) and (frames - 5) % 17 == 0
    lead = int(0.15 * sr)
    assert not wav[:lead].any() and np.allclose(wav[lead:lead + raw.size], raw)            # lead silence, then the real line
    assert wav.size / sr >= 2.8 and wav.size / sr >= 0.15 + 1.76 + 0.35                      # floor and tail respected
    assert not wav[lead + raw.size + int(0.3 * sr):lead + raw.size + int(0.34 * sr)].any()  # mouth has time to close before the cut


def _write_audio(d: Path, i: int, seconds: float, sr: int = 48000) -> None:
    (d / "audio").mkdir(parents=True, exist_ok=True)
    sf.write(str(d / "audio" / f"s{i}.wav"), np.full(int(seconds * sr), 0.1, dtype=np.float32), sr, subtype="PCM_16")


def test_assembly_timing_uses_real_length_for_synced_shots(tmp_path):
    reel = dict(slug="t", scenes=[dict(), dict(), dict()], min_scene=2.8, hold=0.4)
    d = tmp_path / "t"
    _write_audio(d, 1, 6.58)          # padded wav of a synced shot: already clip-long
    _write_audio(d, 2, 1.76)          # phone voice, unsynced: voice + hold, floor 2.8
    _write_audio(d, 3, 5.28)          # unsynced narration: voice + hold
    (d / "audio" / "s1.sync.json").write_text(json.dumps({"lead": 0.15, "clip_seconds": 6.58}), encoding="utf-8")
    t = mr.compute_timing(reel, out=tmp_path)
    assert t["starts"] == pytest.approx([0.0, 6.58, 6.58 + 2.8], abs=0.01)     # no extra hold added after the synced shot
    assert t["total"] == pytest.approx(6.58 + 2.8 + 5.68, abs=0.01)


def test_sfx_word_times_follow_the_synced_wav_without_the_extra_offset(tmp_path):
    reel = dict(slug="t", scenes=[dict(line="hello world", img="", act=""), dict(line="phone voice", img="", act="")])
    d = tmp_path
    for i in (1, 2):
        _write_audio(d, i, 3.0)
        (d / "audio" / f"s{i}.wtimes.json").write_text(json.dumps([[0.15, 0.6], [0.7, 1.2]]), encoding="utf-8")
    (d / "audio" / "s1.sync.json").write_text("{}", encoding="utf-8")
    (d / "timing.json").write_text(json.dumps({"starts": [0.0, 3.0], "voice_dur": [3.0, 3.0], "total": 6.0}), encoding="utf-8")
    shots, _ = sp.shots_from_reel(reel, d)
    assert shots[0].words[0][0] == pytest.approx(0.15)               # synced: the wav's own lead silence is the whole offset
    assert shots[1].words[0][0] == pytest.approx(3.0 + 0.12 + 0.15)  # not synced: the assembly adds 0.12 s


def face_frame(mouth: str, size=(540, 960)) -> np.ndarray:
    """A flat cartoon face: black hair above peach skin, dark-red mouth interior when `mouth` is 'open', a thin black line when 'closed'."""
    f = np.full((size[1], size[0], 3), (150, 130, 120), np.uint8)
    cv2.ellipse(f, (270, 300), (130, 120), 0, 180, 360, (15, 15, 15), -1)       # hair
    cv2.ellipse(f, (270, 360), (125, 150), 0, 0, 360, (170, 200, 245), -1)        # skin (BGR peach)
    cv2.circle(f, (225, 330), 14, (20, 20, 20), -1)
    cv2.circle(f, (315, 330), 14, (20, 20, 20), -1)
    if mouth == "open":
        cv2.ellipse(f, (270, 430), (45, 40), 0, 0, 360, (50, 30, 120), -1)
        cv2.ellipse(f, (270, 445), (30, 15), 0, 0, 360, (110, 90, 230), -1)
    else:
        cv2.line(f, (235, 430), (305, 430), (20, 20, 20), 4)
    return f


def test_mouth_signal_separates_open_from_closed_on_a_drawn_face():
    zone = L.mouth_zone(L._anchor_box(face_frame("closed")))
    assert L.open_fraction(face_frame("open"), zone) > L.open_fraction(face_frame("closed"), zone) + 0.1


def write_video(path: Path, states: list[str], fps=30):
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (540, 960))
    for st in states:
        w.write(face_frame(st))
    w.release()


def test_mouth_series_reads_a_video(tmp_path):
    states = (["closed"] * 15 + ["open"] * 15) * 2
    write_video(tmp_path / "v.mp4", states)
    series, _ = L.mouth_series(tmp_path / "v.mp4", scale=1.0)
    assert len(series) == 60 and series[20] > series[5] + 0.1 and series[50] > series[35] + 0.1


def test_judge_speaking_shot_passes_when_the_mouth_follows_the_voice():
    n = 90
    env = np.zeros(n)
    mouth = np.full(n, 0.05)
    for a in range(10, 80, 14):                     # seven words: voice on, mouth open; gaps: voice off, mouth shut
        env[a:a + 8] = 0.2
        mouth[a:a + 8] = 0.3
    v = L.judge_shot("speak", mouth, env, speech_end_frame=80, clip_frames=n)
    assert v["ok"], v
    assert v["sync_corr"] > 0.8 and v["open_while_speaking"] > 0.9 and v["open_while_silent"] < 0.1


def test_judge_rejects_a_mouth_that_ignores_the_voice_and_a_frozen_tail():
    n = 90
    env = np.zeros(n)
    env[10:80] = 0.2
    frozen = np.full(n, 0.05)                        # mouth never opens while he is "speaking"
    v = L.judge_shot("speak", frozen, env, speech_end_frame=80, clip_frames=n)
    assert not v["ok"] and any("no mouth moving" in p for p in v["problems"])
    short = L.judge_shot("speak", np.where(np.arange(n) % 10 < 5, 0.3, 0.05), env, speech_end_frame=80, clip_frames=60)
    assert any("frozen" in p for p in short["problems"])           # the clip ends 20 frames before the voice does


def test_judge_rejects_an_open_mouth_in_a_shot_the_character_does_not_speak():
    n = 90
    env = np.zeros(n)
    env[10:60] = 0.2                                              # the boss talks on the phone
    talking = np.where(np.arange(n) % 12 < 6, 0.3, 0.05)          # the boy's mouth flaps anyway
    assert not L.judge_shot("closed", talking, env)["ok"]
    assert L.judge_shot("closed", np.full(n, 0.05), env)["ok"]


def test_judge_rejects_a_mouth_held_open_all_shot():
    assert any("held open" in p for p in L.judge_shot("closed", np.full(60, 0.3), np.zeros(60))["problems"])


def test_closed_shot_prompt_keeps_the_lips_shut_and_speaking_prompt_carries_the_words():
    r = v3.FEVER_V3
    assert "lips stay gently closed" in mr.turbo_prompt(r, r["scenes"][2])           # boss line, boy on the phone
    assert "lips stay gently closed" not in mr.turbo_prompt(r, r["scenes"][0])       # his own line: silent clip is not used at all
    p = lipsync.speak_prompt(r, r["scenes"][3])
    assert "<d>[English] Sir, I have a very heavy fever. I can barely move.</d>" in p and "lips move in exact sync" in p
    assert "gamer in the gray hoodie" in p


def test_lipsync_reel_does_not_render_silent_clips_for_speaking_shots(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(mr, "REELS", [v3.FEVER_V3])
    monkeypatch.setattr(mr, "turbo_clip", lambda panel, prompt, seed, tag: calls.append(tag) or b"x")
    reel = dict(v3.FEVER_V3)
    d = tmp_path / reel["slug"]
    (d / "panels").mkdir(parents=True)
    for i in range(1, 7):
        (d / "panels" / f"s{i}.png").write_bytes(b"png")
    made = mr._clips_one(reel, tmp_path, "turbo4", {})
    assert made == ["s3.mp4", "s5.mp4"]                       # only the boss's lines (boy listens) get a silent clip
