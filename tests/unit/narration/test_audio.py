import wave

import numpy as np
import pytest

from pathlib import Path

from engine.narration.runtime.audio import SR, normalize_silence, wer, write_wav_atomic
from engine.narration.runtime.roles import load_stt_config, load_tts_config


def _tone(sec):
    t = np.arange(int(SR * sec)) / SR
    return (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def _z(sec):
    return np.zeros(int(SR * sec), dtype=np.float32)


def test_normalize_trims_and_pads_to_80ms():
    audio = np.concatenate([_z(0.3), _tone(0.5), _z(0.2)])
    out, lead, tail = normalize_silence(audio)
    assert abs(lead - 300) <= 20 and abs(tail - 200) <= 20
    assert abs(len(out) - (int(SR * 0.5) + 2 * int(SR * 0.08))) <= SR * 0.02
    assert not out[: int(SR * 0.08)].any() and not out[-int(SR * 0.08):].any()


def test_normalize_no_silence_still_pads():
    out, lead, tail = normalize_silence(_tone(0.5))
    assert lead == 0 and tail == 0
    assert len(out) == int(SR * 0.5) + 2 * int(SR * 0.08)


def test_normalize_all_silent_raises():
    with pytest.raises(ValueError, match="take is silent"):
        normalize_silence(_z(0.5))


def test_wer_cases():
    assert wer("the quick brown fox", "The quick, brown fox!") == 0
    assert wer("the quick brown fox", "the quick red fox") == 0.25
    assert wer("the quick brown fox", "") == 1.0
    with pytest.raises(ValueError):
        wer("", "x")


def test_wer_wildcards_match_any_single_token():
    ref = "Shangguan Feixiong stands with black tendrils on his arm."
    hyp = "Shangu in Fakeshin stands with black tendrils on his arm."
    assert wer(ref, hyp) > 0.15
    assert wer(ref, hyp, {"shangguan", "feixiong"}) <= 0.15


def test_force_offline_flips_already_imported_hub(monkeypatch):
    import sys
    import types

    from engine.narration.runtime.audio import _force_offline

    consts = types.SimpleNamespace(HF_HUB_OFFLINE=False)
    monkeypatch.setitem(sys.modules, "huggingface_hub", types.SimpleNamespace(constants=consts))
    monkeypatch.setitem(sys.modules, "huggingface_hub.constants", consts)
    _force_offline()
    assert consts.HF_HUB_OFFLINE is True


def test_write_wav_atomic_duration(tmp_path):
    p = tmp_path / "a.wav"
    assert write_wav_atomic(p, _tone(0.5)) == pytest.approx(0.5)
    with wave.open(str(p)) as w:
        assert w.getframerate() == SR and w.getnchannels() == 1
    assert [f.name for f in tmp_path.iterdir()] == ["a.wav"]


def test_audio_config_loads():
    assert load_tts_config().model == "kokoro-82m" and load_tts_config().voice == "am_michael"
    s = load_stt_config()
    assert (s.model, s.device, s.compute_type) == ("base", "cpu", "int8")


def test_normalize_sub_frame_input_still_pads():
    out, _, _ = normalize_silence(np.full(100, 0.5, np.float32))
    assert len(out) == 100 + 2 * int(SR * 0.08)
    with pytest.raises(ValueError):
        normalize_silence(np.zeros(100, np.float32))


def test_to_16k_resamples_wav(tmp_path):
    import numpy as np
    from engine.narration.runtime.audio import to_16k, write_wav_atomic
    p = tmp_path / "a.wav"
    write_wav_atomic(p, np.ones(24000, dtype=np.float32) * 0.5)
    out = to_16k(p)
    assert out.dtype == np.float32 and abs(out.size - 16000) <= 1 and abs(float(out.mean()) - 0.5) < 1e-3


def test_qwen3_tts_adapter_and_default_routing(monkeypatch):
    from engine.narration.runtime.audio import KokoroTts, Qwen3Tts, get_default_tts
    from engine.narration.runtime.roles import TtsConfig

    monkeypatch.setattr("engine.narration.runtime.roles.load_tts_config", lambda: TtsConfig(model="kokoro-82m", voice="am_michael"))
    assert isinstance(get_default_tts(), KokoroTts)

    monkeypatch.setattr("engine.narration.runtime.roles.load_tts_config", lambda: TtsConfig(model="qwen3-tts-1.7b", voice="marcus_male"))
    adapter = get_default_tts()
    assert isinstance(adapter, Qwen3Tts)


# ---- the control channel: pace, sampler and failure behaviour of the Qwen3-TTS adapter ----

@pytest.fixture
def voice_dir(tmp_path, monkeypatch):
    """A reference folder with one clip, so a voice id names a file and nothing is guessed."""
    folder = tmp_path / "refs"
    folder.mkdir()
    (folder / "narrator.wav").write_bytes(b"RIFF")
    monkeypatch.setattr("engine.narration.runtime.voices.reference_dir", lambda: folder)
    return folder


def test_a_voice_without_a_clip_is_an_error(tmp_path, voice_dir):
    """No substitution: a character must never get another character's timbre silently."""
    import sys

    from engine.narration.runtime.audio import Qwen3Tts, TtsError

    runner = _fake_runner(tmp_path, "")
    tts = Qwen3Tts(python_exe=Path(sys.executable), runner_script=runner)
    with pytest.raises(TtsError, match="no reference clip"):
        tts.synth("a line", "am_adam", 1.0)


def _fake_runner(tmp_path, body: str):
    """A stand-in runner script: same CLI, no model. `body` may use `out` (the --output path)."""
    script = tmp_path / "runner.py"
    script.write_text(
        "import argparse, json, sys\n"
        "from pathlib import Path\n"
        "import numpy as np, soundfile as sf\n"
        "p = argparse.ArgumentParser(); s = p.add_subparsers(dest='cmd'); sp = s.add_parser('synth')\n"
        "sp.add_argument('--text'); sp.add_argument('--output'); sp.add_argument('--ref-audio', dest='ref_audio')\n"
        "sp.add_argument('--temperature'); sp.add_argument('--top-p', dest='top_p'); sp.add_argument('--top-k', dest='top_k')\n"
        "sp.add_argument('--repetition-penalty', dest='rep'); sp.add_argument('--max-new-tokens', dest='max_new_tokens')\n"
        "a = p.parse_args()\n"
        "out = a.output\n"
        "sr = 24000\n"
        "t = np.arange(int(sr * 2.0)) / sr\n"
        "sf.write(out, (0.4 * np.sin(2 * np.pi * 180 * t)).astype(np.float32), sr, subtype='PCM_16')\n"
        f"{body}\n",
        encoding="utf-8",
    )
    return script


def test_qwen_adapter_applies_directed_pace(tmp_path, voice_dir):
    """A 0.80 direction must make the take longer than a 1.20 direction: the pace is real now."""
    import sys

    from engine.narration.runtime.audio import Qwen3Tts

    runner = _fake_runner(tmp_path, "")
    tts = Qwen3Tts(python_exe=Path(sys.executable), runner_script=runner)
    slow = tts.synth("four words are said here", "narrator", 0.80)
    fast = tts.synth("four words are said here", "narrator", 1.20)
    slow_s, fast_s = slow.size / SR, fast.size / SR
    assert slow_s > fast_s * 1.25, (slow_s, fast_s)
    assert slow_s == pytest.approx(2.0 / 0.80, rel=0.06) and fast_s == pytest.approx(2.0 / 1.20, rel=0.06)


def test_qwen_adapter_passes_the_emotion_sampler_to_the_runner(tmp_path, voice_dir):
    import sys

    from engine.narration.runtime.audio import DELIVERY_SAMPLER, Qwen3Tts

    seen = tmp_path / "argv.json"
    runner = _fake_runner(tmp_path, f"Path({str(seen)!r}).write_text(json.dumps(sys.argv[1:]))")
    tts = Qwen3Tts(python_exe=Path(sys.executable), runner_script=runner)
    tts.synth("a line", "narrator", 1.0, emotion="grief")
    argv = seen.read_text(encoding="utf-8")
    assert "--temperature" in argv and str(DELIVERY_SAMPLER["grief"]["temperature"]) in argv
    assert "--top-k" in argv and str(int(DELIVERY_SAMPLER["grief"]["top_k"])) in argv
    assert "--max-new-tokens" in argv  # EOS-miss loops are capped per line


def test_sampler_for_unknown_emotion_is_neutral():
    from engine.narration.runtime.audio import DELIVERY_SAMPLER, sampler_for

    assert sampler_for("deeply melancholic") == DELIVERY_SAMPLER["neutral"]
    assert sampler_for(None) == DELIVERY_SAMPLER["neutral"]
    assert sampler_for("GRIEF ") == DELIVERY_SAMPLER["grief"]
    assert 0.5 <= DELIVERY_SAMPLER["grief"]["temperature"] <= 1.0  # a bias, not a runaway sampler


def test_time_stretch_keeps_pitch_and_changes_length():
    import numpy as np

    from engine.narration.runtime.audio import time_stretch

    t = np.arange(int(SR * 2.0)) / SR
    tone = (0.4 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)
    slow = time_stretch(tone, 0.8)
    fast = time_stretch(tone, 1.2)
    assert slow.size / SR == pytest.approx(2.5, rel=0.03) and fast.size / SR == pytest.approx(1.667, rel=0.03)
    # pitch stays: count zero crossings per second on the stretched signal
    zc = lambda a: int(np.sum(np.diff(np.signbit(a)))) / (a.size / SR)  # noqa: E731
    assert zc(slow) == pytest.approx(zc(tone), rel=0.12) and zc(fast) == pytest.approx(zc(tone), rel=0.12)
    assert time_stretch(tone, 1.01) is tone  # inside the dead band nothing is reprocessed


def test_qwen_adapter_fails_loudly_instead_of_switching_engine(tmp_path, voice_dir):
    import sys

    from engine.narration.runtime.audio import Qwen3Tts, TtsError

    runner = _fake_runner(tmp_path, "sys.stderr.write('CUDA out of memory'); sys.exit(3)")
    tts = Qwen3Tts(python_exe=Path(sys.executable), runner_script=runner)
    with pytest.raises(TtsError, match="CUDA out of memory"):
        tts.synth("a line", "narrator", 1.0)


def test_qwen_adapter_reports_a_missing_install(tmp_path):
    from engine.narration.runtime.audio import Qwen3Tts, TtsError

    tts = Qwen3Tts(python_exe=tmp_path / "nope" / "python.exe", runner_script=tmp_path / "nope" / "runner.py")
    with pytest.raises(TtsError, match="not installed"):
        tts.synth("a line", "narrator", 1.0)


def test_model_variant_is_read_from_the_weights(tmp_path):
    """A run must never claim a capability the installed weights do not have."""
    from engine.narration.runtime.audio import qwen_model_variant

    (tmp_path / "config.json").write_text('{"tts_model_type": "base"}', encoding="utf-8")
    assert qwen_model_variant(tmp_path) == "base"
    (tmp_path / "config.json").write_text('{"tts_model_type": "custom_voice"}', encoding="utf-8")
    assert qwen_model_variant(tmp_path) == "custom_voice"
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    assert qwen_model_variant(tmp_path) == "unknown"
    assert qwen_model_variant(tmp_path / "missing") == "unknown"


def test_batch_session_returns_none_for_a_line_the_runner_failed(tmp_path, voice_dir):
    import sys

    from engine.narration.runtime.audio import Qwen3Tts

    runner = tmp_path / "runner.py"
    runner.write_text(
        "import argparse, json, sys\n"
        "p = argparse.ArgumentParser(); s = p.add_subparsers(dest='cmd'); b = s.add_parser('batch')\n"
        "b.add_argument('--input'); b.add_argument('--output')\n"
        "a = p.parse_args()\n"
        f"tasks = json.load(open(a.input, encoding='utf-8'))\n"
        "import numpy as np, soundfile as sf\n"
        "out = []\n"
        "for t in tasks:\n"
        "    if t['id'] == '1':\n"
        "        out.append({'id': t['id'], 'success': False, 'error': 'boom'}); continue\n"
        "    sf.write(t['target_path'], np.zeros(2400, np.float32), 24000, subtype='PCM_16')\n"
        "    out.append({'id': t['id'], 'success': True, 'audio_path': t['target_path'], 'duration': 0.1})\n"
        "json.dump(out, open(a.output, 'w', encoding='utf-8'))\n",
        encoding="utf-8",
    )
    tts = Qwen3Tts(python_exe=Path(sys.executable), runner_script=runner)
    audios = tts.synth_batch([("one line", "narrator", 1.0, "calm"), ("two line", "narrator", 1.0, "calm")])
    assert audios[0] is not None and audios[1] is None  # the caller retries only the failed line

