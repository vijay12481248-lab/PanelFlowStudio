"""Objective pose-adherence scoring: YOLOX person detect -> DWPose keypoints -> PCK vs target skeleton.

Pipeline mirrors comfyui_controlnet_aux's DWPoseEstimator (yzd-v ONNX pair, Apache-2.0):
person box from yolox_l.onnx, padded crop affine-resized to 288x384, dw-ll_ucoco_384.onnx
(raw 0-255 input - normalization is baked into the graph; verified by logit spread), SimCC
softmax decode of COCO-133 (body-18 subset used here).

Score: after aligning pelvis translation and normalizing by torso length (neck->pelvis),
PCK@0.2 = fraction of the 14 body keypoints within 0.2 torso-lengths of the target, plus
mean normalized error. Also emits an overlay PNG per image for visual QA.

Usage:
  .venv\\Scripts\\python.exe tools\\model_benchmark\\pose_score.py --results tools\\model_benchmark\\results\\run1_pose
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw

HERE = Path(__file__).parent
DWP_DIR = HERE / "assets" / "dwpose"
BODY_IDX = list(range(14))  # COCO-18 body subset (DW133 first 18 are COCO body/face order-compatible for 0..13)
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (1, 5), (5, 6), (6, 7), (1, 8), (8, 9), (9, 10),
         (1, 11), (11, 12), (12, 13), (8, 11)]


def nms(boxes: np.ndarray, scores: np.ndarray, iou_thr: float = 0.5) -> list[int]:
    order = scores.argsort()[::-1]
    keep = []
    while len(order):
        i = order[0]
        keep.append(i)
        if len(order) == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(boxes[i][0], boxes[rest][:, 0]); yy1 = np.maximum(boxes[i][1], boxes[rest][:, 1])
        xx2 = np.minimum(boxes[i][2], boxes[rest][:, 2]); yy2 = np.minimum(boxes[i][3], boxes[rest][:, 3])
        inter = np.maximum(0, xx2 - xx1) * np.maximum(0, yy2 - yy1)
        area_i = (boxes[i][2] - boxes[i][0]) * (boxes[i][3] - boxes[i][1])
        area_r = (boxes[rest][:, 2] - boxes[rest][:, 0]) * (boxes[rest][:, 3] - boxes[rest][:, 1])
        iou = inter / np.maximum(area_i + area_r - inter, 1e-9)
        order = rest[iou < iou_thr]
    return keep


class PoseScorer:
    def __init__(self):
        self.det = ort.InferenceSession(str(DWP_DIR / "yolox_l.onnx"), providers=["CPUExecutionProvider"])
        self.pose = ort.InferenceSession(str(DWP_DIR / "dw-ll_ucoco_384.onnx"), providers=["CPUExecutionProvider"])

    def detect_person(self, img: Image.Image) -> tuple[float, float, float, float] | None:
        """YOLOX-L person box. Verified decode (probe_yolox3): ImageNet-normalized input,
        anchor-free grid decode over strides 8/16/32, obj*cls already sigmoided by the graph."""
        w0, h0 = img.size
        size = 640
        scale = min(size / w0, size / h0)
        canvas = Image.new("RGB", (size, size), (114, 114, 114))
        canvas.paste(img.resize((int(w0 * scale), int(h0 * scale)), Image.BILINEAR), (0, 0))
        base = np.asarray(canvas).astype(np.float32)
        mean = np.array([123.675, 116.28, 103.53], dtype=np.float32)
        std = np.array([58.395, 57.12, 57.375], dtype=np.float32)
        x = ((base - mean) / std).transpose(2, 0, 1)[None]
        o = self.det.run(None, {self.det.get_inputs()[0].name: x})[0][0].copy()
        rows = []
        start = 0
        for stride in (8, 16, 32):
            feat = size // stride
            block = o[start:start + feat * feat].copy()
            gx = np.tile(np.arange(feat), feat)
            gy = np.repeat(np.arange(feat), feat)
            block[:, 0] = (block[:, 0] + gx) * stride
            block[:, 1] = (block[:, 1] + gy) * stride
            block[:, 2] = np.exp(np.clip(block[:, 2], -10, 10)) * stride
            block[:, 3] = np.exp(np.clip(block[:, 3], -10, 10)) * stride
            rows.append(block)
            start += feat * feat
        dec = np.concatenate(rows)
        score = dec[:, 4] * dec[:, 5]  # person class 0
        cand = np.where(score > 0.25)[0]
        if len(cand) == 0:
            return None
        boxes = np.stack([dec[cand, 0] - dec[cand, 2] / 2, dec[cand, 1] - dec[cand, 3] / 2,
                          dec[cand, 0] + dec[cand, 2] / 2, dec[cand, 1] + dec[cand, 3] / 2], axis=1) / scale
        keep = nms(boxes, score[cand])
        best = boxes[keep[0]]
        return (float(np.clip(best[0], 0, w0)), float(np.clip(best[1], 0, h0)),
                float(np.clip(best[2], 0, w0)), float(np.clip(best[3], 0, h0)))

    def keypoints(self, img: Image.Image) -> np.ndarray | None:
        box = self.detect_person(img)
        if box is None:
            return None
        x1, y1, x2, y2 = box
        w0, h0 = img.size
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        bw, bh = (x2 - x1) * 1.25, (y2 - y1) * 1.25
        # fit crop into 288x384 aspect with padding (mmpose-style top-down transform, approx)
        target_ar = 288 / 384
        if bw / bh > target_ar:
            bh = bw / target_ar
        else:
            bw = bh * target_ar
        cx1, cy1 = cx - bw / 2, cy - bh / 2
        crop = Image.new("RGB", (int(bw) + 2, int(bh) + 2), (0, 0, 0))
        src = img.crop((int(max(cx1, 0)), int(max(cy1, 0)), int(min(cx1 + bw, w0)), int(min(cy1 + bh, h0))))
        crop.paste(src, (int(max(cx1, 0) - cx1), int(max(cy1, 0) - cy1)))
        resized = crop.resize((288, 384), Image.BILINEAR)
        x = np.asarray(resized).astype(np.float32).transpose(2, 0, 1)[None]  # raw 0-255
        simcc_x, simcc_y = self.pose.run(None, {self.pose.get_inputs()[0].name: x})

        def soft(vals: np.ndarray) -> float:
            e = np.exp(vals - vals.max())
            return float((e * np.arange(len(vals))).sum() / e.sum())

        pts = []
        for k in range(133):
            bx = soft(simcc_x[0, k]) / 2.0  # undo simcc split factor 2 -> crop px (288 wide)
            by = soft(simcc_y[0, k]) / 2.0  # -> crop px (384 tall)
            pts.append((cx1 + bx / 288 * bw, cy1 + by / 384 * bh))
        return np.array(pts[:18])

    @staticmethod
    def score(detected: np.ndarray, target_norm: list[list[float]], img_size: tuple[int, int]) -> dict:
        w, h = img_size
        target = np.array(target_norm[:14], dtype=np.float64) * [w, h]
        det = detected[:14].astype(np.float64)

        def pelvis(p):
            return (p[8] + p[11]) / 2

        def torso(p):
            return float(np.linalg.norm(p[1] - pelvis(p))) or 1.0

        # align: translate det pelvis onto target pelvis, scale by torso ratio
        det_aligned = (det - pelvis(det)) * (torso(target) / torso(det)) + pelvis(target)
        errs = np.linalg.norm(det_aligned - target, axis=1) / torso(target)
        return {"pck02": float((errs < 0.2).mean()), "mean_norm_err": float(errs.mean()),
                "per_keypoint_err": [round(float(e), 3) for e in errs]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", type=Path, required=True, help="benchmark results dir (workflow subdirs inside)")
    ap.add_argument("--poses", type=Path, default=HERE / "poses.json")
    args = ap.parse_args()

    poses = {p["id"]: p["keypoints"] for p in json.loads(args.poses.read_text(encoding="utf-8"))["poses"]}
    scorer = PoseScorer()
    overlay_root = args.results / "pose_overlays"
    rows = []
    for workflow_dir in sorted(p for p in args.results.iterdir() if p.is_dir() and (p / "x").exists() is False):
        if workflow_dir.name.startswith("_") or workflow_dir.name == "pose_overlays":
            continue
        for png in sorted(workflow_dir.glob("*.png")):
            pose_id = png.name.rsplit("_s", 1)[0]
            if pose_id not in poses:
                continue
            img = Image.open(png).convert("RGB")
            det = scorer.keypoints(img)
            if det is None:
                row = {"workflow": workflow_dir.name, "pose": pose_id, "detected": False, "pck02": 0.0}
            else:
                s = scorer.score(det, poses[pose_id], img.size)
                row = {"workflow": workflow_dir.name, "pose": pose_id, "detected": True, **s}
                ov = img.copy(); d = ImageDraw.Draw(ov)
                tgt = np.array(poses[pose_id]) * list(img.size)
                for a, b in BONES:
                    d.line([tuple(det[a]), tuple(det[b])], fill=(255, 255, 0), width=3)
                    d.line([tuple(tgt[a]), tuple(tgt[b])], fill=(0, 255, 255), width=1)
                (overlay_root / workflow_dir.name).mkdir(parents=True, exist_ok=True)
                ov.save(overlay_root / workflow_dir.name / png.name)
            rows.append(row)
            print(f"{row['workflow']}/{row['pose']}: detected={row['detected']} pck02={row['pck02']:.3f} "
                  f"{('mean_err=' + format(row['mean_norm_err'], '.3f')) if row['detected'] else ''}", flush=True)

    summary: dict[str, dict] = {}
    for r in rows:
        agg = summary.setdefault(r["workflow"], {"n": 0, "detected": 0, "pck02_sum": 0.0})
        agg["n"] += 1; agg["detected"] += int(r["detected"]); agg["pck02_sum"] += r["pck02"]
    for wf, agg in summary.items():
        agg["mean_pck02"] = round(agg["pck02_sum"] / max(agg["n"], 1), 4)
        print(f"SUMMARY {wf}: mean PCK@0.2={agg['mean_pck02']} over {agg['n']} poses (detected {agg['detected']})")
    out = args.results / "pose_scores.json"
    out.write_text(json.dumps({"rows": rows, "summary": summary}, indent=1), encoding="utf-8")
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
