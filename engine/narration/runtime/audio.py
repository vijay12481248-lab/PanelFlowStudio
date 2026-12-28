"""Local speech adapters (Kokoro TTS, faster-whisper STT) and signal helpers."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Protocol, Sequence

import numpy as np

from engine.narration.artifacts import Word
from engine.narration.runtime.roles import load_stt_config

SR = 24000
PAD_MS = 80
_FRAME_MS = 20


class TtsError(RuntimeError):
    """The configured speech engine failed. It is never replaced by another engine silently."""


class Tts(Protocol):
    def synth(self, text: str, voice: str, rate: float, emotion: str = "neutral") -> np.ndarray: ...


class Stt(Protocol):
    def words(self, wav_path: Path) -> tuple[str, list[Word]]: ...


# Qwen3-TTS Base has no instruction channel, so the generation sampler is the only
# acoustic lever it exposes. These values are a modest, auditable bias, not a claim of
# emotional acting: the real delivery levers are the reference clip (voice identity and
# the delivery recorded in it), the text shaping and the pace applied after synthesis.
DELIVERY_SAMPLER: dict[str, dict[str, float]] = {
    "neutral":     {"temperature": 0.90, "top_p": 0.95, "top_k": 50, "repetition_penalty": 1.05},
    "calm":        {"temperature": 0.85, "top_p": 0.92, "top_k": 45, "repetition_penalty": 1.06},
    "sad":         {"temperature": 0.82, "top_p": 0.90, "top_k": 40, "repetition_penalty": 1.08},
    "grief":       {"temperature": 0.80, "top_p": 0.88, "top_k": 35, "repetition_penalty": 1.08},
    "tender":      {"temperature": 0.84, "top_p": 0.90, "top_k": 40, "repetition_penalty": 1.06},
    "tense":       {"temperature": 0.88, "top_p": 0.93, "top_k": 45, "repetition_penalty": 1.06},
    "suspense":    {"temperature": 0.86, "top_p": 0.90, "top_k": 40, "repetition_penalty": 1.07},
    "fear":        {"temperature": 0.92, "top_p": 0.95, "top_k": 55, "repetition_penalty": 1.05},
    "angry":       {"temperature": 0.95, "top_p": 0.97, "top_k": 60, "repetition_penalty": 1.04},
    "excited":     {"temperature": 0.98, "top_p": 0.97, "top_k": 70, "repetition_penalty": 1.03},
    "surprised":   {"temperature": 0.97, "top_p": 0.97, "top_k": 65, "repetition_penalty": 1.04},
    "amused":      {"temperature": 0.94, "top_p": 0.96, "top_k": 60, "repetition_penalty": 1.04},
    "wry":         {"temperature": 0.90, "top_p": 0.94, "top_k": 50, "repetition_penalty": 1.05},
    "determined":  {"temperature": 0.90, "top_p": 0.94, "top_k": 50, "repetition_penalty": 1.05},
    "whisper":     {"temperature": 0.80, "top_p": 0.88, "top_k": 35, "repetition_penalty": 1.08},
}


def sampler_for(emotion: str | None) -> dict[str, float]:
    """The sampler for a delivery name; unknown names fall back to neutral, never to a random one."""
    return DELIVERY_SAMPLER.get((emotion or "").strip().lower(), DELIVERY_SAMPLER["neutral"])


def qwen_model_variant(model_dir: Path | None = None) -> str:
    """The variant the installed weights declare ('base', 'custom_voice', 'voice_design'), or 'unknown'.

    Read from the model's own config.json so a run log can never claim a power the weights
    do not have.
    """
    root = model_dir or Path(os.environ.get("PANELFLOW_QWEN3_TTS_DIR", r"D:\models\Qwen3-TTS\Qwen3-TTS-12Hz-1.7B-Base"))
    try:
        import json as _json
        config = _json.loads((root / "config.json").read_text(encoding="utf-8"))
        return str(config.get("tts_model_type") or "unknown")
    except (OSError, ValueError):
        return "unknown"


def time_stretch(audio: np.ndarray, rate: float, sr: int = SR) -> np.ndarray:
    """Pitch-preserving tempo change: rate 0.90 makes the line ~11% longer, 1.10 ~9% shorter.

    ffmpeg's atempo is a WSOLA time-stretch, so the speaker's pitch does not move with the
    pace. A missing ffmpeg is an error, not a quiet pitch shift.
    """
    if not audio.size or abs(rate - 1.0) < 0.02:
        return audio
    exe = shutil.which("ffmpeg")
    if not exe:
        raise TtsError("ffmpeg is required to apply the directed pace and was not found on PATH")
    # atempo accepts 0.5-2.0 per stage; chain stages for anything outside that window.
    stages, remaining = [], float(rate)
    while remaining < 0.5:
        stages.append(0.5)
        remaining /= 0.5
    while remaining > 2.0:
        stages.append(2.0)
        remaining /= 2.0
    stages.append(remaining)
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "in.wav", Path(tmp) / "out.wav"
        write_wav_atomic(src, audio, sr)
        cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
               "-filter:a", ",".join(f"atempo={s:.6f}" for s in stages), str(dst)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not dst.exists():
            raise TtsError(f"ffmpeg time-stretch failed: {res.stderr.strip()[:300] or 'no output'}")
        import soundfile as sf
        out, out_sr = sf.read(str(dst), dtype="float32")
    if out.ndim > 1:
        out = out.mean(axis=1)
    if out_sr != sr:
        n = max(1, round(out.size * sr / out_sr))
        out = np.interp(np.linspace(0, out.size - 1, n), np.arange(out.size), out).astype(np.float32)
    return out.astype(np.float32)



_pipeline = None
_whisper = None


def _force_offline() -> None:
    """Models are cached; never reach the network. The env var is too late once huggingface_hub is imported."""
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    try:
        from huggingface_hub import constants
    except ImportError:
        return
    constants.HF_HUB_OFFLINE = True


class KokoroTts:
    def synth(self, text: str, voice: str, rate: float, emotion: str = "neutral") -> np.ndarray:
        global _pipeline
        if _pipeline is None:
            _force_offline()
            from kokoro import KPipeline  # lazy: heavy import

            _pipeline = KPipeline(lang_code="a")
        chunks = [np.asarray(a.cpu() if hasattr(a, "cpu") else a, dtype=np.float32).reshape(-1)
                  for _, _, a in _pipeline(text, voice=voice, speed=rate) if a is not None]
        return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


class Qwen3Tts:
    r"""Qwen3-TTS adapter executing via D:\Tools\Qwen3-TTS runner on CUDA.

    The installed weights are the 1.7B **Base** variant: it can clone a voice but cannot be
    told *how* to say a line. The direction therefore reaches it through the three levers it
    does have: the reference clip (identity and the delivery recorded in it), the generation
    sampler, and a pitch-preserving tempo change after synthesis. A failure is raised, never
    covered up by switching engine.
    """

    def __init__(self, python_exe: Path | None = None, runner_script: Path | None = None,
                 timeout_s: float = 180.0):
        self.python_exe = python_exe or Path(os.environ.get("PANELFLOW_QWEN3_TTS_PYTHON", r"D:\Tools\Qwen3-TTS\.venv\Scripts\python.exe"))
        self.runner_script = runner_script or Path(os.environ.get("PANELFLOW_QWEN3_TTS_RUNNER", r"D:\Tools\Qwen3-TTS\runner.py"))
        self.timeout_s = timeout_s

    def _reference(self, voice: str) -> Path | None:
        """The clip this voice names, resolved strictly: a voice without a clip is an error.

        Letting the runner fall back to its default reference would give a character the
        narrator's (or another character's) voice without anyone noticing.
        """
        from engine.narration.runtime import voices as voice_refs

        path = voice_refs.resolve(voice)
        if path is None:
            known = ", ".join(sorted(voice_refs.available())) or "none"
            raise TtsError(f"voice '{voice}' has no reference clip for Qwen3-TTS; available: {known}")
        return path

    def synth(self, text: str, voice: str, rate: float = 1.0, emotion: str = "neutral") -> np.ndarray:
        if not self.python_exe.exists() or not self.runner_script.exists():
            raise TtsError(f"Qwen3-TTS is not installed at {self.python_exe} / {self.runner_script}")

        ref_path = self._reference(voice)

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_wav = Path(tmp.name)

        sampler = sampler_for(emotion)
        try:
            cmd = [
                str(self.python_exe),
                str(self.runner_script),
                "synth",
                "--text", text,
                "--output", str(tmp_wav),
                "--temperature", str(sampler["temperature"]),
                "--top-p", str(sampler["top_p"]),
                "--top-k", str(int(sampler["top_k"])),
                "--repetition-penalty", str(sampler["repetition_penalty"]),
                "--max-new-tokens", str(max(384, len(text.split()) * 24)),
                "--ref-audio", str(ref_path),
            ]

            res = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout_s)
            if res.returncode != 0 or not tmp_wav.exists():
                detail = (res.stderr or res.stdout or "").strip()[-400:]
                raise TtsError(f"Qwen3-TTS synthesis failed: {detail or f'exit {res.returncode}'}")
            import soundfile as sf
            data, sr = sf.read(str(tmp_wav), dtype="float32")
            if len(data.shape) > 1:
                data = data[:, 0]
            if sr != SR:
                n = max(1, round(data.size * SR / sr))
                data = np.interp(np.linspace(0, data.size - 1, n), np.arange(data.size), data).astype(np.float32)
            return time_stretch(data, rate, SR)
        finally:
            if tmp_wav.exists():
                try:
                    tmp_wav.unlink(missing_ok=True)
                except Exception:
                    pass

    def synth_batch(self, items: Sequence[tuple[str, str, float, str]]) -> list[np.ndarray | None]:
        """Synthesise many lines in one runner session: the model loads once and each
        character's voice-clone prompt is built once.

        `items` is (text, voice, rate, emotion) per line, in order. A line the runner
        reports as failed comes back as None so the caller can retry it alone; a session
        that fails wholesale raises, because a silently empty chapter is worse than a stop.
        """
        if not items:
            return []
        if not self.python_exe.exists() or not self.runner_script.exists():
            raise TtsError(f"Qwen3-TTS is not installed at {self.python_exe} / {self.runner_script}")

        import soundfile as sf

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            tasks = []
            for index, (text, voice, rate, emotion) in enumerate(items):
                task = {
                    "id": str(index),
                    "text": text,
                    "target_path": str(work / f"{index}.wav"),
                    "language": "English",
                    "ref_audio": str(self._reference(voice)),
                    **{k: sampler_for(emotion)[k] for k in ("temperature", "top_p", "top_k", "repetition_penalty")},
                    # Bound EOS-miss loops: without a cap a sampled run can
                    # generate to the library maximum for many minutes.
                    "max_new_tokens": max(384, len(text.split()) * 24),
                }
                tasks.append(task)
            inp, out = work / "in.json", work / "out.json"
            inp.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")

            cmd = [str(self.python_exe), str(self.runner_script), "batch", "--input", str(inp), "--output", str(out)]
            timeout = max(self.timeout_s, 30.0 + 15.0 * len(tasks))
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if res.returncode != 0 or not out.exists():
                detail = (res.stderr or res.stdout or "").strip()[-400:]
                raise TtsError(f"Qwen3-TTS batch session failed: {detail or f'exit {res.returncode}'}")

            by_id = {str(r.get("id")): r for r in json.loads(out.read_text(encoding="utf-8"))}
            audios: list[np.ndarray | None] = []
            for index, (_text, _voice, rate, _emotion) in enumerate(items):
                result = by_id.get(str(index), {})
                path = Path(str(result.get("audio_path", "")))
                if not result.get("success") or not path.exists():
                    audios.append(None)
                    continue
                data, sr = sf.read(str(path), dtype="float32")
                if len(data.shape) > 1:
                    data = data[:, 0]
                if sr != SR:
                    n = max(1, round(data.size * SR / sr))
                    data = np.interp(np.linspace(0, data.size - 1, n), np.arange(data.size), data).astype(np.float32)
                audios.append(time_stretch(data, rate, SR))
            return audios


def get_default_tts() -> Tts:
    try:
        from engine.narration.runtime.roles import load_tts_config
        cfg = load_tts_config()
        if "qwen" in cfg.model.lower():
            qwen = Qwen3Tts()
            if qwen.python_exe.exists() and qwen.runner_script.exists():
                return qwen
    except Exception:
        pass
    return KokoroTts()


class VoiceEmbedder:
    r"""Speaker embeddings from the installed Qwen3-TTS speaker encoder, via the same runner.

    Used to check that a character keeps one voice across a chapter (nearest-anchor, see
    `engine.narration.speaker_check`). One runner session embeds many clips.
    """

    def __init__(self, python_exe: Path | None = None, runner_script: Path | None = None,
                 timeout_s: float = 300.0):
        self.python_exe = python_exe or Path(os.environ.get("PANELFLOW_QWEN3_TTS_PYTHON", r"D:\Tools\Qwen3-TTS\.venv\Scripts\python.exe"))
        self.runner_script = runner_script or Path(os.environ.get("PANELFLOW_QWEN3_TTS_RUNNER", r"D:\Tools\Qwen3-TTS\runner.py"))
        self.timeout_s = timeout_s

    def embed(self, clips: dict[str, Path]) -> dict[str, list[float]]:
        """Voice id -> embedding. A clip that cannot be embedded is left out, never faked."""
        if not clips:
            return {}
        if not self.python_exe.exists() or not self.runner_script.exists():
            raise TtsError(f"Qwen3-TTS is not installed at {self.python_exe} / {self.runner_script}")
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            items = [{"id": key, "audio": str(path)} for key, path in clips.items() if Path(path).exists()]
            if not items:
                return {}
            inp, out = work / "in.json", work / "out.json"
            inp.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
            res = subprocess.run([str(self.python_exe), str(self.runner_script), "embed",
                                  "--input", str(inp), "--output", str(out)],
                                 capture_output=True, text=True, timeout=self.timeout_s)
            if res.returncode != 0 or not out.exists():
                detail = (res.stderr or res.stdout or "").strip()[-400:]
                raise TtsError(f"Qwen3-TTS speaker embedding failed: {detail or f'exit {res.returncode}'}")
            return {item["id"]: item["embedding"] for item in json.loads(out.read_text(encoding="utf-8"))
                    if item.get("success") and item.get("embedding")}


class WhisperStt:
    def words(self, wav_path: Path) -> tuple[str, list[Word]]:
        global _whisper
        if _whisper is None:
            _force_offline()
            from faster_whisper import WhisperModel  # lazy: heavy import

            cfg = load_stt_config()
            _whisper = WhisperModel(cfg.model, device=cfg.device, compute_type=cfg.compute_type)
        # pass samples, not a path: faster-whisper's file decoder breaks on the installed PyAV version
        segments, _ = _whisper.transcribe(to_16k(wav_path), word_timestamps=True, language="en")
        words = [Word(text=w.word.strip(), start=w.start, end=max(w.end, w.start))
                 for s in segments for w in (s.words or []) if w.word.strip()]
        return " ".join(w.text for w in words), words


def to_16k(wav_path: Path) -> np.ndarray:
    """Mono float32 samples at Whisper's 16 kHz (linear resampling is enough for speech recognition)."""
    import soundfile as sf

    audio, sr = sf.read(str(wav_path), dtype="float32", always_2d=True)
    audio = audio.mean(axis=1)
    if sr == 16000 or audio.size == 0:
        return audio.astype(np.float32)
    n = max(1, round(audio.size * 16000 / sr))
    return np.interp(np.linspace(0, audio.size - 1, n), np.arange(audio.size), audio).astype(np.float32)


def release_audio_models() -> None:
    global _pipeline, _whisper
    _pipeline = _whisper = None
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:  # torch absent or CUDA unhappy: freeing the cache is best effort
        pass


def normalize_silence(audio: np.ndarray, sr: int = SR, pad_ms: int = PAD_MS,
                      thresh_db: float = -40.0) -> tuple[np.ndarray, int, int]:
    frame = sr * _FRAME_MS // 1000
    if len(audio) < frame:  # shorter than one frame: judge it as a single frame
        frame = max(len(audio), 1)
    n = len(audio) // frame
    rms = np.sqrt((audio[: n * frame].reshape(n, frame).astype(np.float64) ** 2).mean(axis=1))
    loud = np.flatnonzero(rms > 10 ** (thresh_db / 20))
    if loud.size == 0:
        raise ValueError("take is silent")
    start, end = int(loud[0]) * frame, (int(loud[-1]) + 1) * frame
    end = len(audio) if loud[-1] == n - 1 else end  # keep the sub-frame remainder after the last full frame
    pad = np.zeros(sr * pad_ms // 1000, dtype=np.float32)
    out = np.concatenate([pad, audio[start:end].astype(np.float32), pad])
    return out, start * 1000 // sr, (len(audio) - end) * 1000 // sr


def write_wav_atomic(path: Path, audio: np.ndarray, sr: int = SR) -> float:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")  # mkstemp names are already unique
    try:
        with os.fdopen(fd, "wb") as f, wave.open(f, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(pcm.tobytes())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return len(audio) / sr


def _tokens(s: str) -> list[str]:
    return re.sub(r"[^\w\s']", " ", s.lower()).split()


def wer(ref: str, hyp: str, wildcards: set[str] | frozenset[str] = frozenset()) -> float:
    """Word error rate; a ref token in `wildcards` (lower-case) matches any one hyp token for free."""
    r, h = _tokens(ref), _tokens(hyp)
    if not r:
        raise ValueError("reference is empty")
    prev = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        cur = [i]
        for j, hw in enumerate(h, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rw != hw and rw not in wildcards)))
        prev = cur
    return prev[-1] / len(r)
