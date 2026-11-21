"""Compliance & Publisher (spec 5.3): licence status of every model used, packaging copy and cover, and the PRIVATE upload.

The upload happens only through ``upload_private`` and only after: an APPROVED `finished_video` card (latest one of the work order),
a DECIDED `made_for_kids` card, and no open or refused `licence_question`. It is always private, never scheduled, never public:
going public is a separate owner decision this module cannot make. Nothing here approves anything."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..approvals import gates_ready

# status: unchecked | restricted | not_recorded | read_not_confirmed. NOTHING is "cleared": only the owner clears a licence, by
# approving the licence_question card (with their own words). Sources are the owner's rules and earlier research notes.
LICENCES: Dict[str, dict] = {
    "zimage_turbo": {"name": "Z-Image Turbo (pictures)", "status": "unchecked", "source": "AGENTS.md",
                     "note": "licence not checked for monetised use"},
    "hidream_i1_fast": {"name": "HiDream-I1 Fast (pictures)", "status": "unchecked", "source": "AGENTS.md",
                        "note": "transformer is MIT, but the licences of its text encoders were not checked"},
    "minimax_h3_image_edit": {"name": "MiniMax H3-Image (pictures)", "status": "restricted", "source": "AGENTS.md",
                              "note": "licence excludes the US, EU, UK and South Korea"},
    "h3_video": {"name": "MiniMax H3 video (clips)", "status": "not_recorded", "source": "shorts-reels-production skill",
                 "note": "not checked for commercial use"},
    "qwen3_tts": {"name": "Qwen3-TTS voice clone (narration)", "status": "not_recorded", "source": "shorts-reels-production skill",
                  "note": "model licence and the voice-reference recordings were not checked for commercial use"},
    "ace_step": {"name": "ACE-Step 1.5 (music)", "status": "read_not_confirmed", "source": "docs/superpowers/specs/2026-11-15-audio-studio-design.md",
                 "note": "MIT licence text read on 2026-11-15; README adds a copyright-similarity disclaimer; not confirmed by the owner"},
    "ollama_qwen": {"name": "qwen3.5:9b (script, local)", "status": "not_recorded", "source": "AGENTS.md",
                    "note": "model licence not recorded"},
}
IMAGE_WORKFLOWS = {"zimage_turbo", "hidream_i1_fast", "minimax_h3_image_edit"}


class PublishRefused(Exception):
    """A precondition of the private upload is not met. The message says which."""


def stage_results(work_order_id: str, upstream: Optional[dict]) -> dict:
    """Results of every finished stage of the order (a stage only receives the stages it depends on, so the review and packaging stages
    would otherwise never see which picture model was used), merged with what the caller already holds."""
    merged = dict(upstream or {})
    try:
        from ..workorders import WorkOrderStore  # noqa: PLC0415

        for s in WorkOrderStore().stages(work_order_id):
            if s["status"] == "done" and isinstance(s.get("result"), dict):
                merged.setdefault(s["key"], s["result"])
    except Exception:  # noqa: BLE001 - no store row (a test, a hand-run stage): the caller's results stand
        pass
    return merged


def licences_for(upstream: dict, *, default_image_workflow: str = "zimage_turbo") -> List[dict]:
    """Every model that made this Short, with its licence status. The picture model comes from the pictures stage result."""
    pic = (upstream or {}).get("pictures") or {}
    wf = pic.get("workflow") if isinstance(pic, dict) else None
    ids = [wf if wf in LICENCES else default_image_workflow, "h3_video", "qwen3_tts", "ace_step", "ollama_qwen"]
    out = []
    for mid in dict.fromkeys(ids):
        e = LICENCES[mid]
        out.append({"model_id": mid, "name": e["name"], "status": e["status"], "note": e["note"], "source": e["source"]})
    return out


def open_licences(entries: List[dict]) -> List[dict]:
    return [e for e in entries if e["status"] != "cleared"]


def _cards(approvals: Any, kind: str, wo_id: str, channel_id: str) -> List[dict]:
    return [c for c in approvals.list(kind=kind, channel_id=channel_id) if c["work_order_id"] == wo_id]


def ensure_licence_card(approvals: Any, *, work_order_id: str, channel_id: str, entries: List[dict]) -> Optional[int]:
    """File the licence question once per work order (a pending, approved or rejected card means it was asked). None when nothing is open or already asked."""
    todo = open_licences(entries)
    cards = _cards(approvals, "licence_question", work_order_id, channel_id)
    if not todo or (cards and _covers(cards[-1], todo)):
        return None  # nothing open, or the latest question already named every open model
    return approvals.submit(
        kind="licence_question", channel_id=channel_id, work_order_id=work_order_id, requested_by="compliance_publisher",
        title=f"Licences for monetised use: {len(todo)} model(s) not cleared",
        payload={"question": "Approve = YOU have read these licences and accept them for monetised use of this video (write it in your own words). "
                             "Reject = do not publish this video. The Short is not ready or uploadable while this is open.",
                 "models": todo},
    )


def _covers(card: dict, todo: List[dict]) -> bool:
    """Did this licence card name every model that is open now? (A redo that switches the picture model needs a new question.)"""
    named = {m.get("model_id") for m in (card.get("payload") or {}).get("models", []) if isinstance(m, dict)}
    return {e["model_id"] for e in todo} <= named


def licence_state(approvals: Any, work_order_id: str, channel_id: str, entries: List[dict]) -> str:
    """'clear' (nothing open, or the latest question approved), 'open' (pending) or 'refused' (latest rejected / never asked)."""
    if not open_licences(entries):
        return "clear"
    cards = _cards(approvals, "licence_question", work_order_id, channel_id)
    if not cards or not _covers(cards[-1], open_licences(entries)):
        return "open"
    last = cards[-1]["state"]
    return "clear" if last == "approved" else "refused" if last == "rejected" else "open"


# ----- cover and package -----

def make_cover(reel: dict, out: Path) -> Optional[str]:
    """A simple cover: the first scene's picture, the hook title in Impact on top. Hand-planned covers (tools/reels/thumbs.py) win when they exist."""
    d = out / reel["slug"]
    existing = sorted((d / "thumb").glob("thumb_*.jpg")) if (d / "thumb").is_dir() else []
    if existing:
        return f"thumb/{existing[0].name}"
    src = d / "panels" / "s1.png"
    if not src.is_file():
        return None
    from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415

    img = Image.open(src).convert("RGB")
    w, h = 1080, 1920
    scale = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    left, top = (img.width - w) // 2, (img.height - h) // 2
    img = img.crop((left, top, left + w, top + h))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("impact.ttf", 130)
    except OSError:
        font = ImageFont.load_default()
    words, lines, cur = reel["hook"].upper().split(), [], ""
    for word in words:
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=font) > w - 120 and cur:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    lines.append(cur)
    y = 150
    for line in lines[:3]:
        x = (w - draw.textlength(line, font=font)) / 2
        draw.text((x, y), line, font=font, fill=(255, 229, 0), stroke_width=9, stroke_fill=(0, 0, 0))
        y += 150
    target = d / "thumb" / "cover_auto.jpg"
    target.parent.mkdir(parents=True, exist_ok=True)
    quality = 90
    while True:
        img.save(target, "JPEG", quality=quality)
        if target.stat().st_size <= 1_900_000 or quality <= 40:
            break
        quality -= 10
    return f"thumb/{target.name}"


def _clean(text: str) -> str:
    return re.sub(r"[<>]", "", text)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_package(reel: dict, out: Path, *, entries: List[dict], review_result: dict, licence_card: Optional[int], cover: Optional[str]) -> dict:
    d = out / reel["slug"]
    video = d / f"{reel['slug']}.mp4"
    title = _clean(f"{reel['title']} #shorts")[:100]
    description = _clean(
        f"{reel['scenes'][-1]['line']}\n\n{reel['tags']}\n\n"
        "Script, pictures, voice and music of this video were made with AI tools (synthetic narration)."
    )
    return {
        "video": video.name, "video_sha256": sha256_of(video) if video.is_file() else None, "title": title, "description": description,
        "tags": [t.lstrip("#") for t in reel["tags"].split() if t.strip("#")], "privacy": "private", "cover": cover,
        "synthetic_disclosure": True, "upload": "not done", "gates_verdict": review_result.get("verdict", "unknown"),
        "finished_video_card": review_result.get("card_id"), "licence_card": licence_card, "models": entries,
        "owner_must": ["decide the finished_video card", "answer the made_for_kids card", "answer the licence question",
                       "confirm any upload (private) in the Team screen", "going public is a separate decision"],
    }


def write_package(d: Path, package: dict) -> Path:
    path = d / "package.json"
    path.write_text(json.dumps(package, indent=2), encoding="utf-8")
    return path


# ----- the private upload -----

def _latest(cards: List[dict]) -> Optional[dict]:
    return cards[-1] if cards else None


def upload_private(*, work_order_id: str, channel_id: str, slug: str, out: Path, approvals: Any, client_factory: Callable[[str], Any],
                   made_for_kids: Callable[[Any, str, str], Optional[bool]], licences: List[dict], order_status: str) -> dict:
    """Upload the approved video as PRIVATE. Every refusal raises ``PublishRefused`` with the unmet precondition.
    ``licences`` is the licence list the CALLER derives from the work order's stage results (never read back from package.json)."""
    d = out / slug
    if order_status != "done":
        raise PublishRefused(f"the work order is {order_status}, not done: let it finish (or redo it) first")
    pkg_path, result_path = d / "package.json", d / "upload.json"
    if result_path.is_file():
        try:
            earlier = json.loads(result_path.read_text(encoding="utf-8"))
        except ValueError:
            earlier = {}
        if earlier.get("video_id"):
            raise PublishRefused("this video was already uploaded (see upload.json); uploading again needs the owner to delete the first one")
        raise PublishRefused("an upload of this video is running, or an earlier one stopped before YouTube answered (upload.json has no video id): "
                             "check YouTube, then delete upload.json to allow another try")
    if not pkg_path.is_file():
        raise PublishRefused("the packaging stage has not run: there is no package.json")
    package = json.loads(pkg_path.read_text(encoding="utf-8"))
    if package.get("video") != f"{slug}.mp4":
        raise PublishRefused("package.json names a different video file")
    cover_name = package.get("cover")
    if cover_name is not None and not (isinstance(cover_name, str) and cover_name.startswith("thumb/") and ".." not in cover_name and "\\" not in cover_name):
        raise PublishRefused("package.json names a cover outside the thumb folder")
    video = d / f"{slug}.mp4"
    if not video.is_file() or video.stat().st_size == 0:
        raise PublishRefused("the video file is missing")
    if package.get("video_sha256") != sha256_of(video):
        raise PublishRefused("the video changed after it was packaged: run the review and packaging stages again")
    card = _latest(_cards(approvals, "finished_video", work_order_id, channel_id))
    if card is None or card["state"] != "approved":
        raise PublishRefused("the finished_video card of this video is not approved (the latest card decides)")
    if not gates_ready(card.get("payload") or {}):
        raise PublishRefused("the approved card still has open gates")
    packaged_card = package.get("finished_video_card")
    if isinstance(packaged_card, int) and card["id"] < packaged_card:
        raise PublishRefused("the approved card is older than the one this package was made for")
    kids = made_for_kids(approvals, work_order_id, channel_id)
    if kids is None:
        raise PublishRefused("the made_for_kids question has not been answered by the owner")
    state = licence_state(approvals, work_order_id, channel_id, licences)
    if state != "clear":
        raise PublishRefused(f"the licence question is {state}: the owner must approve it first")

    from engine.youtube.client import UploadMeta  # noqa: PLC0415

    meta = UploadMeta(title=package["title"], description=package["description"], tags=list(package.get("tags") or []),
                      privacy="private", made_for_kids=bool(kids), synthetic=True, publish_at=None)
    try:
        with result_path.open("x", encoding="utf-8") as lock:  # exclusive create: a second request in the same moment is refused
            lock.write(json.dumps({"state": "uploading", "pid": os.getpid(), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}))
    except FileExistsError:
        raise PublishRefused("an upload of this video is already running or done (see upload.json)") from None
    try:
        client = client_factory(channel_id)
        sent = client.upload(video, meta)
    except BaseException:
        result_path.unlink(missing_ok=True)  # nothing went up: allow a retry
        raise
    video_id = sent.get("id") if isinstance(sent, dict) else None
    thumb = False
    cover = d / str(package["cover"]) if package.get("cover") else None
    if video_id and cover is not None and cover.is_file():
        try:
            client.set_thumbnail(video_id, cover)
            thumb = True
        except Exception as exc:  # noqa: BLE001 - the video is up; a failed cover is reported, not retried here
            thumb = False
            package["cover_error"] = type(exc).__name__
    record = {"video_id": video_id, "privacy": "private", "made_for_kids": bool(kids), "synthetic_disclosure": True, "thumbnail_set": thumb,
              "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    result_path.write_text(json.dumps(record, indent=2), encoding="utf-8")
    package["upload"] = "private"
    write_package(d, package)
    return record


def default_client_factory(channel_id: str) -> Any:
    from engine.youtube.auth import YouTubeAuth  # noqa: PLC0415
    from engine.youtube.client import YouTubeClient  # noqa: PLC0415

    return YouTubeClient(YouTubeAuth(), channel_id=channel_id)
