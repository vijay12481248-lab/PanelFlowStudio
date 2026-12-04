"""Multi-agent viral stage handlers: Trend Research -> Script & Critique Loop -> Media (Frontier/GPU) -> Gates + Viral Audit."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from ..bus import MessageBus
from ..schemas import BrainRequest
from ..shorts import director as shorts_director
from ..shorts import director_craft as craft
from ..shorts import review as shorts_review
from ..shorts import stages as shorts_stages
from ..shorts.reel_api import custom_spec_path, has_spec, out_dir, reel_module, register_spec
from ..workorders import StageContext, StageError
from .brain import ROUTER_FACTORY, ask_structured, brain_label
from .bridge_client import execute_bridge_image, execute_bridge_video, execute_bridge_vision
from .evaluator import evaluate_finished_video, evaluate_script_virality
from .full_video import full_concept, full_produce_media, full_review_and_package
from .media_cpu import animate_image_cpu, synth_cpu_bgm, synth_kokoro_line
from .models import TrendingConcept
from .researcher import research_trending_concept

log = logging.getLogger("panelflow.studio_team.viral.stages")

MAX_SCRIPT_REVISION_ROUNDS = 2

_STYLE_PROMPTS = {
    "stickman": (
        "funny hand-drawn cartoon doodle, simple stick-figure style characters with round heads, "
        "dot eyes and very expressive faces, thick black marker outlines, flat bright colors, "
        "clean uncluttered background, vertical 9:16 composition"
    ),
    "cinematic": (
        "cinematic 35mm widescreen film photograph, dramatic volumetric lighting, crisp focus, "
        "rich color grading, vertical 9:16 composition"
    ),
    "anime": (
        "modern high-budget 2D anime illustration, crisp cel-shaded linework, expressive character eyes, "
        "dramatic atmospheric lighting, vertical 9:16 composition"
    ),
    "comic": (
        "bold stylized graphic novel illustration, clean ink outlines, vibrant saturated colors, "
        "dramatic rim lighting, vertical 9:16 composition"
    ),
}

_CLIP_STYLES = {
    "stickman": "everything else stays exactly as drawn in the same flat hand-drawn doodle cartoon style, no new objects appear.",
    "cinematic": "everything else stays visually consistent in the same photorealistic cinematic style with steady lighting.",
    "anime": "everything else stays in the same crisp 2D anime cel-shaded style with smooth natural motion.",
    "comic": "everything else stays in the same bold graphic novel illustration style with consistent colors.",
}


def _bus() -> MessageBus:
    return MessageBus()


def _bus_send(bus: Optional[MessageBus], **kw: Any) -> None:
    if bus is None:
        return
    try:
        bus.send(**kw)
    except Exception as exc:  # noqa: BLE001
        log.warning("bus note failed (%s)", type(exc).__name__)


def _router_for(ctx: StageContext) -> Any:
    prefer_frontier = bool(ctx.params.get("prefer_frontier", True))
    preferred_web = str(ctx.params.get("preferred_web_provider") or "auto")
    return ROUTER_FACTORY(prefer_frontier=prefer_frontier, preferred_web_provider=preferred_web)


def _style_key(raw_style: str) -> str:
    low = (raw_style or "stickman").lower()
    if "anime" in low or "manga" in low:
        return "anime"
    if "comic" in low or "graphic" in low:
        return "comic"
    if "cinematic" in low or "real" in low or "film" in low:
        return "cinematic"
    return "stickman"


def trend_research(ctx: StageContext) -> dict:
    """Producer + Researcher Agent: run Antigravity 3-frontier consensus when active, else BrainRouter trend research."""
    brief = ctx.params.get("brief") or {}
    raw_prompt = str(brief.get("topic") or ctx.params.get("prompt") or "").strip()
    if not raw_prompt:
        raise StageError("viral brief is missing a topic/prompt")
    length_s = int(ctx.params.get("length_s", 25))
    visual_style = str(ctx.params.get("visual_style") or ctx.params.get("style") or "auto")
    fmt_mode = str(ctx.params.get("format_mode") or "reel")

    preferred_web = str(ctx.params.get("preferred_web_provider") or "auto").strip().lower()
    use_council = bool(ctx.params.get("use_frontier_researcher"))
    if not use_council and preferred_web == "auto" and bool(ctx.params.get("prefer_frontier", True)):
        try:
            from .bridge_client import get_bridge_status  # noqa: PLC0415

            st = get_bridge_status()
            provs = st.get("providers") or {}
            if st.get("extension_active") and all((provs.get(p) or {}).get("isOpen") for p in ("chatgpt", "meta_ai", "gemini")):
                use_council = True
        except Exception:  # noqa: BLE001
            use_council = False

    bus = _bus()
    if use_council:
        from .researcher import ResearchRunRequest, run_frontier_researcher  # noqa: PLC0415

        req = ResearchRunRequest(
            niche_hint=raw_prompt,
            channel_id=ctx.channel_id,
            project_id=ctx.channel_id or "viral_researcher",
            work_order_id=ctx.work_order_id,
            format_type="long_form" if fmt_mode == "full" else "shorts",
            target_duration_sec=max(15, min(600, length_s)),
            visual_style="stickman" if visual_style in ("", "auto") else visual_style,
        )
        handoff, concept = asyncio.run(run_frontier_researcher(req, bus=bus))
        out = concept.model_dump(mode="json")
        out["research_handoff"] = handoff.model_dump(mode="json")
        return out

    router = _router_for(ctx)
    concept = asyncio.run(
        research_trending_concept(
            raw_prompt,
            router=router,
            bus=bus,
            work_order_id=ctx.work_order_id,
            channel_id=ctx.channel_id,
            visual_style=visual_style,
            length_s=length_s,
        )
    )
    return concept.model_dump(mode="json")


async def _draft_and_refine_spec(
    *,
    concept: TrendingConcept,
    slug: str,
    length_s: int,
    brief_id: str,
    channel_id: str,
    router: Any,
    bus: MessageBus,
) -> tuple[dict, dict, str, Optional[str]]:
    """Director writes spec, Quality Reviewer critiques viral/fun factors, Director refines if needed."""
    topic_text = f"{concept.refined_topic} ({concept.chosen_angle})"
    extra = (
        f"Format: {concept.presentation_format}. "
        f"Fun factors: {'; '.join(concept.enjoyable_factors[:3])}."
    )
    plan = craft.build_plan(topic_text, extra, length_s, shorts_director.SCENES)
    style_k = _style_key(concept.visual_style)

    last_err: Optional[str] = None
    best_reel: Optional[dict] = None
    best_eval: Optional[dict] = None
    last_brain = ""
    last_fallback: Optional[str] = None
    critique_notes: list[str] = []

    for round_num in range(1, MAX_SCRIPT_REVISION_ROUNDS + 2):
        _bus_send(
            bus,
            kind="task",
            sender="producer",
            recipient="director",
            channel_id=channel_id,
            work_order_id=brief_id,
            stage_key="concept",
            subject=f"Draft viral script (round {round_num})",
            body={"topic": concept.refined_topic, "critique_notes": critique_notes[:5]},
        )

        prompt = shorts_director.build_prompt(topic_text, extra, length_s, plan)
        if style_k != "stickman":
            prompt = prompt.replace("stick-figure Short", f"{style_k} visual Short")
            prompt = prompt.replace("stick-figure characters", f"{style_k} characters")
        if last_err:
            prompt += f"\nPrevious spec validation error: {last_err}. Fix that completely."
        if critique_notes:
            prompt += (
                "\nQuality Reviewer viral/enjoyment critique you MUST improve:\n- "
                + "\n- ".join(critique_notes[:5])
            )

        req = BrainRequest(
            agent_id="director",
            prompt=prompt,
            output_schema=shorts_director.SPEC_SCHEMA,
            brief_id=brief_id,
            channel_id=channel_id,
            temperature=0.65 if round_num > 1 else 0.5,
            max_tokens=16384,
            timeout_seconds=300,
        )
        try:
            res = await router.complete(req)
        except Exception as exc:  # noqa: BLE001 - retry once or keep best_reel if already drafted
            last_err = str(exc)[:200]
            if best_reel is not None:
                break
            continue
        last_brain = brain_label(res)
        last_fallback = res.fallback_from

        try:
            candidate = shorts_director.spec_from_answer(res.data, slug, plan)
        except shorts_director.SpecRejected as exc:
            last_err = str(exc)
            _bus_send(
                bus,
                kind="alert",
                sender="director",
                recipient="producer",
                channel_id=channel_id,
                work_order_id=brief_id,
                stage_key="concept",
                subject=f"Draft rejected by spec check (round {round_num})",
                body={"error": last_err},
            )
            continue

        last_err = None
        if style_k in _STYLE_PROMPTS:
            candidate["style"] = _STYLE_PROMPTS[style_k]
            candidate["clip_style"] = _CLIP_STYLES[style_k]

        ev = await evaluate_script_virality(
            candidate,
            concept,
            plan,
            router=router,
            bus=bus,
            work_order_id=brief_id,
            channel_id=channel_id,
            round_num=round_num,
        )
        ev_dict = ev.model_dump(mode="json")

        if best_eval is None or ev.overall_score >= best_eval["overall_score"]:
            best_reel = candidate
            best_eval = ev_dict

        if ev.verdict == "approved" or round_num > MAX_SCRIPT_REVISION_ROUNDS:
            break

        critique_notes = list(ev.revision_directives or ev.weaknesses or ["Strengthen hook and enjoyable payoff"])

    if best_reel is None:
        raise StageError(f"Director could not produce a valid viral spec: {last_err or 'invalid output'}")

    best_reel["trending_concept"] = concept.model_dump(mode="json")
    best_reel["viral_pre_evaluation"] = best_eval
    return best_reel, best_eval or {}, last_brain, last_fallback


def concept(ctx: StageContext) -> dict:
    """Director + Quality Reviewer: collaborative script writing & viral/enjoyable critique loop."""
    slug = ctx.params.get("spec_slug")
    if not isinstance(slug, str) or not slug:
        raise StageError("viral work order is missing spec_slug")

    raw_concept = ctx.upstream.get("trend_research")
    if not isinstance(raw_concept, dict):
        raise StageError("trend_research stage output is missing")
    tc = TrendingConcept.model_validate(raw_concept)

    if has_spec(slug):
        reel = shorts_stages.reel_of(ctx)
        return {
            "slug": reel["slug"],
            "scenes": len(reel["scenes"]),
            "hook": reel["hook"],
            "spec_written_by_director": False,
        }

    router = _router_for(ctx)
    bus = _bus()
    length_s = int(ctx.params.get("length_s", 25))
    reel, ev_dict, brain_used, fallback_from = asyncio.run(
        _draft_and_refine_spec(
            concept=tc,
            slug=slug,
            length_s=length_s,
            brief_id=ctx.work_order_id,
            channel_id=ctx.channel_id,
            router=router,
            bus=bus,
        )
    )

    path = custom_spec_path(slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(reel, indent=2, ensure_ascii=False), encoding="utf-8")
    register_spec(reel)

    verdict_word = "approved" if ev_dict.get("verdict") == "approved" else "best draft ready"
    _bus_send(
        bus,
        kind="handoff",
        sender="director",
        recipient="image_artist",
        channel_id=ctx.channel_id,
        work_order_id=ctx.work_order_id,
        stage_key="pictures",
        subject=f"Script & visual brief {verdict_word} ({ev_dict.get('overall_score', '?')}/10)",
        body={"slug": slug, "hook": reel["hook"], "style": tc.visual_style, "brain_used": brain_used},
    )
    _bus_send(
        bus,
        kind="handoff",
        sender="director",
        recipient="voice_audio",
        channel_id=ctx.channel_id,
        work_order_id=ctx.work_order_id,
        stage_key="narration",
        subject="Voice & music cues ready",
        body={"slug": slug, "voice": reel["voice"], "bpm": reel["bpm"]},
    )

    return {
        "slug": reel["slug"],
        "scenes": len(reel["scenes"]),
        "hook": reel["hook"],
        "spec_written_by_director": True,
        "brain_used": brain_used,
        "fallback_from": fallback_from,
        "viral_pre_score": ev_dict.get("overall_score"),
        "is_fun_and_watchable": ev_dict.get("is_fun_and_watchable"),
    }


def narration(ctx: StageContext) -> dict:
    """Voice & Audio: CPU Kokoro when avoid_local_gpu=True (0 VRAM), else Qwen3-TTS."""
    if not ctx.params.get("avoid_local_gpu"):
        return shorts_stages.narration(ctx)
    reel = shorts_stages.reel_of(ctx)
    d = out_dir() / reel["slug"]
    voice = "am_adam" if "male" in str(reel.get("voice", "")) and "female" not in str(reel.get("voice", "")) else "af_heart"
    made = []
    for i, sc in enumerate(reel["scenes"], 1):
        wav = d / "audio" / f"s{i}.wav"
        if wav.is_file() and wav.stat().st_size > 0:
            continue
        line = str(sc.get("line") or "").strip()
        if line:
            synth_kokoro_line(line, wav, voice=voice)
            made.append(wav.name)
    _bus_send(
        _bus(),
        kind="handoff",
        sender="voice_audio",
        recipient="editor",
        channel_id=ctx.channel_id,
        work_order_id=ctx.work_order_id,
        stage_key="assembly",
        subject=f"CPU Kokoro narration ready ({len(made)} lines)",
        body={"engine": "kokoro_cpu", "voice": voice, "made": len(made)},
    )
    return {"files": [f"s{i}.wav" for i in range(1, len(reel["scenes"]) + 1)], "lines_made": len(made), "engine": "kokoro_cpu"}


def music(ctx: StageContext) -> dict:
    """Voice & Audio: CPU musical bed when avoid_local_gpu=True (0 VRAM), else ACE-Step."""
    if not ctx.params.get("avoid_local_gpu"):
        return shorts_stages.music(ctx)
    reel = shorts_stages.reel_of(ctx)
    mdir = out_dir() / reel["slug"] / "audio" / "music"
    existing = list(mdir.glob("music_*.wav"))
    if not existing:
        target = mdir / "music_cpu.wav"
        mood = "warm" if str(reel.get("music", "")).startswith("soft") else "comedy"
        synth_cpu_bgm(float(reel.get("music_sec", 35.0)), target, mood=mood, bpm=int(reel.get("bpm", 112)))
        existing = [target]
    return {"files": [p.name for p in existing], "made": 1, "engine": "cpu_synth"}


def pictures(ctx: StageContext) -> dict:
    """Image Artist: generate 9:16 panels locally via Z-Image Turbo by default (opt in to Frontier web portals via use_frontier_images or portal name)."""
    reel = shorts_stages.reel_of(ctx)
    out = out_dir()
    bus = _bus()
    frontier_used = 0
    vision_notes = []
    use_frontier_images = bool(ctx.params.get("use_frontier_images", False))
    avoid_gpu = bool(ctx.params.get("avoid_local_gpu"))
    img_provider = str(ctx.params.get("image_workflow") or "zimage_turbo").strip()
    if img_provider == "meta_ai":
        img_provider = "zimage_turbo"
    _WEB_IMAGE_PORTALS = {"gemini", "chatgpt", "qwen", "grok", "google_flow"}
    want_frontier_images = (use_frontier_images and img_provider not in ("zimage_turbo", "hidream_i1_fast", "minimax_h3_image_edit", "local", "comfyui")) or (img_provider in _WEB_IMAGE_PORTALS)

    if want_frontier_images:
        mod = reel_module()
        for i, scene in enumerate(reel["scenes"], 1):
            target = out / reel["slug"] / "panels" / f"s{i}.png"
            if target.is_file() and target.stat().st_size > 0 and not ctx.settings:
                continue
            prompt = mod.still_prompt(reel, scene)
            got = asyncio.run(
                execute_bridge_image(
                    prompt,
                    aspect_ratio="9:16",
                    style_preset="custom",
                    provider=img_provider if img_provider in _WEB_IMAGE_PORTALS else "gemini",
                )
            )
            if got is not None:
                raw_bytes, prov = got
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw_bytes)
                frontier_used += 1
                if i in (1, len(reel["scenes"])):
                    vr = asyncio.run(
                        execute_bridge_vision(
                            raw_bytes,
                            "Inspect this 9:16 video panel for clarity, visual quality, and stray text. Reply PASS or DEFECTS.",
                            timeout_s=35.0,
                        )
                    )
                    if vr:
                        vision_notes.append({"scene": i, **vr})

    missing = [
        i for i in range(1, len(reel["scenes"]) + 1)
        if not (out / reel["slug"] / "panels" / f"s{i}.png").is_file()
    ]
    if missing:
        if avoid_gpu and want_frontier_images:
            log.info("Frontier missed %d scene(s); falling back to local GPU ComfyUI only for missing panels", len(missing))
        if not ctx.settings and img_provider in ("zimage_turbo", "hidream_i1_fast"):
            ctx.settings = {"img_wf": img_provider}
        result = shorts_stages.pictures(ctx)
    else:
        result = {
            "files": [f"s{i}.png" for i in range(1, len(reel["scenes"]) + 1)],
            "made": frontier_used,
            "workflow": "web_bridge_frontier",
        }

    result["frontier_images"] = frontier_used
    if vision_notes:
        result["vision_reviews"] = vision_notes
    _bus_send(
        bus,
        kind="handoff",
        sender="image_artist",
        recipient="animator",
        channel_id=ctx.channel_id,
        work_order_id=ctx.work_order_id,
        stage_key="animation",
        subject=f"Pictures ready ({len(result.get('files', []))} frames, frontier={frontier_used})",
        body=result,
    )
    return result


def animation(ctx: StageContext) -> dict:
    """Animator: try Frontier Google Flow first; when avoid_local_gpu=True use CPU FFmpeg zoompan, else FastH3 GPU."""
    reel = shorts_stages.reel_of(ctx)
    out = out_dir()
    d = out / reel["slug"]
    bus = _bus()
    frontier_clips = 0
    cpu_clips = 0
    use_frontier = bool(ctx.params.get("use_frontier_media", True) or ctx.params.get("avoid_local_gpu"))
    avoid_gpu = bool(ctx.params.get("avoid_local_gpu"))
    vid_provider = str(ctx.params.get("video_workflow") or "google_flow")

    if use_frontier or avoid_gpu:
        for i, scene in enumerate(reel["scenes"], 1):
            clip = d / "clips" / f"s{i}.mp4"
            panel = d / "panels" / f"s{i}.png"
            if clip.is_file() and clip.stat().st_size > 0 and not ctx.settings:
                continue
            if not panel.is_file():
                raise StageError(f"panel s{i}.png missing before animation")
            got = None
            if use_frontier:
                got = asyncio.run(
                    execute_bridge_video(
                        scene.get("act", ""),
                        first_frame_bytes=panel.read_bytes(),
                        aspect_ratio="9:16",
                        provider=vid_provider,
                    )
                )
            if got is not None:
                clip.parent.mkdir(parents=True, exist_ok=True)
                clip.write_bytes(got[0])
                frontier_clips += 1
            elif avoid_gpu:
                wav = d / "audio" / f"s{i}.wav"
                dur = 4.6
                if wav.is_file():
                    try:
                        import soundfile as sf  # noqa: PLC0415

                        info = sf.info(str(wav))
                        dur = max(3.6, float(info.duration) + 0.5)
                    except Exception:  # noqa: BLE001
                        pass
                animate_image_cpu(panel, dur, clip, width=1080, height=1920, motion_index=i - 1)
                cpu_clips += 1

    missing = [i for i in range(1, len(reel["scenes"]) + 1) if not (d / "clips" / f"s{i}.mp4").is_file()]
    if missing:
        result = shorts_stages.animation(ctx)
    else:
        result = {
            "files": [f"s{i}.mp4" for i in range(1, len(reel["scenes"]) + 1)],
            "made": frontier_clips + cpu_clips,
            "mode": "google_flow" if frontier_clips and not cpu_clips else "cpu_ken_burns",
        }
    result["frontier_clips"] = frontier_clips
    result["cpu_clips"] = cpu_clips
    _bus_send(
        bus,
        kind="handoff",
        sender="animator",
        recipient="editor",
        channel_id=ctx.channel_id,
        work_order_id=ctx.work_order_id,
        stage_key="assembly",
        subject=f"Clips ready ({len(result.get('files', []))} clips, frontier={frontier_clips}, cpu={cpu_clips})",
        body=result,
    )
    return result


def review(ctx: StageContext) -> dict:
    """Quality Reviewer: run all 4 Plan E gates PLUS final watchability & fun evaluation."""
    gate_res = shorts_review.review(ctx)
    reel = shorts_stages.reel_of(ctx)
    d = out_dir() / reel["slug"]
    router = _router_for(ctx)
    bus = _bus()

    try:
        ev = asyncio.run(
            evaluate_finished_video(
                reel,
                gate_res,
                router=router,
                bus=bus,
                work_order_id=ctx.work_order_id,
                channel_id=ctx.channel_id,
            )
        )
        ev_dict = ev.model_dump(mode="json")
        (d / "viral_evaluation.json").write_text(json.dumps(ev_dict, indent=2), encoding="utf-8")
        gate_res["viral_evaluation"] = {
            "overall_score": ev.overall_score,
            "hook_score": ev.hook_score,
            "enjoyable_score": ev.enjoyable_score,
            "watchability_score": ev.watchability_score,
            "is_fun_and_watchable": ev.is_fun_and_watchable,
            "verdict": ev.verdict,
            "evaluator_brain": ev.evaluator_brain,
            "fallback_from": ev.fallback_from,
        }
    except Exception as exc:  # noqa: BLE001 - technical gates still stand even if optional LLM audit fails
        log.warning("Post-production viral evaluation skipped (%s)", type(exc).__name__)
        gate_res["viral_evaluation"] = {"error": type(exc).__name__}

    return gate_res


def packaging(ctx: StageContext) -> dict:
    """Compliance & Publisher: build YouTube package enriched with viral evaluation & notify Producer."""
    pkg_res = shorts_review.packaging(ctx)
    reel = shorts_stages.reel_of(ctx)
    d = out_dir() / reel["slug"]
    pkg_path = d / "package.json"
    if pkg_path.is_file():
        try:
            data = json.loads(pkg_path.read_text(encoding="utf-8"))
            if "trending_concept" in reel:
                data["trending_concept"] = reel["trending_concept"]
            eval_path = d / "viral_evaluation.json"
            if eval_path.is_file():
                data["viral_evaluation"] = json.loads(eval_path.read_text(encoding="utf-8"))
            pkg_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            log.warning("Could not enrich package.json (%s)", type(exc).__name__)

    _bus_send(
        _bus(),
        kind="result",
        sender="compliance_publisher",
        recipient="producer",
        channel_id=ctx.channel_id,
        work_order_id=ctx.work_order_id,
        stage_key="packaging",
        subject=f"Package ready for owner review ({reel['slug']})",
        body=pkg_res,
    )
    return pkg_res


def handlers() -> Dict[str, Callable]:
    return {
        "viral.trend_research": trend_research,
        "viral.concept": concept,
        "viral.narration": narration,
        "viral.music": music,
        "viral.pictures": pictures,
        "viral.animation": animation,
        "viral.review": review,
        "viral.packaging": packaging,
        "viral.full_concept": full_concept,
        "viral.full_media": full_produce_media,
        "viral.full_review": full_review_and_package,
    }
