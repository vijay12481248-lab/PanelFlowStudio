"""Reliability & Calibration Benchmark Suite for the AI Visual Quality Inspector.

Evaluates ImageInspector across ground-truth labelled pictures (tests/data/anatomy_labels.json) and writes
docs/quality_inspector/BENCHMARK_CALIBRATION_REPORT.md.

Honesty rules (2026-11-20, after the first report showed recall 0/14 next to a PASS):
- A hit is a defect of the EXPECTED kind, not any defect.
- The labelled `people` count is NOT handed to the inspector (production does not have it); `--label-people` turns it on for debugging.
- Pictures the inspector could not fully inspect (`decision.incomplete`) are counted as unverified, never as clean or as missed.
- The recall gate (extra_hands + duplicate_object, the owner-agreed kinds) is NOT MEASURED when the VLM is off, FAIL when it is below the target,
  and the report never prints a PASS it did not compute.
"""
from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from typing import Any, Dict, List, Optional

from engine.inspector.image_inspector import ImageInspector
from engine.inspector.schema import InspectorConfig
from engine.inspector.temporal import TemporalVideoInspector

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("panelflow.calibration")

GATED_KINDS = ("extra_hands", "duplicate_object")  # pose_missing / merged_bodies are not trustworthy yet (docs/ANATOMY_REVIEW.md): reported, never gating
RECALL_TARGET = 0.90
FPR_TARGET = 0.02


def kind_of(expected: str) -> str:
    """'pose_missing|hands_on_knees' -> 'pose_missing'."""
    return expected.split("|")[0]


def score_results(rows: List[Dict[str, Any]], enable_vlm: bool) -> Dict[str, Any]:
    """rows: {"expected": [label, ...], "detected": [category, ...], "unverified": bool}. Pure: no models, no files."""
    tp = fp = tn = fn = unverified = 0
    defect_expected = clean_expected = 0
    kind_total: Dict[str, int] = {}
    kind_hit: Dict[str, int] = {}
    gated_total = gated_hit = 0

    for r in rows:
        expected_kinds = {kind_of(e) for e in (r.get("expected") or [])}
        detected = set(r.get("detected") or [])
        if r.get("unverified"):
            unverified += 1
            continue
        if expected_kinds:
            defect_expected += 1
            hit = bool(expected_kinds & detected)
            tp, fn = (tp + 1, fn) if hit else (tp, fn + 1)
            for k in expected_kinds:
                kind_total[k] = kind_total.get(k, 0) + 1
                if k in detected:
                    kind_hit[k] = kind_hit.get(k, 0) + 1
            if expected_kinds & set(GATED_KINDS):
                gated_total += 1
                gated_hit += int(bool(expected_kinds & set(GATED_KINDS) & detected))
        else:
            clean_expected += 1
            if detected:
                fp += 1
            else:
                tn += 1

    recall = tp / defect_expected if defect_expected else 0.0
    fpr = fp / clean_expected if clean_expected else 0.0
    gated_recall = gated_hit / gated_total if gated_total else None
    if gated_total == 0:
        gate = "NO GATED LABELS (no extra_hands / duplicate_object pictures in the set)"
    elif not enable_vlm:
        gate = "NOT MEASURED (VLM disabled: extra hands and doubled objects cannot be seen by the CPU stage)"
    else:
        gate = "PASS" if gated_recall >= RECALL_TARGET else "FAIL"
    return {
        "defect_expected": defect_expected,
        "clean_expected": clean_expected,
        "true_positives": tp,
        "false_negatives": fn,
        "false_positives": fp,
        "true_negatives": tn,
        "unverified": unverified,
        "recall_tpr": round(recall, 4),
        "false_positive_rate": round(fpr, 4),
        "recall_by_kind": {k: round(kind_hit.get(k, 0) / n, 4) for k, n in sorted(kind_total.items())},
        "gated_recall": None if gated_recall is None else round(gated_recall, 4),
        "gated_counts": f"{gated_hit}/{gated_total}",
        "recall_gate": gate,
        "fpr_gate": "PASS" if fpr < FPR_TARGET else "FAIL",
        "enable_vlm": enable_vlm,
    }


def render_gate_rows(m: Dict[str, Any]) -> List[str]:
    """The summary table rows, every verdict computed from the numbers."""
    gate = m["recall_gate"]
    mark = "✅ PASS" if gate == "PASS" else ("❌ FAIL" if gate == "FAIL" else f"⚠️ {gate}")
    fmark = "✅ PASS" if m["fpr_gate"] == "PASS" else "❌ FAIL"
    return [
        f"| **Recall on gated kinds** ({', '.join(GATED_KINDS)}) | &ge; {RECALL_TARGET * 100:.0f}% | **{m['gated_counts']}** | {mark} |",
        f"| **False Positive Rate (FPR)** | &lt; {FPR_TARGET * 100:.0f}% on clean pictures | **{m['false_positive_rate'] * 100:.1f}%** ({m['false_positives']}/{m['clean_expected']}) | {fmark} |",
        f"| **Unverified pictures** (a stage did not run) | 0 | **{m['unverified']}** | {'✅ none' if m['unverified'] == 0 else '❌ not counted as clean or missed'} |",
    ]


def run_calibration(
    limit: int = 0,
    enable_vlm: bool = False,
    data_labels_path: str = "tests/data/anatomy_labels.json",
    images_dir: str = "output/anatomy_labels",
    video_path: Optional[str] = None,
    output_report_path: str = "docs/quality_inspector/BENCHMARK_CALIBRATION_REPORT.md",
    label_people: bool = False,
) -> Dict[str, Any]:
    labels_file = Path(data_labels_path).resolve()
    img_dir = Path(images_dir).resolve()
    if not labels_file.is_file():
        raise FileNotFoundError(f"Labels file not found: {labels_file}")

    entries = json.loads(labels_file.read_text(encoding="utf-8"))
    if limit > 0:
        entries = entries[:limit]

    inspector = ImageInspector(InspectorConfig(enable_vlm=enable_vlm))

    rows: List[Dict[str, Any]] = []
    detailed_results: List[Dict[str, Any]] = []
    latencies: List[float] = []

    logger.info("Running calibration across %d labelled pictures (enable_vlm=%s, label_people=%s)...", len(entries), enable_vlm, label_people)

    for i, entry in enumerate(entries, 1):
        file_path = img_dir / entry["file"]
        if not file_path.is_file():
            logger.warning("Image %s not found on disk, skipping.", entry["file"])
            continue

        t0 = time.monotonic()
        decision = inspector.inspect(
            file_path,
            prompt=entry.get("prompt", ""),
            expected_people=entry.get("people") if label_people else None,
        )
        elapsed = time.monotonic() - t0
        latencies.append(elapsed)

        # Only confirmed (non-minor) findings count as a detection; a minor "suspected" flag is reported but never redraws anything.
        detected = [d.category for d in decision.defects if d.severity != "minor"]
        row = {"expected": entry.get("expected") or [], "detected": detected, "unverified": bool(decision.incomplete)}
        rows.append(row)
        detailed_results.append({
            "id": entry["id"],
            "expected_defects": row["expected"],
            "detected_defects": [d.category for d in decision.defects],
            "overall_score": decision.overall_score,
            "status": decision.status,
            "incomplete": decision.incomplete,
            "elapsed_ms": round(elapsed * 1000, 1),
        })
        if i % 10 == 0 or i == len(entries):
            logger.info("Progress: %d/%d", i, len(entries))

    metrics = score_results(rows, enable_vlm)
    avg_latency = (sum(latencies) / len(latencies)) if latencies else 0.0
    total_images = len(rows)

    # Video: a single stability measurement on one (clean) clip. It says nothing about recall on defective video.
    video_benchmark_metrics = None
    if video_path:
        vid_p = Path(video_path).resolve()
        if vid_p.is_file():
            logger.info("Running video temporal benchmark on %s...", vid_p)
            vid_decision = TemporalVideoInspector().inspect_video(vid_p)
            video_benchmark_metrics = {
                "file": vid_p.name,
                "duration_sec": vid_decision.duration_sec,
                "total_frames": vid_decision.total_frames,
                "overall_score": vid_decision.overall_score,
                "status": vid_decision.status,
                "temporal_defects": len(vid_decision.defects),
                "incomplete": vid_decision.incomplete,
                "elapsed_sec": vid_decision.seconds,
            }

    report_data = {**metrics, "total_images": total_images, "avg_latency_ms": round(avg_latency * 1000, 1), "video_benchmark": video_benchmark_metrics}

    out_p = Path(output_report_path).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    md = [
        "# AI Visual Quality Inspector — Reliability & Calibration Benchmark Report",
        "",
        f"- **Date**: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- **Dataset**: `tests/data/anatomy_labels.json` ({total_images} labelled pictures: {metrics['defect_expected']} with a labelled defect, {metrics['clean_expected']} clean, "
        f"{metrics['unverified']} unverified), agent-labelled, small",
        f"- **VLM enabled in this run**: `{enable_vlm}`" + ("" if enable_vlm else "  (**CPU stage only: semantic defects such as extra hands are invisible to it**)"),
        f"- **Labelled people count given to the inspector**: `{label_people}`",
        "",
        "## 1. Executive Performance Summary",
        "",
        "| Metric | Target | Measured | Verdict |",
        "|---|---|---|---|",
        *render_gate_rows(metrics),
        f"| **Mean latency per picture** | informational | **{avg_latency * 1000:.0f} ms** | n/a |",
        "",
        "## 2. Image Confusion Matrix & Ground-Truth Evaluation",
        "",
        "A hit is a defect of the expected kind. Minor (suspected) flags are listed in the breakdown but do not count as detections.",
        "",
        "```",
        "               Defective (Actual)    Clean (Actual)",
        f"Detected (Pos)        {metrics['true_positives']:<10}          {metrics['false_positives']:<10}",
        f"Clean    (Neg)        {metrics['false_negatives']:<10}          {metrics['true_negatives']:<10}",
        f"Unverified            {'(counted apart)':<28}{metrics['unverified']}",
        "```",
        "",
        f"- Overall recall (any labelled kind): **{metrics['recall_tpr'] * 100:.1f}%** ({metrics['true_positives']}/{metrics['defect_expected']})",
        "- Recall by kind: " + (", ".join(f"`{k}` {v * 100:.0f}%" for k, v in metrics["recall_by_kind"].items()) or "n/a"),
        f"- Gate: **{metrics['recall_gate']}**",
    ]

    if video_benchmark_metrics:
        v = video_benchmark_metrics
        md.extend([
            "",
            "## 3. Video Temporal Consistency Benchmark",
            "",
            f"One clip, `{v['file']}` ({v['total_frames']} frames, {v['duration_sec']:.1f} s), inspected on CPU in {v['elapsed_sec']} s. "
            "**It measures false alarms on one clean clip only; there is no labelled defective video, so video recall is UNMEASURED.**",
            "",
            "| Video metric | Measured |",
            "|---|---|",
            f"| Temporal defects found | {v['temporal_defects']} |",
            f"| Score / status | {v['overall_score']:.1f} / `{v['status']}` |",
            f"| Stages that did not run | {'; '.join(v['incomplete']) if v['incomplete'] else 'none'} |",
        ])

    md.extend([
        "",
        "## 4. Detailed Sample Breakdown",
        "",
        "| Sample ID | Expected | Detected (incl. minor) | Score | Status | Incomplete |",
        "|---|---|---|---|---|---|",
    ])
    for item in detailed_results:
        exp = ", ".join(item["expected_defects"]) or "Clean"
        det = ", ".join(item["detected_defects"]) or "None"
        inc = "; ".join(item["incomplete"]) or ""
        md.append(f"| `{item['id']}` | {exp} | {det} | {item['overall_score']:.1f} | `{item['status']}` | {inc} |")

    md.extend([
        "",
        "## 5. Architectural Verification & Commercial Monetization",
        "- Face stage: YuNet and SFace (Apache 2.0); pose: DWPose (Apache 2.0, ONNX); inpaint checkpoint: Animagine XL (CreativeML Open RAIL++-M). InsightFace antelopev2 and Qwen Image 2.1 are not used (non-commercial).",
        "- The CPU stage runs in ONNX Runtime / OpenCV on CPU (no GPU memory). The VLM stage uses Ollama and does use GPU memory.",
        "- Source assets are never mutated; repaired images and videos are written to new UUID-tagged files.",
    ])
    out_p.write_text("\n".join(md), encoding="utf-8")
    logger.info("Calibration report generated: %s", out_p)
    return report_data


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Run Visual Quality Inspector Calibration Benchmark")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of images evaluated (0 = all)")
    parser.add_argument("--vlm", action="store_true", help="Enable the Ollama VLM stage (needed to measure recall on extra hands)")
    parser.add_argument("--video", type=str, default="output/bench_cpu.mp4", help="Path to video sequence for temporal benchmark")
    parser.add_argument("--label-people", action="store_true", help="Give the labelled people count to the inspector (debugging only)")
    args = parser.parse_args()

    results = run_calibration(limit=args.limit, enable_vlm=args.vlm, video_path=args.video, label_people=args.label_people)
    print("\nBenchmark Results:")
    print(json.dumps(results, indent=2))
