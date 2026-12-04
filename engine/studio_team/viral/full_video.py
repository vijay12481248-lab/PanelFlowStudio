"""Full-Length 16:9 Viral YouTube Video Pipeline (Frontier Browser Bridge + CPU / minimal GPU fallback)."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import numpy as np
import soundfile as sf

from ..approvals import ApprovalStore
from ..bus import MessageBus
from ..gates.aggregate import VideoSpec, run_gates, submit_for_approval
from ..gates.sync import Scene as GateScene
from ..gates.watch import RenderProfile
from ..schemas import BrainRequest
from ..shorts import director as shorts_director
from ..shorts import publisher as shorts_publisher
from ..shorts import review as shorts_review
from ..workorders import StageContext, StageError
from .brain import ROUTER_FACTORY, ask_structured, brain_label
from .bridge_client import execute_bridge_image, execute_bridge_video, execute_bridge_vision
from .evaluator import evaluate_finished_video
from .media_cpu import SR, animate_image_cpu, synth_cpu_bgm, synth_kokoro_line
from .models import TrendingConcept, ViralEvaluation

log = logging.getLogger("panelflow.studio_team.viral.full_video")

FULL_SCENES = 8
FULL_W, FULL_H = 1920, 1080

FULL_SPEC_SCHEMA = {
    "type": "object",
    "required": ["title", "hook", "mood", "narrator", "palette", "chars", "tags", "scenes"],
    "properties": {
        "title": {"type": "string"},
        "hook": {"type": "string"},
        "mood": {"type": "string", "enum": ["comedy", "warm"]},
        "narrator": {"type": "string", "enum": ["male", "female"]},
        "palette": {"type": "string"},
        "chars": {"type": "string"},
        "tags": {"type": "string"},
        "scenes": {
            "type": "array",
            "minItems": 6,
            "maxItems": 12,
            "items": {
                "type": "object",
                "required": ["chapter", "img", "act", "line"],
                "properties": {
                    "chapter": {"type": "string"},
                    "img": {"type": "string"},
                    "act": {"type": "string"},
                    "line": {"type": "string"},
                },
            },
        },
    },
}

FULL_EVAL_SCHEMA = {
    "type": "object",
    "required": [
        "hook_score",
        "enjoyable_score",
        "pacing_score",
        "watchability_score",
        "clarity_score",
        "is_fun_and_watchable",
        "strengths",
        "weaknesses",
        "revision_directives",
        "verdict",
    ],
    "properties": {
        "hook_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "enjoyable_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "pacing_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "watchability_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "clarity_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "is_fun_and_watchable": {"type": "boolean"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "weaknesses": {"type": "array", "items": {"type": "string"}},
        "revision_directives": {"type": "array", "items": {"type": "string"}},
        "verdict": {"type": "string", "enum": ["approved", "revise"]},
    },
}


def full_out_dir() -> Path:
    from ..shorts.reel_api import out_dir  # noqa: PLC0415

    return out_dir().parent / "viral_full"


def full_spec_path(slug: str) -> Path:
    from engine.config.settings import settings  # noqa: PLC0415

    return Path(settings.app_data_dir) / "viral_full_specs" / f"{slug}.json"


def _bus_send(bus: Optional[MessageBus], **kw: Any) -> None:
    if bus is None:
        return
    try:
        bus.send(**kw)
    except Exception as exc:  # noqa: BLE001
        log.warning("bus note failed (%s)", type(exc).__name__)


def _ass_time(t: float) -> str:
    cs = round(t * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _chunks(line: str, n: int = 6) -> List[str]:
    words = line.split()
    out, i = [], 0
    while i < len(words):
        take = n if len(words) - i != n + 1 else n + 1
        out.append(" ".join(words[i : i + take]))
        i += take
    return out


def _build_full_ass(spec: dict, starts: List[float], voice_dur: List[float]) -> str:
    head = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
        "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV,Encoding\n"
        "Style: Cap,Arial,54,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,1,0,0,0,100,100,0.5,0,1,4,1,2,140,140,64,1\n"
        "Style: Hook,Arial,74,&H0000E5FF,&H0000E5FF,&H00000000,&H90000000,1,0,0,0,100,100,1,0,1,5,2,8,120,120,70,1\n\n"
        "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"
    )
    ev = [f"Dialogue: 1,{_ass_time(0.0)},{_ass_time(3.2)},Hook,,0,0,0,,{spec['hook'].upper()}"]
    for s, t0, a in zip(spec["scenes"], starts, voice_dur):
        line = str(s.get("line", "")).strip()
        parts = _chunks(line, n=7)
        if not parts:
            continue
        weights = [max(1, len(p)) for p in parts]
        span, t = max(a, 1.0), t0 + 0.15
        for p, w in zip(parts, weights):
            d = span * w / sum(weights)
            ev.append(f"Dialogue: 0,{_ass_time(t)},{_ass_time(t + d)},Cap,,0,0,0,,{p}")
            t += d
    return head + "\n".join(ev) + "\n"


def _read_mono(p: Path) -> np.ndarray:
    d, sr = sf.read(str(p), dtype="float32")
    if d.ndim > 1:
        d = d.mean(axis=1)
    if sr != SR:
        d = np.interp(np.linspace(0, d.size - 1, round(d.size * SR / sr)), np.arange(d.size), d).astype(np.float32)
    return d


def _probe_duration(p: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return float(out.strip())


def _clean_full_spec(raw: dict, slug: str, concept: TrendingConcept) -> dict:
    if not isinstance(raw, dict):
        raise StageError("Director did not return a JSON object for full-length video")
    scenes_in = raw.get("scenes")
    if not isinstance(scenes_in, list) or len(scenes_in) < 5:
        raise StageError("Full-length spec needs at least 5 scenes")

    clean_scenes = []
    for idx, sc in enumerate(scenes_in[:12], 1):
        if not isinstance(sc, dict):
            continue
        img = shorts_director.clean_img(shorts_director.plain(sc.get("img", ""), 600))
        act = shorts_director.plain(sc.get("act", ""), 300) or "gentle motion across the scene"
        line = shorts_director.plain(sc.get("line", ""), 420)
        chapter = shorts_director.plain(sc.get("chapter", f"Part {idx}"), 60)
        if not img or not line:
            raise StageError(f"Full-length scene {idx} is missing img or line")
        clean_scenes.append({"chapter": chapter, "img": img, "act": act, "line": line})

    mood = raw.get("mood") if raw.get("mood") in ("comedy", "warm") else "warm"
    narrator = raw.get("narrator") if raw.get("narrator") in ("male", "female") else "male"
    tags = " ".join(t if t.startswith("#") else "#" + t for t in shorts_director.plain(raw.get("tags", ""), 300).split())
    return {
        "slug": slug,
        "title": shorts_director.plain(raw.get("title") or concept.refined_topic, 90),
        "hook": shorts_director.plain(raw.get("hook") or concept.chosen_hook, 50).upper(),
        "mood": mood,
        "voice": "am_adam" if narrator == "male" else "af_heart",
        "music": "warm" if mood == "warm" else "comedy",
        "bpm": 96 if mood == "warm" else 114,
        "palette": shorts_director.plain(raw.get("palette", ""), 100) or "rich cinematic lighting, crisp contrast",
        "chars": shorts_director.plain(raw.get("chars", ""), 260) or "clean expressive presenter in modern casual attire",
        "tags": tags.strip()[:220] or "#youtube #trending #story",
        "style": f"{concept.visual_style} widescreen 16:9 illustration, rich atmospheric lighting, clean uncluttered composition",
        "scenes": clean_scenes,
        "trending_concept": concept.model_dump(mode="json"),
    }


async def _evaluate_full_script(
    spec: dict,
    concept: TrendingConcept,
    *,
    router: Any,
    bus: MessageBus,
    work_order_id: str,
    channel_id: str,
    round_num: int,
) -> ViralEvaluation:
    scenes_txt = "\n".join(
        f"Scene {i} [{s['chapter']}]: IMG={s['img']} | LINE={s['line']}"
        for i, s in enumerate(spec["scenes"], 1)
    )
    prompt = (
        f"EVALUATE THIS FULL-LENGTH 16:9 YOUTUBE VIDEO SCRIPT (Round {round_num}):\n"
        f"Topic: {concept.refined_topic}\nAngle: {concept.chosen_angle}\n"
        f"Title: {spec['title']}\nHook: {spec['hook']}\n"
        f"Scenes:\n{scenes_txt}\n\n"
        "Score 1-10 on hook_score, enjoyable_score, pacing_score, watchability_score, clarity_score.\n"
        "Check: Is the opening 5s hook gripping? Does each chapter escalate curiosity? Is it genuinely fun/engaging "
        "to watch from start to finish? Does the finale pay off and invite discussion?"
    )
    data, res = await ask_structured(
        router,
        agent_id="quality_reviewer",
        prompt=prompt,
        system="You are a senior YouTube retention editor & audience critic. Be constructive, specific, and honest.",
        output_schema=FULL_EVAL_SCHEMA,
        brief_id=work_order_id,
        channel_id=channel_id,
        temperature=0.2,
        max_tokens=8192,
    )
    scores = [max(1, min(10, int(data.get(k, 7)))) for k in ("hook_score", "enjoyable_score", "pacing_score", "watchability_score", "clarity_score")]
    overall = round(sum(scores) / 5.0, 2)
    verdict = "revise" if (overall < 7.2 or min(scores) < 6 or data.get("verdict") == "revise") else "approved"
    ev = ViralEvaluation(
        hook_score=scores[0],
        enjoyable_score=scores[1],
        pacing_score=scores[2],
        watchability_score=scores[3],
        clarity_score=scores[4],
        overall_score=overall,
        is_fun_and_watchable=bool(data.get("is_fun_and_watchable", overall >= 7.0)),
        strengths=[str(x) for x in (data.get("strengths") or [])[:5]],
        weaknesses=[str(x) for x in (data.get("weaknesses") or [])[:5]],
        revision_directives=[str(x) for x in (data.get("revision_directives") or [])[:5]],
        verdict=verdict,
        evaluator_brain=brain_label(res),
        fallback_from=res.fallback_from,
    )
    _bus_send(
        bus,
        kind="question" if verdict == "revise" else "result",
        sender="quality_reviewer",
        recipient="director",
        channel_id=channel_id,
        work_order_id=work_order_id,
        stage_key="full_concept",
        subject=f"Full-length script review round {round_num}: {verdict} ({overall}/10)",
        body={"overall_score": overall, "directives": ev.revision_directives, "brain_used": ev.evaluator_brain},
    )
    return ev


def full_concept(ctx: StageContext) -> dict:
    """Director + Quality Reviewer: craft & evaluate an 8-scene 16:9 YouTube video script."""
    slug = ctx.params.get("full_slug") or ctx.params.get("spec_slug")
    if not isinstance(slug, str) or not slug:
        raise StageError("full_concept requires full_slug")
    raw_concept = ctx.upstream.get("trend_research")
    if not isinstance(raw_concept, dict):
        raise StageError("trend_research output missing")
    tc = TrendingConcept.model_validate(raw_concept)

    sp = full_spec_path(slug)
    if sp.is_file():
        spec = json.loads(sp.read_text(encoding="utf-8"))
        return {"slug": slug, "scenes": len(spec["scenes"]), "spec_written": False}

    router = ROUTER_FACTORY(
        prefer_frontier=bool(ctx.params.get("prefer_frontier", True)),
        preferred_web_provider=str(ctx.params.get("preferred_web_provider") or "auto"),
    )
    bus = MessageBus()

    async def _run():
        best_spec: Optional[dict] = None
        best_eval: Optional[ViralEvaluation] = None
        critique: List[str] = []
        last_err: Optional[str] = None
        last_brain = ""
        last_fb: Optional[str] = None

        for rnd in range(1, 3):
            _bus_send(
                bus,
                kind="task",
                sender="producer",
                recipient="director",
                channel_id=ctx.channel_id,
                work_order_id=ctx.work_order_id,
                stage_key="full_concept",
                subject=f"Draft 16:9 full-length script (round {rnd})",
                body={"topic": tc.refined_topic, "critique": critique[:4]},
            )
            target_s = max(60, min(300, int(ctx.params.get("length_s") or 90)))
            target_scenes = max(FULL_SCENES, min(12, round(target_s / 15)))
            min_w = max(14, round((target_s * 2.1) / target_scenes))
            max_w = max(min_w + 8, round((target_s * 2.6) / target_scenes))
            prompt = (
                f"Write an engaging, high-retention 16:9 full-length YouTube video (~{target_s}s, EXACTLY {target_scenes} scenes) as JSON.\n"
                f"Topic: {tc.refined_topic}\nChosen Angle: {tc.chosen_angle}\n"
                f"Hook: {tc.chosen_hook}\nEnjoyable Factors: {', '.join(tc.enjoyable_factors)}\n"
                f"Visual Style: {tc.visual_style} widescreen 16:9.\n"
                f"Structure the {target_scenes} scenes cleanly as escalating chapters:\n"
                "1. Scroll-stopping Cold Open Hook\n"
                "2. Why This Subject / Era Still Hits Hard Today\n"
                f"3-{target_scenes - 3}. Escalating Battles, Turning Points, Strategy & Hidden Stories\n"
                f"{target_scenes - 2}. The Defining Climax / Surprising Truth\n"
                f"{target_scenes - 1}. Lasting Legacy & Tactical Takeaway\n"
                f"{target_scenes}. Memorable Payoff + Comment/Subscribe CTA.\n"
                "Each scene: chapter (2-4 words), img (vivid widescreen visual without camera/film words and without text/letters), "
                f"act (smooth visual action), line (punchy spoken narration, {min_w}-{max_w} words per scene so total runtime reaches ~{target_s}s).\n"
                + (f"\nFix previous critique:\n- " + "\n- ".join(critique) if critique else "")
                + (f"\nFix previous error: {last_err}" if last_err else "")
            )
            req = BrainRequest(
                agent_id="director",
                prompt=prompt,
                output_schema=FULL_SPEC_SCHEMA,
                brief_id=ctx.work_order_id,
                channel_id=ctx.channel_id,
                temperature=0.6 if rnd == 1 else 0.7,
                max_tokens=16384,
                timeout_seconds=300,
            )
            try:
                res = await router.complete(req)
                last_brain = brain_label(res)
                last_fb = res.fallback_from
                cand = _clean_full_spec(res.data or {}, slug, tc)
            except Exception as exc:  # noqa: BLE001
                last_err = str(exc)[:200]
                if best_spec is not None:
                    break
                continue

            ev = await _evaluate_full_script(
                cand, tc, router=router, bus=bus, work_order_id=ctx.work_order_id, channel_id=ctx.channel_id, round_num=rnd
            )
            if best_eval is None or ev.overall_score >= best_eval.overall_score:
                best_spec, best_eval = cand, ev
            if ev.verdict == "approved":
                break
            critique = list(ev.revision_directives or ev.weaknesses)

        if best_spec is None or best_eval is None:
            raise StageError(f"Could not write full-length script: {last_err}")
        return best_spec, best_eval, last_brain, last_fb

    spec, ev, brain_used, fallback_from = asyncio.run(_run())
    spec["viral_pre_evaluation"] = ev.model_dump(mode="json")
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")

    _bus_send(
        bus,
        kind="handoff",
        sender="director",
        recipient="image_artist",
        channel_id=ctx.channel_id,
        work_order_id=ctx.work_order_id,
        stage_key="full_media",
        subject=f"16:9 full-length script ready ({ev.overall_score}/10, {len(spec['scenes'])} scenes)",
        body={"slug": slug, "brain_used": brain_used},
    )
    return {
        "slug": slug,
        "scenes": len(spec["scenes"]),
        "title": spec["title"],
        "viral_pre_score": ev.overall_score,
        "brain_used": brain_used,
        "fallback_from": fallback_from,
    }


def full_produce_media(ctx: StageContext) -> dict:
    """Produce 16:9 Frontier images, CPU Kokoro voiceover, CPU music, Frontier/CPU motion clips, and assemble 1080p MP4."""
    slug = ctx.params.get("full_slug") or ctx.params.get("spec_slug")
    sp = full_spec_path(str(slug))
    if not sp.is_file():
        raise StageError("full_concept must run before full_produce_media")
    spec = json.loads(sp.read_text(encoding="utf-8"))

    d = full_out_dir() / spec["slug"]
    panels_dir, audio_dir, clips_dir, seg_dir = d / "panels", d / "audio", d / "clips", d / "seg"
    for p in (panels_dir, audio_dir, clips_dir, seg_dir):
        p.mkdir(parents=True, exist_ok=True)

    avoid_gpu = bool(ctx.params.get("avoid_local_gpu", False))
    use_frontier = bool(ctx.params.get("use_frontier_media", True))
    use_frontier_images = bool(ctx.params.get("use_frontier_images", False))
    img_provider = str(ctx.params.get("image_workflow") or "zimage_turbo").strip()
    if img_provider == "meta_ai":
        img_provider = "zimage_turbo"
    _WEB_IMAGE_PORTALS = {"gemini", "chatgpt", "qwen", "grok", "google_flow"}
    want_frontier_images = (use_frontier_images and img_provider not in ("zimage_turbo", "hidream_i1_fast", "minimax_h3_image_edit", "local", "comfyui")) or (img_provider in _WEB_IMAGE_PORTALS)
    local_img_wf = img_provider if img_provider in ("zimage_turbo", "hidream_i1_fast", "minimax_h3_image_edit") else "zimage_turbo"
    vid_provider = str(ctx.params.get("video_workflow") or "google_flow")
    bus = MessageBus()

    frontier_images = 0
    local_gpu_images = 0
    frontier_clips = 0
    vision_reviews: List[dict] = []

    # 1. Narration (CPU Kokoro-82M)
    for i, sc in enumerate(spec["scenes"], 1):
        wav = audio_dir / f"s{i}.wav"
        if not wav.is_file() or wav.stat().st_size == 0:
            synth_kokoro_line(sc["line"], wav, voice=spec.get("voice", "am_adam"))

    # 2. Pictures (16:9 Frontier Browser Bridge first with dedup + multi-portal fallback; local ComfyUI fallback ONLY if needed)
    from PIL import Image  # noqa: PLC0415

    seen_hashes: Set[str] = set()
    for i, sc in enumerate(spec["scenes"], 1):
        panel = panels_dir / f"s{i}.png"
        if panel.is_file() and panel.stat().st_size > 0:
            existing_bytes = panel.read_bytes()
            digest = hashlib.sha256(existing_bytes).hexdigest()
            is_landscape = True
            try:
                with Image.open(panel) as im:
                    w, h = im.size
                is_landscape = w >= h * 1.15 and w >= 512
            except Exception:  # noqa: BLE001
                is_landscape = False
            if is_landscape and digest not in seen_hashes:
                seen_hashes.add(digest)
                continue
            log.warning("Removing invalid/duplicate existing panel %s (landscape=%s); regenerating", panel.name, is_landscape)
            panel.unlink(missing_ok=True)

        prompt = f"{spec['style']}. {spec['palette']}. {spec['chars']}. {sc['img']}"
        got = None
        if want_frontier_images:
            got = asyncio.run(
                execute_bridge_image(
                    prompt,
                    aspect_ratio="16:9",
                    style_preset="custom",
                    provider=img_provider if img_provider in _WEB_IMAGE_PORTALS else "gemini",
                    exclude_hashes=seen_hashes,
                )
            )
        if got is not None:
            raw_bytes, prov = got
            seen_hashes.add(hashlib.sha256(raw_bytes).hexdigest())
            panel.write_bytes(raw_bytes)
            frontier_images += 1
            if i in (1, len(spec["scenes"])):
                vr = asyncio.run(
                    execute_bridge_vision(
                        raw_bytes,
                        "Review this 16:9 YouTube scene for clarity, visual quality, and stray text artifacts. Reply PASS or DEFECTS.",
                        timeout_s=35.0,
                    )
                )
                if vr:
                    vision_reviews.append({"scene": i, **vr})
        else:
            log.info("Generating 16:9 scene %d locally via ComfyUI (%s)", i, local_img_wf)
            from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry  # noqa: PLC0415
            from engine.comfyui.art import ArtEngine  # noqa: PLC0415

            client = ComfyUIClient()
            ae = ArtEngine(client, ComfyWorkflowRegistry(client))
            art_img = ae.generate(prompt=prompt, negative_prompt="", width=1344, height=768, workflow_id=local_img_wf)
            seen_hashes.add(hashlib.sha256(art_img.png).hexdigest())
            panel.write_bytes(art_img.png)
            local_gpu_images += 1

    # 3. Motion Clips (Google Flow if open, else smooth FFmpeg CPU cinematic motion)
    voice_parts, starts, durs, seg_files, t = [], [], [], [], 0.0
    for i, sc in enumerate(spec["scenes"], 1):
        panel = panels_dir / f"s{i}.png"
        clip = clips_dir / f"s{i}.mp4"
        v = _read_mono(audio_dir / f"s{i}.wav")
        a = v.size / SR
        dur = max(4.5, a + 0.55)

        if not clip.is_file() or clip.stat().st_size == 0:
            got_vid = None
            if use_frontier:
                got_vid = asyncio.run(
                    execute_bridge_video(
                        sc.get("act", ""),
                        first_frame_bytes=panel.read_bytes(),
                        aspect_ratio="16:9",
                        provider=vid_provider,
                    )
                )
            if got_vid is not None:
                clip.write_bytes(got_vid[0])
                frontier_clips += 1
            else:
                animate_image_cpu(panel, dur, clip, width=FULL_W, height=FULL_H, motion_index=i - 1)

        cdur = max(0.1, _probe_duration(clip))
        seg = seg_dir / f"s{i}.mp4"
        vf = f"scale={FULL_W}:{FULL_H}:flags=lanczos,fps=30,setsar=1"
        if dur > cdur + 0.25:
            # Smoothly time-stretch short Flow/I2V clips so we never trigger the 4s freeze-frame gate
            stretch = dur / cdur
            if stretch <= 2.8:
                vf = f"setpts={stretch:.4f}*PTS,{vf}"
            else:
                vf += f",tpad=stop_mode=clone:stop_duration={dur - cdur + 0.1:.2f}"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-vf", vf, "-t", f"{dur:.3f}", "-an", "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p", str(seg)],
            check=True,
        )
        pad = np.zeros(round(dur * SR), dtype=np.float32)
        off = round(0.15 * SR)
        pad[off : off + v.size] = v[: pad.size - off]
        voice_parts.append(pad)
        starts.append(t)
        durs.append(a)
        seg_files.append(seg)
        t += dur

    # 4. CPU Music Bed + Ducked Mix + Burned Captions + Loudness -14 LUFS
    voice = np.concatenate(voice_parts)
    bgm_path = audio_dir / "music" / "music_cpu.wav"
    synth_cpu_bgm(t + 2.0, bgm_path, mood=spec.get("music", "warm"), bpm=int(spec.get("bpm", 96)))
    m = _read_mono(bgm_path)
    m = np.pad(m, (0, max(0, voice.size - m.size)))[: voice.size]
    env = np.convolve(np.abs(voice), np.ones(SR // 5) / (SR // 5), mode="same")
    duck = np.clip(env / 0.03, 0, 1)
    gain = 0.34 - 0.22 * np.convolve(duck, np.ones(SR // 4) / (SR // 4), mode="same")
    fade = np.minimum(1.0, np.linspace(1, 0, voice.size) * (voice.size / SR) / 1.5)
    music = m * gain * fade
    mix = np.clip(voice * 0.95 + music, -1, 1)
    sf.write(str(d / "mix.wav"), mix, SR, subtype="PCM_16")
    sf.write(str(d / "stem_voice.wav"), voice * 0.95, SR, subtype="PCM_16")
    sf.write(str(d / "stem_music.wav"), music, SR, subtype="PCM_16")
    (d / "timing.json").write_text(json.dumps({"starts": starts, "voice_dur": durs, "total": t, "has_music": True}), encoding="utf-8")
    (d / "concat.txt").write_text("\n".join(f"file 'seg/{p.name}'" for p in seg_files), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", "video_nocap.mp4"], cwd=d, check=True)
    (d / "captions.ass").write_text(_build_full_ass(spec, starts, durs), encoding="utf-8")

    final_mp4 = d / f"{spec['slug']}.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", "video_nocap.mp4", "-i", "mix.wav",
            "-vf", "subtitles=captions.ass",
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
            "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", final_mp4.name,
        ],
        cwd=d,
        check=True,
    )

    # 5. Thumbnail (1280x720)
    from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415

    thumb_path = d / "thumb" / "cover_auto.jpg"
    thumb_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.open(panels_dir / "s1.png").convert("RGB").resize((1280, 720), Image.LANCZOS)
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("impact.ttf", 84)
    except OSError:
        font = ImageFont.load_default()
    draw.text((60, 60), spec["hook"][:36], font=font, fill=(255, 229, 0), stroke_width=6, stroke_fill=(0, 0, 0))
    img.save(thumb_path, "JPEG", quality=90)

    _bus_send(
        bus,
        kind="handoff",
        sender="editor",
        recipient="quality_reviewer",
        channel_id=ctx.channel_id,
        work_order_id=ctx.work_order_id,
        stage_key="full_review",
        subject=f"Full-length 1080p video assembled ({round(t, 1)}s, frontier_images={frontier_images})",
        body={"video": str(final_mp4), "frontier_images": frontier_images, "local_gpu_images": local_gpu_images, "frontier_clips": frontier_clips},
    )
    return {
        "video": str(final_mp4),
        "seconds": round(_probe_duration(final_mp4), 2),
        "frontier_images": frontier_images,
        "local_gpu_images": local_gpu_images,
        "frontier_clips": frontier_clips,
        "vision_reviews": vision_reviews,
    }


def full_review_and_package(ctx: StageContext) -> dict:
    """Run Plan E gates (landscape 1080p) + Frontier Viral Audit + YouTube package.json."""
    slug = ctx.params.get("full_slug") or ctx.params.get("spec_slug")
    spec = json.loads(full_spec_path(str(slug)).read_text(encoding="utf-8"))
    d = full_out_dir() / spec["slug"]
    video_path = d / f"{spec['slug']}.mp4"
    if not video_path.is_file():
        raise StageError("full-length video missing before review")

    timing = json.loads((d / "timing.json").read_text(encoding="utf-8"))
    starts = timing["starts"]
    total_t = float(timing.get("total", starts[-1] + 5.0 if starts else 60.0))
    scenes = [
        GateScene(i, s, starts[i + 1] if i + 1 < len(starts) else total_t, s + 0.15, s + 0.15 + a)
        for i, (s, a) in enumerate(zip(starts, timing["voice_dur"]))
    ]
    approvals = ApprovalStore()
    kids_card = shorts_review.ensure_made_for_kids_card(approvals, ctx, spec["slug"])
    kids_decl = shorts_review.made_for_kids_declaration(approvals, ctx.work_order_id, ctx.channel_id)
    profile = RenderProfile("landscape_1080p", FULL_W, FULL_H, 20.0, 600.0, freeze_limit_s=4.0)
    declarations = {
        "original_content_added": True,
        "realistic_synthetic_media": True,
        "audio_sources_recorded": False,
    }
    if kids_decl is not None:
        declarations["made_for_kids_declared"] = kids_decl

    vspec = VideoSpec(
        video=video_path,
        channel_id=ctx.channel_id,
        profile=profile,
        workdir=d / "_review",
        cache_path=full_out_dir() / "_policy_cache.json",
        srt=d / "captions.ass",
        caption_styles=["Cap"],
        script=" ".join(sc["line"] for sc in spec["scenes"]),
        scenes=scenes,
        has_music=True,
        voice_stem=d / "stem_voice.wav",
        music_stem=d / "stem_music.wav",
        declarations=declarations,
        burned_in_captions=True,
        frames=6,
        use_asr=False,
    )
    report = run_gates(vspec)
    report_file = report.save(d / "gate_report.json")
    card_id = submit_for_approval(report, store=approvals, channel_id=ctx.channel_id, work_order_id=ctx.work_order_id, report_file=report_file)

    router = ROUTER_FACTORY(
        prefer_frontier=bool(ctx.params.get("prefer_frontier", True)),
        preferred_web_provider=str(ctx.params.get("preferred_web_provider") or "auto"),
    )
    bus = MessageBus()
    viral_eval = None
    try:
        ev = asyncio.run(
            evaluate_finished_video(
                spec,
                {"verdict": report.verdict, "blocking": report.blocking},
                router=router,
                bus=bus,
                work_order_id=ctx.work_order_id,
                channel_id=ctx.channel_id,
            )
        )
        viral_eval = ev.model_dump(mode="json")
        (d / "viral_evaluation.json").write_text(json.dumps(viral_eval, indent=2), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        log.warning("Full video viral audit skipped (%s)", type(exc).__name__)

    pkg = {
        "video": video_path.name,
        "video_path": str(video_path),
        "video_sha256": shorts_publisher.sha256_of(video_path),
        "title": spec["title"][:100],
        "description": f"{spec['scenes'][0]['line']}\n\n{spec['tags']}\n\nAI-assisted visuals and synthetic narration.",
        "tags": [t.lstrip("#") for t in spec["tags"].split() if t.strip("#")],
        "privacy": "private",
        "cover": "thumb/cover_auto.jpg",
        "gates_verdict": report.verdict,
        "finished_video_card": card_id,
        "made_for_kids_card": kids_card,
        "viral_evaluation": viral_eval,
        "trending_concept": spec.get("trending_concept"),
    }
    shorts_publisher.write_package(d, pkg)
    _bus_send(
        bus,
        kind="result",
        sender="compliance_publisher",
        recipient="producer",
        channel_id=ctx.channel_id,
        work_order_id=ctx.work_order_id,
        stage_key="full_packaging",
        subject=f"Full-length 1080p video packaged ({spec['slug']})",
        body={"video": str(video_path), "gates_verdict": report.verdict, "card_id": card_id},
    )
    return {
        "video": str(video_path),
        "gates_verdict": report.verdict,
        "card_id": card_id,
        "viral_evaluation": viral_eval,
        "package": str(d / "package.json"),
    }
