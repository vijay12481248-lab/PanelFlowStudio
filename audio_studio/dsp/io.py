"""Audio I/O: WAV via soundfile (numpy, channels-last); OGG/MP3 export via bundled ffmpeg as a separate process."""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from ..errors import AudioStudioError, file_not_found
from ..paths import resolve


def read_wav(path: str | Path) -> tuple[np.ndarray, int]:
    """Return float32 array shaped (frames, channels) and sample rate. Non-WAV inputs go through ffmpeg."""
    p = resolve(path)
    if not p.exists():
        raise file_not_found(str(path))
    if p.suffix.lower() == ".wav":
        data, sr = sf.read(str(p), dtype="float32", always_2d=True)
        return np.asarray(data, dtype=np.float64), int(sr)
    # Decode any ffmpeg-supported format to a temp WAV (separate process).
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        tmp = tf.name
    try:
        ffmpeg = _ffmpeg()
        r = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(p), tmp], capture_output=True, text=True)
        if r.returncode != 0:
            raise AudioStudioError("INVALID_INPUT", f"ffmpeg could not decode {path}: {r.stderr[-500:]}", True, "Provide a WAV file or a decodable audio file.")
        data, sr = sf.read(tmp, dtype="float32", always_2d=True)
        return np.asarray(data, dtype=np.float64), int(sr)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover
        raise AudioStudioError("MODEL_NOT_FOUND", f"ffmpeg (imageio-ffmpeg) unavailable: {exc}", True, "Run: uv pip install imageio-ffmpeg")


def write_wav(path: str | Path, data: np.ndarray, sr: int) -> Path:
    p = resolve(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(data, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[:, None]
    sf.write(str(p), np.clip(arr, -1.0, 1.0), int(sr), subtype="PCM_16")
    return p


def export_formats(wav_path: str | Path, formats: list[str], sample_rate: int | None = None) -> dict[str, str]:
    """Export wav/ogg/mp3 siblings of wav_path via ffmpeg. Returns {format: path}."""
    src = resolve(wav_path)
    if not src.exists():
        raise file_not_found(str(wav_path))
    out: dict[str, str] = {}
    stem = src.with_suffix("")
    ffmpeg = _ffmpeg()
    for fmt in formats:
        fmt = fmt.lower()
        if fmt == "wav":
            if sample_rate and sample_rate != _probe_rate(src):
                dst = stem.with_suffix(".wav")
                _run([ffmpeg, "-y", "-v", "error", "-i", str(src), "-ar", str(sample_rate), str(dst)])
                out["wav"] = str(dst)
            else:
                out["wav"] = str(src)
        elif fmt == "ogg":
            dst = stem.with_suffix(".ogg")
            args = [ffmpeg, "-y", "-v", "error", "-i", str(src)]
            if sample_rate:
                args += ["-ar", str(sample_rate)]
            args += ["-c:a", "libvorbis", "-q:a", "6", str(dst)]
            _run(args)
            out["ogg"] = str(dst)
        elif fmt == "mp3":
            dst = stem.with_suffix(".mp3")
            args = [ffmpeg, "-y", "-v", "error", "-i", str(src)]
            if sample_rate:
                args += ["-ar", str(sample_rate)]
            args += ["-c:a", "libmp3lame", "-q:a", "2", str(dst)]
            _run(args)
            out["mp3"] = str(dst)
        else:
            raise AudioStudioError("INVALID_INPUT", f"Unsupported export format '{fmt}'.", True, "Use wav, ogg, or mp3.")
    return out


def _probe_rate(path: Path) -> int | None:
    try:
        info = sf.info(str(path))
        return int(info.samplerate)
    except Exception:
        return None


def _run(args: list[str]) -> None:
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        raise AudioStudioError("INVALID_INPUT", f"ffmpeg export failed: {r.stderr[-500:]}", True, "Check ffmpeg availability and retry.")
