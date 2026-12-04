"""Automated Animation Quality Assurance engine using OpenCV, NumPy, and Pillow."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from engine.animation_pipeline.schemas import (
    AnimationClipSpec,
    AnimationPackage,
    ClipQAMetrics,
    QAIssue,
    QAReport,
)

ALL_QA_CHECKS = [
    "identity_consistency",
    "missing_limbs",
    "duplicate_parts",
    "frame_alignment",
    "sprite_dimensions",
    "transparency",
    "foot_sliding",
    "ground_contact",
    "loop_continuity",
    "incorrect_pivot",
    "frame_duplication",
    "sudden_movement_jump",
    "inconsistent_proportions",
]


def _load_frames(clip: AnimationClipSpec) -> list[np.ndarray]:
    frames: list[np.ndarray] = []
    fdir = Path(clip.frames_dir)
    for p in sorted(fdir.glob("frame_*.png")):
        arr = np.array(Image.open(p).convert("RGBA"))
        frames.append(arr)
    return frames


def _color_hist(rgba: np.ndarray) -> np.ndarray:
    mask = (rgba[:, :, 3] > 16).astype(np.uint8)
    bgr = rgba[:, :, :3][:, :, ::-1]
    hist = cv2.calcHist([bgr], [0, 1, 2], mask, [8, 8, 8], [0, 256, 0, 256, 0, 256])
    cv2.normalize(hist, hist)
    return hist.flatten()


class AnimationQA:
    """Runs all 13 automated animation quality checks on an AnimationPackage."""

    def evaluate(self, package: AnimationPackage) -> QAReport:
        all_issues: list[QAIssue] = []
        clip_metrics: list[ClipQAMetrics] = []
        ref_hist: np.ndarray | None = None
        ref_height: float | None = None

        for clip in package.animations:
            frames = _load_frames(clip)
            issues: list[QAIssue] = []

            if not frames or len(frames) != clip.frame_count:
                issues.append(
                    QAIssue("sprite_dimensions", "P0", clip.name, f"Expected {clip.frame_count} frames, found {len(frames)}.")
                )
                clip_metrics.append(
                    ClipQAMetrics(clip.name, False, len(frames), 0.0, 1.0, 999.0, None, 0.0, 999.0, 0, issues)
                )
                all_issues.extend(issues)
                continue

            hists: list[np.ndarray] = []
            centroids: list[tuple[float, float]] = []
            heights: list[float] = []
            areas: list[int] = []
            bottom_ys: list[int] = []
            bottom_xs: list[float] = []

            for idx, fr in enumerate(frames):
                h, w, c = fr.shape
                if (w, h) != (clip.frame_width, clip.frame_height) or c != 4:
                    issues.append(
                        QAIssue("sprite_dimensions", "P0", clip.name, f"Frame {idx} size {w}x{h}x{c} != {clip.frame_width}x{clip.frame_height}x4.", idx)
                    )

                alpha = fr[:, :, 3]
                opaque = alpha > 16
                area = int(np.count_nonzero(opaque))
                if area == 0:
                    issues.append(QAIssue("missing_limbs", "P0", clip.name, f"Frame {idx} is completely empty.", idx))
                    continue

                # Transparency sanity: corners shouldn't be opaque background
                if alpha[0, 0] > 16 and alpha[0, w - 1] > 16:
                    issues.append(QAIssue("transparency", "P0", clip.name, f"Frame {idx} lacks transparent background.", idx))

                # Connected components check for detached duplicate blobs
                num_labels, _, stats, _ = cv2.connectedComponentsWithStats(opaque.astype(np.uint8), connectivity=8)
                major_blobs = sum(1 for lbl in range(1, num_labels) if stats[lbl, cv2.CC_STAT_AREA] >= max(24, int(area * 0.2)))
                if major_blobs > 3:
                    issues.append(
                        QAIssue("duplicate_parts", "P1", clip.name, f"Frame {idx} has {major_blobs} large disconnected blobs.", idx)
                    )

                ys, xs = np.where(opaque)
                cx, cy = float(np.mean(xs)), float(np.mean(ys))
                centroids.append((cx, cy))
                bbox_h = float(ys.max() - ys.min() + 1)
                heights.append(bbox_h)
                areas.append(area)
                bottom_y = int(ys.max())
                bottom_ys.append(bottom_y)
                foot_xs = xs[ys >= bottom_y - 2]
                bottom_xs.append(float(np.mean(foot_xs)) if len(foot_xs) else cx)
                hists.append(_color_hist(fr))

            if ref_hist is None and hists:
                ref_hist = hists[0]
            if ref_height is None and heights:
                ref_height = float(np.median(heights))

            # 1. Identity consistency
            min_sim = 1.0
            if ref_hist is not None and hists:
                sims = [float(cv2.compareHist(ref_hist, h, cv2.HISTCMP_CORREL)) for h in hists]
                min_sim = min(sims)
                if min_sim < 0.72:
                    issues.append(QAIssue("identity_consistency", "P1", clip.name, f"Min histogram similarity {min_sim:.3f} < 0.72."))

            # 2. Proportions & missing limbs
            prop_cv = float(np.std(heights) / max(1.0, np.mean(heights))) if heights else 1.0
            if clip.name not in ("death", "land") and prop_cv > 0.25:
                issues.append(QAIssue("inconsistent_proportions", "P1", clip.name, f"Height CV {prop_cv:.3f} > 0.25."))
            if areas and ref_height and min(areas) < 40:
                issues.append(QAIssue("missing_limbs", "P0", clip.name, f"Minimum opaque area {min(areas)} px is too small."))

            # 3. Frame alignment & incorrect pivot
            if centroids:
                mean_cx = float(np.mean([c[0] for c in centroids]))
                if abs(mean_cx - clip.pivot[0]) > clip.frame_width * 0.28:
                    issues.append(
                        QAIssue("incorrect_pivot", "P1", clip.name, f"Mean centroid x={mean_cx:.1f} drifted from pivot x={clip.pivot[0]}.")
                    )
                if abs(mean_cx - clip.frame_width * 0.5) > clip.frame_width * 0.28:
                    issues.append(QAIssue("frame_alignment", "P1", clip.name, f"Character off-center (x={mean_cx:.1f})."))

            # 4. Ground contact & foot sliding (for grounded clips)
            ground_ratio = 1.0
            foot_slide = 0.0
            if clip.grounded and bottom_ys:
                target_y = clip.pivot[1] - 2
                contacts = [1 for by in bottom_ys if abs(by - target_y) <= 3]
                ground_ratio = len(contacts) / len(bottom_ys)
                if ground_ratio < 0.85:
                    issues.append(
                        QAIssue("ground_contact", "P1", clip.name, f"Ground contact ratio {ground_ratio:.2f} < 0.85.")
                    )
                if clip.name == "idle" and bottom_xs:
                    foot_slide = float(max(bottom_xs) - min(bottom_xs))
                    if foot_slide > 6.0:
                        issues.append(QAIssue("foot_sliding", "P1", clip.name, f"Idle foot drift {foot_slide:.2f}px > 6.0px."))

            # 5. Frame duplication & sudden movement jump
            dup_pairs = 0
            max_jump = 0.0
            for i in range(len(frames) - 1):
                mse = float(np.mean((frames[i].astype(np.float32) - frames[i + 1].astype(np.float32)) ** 2))
                if mse < 0.25:
                    dup_pairs += 1
                if i < len(centroids) - 1:
                    jump = float(np.hypot(centroids[i + 1][0] - centroids[i][0], centroids[i + 1][1] - centroids[i][1]))
                    max_jump = max(max_jump, jump)
            if dup_pairs > 0:
                issues.append(QAIssue("frame_duplication", "P1", clip.name, f"Detected {dup_pairs} near-identical consecutive frame pair(s)."))
            if max_jump > clip.frame_width * 0.35:
                issues.append(QAIssue("sudden_movement_jump", "P1", clip.name, f"Max centroid jump {max_jump:.1f}px exceeds threshold."))

            # 6. Loop continuity
            loop_iou: float | None = None
            if clip.loop and len(frames) >= 2:
                m0 = frames[0][:, :, 3] > 16
                m1 = frames[-1][:, :, 3] > 16
                inter = int(np.count_nonzero(m0 & m1))
                union = int(np.count_nonzero(m0 | m1))
                loop_iou = inter / max(1, union)
                if loop_iou < 0.45:
                    issues.append(QAIssue("loop_continuity", "P1", clip.name, f"Loop start/end IoU {loop_iou:.3f} < 0.45."))

            clip_passed = not any(iss.severity in ("P0", "P1") for iss in issues)
            clip_metrics.append(
                ClipQAMetrics(
                    clip_name=clip.name,
                    passed=clip_passed,
                    frame_count=len(frames),
                    identity_similarity_min=round(min_sim, 4),
                    proportion_cv=round(prop_cv, 4),
                    max_centroid_jump_px=round(max_jump, 2),
                    loop_iou=round(loop_iou, 4) if loop_iou is not None else None,
                    ground_contact_ratio=round(ground_ratio, 4),
                    foot_slide_px=round(foot_slide, 2),
                    duplicate_pairs=dup_pairs,
                    issues=issues,
                )
            )
            all_issues.extend(issues)

        passed_clips = sum(1 for m in clip_metrics if m.passed)
        overall_passed = passed_clips == len(clip_metrics) and not any(i.severity in ("P0", "P1") for i in all_issues)
        return QAReport(
            passed=overall_passed,
            total_clips=len(clip_metrics),
            passed_clips=passed_clips,
            checks_run=ALL_QA_CHECKS,
            clip_metrics=clip_metrics,
            issues=all_issues,
        )
