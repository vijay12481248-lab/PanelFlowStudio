import asyncio
from pathlib import Path

import numpy as np
import pytest

from engine.narration.artifacts import (
    BibleCharacter, LineMarks, PerformancePlan, ScriptIR, ScriptLine, SeriesBible, Word,
)
from engine.narration.runtime.audio import SR
from engine.narration.steps.voice import tts_text, voice_lines


class FakeTts:
    def __init__(self):
        self.calls = []

    def synth(self, text, voice, rate, emotion="neutral"):
        self.calls.append((text, voice, rate))
        n = len(text.split())
        t = np.arange(int(SR * 0.3 * n)) / SR
        tone = (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        return np.concatenate([np.zeros(int(SR * 0.2), np.float32), tone])


class FakeStt:
    """Returns scripted texts in order (the last repeats); None echoes the reference."""

    def __init__(self, texts):
        self.texts = list(texts)
        self.n = 0

    def words(self, wav_path):
        text = self.texts[min(self.n, len(self.texts) - 1)]
        self.n += 1
        ws = text.split()
        return text, [Word(text=w, start=0.1 + 0.3 * i, end=0.1 + 0.3 * i + 0.25) for i, w in enumerate(ws)]


def _script(*texts):
    return ScriptIR(project_id="p", lines=[
        ScriptLine(line_id=f"L{i}", panel_id=f"P{i}", text=t, facts_used=["action"], kind="narration")
        for i, t in enumerate(texts)])


def _plan(n, rate=1.0):
    return PerformancePlan(project_id="p", script_revision=0, lines=[
        LineMarks(line_id=f"L{i}", emotion="calm", energy="med", rate=rate, pause_after_ms=200) for i in range(n)])


BIBLE = SeriesBible(series_key="s")


def _run(script, plan, stt, tts, tmp_path, bible=BIBLE):
    return asyncio.run(voice_lines(script, plan, bible, tts, stt, tmp_path, "am_michael"))


def test_take_has_80ms_lead_and_words(tmp_path):
    script = _script("the hero draws his sword")
    tts = FakeTts()
    takes, reasons = _run(script, _plan(1), FakeStt([script.lines[0].text]), tts, tmp_path)
    t = takes[0]
    assert reasons == [] and not t.flagged and t.wer == 0 and t.attempt == 1
    assert abs(t.lead_ms - 200) <= 20 and t.words and len(t.words) == 5
    import wave
    with wave.open(t.audio_path) as w:
        head = np.frombuffer(w.readframes(int(SR * 0.08)), dtype="<i2")
        assert not head.any() and w.getnframes() / SR == pytest.approx(t.duration)


def test_names_do_not_count_against_wer(tmp_path):
    from engine.narration.artifacts import PanelFacts
    text = "Shangguan Feixiong stands with black tendrils on his arm."
    bible = SeriesBible(series_key="s", characters=[BibleCharacter(id="c1", name="Shangguan")])
    facts = [PanelFacts(panel_id="P0", order=0, is_story=True, shot="medium", action="a", emotion="calm",
                        importance=3, confidence=0.9, names_mentioned=["Feixiong"])]
    heard = "Shangu in Fakeshin stands with black tendrils on his arm."
    takes, _ = asyncio.run(voice_lines(_script(text), _plan(1), bible, FakeTts(), FakeStt([heard]), tmp_path,
                                       "am_michael", facts))
    assert takes[0].wer <= 0.15 and not takes[0].flagged


def test_bad_wer_retries_slower_then_flags(tmp_path):
    tts = FakeTts()
    takes, reasons = _run(_script("the hero draws his sword"), _plan(1, 1.0), FakeStt(["nothing like it at all"]), tts, tmp_path)
    assert [c[2] for c in tts.calls] == pytest.approx([1.0, 0.95, 0.9])
    assert takes[0].attempt == 3 and takes[0].flagged
    assert reasons == ["1 of 1 takes failed the speech check", "1 of 1 takes failed the audio QA"]


def test_retry_that_passes_is_kept(tmp_path):
    tts = FakeTts()
    takes, _ = _run(_script("the hero draws his sword"), _plan(1), FakeStt(["wrong words entirely here", "the hero draws his sword"]), tts, tmp_path)
    assert takes[0].attempt == 2 and not takes[0].flagged and takes[0].rate == pytest.approx(0.95)


def test_zero_words_from_stt_is_flag_not_crash(tmp_path):
    takes, _ = _run(_script("the hero draws his sword"), _plan(1), FakeStt([""]), FakeTts(), tmp_path)
    assert takes[0].flagged and takes[0].words == [] and takes[0].wer == 1.0


def test_rerun_reuses_wavs(tmp_path):
    script = _script("one two three", "four five six")
    stt = FakeStt([script.lines[0].text, script.lines[1].text])
    first = FakeTts()
    a, _ = _run(script, _plan(2), stt, first, tmp_path)
    second = FakeTts()
    b, _ = _run(script, _plan(2), stt, second, tmp_path)
    assert len(first.calls) == 2 and second.calls == []
    assert a == b


def test_pronunciation_only_in_tts_text(tmp_path):
    bible = SeriesBible(series_key="s", characters=[
        BibleCharacter(id="c", name="Shangguan", aliases=["Guan"], pronunciation="Shang-gwahn")])
    assert tts_text("Shangguan nods. Guanxi stays.", bible) == "Shang-gwahn nods. Guanxi stays."
    script = _script("Shangguan nods")
    tts = FakeTts()
    takes, _ = _run(script, _plan(1), FakeStt([script.lines[0].text]), tts, tmp_path, bible)
    assert tts.calls[0][0] == "Shang-gwahn nods" and takes[0].stt_text == "Shangguan nods"


def test_too_many_flags_reason(tmp_path):
    script = _script(*[f"line number {i}" for i in range(4)])
    stt = FakeStt(["line number 0", "line number 1", "zzz", "zzz", "zzz", "line number 3"])
    takes, reasons = _run(script, _plan(4), stt, FakeTts(), tmp_path)
    assert [t.flagged for t in takes] == [False, False, True, False]
    assert reasons == ["1 of 4 takes failed the speech check", "1 of 4 takes failed the audio QA"]



def test_identical_text_lines_keep_their_own_line_id(tmp_path):
    script = _script("same words here", "same words here")
    takes, _ = _run(script, _plan(2), FakeStt(["same words here"]), FakeTts(), tmp_path)
    assert [t.line_id for t in takes] == ["L0", "L1"]
    again, _ = _run(script, _plan(2), FakeStt(["same words here"]), FakeTts(), tmp_path)
    assert [t.line_id for t in again] == ["L0", "L1"]


class SilentTts(FakeTts):
    def synth(self, text, voice, rate, emotion="neutral"):
        self.calls.append((text, voice, rate))
        return np.zeros(SR, np.float32)


def test_silent_output_is_flagged_not_fatal(tmp_path):
    tts = SilentTts()
    takes, reasons = _run(_script("the hero draws his sword"), _plan(1), FakeStt(["x"]), tts, tmp_path)
    t = takes[0]
    assert len(tts.calls) == 3 and t.flagged and t.words == [] and t.wer == 1.0
    assert t.duration == pytest.approx(0.16) and reasons == ["1 of 1 takes failed the speech check",
                                                            "1 of 1 takes failed the audio QA"]


def test_silent_first_attempt_then_good(tmp_path):
    class Once(FakeTts):
        def synth(self, text, voice, rate, emotion="neutral"):
            return np.zeros(SR, np.float32) if not self.calls and not self.calls.append(1) else super().synth(text, voice, rate)

    takes, _ = _run(_script("the hero draws his sword"), _plan(1), FakeStt(["the hero draws his sword"]), Once(), tmp_path)
    assert takes[0].attempt == 2 and not takes[0].flagged


def test_punctuation_only_line_is_flagged(tmp_path):
    takes, _ = _run(_script("..."), _plan(1), FakeStt(["hmm"]), FakeTts(), tmp_path)
    assert takes[0].flagged and takes[0].wer == 1.0


def test_respelling_heard_by_whisper_is_not_flagged(tmp_path):
    bible = SeriesBible(series_key="s", characters=[
        BibleCharacter(id="c", name="Shangguan", pronunciation="Shang gwahn")])
    takes, _ = _run(_script("Shangguan nods"), _plan(1), FakeStt(["Shang gwahn nods"]), FakeTts(), tmp_path, bible)
    assert not takes[0].flagged and takes[0].wer == 0


def test_partial_rerun_synthesises_only_the_missing_line(tmp_path):
    script = _script("one two three", "four five six")
    stt = FakeStt([script.lines[0].text, script.lines[1].text])
    a, _ = _run(script, _plan(2), stt, FakeTts(), tmp_path)
    gone = Path(a[1].audio_path)
    gone.unlink()
    gone.with_suffix(".json").unlink()
    tts = FakeTts()
    b, _ = _run(script, _plan(2), FakeStt([script.lines[1].text]), tts, tmp_path)
    assert len(tts.calls) == 1 and b[0] == a[0]


class EmotionsTts(FakeTts):
    """Records the delivery name with every call (the four-argument protocol)."""

    def synth(self, text, voice, rate, emotion="neutral"):
        self.calls.append((text, voice, rate, emotion))
        n = len(text.split())
        t = np.arange(int(SR * 0.3 * n)) / SR
        tone = (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        return np.concatenate([np.zeros(int(SR * 0.2), np.float32), tone])


def _plan_emotions(*emotions):
    return PerformancePlan(project_id="p", script_revision=0, lines=[
        LineMarks(line_id=f"L{i}", emotion=e, energy="med", rate=1.0, pause_after_ms=200)
        for i, e in enumerate(emotions)])


def test_direction_reaches_the_speech_engine(tmp_path):
    """The performance plan's emotion and rate must arrive at the TTS, or direction is decoration."""
    tts = EmotionsTts()
    _run(_script("the hero draws his sword"), _plan_emotions("grief"), FakeStt(["the hero draws his sword"]),
         tts, tmp_path)
    assert tts.calls[0][3] == "grief" and tts.calls[0][2] == pytest.approx(1.0)


def test_delivery_change_replaces_the_take_instead_of_reusing_it(tmp_path):
    """A take made for 'calm' must not be served for 'angry' just because the words match."""
    script = _script("the hero draws his sword")
    stt = ["the hero draws his sword"]
    first = EmotionsTts()
    a, _ = _run(script, _plan_emotions("calm"), FakeStt(stt), first, tmp_path)
    second = EmotionsTts()
    b, _ = _run(script, _plan_emotions("angry"), FakeStt(stt), second, tmp_path)
    assert len(second.calls) == 1, "a new delivery must be synthesised, not served from the cache"
    assert b[0].audio_path != a[0].audio_path
    third = EmotionsTts()
    _run(script, _plan_emotions("angry"), FakeStt(stt), third, tmp_path)
    assert third.calls == [], "the same delivery must still be reused on a rerun"


def _line_tone(text, sr=None):
    sr = sr or SR
    t = np.arange(int(sr * 0.3 * len(text.split()))) / sr
    tone = (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    return np.concatenate([np.zeros(int(sr * 0.2), np.float32), tone])


class BatchTts(FakeTts):
    """Speaks the whole chapter in one session, like the Qwen3-TTS adapter does."""

    def __init__(self, fail_in_batch=()):
        super().__init__()
        self.batch_calls: list[list[tuple]] = []
        self.fail_in_batch = set(fail_in_batch)

    def synth_batch(self, items):
        self.batch_calls.append(list(items))
        return [None if text in self.fail_in_batch else _line_tone(text) for text, *_ in items]


def test_whole_chapter_is_spoken_in_one_engine_session(tmp_path):
    script = _script("one two three", "four five six", "seven eight nine")
    tts = BatchTts()
    texts = [ln.text for ln in script.lines]
    takes, _ = _run(script, _plan(3), FakeStt(texts), tts, tmp_path)
    assert len(takes) == 3
    assert len(tts.batch_calls) == 1 and len(tts.batch_calls[0]) == 3
    assert tts.calls == [], "prefetched audio must be used, not synthesised again line by line"
    assert tts.batch_calls[0][0][3] == "calm", "the delivery must travel with the batch request"


def test_a_line_the_batch_could_not_speak_is_retried_alone(tmp_path):
    script = _script("one two three", "four five six")
    tts = BatchTts(fail_in_batch={"four five six"})
    takes, _ = _run(script, _plan(2), FakeStt([ln.text for ln in script.lines]), tts, tmp_path)
    assert [t.text if hasattr(t, "text") else t.line_id for t in takes] == ["L0", "L1"]
    assert len(tts.calls) == 1 and "four five six" in tts.calls[0][0]

def test_the_take_is_fitted_to_the_directed_length(tmp_path):
    """The pace the plan asks for must be audible, so the take is cut to it, not nudged."""
    from engine.narration.steps.voice import fit_duration

    tone = np.zeros(SR * 4, dtype=np.float32)
    tone[SR // 2: SR * 3] = (np.sin(np.linspace(0, 100, SR * 3 - SR // 2)) * 0.5).astype(np.float32)
    assert fit_duration(tone, 4.1) is tone  # 2.5% off: left exactly as spoken
    longer = fit_duration(tone, 5.0, max_ratio=2.0)
    assert len(longer) / SR == pytest.approx(5.0, rel=0.05)
    capped = fit_duration(tone, 12.0)  # the cap keeps a wild target from mangling the read
    assert len(capped) / SR == pytest.approx(5.6, rel=0.06)


def test_fit_duration_is_pitch_preserving():
    from engine.narration.steps.voice import fit_duration

    t = np.arange(SR * 3) / SR
    tone = (0.4 * np.sin(2 * np.pi * 180 * t)).astype(np.float32)
    out = fit_duration(tone, 3.75)
    zc = lambda a: int(np.sum(np.diff(np.signbit(a)))) / (len(a) / SR)
    assert len(out) / SR == pytest.approx(3.75, rel=0.05)
    assert zc(out) == pytest.approx(zc(tone), rel=0.12)


def test_a_new_target_re_cuts_the_take(tmp_path):
    """A re-directed length must re-cut, even when the words and the emotion are unchanged."""
    script = _script("the hero draws his sword")
    stt = ["the hero draws his sword"]
    plan = _plan_emotions("calm")
    plan = plan.model_copy(update={"lines": [plan.lines[0].model_copy(update={"target_seconds": 3.0})]})
    slow, _ = _run(script, plan, FakeStt(stt), FakeTts(), tmp_path)
    faster = plan.model_copy(update={"lines": [plan.lines[0].model_copy(update={"target_seconds": 1.5})]})
    fast, _ = _run(script, faster, FakeStt(stt), FakeTts(), tmp_path)
    assert slow[0].audio_path != fast[0].audio_path
    assert fast[0].duration < slow[0].duration
