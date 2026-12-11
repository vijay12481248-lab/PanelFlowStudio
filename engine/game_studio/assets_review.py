"""Interactive Game Asset Review: staging, owner accept/reject, defect diagnosis, and regeneration."""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any, Dict, Optional

from engine.database import session as db_session
from engine.memory.store import ensure_memory_tables, record_decision

from .prompts import (
    GameAssetLineageRecord,
    _lineage_dict,
    ensure_prompt_tables,
    record_asset_lineage,
    save_prompt_template,
)
from .workspace import get_game_project, git_checkpoint, resolve_game_path


def diagnose_asset_file(asset_file: Path, asset_kind: str, reason: str = "") -> Dict[str, Any]:
    """Run deterministic local inspection on a generated sprite/tileset/audio file + owner feedback."""
    findings: list[str] = []
    suggestions: list[str] = []
    metrics: Dict[str, Any] = {}

    if not asset_file.exists():
        findings.append("Asset file is missing on disk.")
        suggestions.append("Verify the generation output path and re-run asset generation.")
        return {"findings": findings, "suggestions": suggestions, "metrics": metrics}

    ext = asset_file.suffix.lower()
    if ext in (".png", ".webp", ".jpg", ".jpeg"):
        try:
            from PIL import Image  # noqa: PLC0415
            import numpy as np  # noqa: PLC0415

            with Image.open(asset_file) as img:
                rgba = img.convert("RGBA")
                w, h = rgba.size
                arr = np.asarray(rgba)
                metrics["width"] = w
                metrics["height"] = h
                # Border chroma/alpha consistency check
                border = np.concatenate([arr[0, :, :], arr[-1, :, :], arr[:, 0, :], arr[:, -1, :]], axis=0)
                green_ratio = float(
                    np.mean((border[:, 1] > 180) & (border[:, 0] < 90) & (border[:, 2] < 90))
                )
                alpha_ratio = float(np.mean(border[:, 3] < 20))
                metrics["border_chroma_green_ratio"] = round(green_ratio, 3)
                metrics["border_transparent_ratio"] = round(alpha_ratio, 3)
                if asset_kind == "sprite" and green_ratio < 0.5 and alpha_ratio < 0.5:
                    findings.append("Border pixels are neither clean #00FF00 chroma green nor transparent.")
                    suggestions.append("Add 'isolated on solid flat #00FF00 chroma green background, wide empty margin'.")
                if w < 64 or h < 64:
                    findings.append(f"Image resolution is very small ({w}x{h}).")
        except Exception as exc:
            findings.append(f"Image inspection error: {type(exc).__name__}")
    elif ext in (".ogg", ".wav"):
        try:
            from engine.audio.studio.loop import analyze_audio_quality  # noqa: PLC0415

            qa = analyze_audio_quality(asset_file)
            metrics.update(qa)
            if qa.get("lufs", -14.0) < -18.0 or qa.get("lufs", -14.0) > -11.0:
                findings.append(f"Loudness ({qa.get('lufs')} LUFS) is outside -14 LUFS game target.")
                suggestions.append("Run master_game_audio to normalize to -14.0 LUFS.")
        except Exception:
            metrics["size_bytes"] = asset_file.stat().st_size

    if reason.strip():
        low = reason.lower()
        if "hand" in low or "limb" in low or "extra" in low or "anatomy" in low:
            suggestions.append("Specify exact pose/silhouette positively (e.g., 'two arms, clear weapon hand, clean side profile').")
        if "background" in low or "green" in low or "crop" in low:
            suggestions.append("Enforce 'centered full-body character with wide empty margin on solid #00FF00 backdrop'.")
        if "style" in low or "color" in low or "palette" in low:
            suggestions.append("Lock style keywords from docs/ART_BIBLE.md and record approved seed.")
        if "harsh" in low or "loud" in low or "loop" in low:
            suggestions.append("Use warm cohesive instrumentation and avoid harsh/dissonant tags for ACE-Step 1.5.")

    if not findings and not suggestions:
        findings.append(reason.strip() or "Rejected by owner for visual/creative revision.")
        suggestions.append("Refine prompt wording, adjust seed, and save the improved prompt to Prompt Vault.")

    return {"findings": findings, "suggestions": suggestions, "metrics": metrics}


def stage_candidate_asset(
    *,
    project_id: str,
    asset_kind: str,
    subject_or_prompt: str,
    target_rel_path: str,
    style: str = "fantasy_handpainted",
    seed: int = 101,
    template_id: Optional[str] = None,
    bpm: int = 96,
    duration_sec: float = 24.0,
) -> Dict[str, Any]:
    """Generate a candidate game asset into ``.panelflow/staged_assets/`` for UI review before placing in-game."""
    proj = get_game_project(project_id)
    if proj is None:
        raise ValueError(f"game project {project_id!r} not found")
    root = Path(proj["root_dir"]).resolve()
    # Validate target_rel_path is safe inside workspace
    final_target = resolve_game_path(root, target_rel_path, for_write=True)
    final_rel = final_target.relative_to(root).as_posix()
    staged_rel = f".panelflow/staged_assets/{final_rel}"
    staged_path = resolve_game_path(root, staged_rel, for_write=True)
    staged_path.parent.mkdir(parents=True, exist_ok=True)

    rendered_prompt = subject_or_prompt
    model_name = "zimage_turbo"
    backend_name = "comfyui"

    if asset_kind in ("sprite", "tileset", "parallax"):
        from engine.game_assets.pipeline import generate_game_still  # noqa: PLC0415

        atype = "platform_tileset" if asset_kind == "tileset" else "character_sprite"
        res = generate_game_still(
            subject_or_prompt,
            staged_path,
            asset_type=atype,
            style=style,
            seed=seed,
            make_seamless=(asset_kind == "tileset"),
        )
        rendered_prompt = res.get("prompt", subject_or_prompt)
        model_name = res.get("workflow", "zimage_turbo")
        seed = int(res.get("seed", seed))
    elif asset_kind == "bgm":
        from engine.game_assets.pipeline import generate_game_music, master_game_audio  # noqa: PLC0415

        raw_wav = staged_path.with_suffix(".raw.wav")
        gen = generate_game_music(
            f"staged_{int(time.time())}",
            raw_wav,
            subject_or_prompt,
            duration_sec=duration_sec,
            bpm=bpm,
            seed=seed,
            make_loopable=True,
        )
        master_game_audio(raw_wav, staged_path, is_loop=True)
        if raw_wav.exists():
            raw_wav.unlink(missing_ok=True)
        backend_name = "ace_step"
        model_name = gen.get("model", "acestep-v15-sft")
        seed = int(gen.get("seed", seed))
    else:
        raise ValueError(f"unsupported asset_kind {asset_kind!r}; expected sprite, tileset, parallax, or bgm")

    with db_session.SessionLocal() as db:
        return record_asset_lineage(
            db,
            project_id=proj["id"],
            asset_path=staged_rel,
            asset_kind=asset_kind,
            rendered_prompt=rendered_prompt,
            role_id="owner_studio",
            template_id=template_id,
            backend=backend_name,
            model=model_name,
            seed=seed,
            params={"target_path": final_rel, "style": style},
            qa_status="pending",
            approved_by_owner=False,
        )


def decide_game_asset(
    lineage_id: str,
    *,
    decision: str,
    reason: str = "",
    target_rel_path: Optional[str] = None,
    improved_prompt: Optional[str] = None,
    save_prompt_slug: Optional[str] = None,
    run_diagnosis: bool = True,
) -> Dict[str, Any]:
    """Accept an asset (promoting staged files into the game) or reject + diagnose + record lesson."""
    if decision not in ("accept", "reject"):
        raise ValueError("decision must be 'accept' or 'reject'")

    with db_session.SessionLocal() as db:
        ensure_prompt_tables(db.get_bind())
        ensure_memory_tables(db.get_bind())
        rec = db.get(GameAssetLineageRecord, lineage_id)
        if rec is None:
            raise ValueError(f"asset lineage {lineage_id!r} not found")

        proj = get_game_project(rec.project_id)
        if proj is None:
            raise ValueError(f"game project {rec.project_id!r} not found")
        root = Path(proj["root_dir"]).resolve()
        src_path = resolve_game_path(root, rec.asset_path, for_write=False)

        params = dict(rec.params_json or {})
        diagnosis = None

        if decision == "accept":
            dest_rel = (target_rel_path or params.get("target_path") or rec.asset_path).strip()
            if dest_rel.startswith(".panelflow/staged_assets/"):
                dest_rel = dest_rel[len(".panelflow/staged_assets/"):]
            dest_path = resolve_game_path(root, dest_rel, for_write=True)
            if src_path.exists() and src_path != dest_path:
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_path, dest_path)
            rec.asset_path = dest_path.relative_to(root).as_posix()
            rec.qa_status = "passed"
            rec.approved_by_owner = True
            params["accepted_at"] = time.time()
            if reason.strip():
                params["accept_note"] = reason.strip()
            rec.params_json = params
            db.commit()
            db.refresh(rec)
            record_decision(
                db,
                project_id="profile:game_studio",
                title=f"Accepted {rec.asset_kind}: {rec.asset_path}",
                detail=f"Prompt: {rec.rendered_prompt[:400]} | Model: {rec.model} | Seed: {rec.seed}",
                kind="decision",
                provider_id="owner",
            )
            git_checkpoint(root, f"asset: accept {rec.asset_path}")
        else:
            rec.qa_status = "failed"
            rec.approved_by_owner = False
            if run_diagnosis:
                diagnosis = diagnose_asset_file(src_path, rec.asset_kind, reason=reason)
                params["diagnosis"] = diagnosis
            if reason.strip():
                params["rejection_reason"] = reason.strip()
            if improved_prompt and improved_prompt.strip():
                params["improved_prompt"] = improved_prompt.strip()
                if save_prompt_slug and save_prompt_slug.strip():
                    saved_tpl = save_prompt_template(
                        db,
                        slug=save_prompt_slug.strip(),
                        title=f"Improved {rec.asset_kind} ({save_prompt_slug.strip()})",
                        category="tileset" if rec.asset_kind == "tileset" else ("music" if rec.asset_kind == "bgm" else "sprite"),
                        prompt_text=improved_prompt.strip(),
                        notes=f"Improved after rejecting {rec.asset_path}: {reason.strip()}",
                        approved=True,
                        activate=True,
                        created_by="owner",
                    )
                    params["saved_prompt_slug"] = saved_tpl["slug"]
            params["rejected_at"] = time.time()
            rec.params_json = params
            db.commit()
            db.refresh(rec)
            diag_summary = "; ".join((diagnosis or {}).get("suggestions", [])[:2])
            record_decision(
                db,
                project_id="profile:game_studio",
                title=f"Rejected {rec.asset_kind}: {rec.asset_path}",
                detail=f"Reason: {reason.strip() or 'quality check failed'} | Fix: {diag_summary}",
                kind="rejection",
                provider_id="owner",
            )

        return {"asset": _lineage_dict(rec), "diagnosis": diagnosis}
