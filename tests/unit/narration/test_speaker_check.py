"""The voice-identity check: nearest anchor, never a fixed threshold."""
import json
from pathlib import Path

import pytest

from engine.narration import speaker_check
from engine.narration.speaker_check import MIN_MARGIN, VoiceIdentity, match_takes, report


def _axis(i: int, size: int = 6) -> list[float]:
    """A unit vector along one axis: 'different speakers' are far apart in this toy space."""
    vec = [0.0] * size
    vec[i] = 1.0
    return vec


def test_a_take_that_matches_its_character_passes():
    anchors = {"kai": _axis(0), "vex": _axis(1)}
    ids = match_takes({"L1": "kai"}, {"L1": _axis(0)}, anchors)
    assert ids["L1"].verdict == "match" and ids["L1"].best_id == "kai"
    assert ids["L1"].margin == pytest.approx(1.0)


def test_a_take_sung_by_the_wrong_character_is_flagged():
    anchors = {"kai": _axis(0), "vex": _axis(1)}
    ids = match_takes({"L1": "kai"}, {"L1": _axis(1)}, anchors)  # Vex's voice on Kai's line
    assert ids["L1"].verdict == "drift"
    assert ids["L1"].best_id == "vex" and ids["L1"].margin == pytest.approx(-1.0)


def test_a_near_tie_is_a_drift_not_a_guess():
    anchors = {"kai": [1.0, 0.0], "vex": [0.999, 0.001]}
    ids = match_takes({"L1": "kai"}, {"L1": [1.0, 0.0005]}, anchors, min_margin=0.01)
    assert ids["L1"].verdict == "drift" and ids["L1"].margin < 0.01


def test_a_missing_anchor_is_unknown_not_a_failure():
    ids = match_takes({"L1": "ghost"}, {"L1": _axis(0)}, {"kai": _axis(0)})
    assert ids["L1"].verdict == "unknown" and ids["L1"].speaker_id == "ghost"


def test_no_anchors_at_all_is_unknown():
    ids = match_takes({"L1": "kai"}, {"L1": _axis(0)}, {})
    assert ids["L1"].verdict == "unknown"


def test_the_report_lists_drift_and_keeps_the_margin():
    anchors = {"kai": _axis(0), "vex": _axis(1)}
    ids = match_takes({"L1": "kai", "L2": "kai"}, {"L1": _axis(0), "L2": _axis(1)}, anchors)
    out = report(ids)
    assert out["checked"] == 2 and out["drift_lines"] == ["L2"]
    assert out["verdicts"] == {"L1": "match", "L2": "drift"}
    assert out["speakers"]["L2"]["best"] == "vex"


def test_the_default_margin_is_small_but_not_zero():
    # measured spread between speakers on the real library is ~0.045; the guard only rejects ties
    assert 0 < MIN_MARGIN < 0.02


def test_the_identity_step_writes_its_findings_and_names_the_drift(tmp_path, monkeypatch):
    """The compiler step must record what it found and surface drift, not decide silently."""
    from engine.narration import compiler as comp
    from engine.narration.artifacts import ScriptIR, ScriptLine, VoiceTake
    from engine.narration.runtime.audio import Qwen3Tts, VoiceEmbedder

    refs = tmp_path / "refs"
    refs.mkdir()
    for name in ("kai_voice.wav", "vex_voice.wav"):
        (refs / name).write_bytes(b"RIFF")
    monkeypatch.setattr("engine.narration.runtime.voices.reference_dir", lambda: refs)

    class FakeEmbedder:
        def embed(self, clips):
            table = {"kai_voice": _axis(0), "vex_voice": _axis(1), "L1": _axis(0), "L2": _axis(1)}
            return {k: table[Path(v).stem if Path(v).stem in table else k] for k, v in clips.items()}

    monkeypatch.setattr(comp, "VoiceEmbedder", FakeEmbedder, raising=False)
    import engine.narration.runtime.audio as audio_mod
    monkeypatch.setattr(audio_mod, "VoiceEmbedder", FakeEmbedder)

    script = ScriptIR(project_id="p", lines=[
        ScriptLine(line_id="L1", panel_id="p1", text="kai speaks here now", facts_used=["action"], kind="narration",
                   speaker_id="kai"),
        ScriptLine(line_id="L2", panel_id="p2", text="kai speaks again now", facts_used=["action"], kind="narration",
                   speaker_id="kai"),
    ])
    takes = []
    for lid, name in (("L1", "L1"), ("L2", "L2")):
        wav = tmp_path / f"{name}.wav"
        wav.write_bytes(b"RIFF")
        takes.append(VoiceTake(line_id=lid, audio_path=str(wav), duration=1.0, words=[], lead_ms=0, tail_ms=0,
                               stt_text="", wer=0.0, tts_model="qwen3-tts-1.7b", voice_id="kai_voice", rate=1.0,
                               attempt=1))
    tts = Qwen3Tts(python_exe=tmp_path / "py.exe", runner_script=tmp_path / "runner.py")
    drift = comp._voice_identity(tmp_path, takes, script, {"kai": "kai_voice", "vex": "vex_voice"}, "narrator", tts)

    assert drift == ["L2"]  # L2 is Kai's line but carries Vex's anchor
    written = json.loads((tmp_path / "voice_identity.json").read_text(encoding="utf-8"))
    assert written["drift_lines"] == ["L2"]
    assert (tmp_path / "voice_anchors.json").exists()


def test_the_identity_step_records_a_failure_instead_of_claiming_a_pass(tmp_path, monkeypatch):
    from engine.narration import compiler as comp
    from engine.narration.artifacts import ScriptIR, ScriptLine
    from engine.narration.runtime.audio import Qwen3Tts, TtsError

    refs = tmp_path / "refs"
    refs.mkdir()
    (refs / "kai_voice.wav").write_bytes(b"RIFF")
    monkeypatch.setattr("engine.narration.runtime.voices.reference_dir", lambda: refs)

    class Boom:
        def embed(self, clips):
            raise TtsError("CUDA out of memory")

    import engine.narration.runtime.audio as audio_mod
    monkeypatch.setattr(audio_mod, "VoiceEmbedder", Boom)

    script = ScriptIR(project_id="p", lines=[
        ScriptLine(line_id="L1", panel_id="p1", text="a line is said here", facts_used=["action"], kind="narration")])
    tts = Qwen3Tts(python_exe=tmp_path / "py.exe", runner_script=tmp_path / "runner.py")
    assert comp._voice_identity(tmp_path, [], script, {"kai": "kai_voice"}, "kai_voice", tts) == []
    written = json.loads((tmp_path / "voice_identity.json").read_text(encoding="utf-8"))
    assert "CUDA out of memory" in written["error"]


def test_a_non_qwen_engine_skips_the_check(tmp_path):
    from engine.narration import compiler as comp
    from engine.narration.artifacts import ScriptIR, ScriptLine
    from engine.narration.runtime.audio import KokoroTts

    script = ScriptIR(project_id="p", lines=[
        ScriptLine(line_id="L1", panel_id="p1", text="a line is said here", facts_used=["action"], kind="narration")])
    assert comp._voice_identity(tmp_path, [], script, {}, "am_michael", KokoroTts()) == []
    assert not (tmp_path / "voice_identity.json").exists()
