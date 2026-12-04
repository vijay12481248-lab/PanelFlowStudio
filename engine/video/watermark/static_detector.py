"""Automated static watermark and logo detector using temporal variance and persistent gradient analysis.

Detects static broadcast bugs, station watermarks, promotional stamps, and semi-transparent overlays:
- Opaque static overlays have near-zero temporal pixel standard deviation and persistent edges.
- Semi-transparent static overlays have persistent directional spatial gradients across changing backgrounds.
"""
from __future__ import annotations

from pathlib import Path
from typing import List
import cv2
import numpy as np

from engine.video.watermark.models import DetectionCandidate, WatermarkBoundingBox


def detect_static_watermarks(
    video_path: str | Path,
    num_samples: int = 150,
    max_candidates: int = 5,
    min_area_px: int = 200,
    max_area_ratio: float = 0.12,
    temporal_variance_threshold: float = 8.0,
) -> List[DetectionCandidate]:
    """
    Scans a video for stationary watermarks or logos (both opaque and semi-transparent)
    using temporal variance mapping combined with persistent directional gradient analysis.
    """
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Unable to open video: {video_path}")

    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)

        if total_frames <= 1 or width <= 0 or height <= 0:
            return []

        sample_step = max(1, total_frames // num_samples)
        gray_frames: list[np.ndarray] = []
        gx_frames: list[np.ndarray] = []
        gy_frames: list[np.ndarray] = []
        frame_indices: list[int] = []

        idx = 0
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break
            if idx % sample_step == 0:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                gray_f = gray.astype(np.float32)
                gray_frames.append(gray_f)
                gx_frames.append(cv2.Sobel(gray_f, cv2.CV_32F, 1, 0, ksize=3))
                gy_frames.append(cv2.Sobel(gray_f, cv2.CV_32F, 0, 1, ksize=3))
                frame_indices.append(idx)
                if len(gray_frames) >= num_samples:
                    break
            idx += 1

        if len(gray_frames) < 3:
            return []

        stack = np.stack(gray_frames, axis=0)  # (N, H, W)
        gx_stack = np.stack(gx_frames, axis=0)
        gy_stack = np.stack(gy_frames, axis=0)

        # 1. Opaque static score: persistent edges with low temporal standard deviation
        std_map = np.std(stack, axis=0)
        mean_img = np.mean(stack, axis=0).astype(np.uint8)
        edges = cv2.Canny(mean_img, 50, 150).astype(np.float32) / 255.0
        opaque_score = edges * np.maximum(0.0, 1.0 - (std_map / max(temporal_variance_threshold, 1.0)))
        norm_opaque = cv2.normalize(opaque_score, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        _, opaque_mask = cv2.threshold(norm_opaque, 40, 255, cv2.THRESH_BINARY)

        # 2. Semi-transparent & opaque persistent-gradient score:
        #    grad(I_t) = (1 - alpha) * grad(B_t) + grad(alpha * W)
        #    Median gradient isolates constant overlay edges even when background moves underneath.
        med_gx = np.median(gx_stack, axis=0)
        med_gy = np.median(gy_stack, axis=0)
        pgrad = np.hypot(med_gx, med_gy)
        cx = np.abs(np.mean(gx_stack, axis=0)) / (np.mean(np.abs(gx_stack), axis=0) + 1e-3)
        cy = np.abs(np.mean(gy_stack, axis=0)) / (np.mean(np.abs(gy_stack), axis=0) + 1e-3)
        grad_score = pgrad * np.maximum(cx, cy)
        grad_mask = (grad_score > 14.0).astype(np.uint8) * 255

        binary_mask = cv2.bitwise_or(opaque_mask, grad_mask)

        # Morphological bridge to connect text / emblem characters
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (11, 7))
        connected = cv2.morphologyEx(binary_mask, cv2.MORPH_CLOSE, kernel)
        connected = cv2.morphologyEx(connected, cv2.MORPH_DILATE, kernel)

        contours, _ = cv2.findContours(connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        frame_area = width * height
        candidates: List[DetectionCandidate] = []

        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < min_area_px or area > (frame_area * max_area_ratio):
                continue

            x, y, w, h = cv2.boundingRect(cnt)

            is_near_corner_or_edge = (
                x < width * 0.25 or (x + w) > width * 0.75 or
                y < height * 0.25 or (y + h) > height * 0.75
            )
            position_multiplier = 1.2 if is_near_corner_or_edge else 0.8

            box_std = float(np.mean(std_map[y:y+h, x:x+w]))
            std_confidence = max(0.0, min(1.0, 1.0 - (box_std / (temporal_variance_threshold * 2.0))))

            box_grad = grad_score[y:y+h, x:x+w]
            peak_grad = float(np.percentile(box_grad, 95)) if box_grad.size > 0 else 0.0
            grad_confidence = max(0.0, min(1.0, peak_grad / 60.0))

            confidence = min(1.0, max(std_confidence, grad_confidence) * position_multiplier)

            if confidence >= 0.35:
                det_type = "temporal_variance" if std_confidence >= grad_confidence else "persistent_gradient"
                candidates.append(DetectionCandidate(
                    box=WatermarkBoundingBox(x=x, y=y, width=w, height=h),
                    confidence=round(confidence, 3),
                    detection_type=det_type,
                    sample_frame_sec=round(float(frame_indices[len(frame_indices) // 2]) / fps, 2),
                    label="Stationary Logo / Watermark",
                ))

        candidates.sort(key=lambda c: c.confidence, reverse=True)
        return candidates[:max_candidates]

    finally:
        cap.release()
