"""Gate aggregator: run the gates for one finished video, give ONE verdict, file a `finished_video` approval card.

Verdict: `ready` only when every gate passed; `failed` when any gate failed; otherwise `not_verified`. ANY not_verified gate blocks `ready`
(the card carries `ready: false`, and `ApprovalStore.decide(approved)` refuses it) until the OWNER records an override with a reason
(`ApprovalStore.record_override`, desktop / outside MCP client only). This module never decides or overrides anything.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from .loudness import run_loudness_gate
from .policy import run_policy_gate
from .schema import GateResult, Redo
from .sync import Scene, run_sync_gate
from .watch import PictureCheck, RenderProfile, run_watch_gate

log = logging.getLogger("panelflow.studio_team.gates")

GATE_ORDER = ("loudness", "final_watch", "sync_captions", "youtube_policy")


@dataclass
class VideoSpec:
    video: Path
    channel_id: str
    profile: RenderProfile
    workdir: Path
    cache_path: Path
    srt: Optional[Path] = None  # .srt or .ass
    caption_styles: Optional[Sequence[str]] = None  # .ass only: keep these styles (leave the on-screen hook title out)
    script: Optional[str] = None
    scenes: Optional[Sequence[Scene]] = None
    has_music: bool = False
    voice_stem: Optional[Path] = None
    music_stem: Optional[Path] = None
    declarations: dict = field(default_factory=dict)
    burned_in_captions: bool = True
    frames: int = 6
    picture_check: Optional[PictureCheck] = None
    use_asr: bool = False  # the offline Whisper from the narration runtime; off by default (slow, needs the model on disk)
    fetcher: Optional[Callable[[str], str]] = None


@dataclass
class GateReport:
    video: str
    channel_id: str
    gates: List[GateResult]
    overrides: List[dict] = field(default_factory=list)

    @property
    def verdict(self) -> str:
        statuses = {g.status for g in self.gates}
        if "fail" in statuses:
            return "failed"
        return "ready" if self.gates and statuses == {"pass"} else "not_verified"

    @property
    def ready(self) -> bool:
        return self.verdict == "ready"

    @property
    def blocking(self) -> List[str]:
        return [g.gate_id for g in self.gates if g.status != "pass"]

    @property
    def redo(self) -> List[Redo]:
        return [r for g in self.gates for r in g.redo]

    def to_dict(self) -> dict:
        return {"video": self.video, "channel_id": self.channel_id, "verdict": self.verdict, "ready": self.ready,
                "blocking": self.blocking, "gates": [g.to_dict() for g in self.gates], "overrides": self.overrides}

    def save(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return path


def _loudness(spec: VideoSpec) -> GateResult:
    return run_loudness_gate(spec.video, voice_stem=spec.voice_stem, music_stem=spec.music_stem, has_music=spec.has_music)


def _watch(spec: VideoSpec) -> GateResult:
    return run_watch_gate(spec.video, profile=spec.profile, frames=spec.frames, workdir=spec.workdir / "frames",
                          picture_check=spec.picture_check, burned_in_captions=spec.burned_in_captions)


def _sync(spec: VideoSpec, duration: Optional[float] = None) -> GateResult:
    if spec.srt is None:
        return GateResult("sync_captions", "not_verified", "no caption file was given", {}, [],
                          ["caption timing", "caption text", "picture-narration sync"])
    if not duration:
        from .watch import probe

        try:
            duration = float(probe(spec.video)["duration_s"])
        except Exception:
            return GateResult("sync_captions", "not_verified", "the video duration could not be read", {}, [], ["caption timing"])
    asr = None
    if spec.use_asr:
        from .sync import default_asr

        asr = default_asr(spec.video)
    return run_sync_gate(duration, srt=spec.srt, script=spec.script, scenes=spec.scenes, asr=asr, styles=spec.caption_styles)


def _policy(spec: VideoSpec) -> GateResult:
    kw = {"fetcher": spec.fetcher} if spec.fetcher else {}
    return run_policy_gate(spec.declarations, cache_path=spec.cache_path, **kw)


def default_runners() -> Dict[str, Callable[[VideoSpec], GateResult]]:
    return {"loudness": _loudness, "final_watch": _watch, "sync_captions": _sync, "youtube_policy": _policy}


def run_gates(spec: VideoSpec, *, runners: Optional[Dict[str, Callable[[VideoSpec], GateResult]]] = None) -> GateReport:
    table = runners or default_runners()
    results: List[GateResult] = []
    for gid in GATE_ORDER:
        try:
            res = table[gid](spec)
        except Exception as exc:  # a gate that crashed measured nothing: never a pass, and no raw error text leaves
            log.warning("gate %s crashed: %s", gid, type(exc).__name__)
            res = GateResult(gid, "not_verified", f"the gate crashed ({type(exc).__name__})", {}, [], ["the whole gate"])
        results.append(res)
    return GateReport(video=str(spec.video), channel_id=spec.channel_id, gates=results)


def submit_for_approval(report: GateReport, *, store, channel_id: str, work_order_id: Optional[str] = None,
                        requested_by: str = "quality_reviewer", report_file: Optional[Path] = None) -> int:
    """File a `finished_video` card. `ready` is true only when every gate passed; the card is always pending (only the owner decides)."""
    cut = lambda t, n: t if len(t) <= n else t[: n - 1] + "…"
    payload = {
        "video": cut(Path(report.video).name, 200), "verdict": report.verdict, "ready": report.ready, "overrides": [],
        "gates": [{"gate_id": g.gate_id, "status": g.status, "summary": cut(g.summary, 300),
                   "redo": [r.to_dict() for r in g.redo][:5], "not_verified": [cut(x, 200) for x in g.not_verified][:6]} for g in report.gates],
        "policy_citations": [{"item": k, "url": v.get("url"), "fetched_at": v.get("fetched_at"), "snippet": v.get("snippet")}
                             for g in report.gates if g.gate_id == "youtube_policy" for k, v in g.evidence.get("items", {}).items() if v.get("snippet")],
    }
    if report_file is not None:
        payload["report_file"] = Path(report_file).name
    title = cut(f"Finished video ({report.verdict}): {Path(report.video).name}", 200)
    return store.submit(kind="finished_video", channel_id=channel_id, title=title, payload=payload, requested_by=requested_by,
                        work_order_id=work_order_id)
