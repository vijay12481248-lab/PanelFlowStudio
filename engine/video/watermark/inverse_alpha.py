"""Inverse alpha-blending engine for transparent / semi-opaque video watermarks.

Restores the authentic original background pixels mathematically using:
    B = (I - alpha * W) / (1 - alpha)
where:
    I = observed watermarked frame
    B = clean original background to recover
    W = watermark overlay graphic / color
    alpha = watermark opacity mask in [0, 1)

For semi-transparent watermarks, this achieves exact mathematical recovery
with zero blur and without needing any neural network.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple
import numpy as np
import cv2


@dataclass
class AlphaWatermarkProfile:
    """Estimated spatial silhouette, opacity, and color of a stationary watermark inside a bounding box."""

    mask_box: np.ndarray        # uint8 (bh, bw): 255 at watermark pixels, 0 at clean background
    alpha_map: np.ndarray       # float32 (bh, bw): per-pixel opacity in [0.0, 0.99]
    watermark_color: np.ndarray # float32 (bh, bw, 3): estimated overlay BGR color
    rim_box: np.ndarray         # uint8 (bh, bw): thin perimeter band for anti-alias / ringing cleanup
    median_alpha: float         # median opacity on core watermark pixels
    ambient_std: float          # temporal std of clean background around the box
    is_translucent: bool        # True when inverse-alpha yields crisp recovery (0.04 < alpha <= 0.72)


def restore_inverse_alpha_patch(
    patch: np.ndarray,
    alpha_mask: np.ndarray,
    watermark_color: np.ndarray | Tuple[int, int, int] = (255, 255, 255),
    max_alpha: float = 0.95,
    rim_mask: Optional[np.ndarray] = None,
) -> np.ndarray:
    """
    Invert the alpha blending equation on an image patch (H, W, 3).

    Args:
        patch: uint8 RGB/BGR patch of shape (H, W, 3).
        alpha_mask: float32 mask of shape (H, W) or (H, W, 1) in [0.0, 1.0].
        watermark_color: RGB/BGR tuple or (H, W, 3) array representing watermark color.
        max_alpha: Cap on alpha to avoid division-by-zero on fully opaque pixels.
        rim_mask: Optional uint8 (H, W) thin perimeter mask (1-2px) to clean compression ringing.

    Returns:
        Cleaned uint8 patch with original background restored.
    """
    if patch.dtype != np.uint8:
        patch = np.clip(patch, 0, 255).astype(np.uint8)

    patch_float = patch.astype(np.float32)

    if alpha_mask.ndim == 2:
        alpha_mask = alpha_mask[:, :, np.newaxis]
    alpha_clamped = np.clip(alpha_mask.astype(np.float32), 0.0, max_alpha)

    if isinstance(watermark_color, (tuple, list)):
        w_color = np.array(watermark_color, dtype=np.float32).reshape(1, 1, 3)
    else:
        w_color = watermark_color.astype(np.float32)
        if w_color.ndim == 2:
            w_color = w_color[:, :, np.newaxis]

    numerator = patch_float - (alpha_clamped * w_color)
    denominator = 1.0 - alpha_clamped
    clean_background = numerator / np.maximum(denominator, 1e-4)

    # Preserve pixels with negligible alpha byte-for-byte
    restored = np.where(alpha_clamped > 0.02, np.clip(clean_background, 0.0, 255.0), patch_float)
    out = restored.astype(np.uint8)

    if rim_mask is not None and np.count_nonzero(rim_mask) > 0:
        out = cv2.inpaint(out, rim_mask, inpaintRadius=2, flags=cv2.INPAINT_TELEA)

    return out


def estimate_alpha_and_watermark_from_frames(
    frames_in_box: list[np.ndarray],
    context_border_px: int = 8,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Analytically estimate alpha mask and watermark color from a sequence of temporal frames
    where the watermark is static while the background changes underneath.

    Uses temporal variance decomposition:
        std(I) = (1 - alpha) * std(B)
        => alpha = 1 - (std(I) / std(B_ambient))
    """
    if not frames_in_box:
        raise ValueError("At least one frame patch is required for alpha estimation")

    stack = np.stack(frames_in_box, axis=0).astype(np.float32)
    n_frames, h, w, c = stack.shape

    if n_frames < 2:
        alpha_mask = np.full((h, w, 1), 0.5, dtype=np.float32)
        w_color = np.full((h, w, 3), 255.0, dtype=np.float32)
        return alpha_mask, w_color

    temporal_std = np.std(stack, axis=0)
    gray_std = np.mean(temporal_std, axis=-1, keepdims=True)

    cb = max(1, min(context_border_px, h // 3, w // 3))
    border_pixels = np.concatenate([
        gray_std[:cb, :].flatten(),
        gray_std[-cb:, :].flatten(),
        gray_std[:, :cb].flatten(),
        gray_std[:, -cb:].flatten(),
    ])
    ambient_std = max(float(np.median(border_pixels)), 1.0)

    ratio = gray_std / ambient_std
    alpha_est = 1.0 - ratio
    alpha_mask = np.clip(alpha_est, 0.0, 0.92).astype(np.float32)

    alpha_2d = alpha_mask[:, :, 0]
    alpha_cleaned = cv2.GaussianBlur(alpha_2d, (5, 5), 1.0)
    alpha_mask = alpha_cleaned[:, :, np.newaxis]

    temporal_mean = np.mean(stack, axis=0)
    border_mean = np.array([
        np.median(stack[:, :cb, :, i]) for i in range(c)
    ], dtype=np.float32)

    watermark_color = np.zeros_like(temporal_mean)
    for i in range(c):
        num = temporal_mean[:, :, i] - (1.0 - alpha_mask[:, :, 0]) * border_mean[i]
        den = np.maximum(alpha_mask[:, :, 0], 0.05)
        watermark_color[:, :, i] = np.clip(num / den, 0.0, 255.0)

    return alpha_mask, watermark_color


def estimate_watermark_profile_from_frames(
    window_frames: list[np.ndarray],
    rel_x: int,
    rel_y: int,
    box_w: int,
    box_h: int,
) -> AlphaWatermarkProfile:
    """
    Computes a high-precision spatial silhouette, per-pixel opacity map, and watermark color
    from sampled window frames across the video.

    1. Isolates the exact watermark contour inside the user's bounding box via persistent
       signed spatial gradients (leaving unrelated clean background pixels untouched).
    2. Estimates clean background B_tilde inside the contour for each sampled frame, weighting
       uniform-background frames highest, and solves shared-alpha / per-pixel color.
    3. Refines exact 1-parameter alpha while keeping the 2-3px anti-aliased perimeter ring
       separate so interior plateau smoothing never darkens anti-aliased edges.
    """
    if not window_frames:
        raise ValueError("At least one window frame is required")

    stack = np.stack(window_frames, axis=0).astype(np.float32)  # (T, Hw, Ww, 3)
    T, Hw, Ww, _ = stack.shape
    rx = max(0, min(Ww - 1, rel_x))
    ry = max(0, min(Hw - 1, rel_y))
    bw = max(1, min(box_w, Ww - rx))
    bh = max(1, min(box_h, Hw - ry))

    empty_mask = np.zeros((bh, bw), dtype=np.uint8)
    empty_alpha = np.zeros((bh, bw), dtype=np.float32)
    empty_w = np.full((bh, bw, 3), 255.0, dtype=np.float32)

    if T < 3:
        return AlphaWatermarkProfile(
            mask_box=np.full((bh, bw), 255, dtype=np.uint8),
            alpha_map=empty_alpha,
            watermark_color=empty_w,
            rim_box=empty_mask,
            median_alpha=0.0,
            ambient_std=0.0,
            is_translucent=False,
        )

    # 1. Measure background variation outside the bounding box
    t_std = np.std(stack, axis=0).mean(axis=-1)
    border_mask = np.ones((Hw, Ww), dtype=bool)
    border_mask[ry : ry + bh, rx : rx + bw] = False
    ambient_std = float(np.median(t_std[border_mask])) if np.any(border_mask) else float(np.median(t_std))

    # 2. Persistent directional gradients isolate stationary overlay edges across changing backgrounds
    grays = np.mean(stack, axis=-1)
    gxs = np.array([cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3) for g in grays])
    gys = np.array([cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3) for g in grays])
    med_gx = np.median(gxs, axis=0)
    med_gy = np.median(gys, axis=0)
    pgrad = np.hypot(med_gx, med_gy)
    cx = np.abs(np.mean(gxs, axis=0)) / (np.mean(np.abs(gxs), axis=0) + 1e-3)
    cy = np.abs(np.mean(gys, axis=0)) / (np.mean(np.abs(gys), axis=0) + 1e-3)
    grad_score = pgrad * np.maximum(cx, cy)

    box_gscore = grad_score[ry : ry + bh, rx : rx + bw]
    edge_bin = (box_gscore > 12.0).astype(np.uint8) * 255
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    edge_closed = cv2.morphologyEx(edge_bin, cv2.MORPH_CLOSE, k3)
    cnts, _ = cv2.findContours(edge_closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    mask_box = np.zeros((bh, bw), dtype=np.uint8)
    for c in cnts:
        if cv2.contourArea(c) >= 16:
            cv2.drawContours(mask_box, [c], -1, 255, thickness=-1)

    if np.count_nonzero(mask_box) == 0:
        # Check if temporal std dropped uniformly inside the box without sharp internal edges
        box_std = t_std[ry : ry + bh, rx : rx + bw]
        if ambient_std > 4.0:
            low_std = (box_std < ambient_std * 0.65).astype(np.uint8) * 255
            low_std = cv2.morphologyEx(low_std, cv2.MORPH_OPEN, k3)
            if np.count_nonzero(low_std) >= 16:
                mask_box = low_std

    if np.count_nonzero(mask_box) == 0 or ambient_std < 3.5:
        return AlphaWatermarkProfile(
            mask_box=mask_box,
            alpha_map=empty_alpha,
            watermark_color=empty_w,
            rim_box=empty_mask,
            median_alpha=0.0,
            ambient_std=ambient_std,
            is_translucent=False,
        )

    # 3. Estimate clean background inside mask_box on each frame, weighted by local ring smoothness
    win_mask = np.zeros((Hw, Ww), dtype=np.uint8)
    win_mask[ry : ry + bh, rx : rx + bw] = mask_box
    ring_out = cv2.dilate(win_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))) - win_mask
    ring_bool = ring_out > 0

    B_tilde = np.zeros((T, bh, bw, 3), dtype=np.float32)
    weights = np.zeros(T, dtype=np.float32)

    for t in range(T):
        f_u8 = np.clip(stack[t], 0, 255).astype(np.uint8)
        inpainted = cv2.inpaint(f_u8, win_mask, inpaintRadius=5, flags=cv2.INPAINT_TELEA).astype(np.float32)
        B_tilde[t] = inpainted[ry : ry + bh, rx : rx + bw]
        ring_vals = stack[t][ring_bool]
        ring_std = float(np.mean(np.std(ring_vals, axis=0))) if len(ring_vals) > 0 else 50.0
        weights[t] = 1.0 / (1.0 + (ring_std / 6.0) ** 2)

    weights = weights / (np.sum(weights) + 1e-8)
    I_box = stack[:, ry : ry + bh, rx : rx + bw, :]

    w_exp = weights[:, None, None, None]
    B_mean = np.sum(w_exp * B_tilde, axis=0, keepdims=True)
    I_mean = np.sum(w_exp * I_box, axis=0, keepdims=True)
    dB = B_tilde - B_mean
    dI = I_box - I_mean

    cov_BI = np.sum(w_exp * dB * dI, axis=(0, 3))
    var_B = np.sum(w_exp * dB * dB, axis=(0, 3)) + 1e-6
    s_map = np.clip(cov_BI / var_B, 0.0, 1.0)
    alpha_raw = np.clip(1.0 - s_map, 0.0, 0.99)
    b_map = I_mean[0] - s_map[:, :, None] * B_mean[0]

    core_eroded = cv2.erode(mask_box, k3, iterations=1)
    if np.count_nonzero(core_eroded) == 0:
        core_eroded = mask_box.copy()

    core_bool = (core_eroded > 0) & (alpha_raw > 0.06)
    W_map = np.zeros((bh, bw, 3), dtype=np.float32)
    if np.any(core_bool):
        W_core_raw = np.clip(b_map / np.maximum(alpha_raw[:, :, None], 0.06), 0.0, 255.0)
        W_med = np.median(W_core_raw[core_bool], axis=0)
        W_std = np.std(W_core_raw[core_bool], axis=0)
        if np.max(W_std) < 25.0:
            W_map[mask_box > 0] = W_med
        else:
            W_map[core_bool] = W_core_raw[core_bool]
            fringe = (mask_box > 0) & (~core_bool)
            if np.any(fringe):
                W_dil = cv2.dilate(W_map, np.ones((5, 5), np.uint8))
                W_map[fringe] = W_dil[fringe]
    else:
        W_map[mask_box > 0] = 255.0

    # 4. 1-parameter alpha refinement using stabilized W_map
    diff_WB = W_map[None, :, :, :] - B_tilde
    diff_IB = I_box - B_tilde
    num = np.sum(w_exp * diff_IB * diff_WB, axis=(0, 3))
    den = np.sum(w_exp * diff_WB * diff_WB, axis=(0, 3)) + 1e-6
    alpha_refined = np.clip(num / den, 0.0, 0.99)

    # Stabilize plateau alpha with normalized Gaussian smoothing while keeping anti-aliased edge separate
    k7 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    inner_eroded = cv2.erode(mask_box, k7, iterations=1) > 0
    if np.count_nonzero(inner_eroded) < 16:
        inner_eroded = (core_eroded > 0)
    if np.any(inner_eroded):
        plateau_med = float(np.median(alpha_refined[inner_eroded]))
        plateau_core = inner_eroded & (alpha_refined >= 0.88 * plateau_med)
    else:
        plateau_core = mask_box > 0

    core_f = plateau_core.astype(np.float32)
    if np.any(core_f > 0):
        num_s = cv2.GaussianBlur(alpha_refined * core_f, (9, 9), 2.5)
        den_s = np.maximum(cv2.GaussianBlur(core_f, (9, 9), 2.5), 1e-4)
        alpha_smooth = num_s / den_s
        alpha_refined[plateau_core] = alpha_smooth[plateau_core]

    alpha_refined[alpha_refined < 0.03] = 0.0
    alpha_refined[mask_box == 0] = 0.0

    # Thin perimeter band (anti-aliasing + H.264 Gibbs ringing just outside core)
    rim_outer = cv2.dilate(mask_box, k3, iterations=1)
    rim_box = ((rim_outer > 0) & (~plateau_core)).astype(np.uint8) * 255

    med_alpha = float(np.median(alpha_refined[plateau_core])) if np.any(plateau_core) else 0.0
    is_translucent = (0.04 < med_alpha <= 0.72) and (ambient_std >= 4.0)

    return AlphaWatermarkProfile(
        mask_box=mask_box,
        alpha_map=alpha_refined,
        watermark_color=W_map,
        rim_box=rim_box,
        median_alpha=med_alpha,
        ambient_std=ambient_std,
        is_translucent=is_translucent,
    )
