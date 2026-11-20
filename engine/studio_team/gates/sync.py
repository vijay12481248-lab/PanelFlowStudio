"""Narration-picture sync and caption accuracy gate.

Deterministic where possible: SRT sanity, caption text vs the narration script (word similarity), scene timing (the voice line sits inside its
picture). Caption text/timing vs what is actually SPOKEN needs speech recognition: the repo has one (`WhisperStt`, offline, never
downloads), passed in as a callable; when it is missing or fails the item is listed as not verified, never guessed.
Thresholds named OUR_* are ours.
"""
from __future__ import annotations

import re
import statistics
import subprocess
import tempfile
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable, List, Optional, Sequence

from .loudness import FFMPEG
from .schema import GateResult, Redo, derive_status

OUR_MAX_CPS = 25.0               # characters per second a viewer can read
OUR_MIN_SCRIPT_SIMILARITY = 0.90  # caption words vs script words
OUR_MIN_ASR_SIMILARITY = 0.80     # caption words vs recognised words (recognition makes its own mistakes)
OUR_SYNC_TOL_S = 0.5              # voice may start/end this far outside its picture
OUR_MAX_CAPTION_OFFSET_S = 0.5    # median |caption start - spoken start|


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float


@dataclass(frozen=True)
class Scene:
    index: int
    picture_start: float
    picture_end: float
    voice_start: float
    voice_end: float


_TIME = r"(\d+):(\d\d):(\d\d)[,.](\d{1,3})"
_CUE = re.compile(rf"{_TIME}\s*-->\s*{_TIME}[^\n]*\n(.*?)(?:\n\s*\n|\Z)", re.S)


def _secs(h, m, s, ms) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000.0


def parse_srt(text: str) -> List[Cue]:
    cues = []
    for g in _CUE.finditer(text.replace("\r\n", "\n").lstrip("﻿")):
        a, b = _secs(*g.groups()[0:4]), _secs(*g.groups()[4:8])
        cues.append(Cue(a, b, _strip_tags(g.group(9))))
    return cues


def _strip_tags(text: str) -> str:
    cleaned = re.sub(r"<[^>]*>|\{[^}]*\}", "", text)
    return " ".join(re.sub(r"\\[Nn]", " ", cleaned).split())  # ASS line breaks are the two characters backslash-N


_ASS_T = re.compile(r"(\d+):(\d\d):(\d\d)[.](\d{1,3})")


def parse_ass(text: str, styles: Optional[Sequence[str]] = None) -> List[Cue]:
    """Dialogue lines of an .ass file (the reels' caption format). `styles` keeps only those styles (e.g. ("Cap",)): a title/hook overlay
    that is not spoken must be left out by the caller, the parser cannot know."""
    cues = []
    for line in text.splitlines():
        if not line.startswith("Dialogue:"):
            continue
        parts = line[len("Dialogue:"):].split(",", 9)
        if len(parts) < 10 or (styles is not None and parts[3].strip() not in styles):
            continue
        a, b = _ASS_T.fullmatch(parts[1].strip()), _ASS_T.fullmatch(parts[2].strip())
        if a and b:
            cues.append(Cue(_secs(*a.groups()), _secs(*b.groups()), _strip_tags(parts[9])))
    return sorted(cues, key=lambda c: c.start)


def load_cues(path: Path, styles: Optional[Sequence[str]] = None) -> List[Cue]:
    raw = Path(path).read_text(encoding="utf-8")
    return parse_ass(raw, styles) if Path(path).suffix.lower() in (".ass", ".ssa") else parse_srt(raw)


def _words(text: str) -> List[str]:
    return [w for w in re.split(r"[^a-z0-9']+", text.lower()) if w]


def _similarity(a: Sequence[str], b: Sequence[str]) -> float:
    return 1.0 if not a and not b else SequenceMatcher(None, a, b, autojunk=False).ratio()


def default_asr(media: Path) -> Callable[[], List[Word]]:
    """Speech recognition with the repo's offline WhisperStt over the file's audio (raises if the model is not on disk)."""
    def run() -> List[Word]:
        from engine.narration.runtime.audio import WhisperStt

        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "a.wav"
            subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(media), "-vn", "-ac", "1", "-ar", "16000", str(wav)], check=True, timeout=600)
            _, words = WhisperStt().words(wav)
        return [Word(w.text, float(w.start), float(w.end)) for w in words]

    return run


def _caption_offsets(cues: List[Cue], heard: List[Word]) -> List[float]:
    cap_words, owner = [], []
    for i, c in enumerate(cues):
        for w in _words(c.text):
            cap_words.append(w)
            owner.append(i)
    heard_words = [(_words(w.text) or [""])[0] for w in heard]
    first_index = {}
    for k, i in enumerate(owner):
        first_index.setdefault(i, k)
    matched = {}
    for blk in SequenceMatcher(None, cap_words, heard_words, autojunk=False).get_matching_blocks():
        for d in range(blk.size):
            matched[blk.a + d] = blk.b + d
    return [cues[i].start - heard[matched[k]].start for i, k in first_index.items() if k in matched]


def run_sync_gate(video_duration: float, *, srt: Path, script: Optional[str] = None, scenes: Optional[Sequence[Scene]] = None,
                  asr: Optional[Callable[[], List[Word]]] = None, styles: Optional[Sequence[str]] = None) -> GateResult:
    srt = Path(srt)
    evidence: dict = {"srt": str(srt), "video_duration_s": round(float(video_duration), 2)}
    try:
        cues = load_cues(srt, styles)
    except Exception as exc:
        return GateResult("sync_captions", "not_verified", f"could not read the captions ({type(exc).__name__})", evidence, [],
                          ["caption timing", "caption text", "picture-narration sync"])
    if not cues:
        return GateResult("sync_captions", "fail", "the caption file has no captions", evidence, [Redo("editor", "generate the captions")])
    evidence["cues"] = len(cues)
    checks: List[str] = []
    notes: List[str] = []
    redo: List[Redo] = []
    unverified: List[str] = []

    def bad(note: str, role: str, what: str) -> None:
        checks.append("fail")
        notes.append(note)
        redo.append(Redo(role, what))

    # 1. caption file sanity
    problems = []
    for i, c in enumerate(cues):
        if c.end <= c.start:
            problems.append(f"caption {i + 1} ends before it starts")
        if i and c.start < cues[i - 1].end - 0.001:
            problems.append(f"captions {i} and {i + 1} overlap")
        if c.end > video_duration + 0.2:
            problems.append(f"caption {i + 1} ends after the video ends")
        elif c.end > c.start and len(c.text) / (c.end - c.start) > OUR_MAX_CPS:
            problems.append(f"caption {i + 1} reading speed {len(c.text) / (c.end - c.start):.0f} chars/s")
    evidence["srt_problems"] = problems[:10]
    if problems:
        bad("; ".join(problems[:3]), "editor", "fix the caption timing")
    else:
        checks.append("pass")
    # 2. captions vs the narration script
    cap_words = _words(" ".join(c.text for c in cues))
    if script is None:
        checks.append("not_verified")
        unverified.append("caption text vs the narration script: no script was given")
    else:
        sim = _similarity(cap_words, _words(script))
        evidence["script_similarity"] = round(sim, 3)
        if sim < OUR_MIN_SCRIPT_SIMILARITY:
            bad(f"captions match the script only {sim:.0%}", "editor", "re-generate the captions from the narration script")
        else:
            checks.append("pass")
    # 3. scene timing
    if not scenes:
        checks.append("not_verified")
        unverified.append("scene timing: no scene/voice timings were given, so picture-narration sync was not measured")
    else:
        sp = []
        for s in scenes:
            if s.voice_start < s.picture_start - OUR_SYNC_TOL_S or s.voice_start > s.picture_end:
                sp.append(f"scene {s.index}: voice starts at {s.voice_start:.1f}s, picture shows {s.picture_start:.1f}-{s.picture_end:.1f}s")
            elif s.voice_end > s.picture_end + OUR_SYNC_TOL_S:
                sp.append(f"scene {s.index}: voice runs {s.voice_end - s.picture_end:.1f}s past its picture")
        evidence["scene_problems"] = sp
        if sp:
            bad(sp[0], "editor", "re-time the scenes to the narration")
        else:
            checks.append("pass")
    # 4. captions vs what is spoken
    if asr is None:
        checks.append("not_verified")
        unverified.append("speech recognition: not run, so caption text and timing were not compared with the spoken audio")
    else:
        try:
            heard = asr()
            if not heard:
                raise RuntimeError("no speech recognised")
            sim = _similarity(cap_words, [(_words(w.text) or [""])[0] for w in heard])
            offsets = _caption_offsets(cues, heard)
            evidence["asr_similarity"] = round(sim, 3)
            if offsets:
                evidence["median_caption_offset_s"] = round(statistics.median(offsets), 2)
            if sim < OUR_MIN_ASR_SIMILARITY:
                bad(f"captions match the spoken words only {sim:.0%}", "editor", "check the captions against the narration audio")
            elif not offsets:
                checks.append("not_verified")
                unverified.append("caption timing against the speech: no caption words could be matched to recognised words")
            elif abs(statistics.median(offsets)) > OUR_MAX_CAPTION_OFFSET_S:
                m = statistics.median(offsets)
                bad(f"captions are {abs(m):.1f}s {'early' if m < 0 else 'late'} against the speech", "editor", "re-time the captions to the speech")
            else:
                checks.append("pass")
        except Exception as exc:
            checks.append("not_verified")
            unverified.append(f"speech recognition did not run ({type(exc).__name__}), so captions were not compared with the spoken audio")
    status = derive_status(checks)
    summary = "; ".join(notes) if notes else ("captions and sync consistent" if status == "pass" else "; ".join(unverified))
    return GateResult("sync_captions", status, summary, evidence, redo if status == "fail" else [], unverified)
