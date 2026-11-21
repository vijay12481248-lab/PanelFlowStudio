"""Real stage handlers for the `short_stickman` template. Each handler belongs to the role named in the template, calls one
per-reel function of tools/reels/make_reel.py and returns small JSON (file names, counts), never paths or text of the models.
Handlers are synchronous: the work order runs them in a worker thread."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict
import re
import subprocess

from ..workorders import StageContext, StageError
from .reel_api import load_reel, out_dir, reel_module
from .settings import filter_settings


def reel_of(ctx: StageContext) -> dict:
    slug = ctx.params.get("spec_slug")
    if not isinstance(slug, str) or not slug:
        raise StageError("the work order has no spec_slug: plan it with parameterise_real")
    try:
        return load_reel(slug)
    except Exception as exc:  # noqa: BLE001 - ReelStageError text is ours
        raise StageError(str(exc)) from None


def _program(cmd) -> str:
    """The script or program name of a failed command line (the second word when the first is just python), never a folder."""
    parts = [str(c) for c in cmd] if isinstance(cmd, (list, tuple)) else str(cmd).split()
    pick = parts[1] if len(parts) > 1 and Path(parts[0]).stem.lower().startswith("python") else (parts[0] if parts else "?")
    return Path(pick).name


def _run(fn: Callable, *args, **kwargs) -> dict:
    """Map the script's stage error to a deliberate StageError (its text is shown to the owner); a missing model is an engine problem."""
    mod = reel_module()
    try:
        return fn(*args, **kwargs)
    except subprocess.CalledProcessError as exc:
        # A helper program (TTS, ffmpeg, ...) failed. Its own output went to the engine log; the card only says which one and its exit code.
        raise StageError(f"a helper program ({_program(exc.cmd)}) exited with code {exc.returncode}; see the engine log") from None
    except mod.ReelStageError as exc:
        text = re.sub(r"[A-Za-z]:[/\\][^\s'\"\]]+", lambda m: re.split(r"[/\\]", m.group(0))[-1], str(exc))  # file names only, no folders
        raise StageError(text, "engine_defect" if ("not found" in text or "preflight" in text) else "generic") from None


def concept(ctx: StageContext) -> dict:
    from .director import ensure_spec  # noqa: PLC0415 - only a brief without a ready spec needs the Director

    wrote = ensure_spec(ctx)
    reel = reel_of(ctx)
    problems = reel_module().check_spec(reel)
    if problems:
        raise StageError("reel spec problems: " + "; ".join(problems[:5]))
    return {"slug": reel["slug"], "scenes": len(reel["scenes"]), "hook": reel["hook"], "spec_written_by_director": wrote}


def narration(ctx: StageContext) -> dict:
    return _run(reel_module().do_narration, reel_of(ctx), out_dir())


def pictures(ctx: StageContext) -> dict:
    s = filter_settings("pictures", ctx.settings)
    # auto_repair is never requested: an inpainted patch is not publishable without the owner's look (Plan A).
    # changed settings redraw EVERY picture: one reel never mixes two drawing models
    return _run(reel_module().do_pictures, reel_of(ctx), out_dir(), img_wf=s.get("img_wf"), seed_bump=s.get("seed_bump", 0), redraw=bool(s))


def music(ctx: StageContext) -> dict:
    s = filter_settings("music", ctx.settings)
    return _run(reel_module().do_music, reel_of(ctx), out_dir(), seed_bump=s.get("seed_bump", 0))


def animation(ctx: StageContext) -> dict:
    s = filter_settings("animation", ctx.settings)
    return _run(reel_module().do_animation, reel_of(ctx), out_dir(), mode=s.get("clip_mode"), seed_bump=s.get("seed_bump", 0), redraw=bool(s))


def assembly(ctx: StageContext) -> dict:
    """Editor: joined video + mix, captions burned in with loudness normalisation, then the cover if the reel has a plan for one."""
    s = filter_settings("assembly", ctx.settings)
    mod, reel, out = reel_module(), reel_of(ctx), out_dir()
    force = bool(s.get("force"))
    a = _run(mod.do_assembly, reel, out, force=force)
    c = _run(mod.do_captions, reel, out, force=force)
    t = _run(mod.do_thumbnail, reel, out)
    return {"video": f"{reel['slug']}.mp4", "seconds": c.get("seconds"), "has_music": a.get("has_music"),
            "skipped": a.get("skipped") or c.get("skipped"), "thumbnail": t.get("files") or t.get("skipped")}


def handlers() -> Dict[str, Callable]:
    from . import review  # noqa: PLC0415 - review needs the gates package
    return {
        "shorts.concept": concept, "shorts.narration": narration, "shorts.pictures": pictures, "shorts.music": music,
        "shorts.animation": animation, "shorts.assembly": assembly,
        "shorts.review": review.review, "shorts.packaging": review.packaging,
    }
