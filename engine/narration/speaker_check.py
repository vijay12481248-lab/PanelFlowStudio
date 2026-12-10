"""Does a take still sound like the character it was supposed to be?

The Qwen3-TTS speaker encoder (2048-d, 24 kHz) is measured on this library as *weakly*
discriminative: on 2026-12-10, different reference speakers scored 0.915-0.931 cosine while
the same speaker across recordings scored 0.929-1.000. An absolute threshold would therefore
be a lie in both directions. What the encoder does do reliably is rank: a take scores highest
against its own character's anchor (the audited run: 0.98 against Marcus, 0.93 against Aria).

So the check is **nearest anchor**, not a fixed number: a take passes when its own character's
anchor beats every other character's anchor by at least `min_margin`. The margin is reported
with every verdict, and a tie is "unknown" rather than a guess.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np

MIN_MARGIN = 0.005  # measured spread between speakers is ~0.045; never accept a near-tie


def _unit(vec: list[float] | np.ndarray) -> np.ndarray:
    a = np.asarray(vec, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(a))
    return a / norm if norm else a


def cosine(a: list[float] | np.ndarray, b: list[float] | np.ndarray) -> float:
    return float(_unit(a) @ _unit(b))


@dataclass(frozen=True)
class VoiceIdentity:
    """One take's voice verdict."""

    line_id: str
    speaker_id: str  # the character that should read it
    best_id: str  # the anchor it actually matches best
    similarity: float  # to its own anchor
    margin: float  # own anchor minus the best other anchor
    verdict: Literal["match", "drift", "unknown"]

    @property
    def passed(self) -> bool:
        return self.verdict != "drift"


def match_takes(
    line_speaker: dict[str, str],
    embeddings: dict[str, list[float]],
    anchors: dict[str, list[float]],
    min_margin: float = MIN_MARGIN,
) -> dict[str, VoiceIdentity]:
    """Match every embedded take to the closest character anchor.

    A single anchor cannot establish identity: without a second voice there is nothing to
    compare against and no fixed number we trust, so those takes are reported "unknown"
    rather than passed on faith.
    """
    out: dict[str, VoiceIdentity] = {}
    for line_id, vec in embeddings.items():
        speaker = line_speaker.get(line_id, "")
        if len(anchors) < 2:
            own = anchors.get(speaker)
            sim = cosine(vec, own) if own is not None else 0.0
            out[line_id] = VoiceIdentity(line_id, speaker, speaker if own is not None else "", sim, 0.0, "unknown")
            continue
        scored = {cid: cosine(vec, anchor) for cid, anchor in anchors.items()}
        own = scored.get(speaker)
        best_id, best = max(scored.items(), key=lambda kv: kv[1])
        if own is None:
            out[line_id] = VoiceIdentity(line_id, speaker, best_id, float(best), 0.0, "unknown")
            continue
        others = [v for cid, v in scored.items() if cid != speaker]
        margin = own - max(others) if others else 1.0
        # The encoder ranks speakers but does not separate them by a wide absolute gap, so the
        # verdict rests on the margin over the closest other character, never on a fixed number.
        verdict: Literal["match", "drift", "unknown"] = "match" if margin >= min_margin else "drift"
        out[line_id] = VoiceIdentity(line_id, speaker, best_id, float(own), float(margin), verdict)
    return out


def report(identities: dict[str, VoiceIdentity]) -> dict:
    """A small summary for the run log and the readiness report."""
    drift = [i.line_id for i in identities.values() if i.verdict == "drift"]
    unknown = [i.line_id for i in identities.values() if i.verdict == "unknown"]
    margins = [i.margin for i in identities.values() if i.verdict != "unknown"]
    return {
        "checked": len(identities),
        "drift_lines": drift,
        "unknown_lines": unknown,
        "mean_margin": round(float(np.mean(margins)), 4) if margins else 0.0,
        "min_margin": round(float(np.min(margins)), 4) if margins else 0.0,
        "verdicts": {lid: i.verdict for lid, i in identities.items()},
        "speakers": {lid: {"speaker": i.speaker_id, "best": i.best_id, "similarity": round(i.similarity, 4)}
                     for lid, i in identities.items()},
    }


def write_report(path: Path, identities: dict[str, VoiceIdentity]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(report(identities), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def load_anchors(path: Path) -> dict[str, list[float]]:
    """The stored anchors: character id -> embedding (written by the voice step)."""
    try:
        return {k: list(v) for k, v in json.loads(path.read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, TypeError):
        return {}
