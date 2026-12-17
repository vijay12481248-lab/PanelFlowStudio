"""LAION-CLAP semantic alignment (CC0-1.0 code). Optional: requires the `laion-clap` package AND a local checkpoint.

Returns None (score unavailable) rather than a fabricated number when CLAP is not configured.
Weights are never downloaded automatically — point config/models.yaml engines.clap.checkpoint at a local file.
"""
from __future__ import annotations

from pathlib import Path

_MODEL = None
_CHECKPOINT = None


def clap_available(checkpoint: str | None = None) -> bool:
    if checkpoint:
        return Path(checkpoint).expanduser().exists()
    return _MODEL is not None


def score_prompt_alignment(audio_path: str, prompt: str, checkpoint: str | None = None) -> float | None:
    """Cosine similarity in [0,1]-ish range; None when CLAP is unavailable (package or checkpoint missing)."""
    global _MODEL, _CHECKPOINT
    try:
        import laion_clap  # type: ignore
    except Exception:
        return None
    ckpt = checkpoint
    if not ckpt:
        return None
    if _MODEL is None or _CHECKPOINT != ckpt:
        try:
            _MODEL = laion_clap.CLAP_Module(enable_fusion=False)
            _MODEL.load_ckpt(str(Path(ckpt).expanduser()))
            _CHECKPOINT = ckpt
        except Exception:
            return None
    try:
        audio_emb = _MODEL.get_audio_embedding_from_file(str(audio_path), use_tensor=False)
        text_emb = _MODEL.get_text_embedding([prompt], use_tensor=False)
        import numpy as np
        a = np.asarray(audio_emb, dtype=np.float64).reshape(-1)
        t = np.asarray(text_emb, dtype=np.float64).reshape(-1)
        denom = (np.linalg.norm(a) * np.linalg.norm(t))
        if denom == 0:
            return None
        return float(np.dot(a, t) / denom)
    except Exception:
        return None
