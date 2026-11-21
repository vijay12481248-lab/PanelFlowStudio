"""Review and packaging stages of the Shorts crew: the Plan E gates run on the real file with declarations that are linked to
evidence, never typed in by an agent. Nothing here decides or uploads anything: it files a pending `finished_video` card."""
from __future__ import annotations

import dataclasses
import json
import logging
from pathlib import Path
from typing import Any, Callable, Optional

from ..approvals import ApprovalStore
from ..gates.aggregate import VideoSpec, run_gates, submit_for_approval
from ..gates.sync import Scene
from ..gates.watch import PROFILES
from ..workorders import StageContext, StageError
from .reel_api import out_dir, reel_module
from .stages import reel_of

log = logging.getLogger("panelflow.studio_team.shorts")
OWN_CAPTION_STYLES = ["Cap"]  # the on-screen hook title ("Hook" style) is not a caption
APPROVALS_FACTORY: Callable[[], Any] = ApprovalStore  # tests replace these three
PICTURE_CHECK: Optional[Callable] = None
FETCHER: Optional[Callable[[str], str]] = None
DISCLOSURE_LINE = "tick the altered/synthetic content disclosure on upload"


def made_for_kids_declaration(approvals: Any, work_order_id: str, channel_id: str) -> Optional[bool]:
    """The owner's declaration for this work order, from a DECIDED `made_for_kids` card: approved = the video IS made for kids,
    rejected = it is NOT. None while nobody has decided (the setting has no default)."""
    decided = [c for c in approvals.list(kind="made_for_kids", channel_id=channel_id)
               if c["work_order_id"] == work_order_id and c["state"] in ("approved", "rejected")]
    if not decided:
        return None
    return decided[-1]["state"] == "approved"


def ensure_made_for_kids_card(approvals: Any, ctx: StageContext, slug: str) -> Optional[int]:
    """File the question once. Returns the new card id, or None when a card (pending or decided) already exists."""
    cards = [c for c in approvals.list(kind="made_for_kids", channel_id=ctx.channel_id) if c["work_order_id"] == ctx.work_order_id]
    if any(c["state"] in ("pending", "approved", "rejected") for c in cards):
        return None
    return approvals.submit(
        kind="made_for_kids", channel_id=ctx.channel_id, work_order_id=ctx.work_order_id, requested_by="compliance_publisher",
        title=f"Is {slug} made for kids?",
        payload={"question": "Approve = declare this video as MADE FOR KIDS. Reject = declare it as NOT made for kids. The setting has no default; write your answer in your own words.",
                 "reel": slug},
    )


def audio_sources(reel: dict, out: Path) -> dict:
    """Write the source record of every audio file and return the declaration. It is True only when the owner has checked each licence
    (`licence_checked_by_owner` set to true by hand in audio_sources.json): the pipeline cannot know the licence of the models' output."""
    d = out / reel["slug"]
    path = d / "audio_sources.json"
    old: dict = {}
    if path.is_file():
        try:
            old = {e["file"]: e for e in json.loads(path.read_text(encoding="utf-8")).get("entries", [])}
        except Exception:  # noqa: BLE001 - a damaged record is rewritten, and the declaration stays False
            old = {}
    entries = []
    for i, s in enumerate(reel["scenes"], 1):
        if s.get("line"):
            entries.append({"file": f"audio/s{i}.wav", "source": "Qwen3-TTS voice clone", "voice": s.get("voice", reel["voice"])})
    for p in sorted((d / "audio" / "music").glob("music_*.wav")):
        entries.append({"file": f"audio/music/{p.name}", "source": "ACE-Step 1.5 (instrumental, generated here)"})
    for e in entries:
        size = (d / e["file"]).stat().st_size if (d / e["file"]).is_file() else -1
        e["size"] = size  # a regenerated file loses the owner's tick
        e["licence_checked_by_owner"] = bool(old.get(e["file"], {}).get("licence_checked_by_owner") is True and old[e["file"]].get("size") == size)
    path.write_text(json.dumps({"note": "Set licence_checked_by_owner to true for a file only after you have read the model's licence.",
                                "entries": entries}, indent=2), encoding="utf-8")
    return {"recorded": bool(entries) and all(e["licence_checked_by_owner"] for e in entries), "file": path.name}


def timing_of(reel: dict, out: Path) -> dict:
    p = out / reel["slug"] / "timing.json"
    if p.is_file():
        data = json.loads(p.read_text(encoding="utf-8"))
        data.setdefault("has_music", bool(list((out / reel["slug"] / "audio" / "music").glob("music_*.wav"))))
        return data
    data = reel_module().compute_timing(reel, out)  # a reel assembled before timing.json existed
    data["has_music"] = bool(list((out / reel["slug"] / "audio" / "music").glob("music_*.wav")))
    return data


def build_video_spec(reel: dict, out: Path, *, approvals: Any, ctx: StageContext, settings: dict) -> VideoSpec:
    d = out / reel["slug"]
    t = timing_of(reel, out)
    scenes = []
    for i, (start, a) in enumerate(zip(t["starts"], t["voice_dur"])):
        scenes.append(Scene(i, start, start + max(3.4, a + 0.4), start + 0.12, start + 0.12 + a))
    profile = PROFILES["short_vertical"]
    limit = ctx.params.get("freeze_limit_s")  # from the work order plan only
    if isinstance(limit, (int, float)) and not isinstance(limit, bool) and 0.5 <= limit <= 30:
        profile = dataclasses.replace(profile, freeze_limit_s=float(limit))
    kids = made_for_kids_declaration(approvals, ctx.work_order_id, ctx.channel_id)
    declarations: dict = {
        "original_content_added": True,                      # the template is USER_OWNED: own drawings, own script, own voice
        "realistic_synthetic_media": True,                   # the narration is a cloned voice: treated as realistic synthetic media
        "audio_sources_recorded": audio_sources(reel, out)["recorded"],
    }
    if kids is not None:
        declarations["made_for_kids_declared"] = kids
    return VideoSpec(
        video=d / f"{reel['slug']}.mp4", channel_id=ctx.channel_id, profile=profile, workdir=d / "_review", cache_path=out / "_policy_cache.json",
        srt=d / "captions.ass", caption_styles=OWN_CAPTION_STYLES, script=" ".join(sc["line"] for sc in reel["scenes"]), scenes=scenes,
        has_music=bool(t["has_music"]), declarations=declarations, burned_in_captions=True, frames=6, use_asr=bool(ctx.params.get("use_asr", True)),
        picture_check=PICTURE_CHECK, fetcher=FETCHER,
    )


def review(ctx: StageContext) -> dict:
    """Quality Reviewer: run every gate on the finished file, save the report, file a PENDING card. A failed verdict is a result, not an error."""
    reel, out = reel_of(ctx), out_dir()
    video = out / reel["slug"] / f"{reel['slug']}.mp4"
    if not video.is_file() or video.stat().st_size == 0:
        raise StageError("the assembly stage left no video to review")
    approvals = APPROVALS_FACTORY()
    kids_card = ensure_made_for_kids_card(approvals, ctx, reel["slug"])
    from . import publisher  # noqa: PLC0415 - file the licence question BEFORE the video card, so the video card can never be approved first

    publisher.ensure_licence_card(approvals, work_order_id=ctx.work_order_id, channel_id=ctx.channel_id,
                                  entries=publisher.licences_for(publisher.stage_results(ctx.work_order_id, ctx.upstream)))
    spec = build_video_spec(reel, out, approvals=approvals, ctx=ctx, settings=ctx.settings)
    report = run_gates(spec)
    report_file = report.save(out / reel["slug"] / "gate_report.json")
    card = submit_for_approval(report, store=approvals, channel_id=ctx.channel_id, work_order_id=ctx.work_order_id,
                               requested_by="quality_reviewer", report_file=report_file)
    return {"verdict": report.verdict, "ready": report.ready, "blocking": report.blocking,
            "redo": [{"role": r.role, "what": r.what} for r in report.redo][:8], "card_id": card,
            "made_for_kids_card": kids_card, "report_file": report_file.name}


def packaging(ctx: StageContext) -> dict:
    """Compliance and Publisher: licence status of every model (a licence_question card while any is not cleared), the cover and the
    upload package beside the video. It never uploads: the private upload is a separate, approved owner action."""
    from . import publisher  # noqa: PLC0415

    reel, out = reel_of(ctx), out_dir()
    d = out / reel["slug"]
    review_result = ctx.upstream.get("review") or {}
    approvals = APPROVALS_FACTORY()
    entries = publisher.licences_for(publisher.stage_results(ctx.work_order_id, ctx.upstream))
    licence_card = publisher.ensure_licence_card(approvals, work_order_id=ctx.work_order_id, channel_id=ctx.channel_id, entries=entries)
    try:
        cover = publisher.make_cover(reel, out)
    except Exception as exc:  # noqa: BLE001 - a missing cover does not stop the package; class name only
        cover = None
        log.warning("cover not made (%s)", type(exc).__name__)
    package = publisher.build_package(reel, out, entries=entries, review_result=review_result, licence_card=licence_card, cover=cover)
    publisher.write_package(d, package)
    return {"upload": "not done", "privacy": "private", "package": "package.json", "gates_verdict": package["gates_verdict"],
            "licences_open": len(publisher.open_licences(entries)), "licence_card": licence_card, "cover": cover}
