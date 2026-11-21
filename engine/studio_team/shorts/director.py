"""Director: turns the manager's brief text into a reel spec (the data that tools/reels/make_reel.py produces a Short from).

The model only fills a fixed schema (hook, mood, character sheet, five scenes); every other field of the spec is set here, and the
result must pass the pipeline's own ``check_spec`` plus length limits. A spec that fails is refused, never half-saved."""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Callable, Optional

from ..schemas import BrainRequest
from ..workorders import StageContext, StageError
from .reel_api import custom_spec_path, has_spec, reel_module, register_spec

SCENES = 5
MAX_LINE = 170
VOICES = {"male": "marcus_male", "female": "aria_female"}
MOODS = ("comedy", "warm")
_EXAMPLE = {
    "img": "the guy stares in horror at a smartphone with a tiny glowing red empty battery icon, his eyes huge, sweat drops flying, living room",
    "act": "his eyes widen, he gasps and starts trembling in panic, sweat drops fly off his head",
    "line": "POV: your phone just hit one percent.",
}
SPEC_SCHEMA = {
    "type": "object",
    "required": ["title", "hook", "mood", "narrator", "palette", "chars", "tags", "scenes"],
    "properties": {
        "title": {"type": "string"}, "hook": {"type": "string"},
        "mood": {"type": "string", "enum": list(MOODS)}, "narrator": {"type": "string", "enum": list(VOICES)},
        "palette": {"type": "string"}, "chars": {"type": "string"}, "tags": {"type": "string"},
        "scenes": {"type": "array", "minItems": SCENES, "maxItems": SCENES, "items": {
            "type": "object", "required": ["img", "act", "line"],
            "properties": {"img": {"type": "string"}, "act": {"type": "string"}, "line": {"type": "string"}}}},
    },
}


def _default_router() -> Any:
    from engine.api.routers.team import get_services  # noqa: PLC0415

    return get_services().router


# Tests replace this to avoid building the real brain layer.
ROUTER_FACTORY: Callable[[], Any] = _default_router


class SpecRejected(ValueError):
    pass


def slug_for(work_order_id: str, topic: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "_", topic.lower()).strip("_")[:24].strip("_") or "short"
    return f"b{work_order_id[:6]}_{words}"


def build_prompt(topic: str, brief: str, length_s: int) -> str:
    return (
        "Write a funny or touching 9:16 stick-figure Short of about "
        f"{length_s} seconds as JSON. Topic: {topic}. " + (f"Extra brief from the owner: {brief} " if brief else "")
        + f"Exactly {SCENES} scenes. Formula: relatable situation, escalation, twist or emotional payoff, comment bait in the last line. "
        "Each scene: img = ONE picture described in one sentence: who is where and what the body does, with objects that matter to the joke "
        "drawn big and clear. Say 'the guy' or 'the girl', never repeat the looks of the character sheet (the picture tool adds it itself), "
        "and never write the word camera or any film terms (close-up, low angle, zoom): the picture tool would draw a real camera. "
        "No writing, no letters and no speech bubbles in any picture. Draw only ONE person unless the joke needs two. act = the one thing that moves; "
        f"line = what the narrator says, one short sentence of at most {MAX_LINE} characters. hook = 2-6 capital-letter words for the first "
        "second. chars = a short look sheet of the stick-figure characters (clothes, hair). palette = the background colour mood. "
        "tags = 5-7 hashtags starting with #shorts. mood = comedy or warm. narrator = male or female. "
        f"Example scene: {json.dumps(_EXAMPLE)}"
    )


_FILM_TERMS = re.compile(r"(?:^|[,;.])\s*(?:camera(?![A-Za-z])|close[- ]?up|low[- ]angle|high[- ]angle|zoom(?:ed)? in|eye[- ]level|wide shot)[^.,;]*", re.IGNORECASE)
_LEADING_FILM = re.compile(r"^\s*(?:close[- ]?up|wide shot|(?:low|high)[- ]angle(?: shot)?|eye[- ]level(?: shot)?)(?:\s+(?:of|on))?\s*[:,-]?\s*", re.IGNORECASE)
_ASS_CHARS = re.compile(r"[{}\\]")  # override-tag characters of the subtitle format: never let model text style the captions


def plain(text: Any, limit: int) -> str:
    return _ASS_CHARS.sub("", " ".join(str(text).split()))[:limit]


def clean_img(text: str) -> str:
    """Film directions in a picture description make the picture model draw a literal camera: drop those clauses."""
    out = _LEADING_FILM.sub("", text)  # "Close-up of a guy ..." keeps its subject: only the film term goes
    out = _FILM_TERMS.sub("", out).strip(" ,;")
    out = out + "." if out and text.rstrip().endswith(".") and not out.endswith(".") else out
    return out if len(out) >= 12 else text


def spec_from_answer(data: Optional[dict], slug: str) -> dict:
    """Model answer -> reel dict. Raises SpecRejected with a plain reason; the model never sets slug, voice file, music prompt or bpm."""
    if not isinstance(data, dict):
        raise SpecRejected("the Director did not return a JSON object")
    mod = reel_module()
    import specs  # noqa: PLC0415 - tools/reels is on sys.path after reel_module()

    scenes = data.get("scenes")
    if not isinstance(scenes, list) or len(scenes) != SCENES:
        raise SpecRejected(f"the spec needs exactly {SCENES} scenes")
    clean_scenes = []
    for sc in scenes:
        if not isinstance(sc, dict):
            raise SpecRejected("a scene is not an object")
        item = {k: plain(sc.get(k, ""), 600) for k in ("img", "act", "line")}
        item["img"] = clean_img(item["img"])
        if len(item["line"]) > MAX_LINE:
            raise SpecRejected(f"a narration line is longer than {MAX_LINE} characters")
        clean_scenes.append(item)
    mood = data.get("mood") if data.get("mood") in MOODS else "comedy"
    tags = " ".join(t if t.startswith("#") else "#" + t for t in plain(data.get("tags", ""), 300).split())
    if "#shorts" not in tags.lower():
        tags = "#shorts " + tags
    reel = {
        "slug": slug, "title": plain(data.get("title", ""), 70),
        "hook": plain(data.get("hook", ""), 40).upper(),
        "voice": VOICES.get(data.get("narrator"), VOICES["male"]),
        "music": specs.COMEDY if mood == "comedy" else specs.WARM, "bpm": 112 if mood == "comedy" else 90,
        "palette": plain(data.get("palette", ""), 80), "chars": plain(data.get("chars", ""), 240),
        "tags": tags.strip()[:200], "scenes": clean_scenes,
    }
    problems = mod.check_spec(reel)
    if problems:
        raise SpecRejected("spec problems: " + "; ".join(problems[:4]))
    return reel


async def write_spec(*, topic: str, brief: str, length_s: int, slug: str, brief_id: str, channel_id: str, router: Any = None) -> dict:
    """Ask the Director's brain for a spec, validate, save, register. One retry: a bad spec gets a second try."""
    router = router or ROUTER_FACTORY()
    last: Optional[Exception] = None
    reel: Optional[dict] = None
    for attempt in range(2):
        req = BrainRequest(agent_id="director", prompt=build_prompt(topic, brief, length_s), output_schema=SPEC_SCHEMA, brief_id=brief_id,
                           channel_id=channel_id, temperature=0.7 if attempt else 0.5, max_tokens=8000, timeout_seconds=300)
        result = await router.complete(req)
        try:
            reel = spec_from_answer(result.data, slug)
            break
        except SpecRejected as exc:
            last = exc
    if reel is None:
        raise StageError(f"the Director could not write a usable spec: {last}")
    path = custom_spec_path(slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(reel, indent=2, ensure_ascii=False), encoding="utf-8")
    register_spec(reel)
    return reel


def ensure_spec(ctx: StageContext) -> bool:
    """Called by the concept stage (sync, in a worker thread). True when it wrote a new spec, False when one already existed."""
    slug = ctx.params.get("spec_slug")
    brief = ctx.params.get("brief")
    if not isinstance(slug, str) or has_spec(slug) or not isinstance(brief, dict):
        return False
    asyncio.run(write_spec(topic=str(brief.get("topic", "")), brief=str(brief.get("text", "")), length_s=int(ctx.params.get("length_s", 25)),
                           slug=slug, brief_id=ctx.work_order_id, channel_id=ctx.channel_id))
    return True
