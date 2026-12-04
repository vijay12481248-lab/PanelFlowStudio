"""Flow-guided temporal inpainting engine for video watermark removal.

Implements windowed optical flow propagation + zero-blur exemplar texture synthesis:
1. Crops a localized context window around the watermark bounding box.
2. Flat-black passthrough: detects black intro/outro frames and bypasses inpainting.
3. Bidirectional DIS optical flow propagation with forward-backward consistency check
   and scene-cut protection: warps real background pixels from neighboring frames.
4. Criminisi exemplar-based patch synthesis fallback: copies crisp surrounding patches
   along strong linear isophotes (zero blur, preserves grain, cracks, and sharp edges).
5. Soft-edge feathered compositing: smoothly pastes the cleaned window back onto the source frame.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple
import cv2
import numpy as np

from engine.video.watermark.models import WatermarkBoundingBox


class FlowInpainter:
    def __init__(
        self,
        box: WatermarkBoundingBox,
        feather_px: int = 3,
        context_margin_px: int = 32,
        models_dir: Optional[Path] = None,
        precise_mask: Optional[np.ndarray] = None,
    ):
        self.box = box
        self.feather_px = max(0, min(feather_px, 16))
        self.context_margin_px = max(8, min(context_margin_px, 128))
        self.models_dir = models_dir
        self.precise_mask = precise_mask

    def is_flat_black(self, patch: np.ndarray, threshold: float = 3.5) -> bool:
        """Detect pure black or fade-to-black frames to avoid AI hallucination or drift."""
        return float(np.mean(patch)) < threshold and float(np.std(patch)) < threshold

    def compute_window(self, frame_w: int, frame_h: int) -> Tuple[WatermarkBoundingBox, np.ndarray]:
        """
        Calculates the expanded window box and the local watermark mask within that window.

        Returns:
            Tuple of (window_box, local_mask) where local_mask is (H_w, W_w) uint8 with 255 at watermark.
        """
        window_box = self.box.expand(self.context_margin_px, frame_w, frame_h)
        local_mask = np.zeros((window_box.height, window_box.width), dtype=np.uint8)

        rel_x = self.box.x - window_box.x
        rel_y = self.box.y - window_box.y

        if (
            self.precise_mask is not None
            and self.precise_mask.shape[:2] == (self.box.height, self.box.width)
            and np.count_nonzero(self.precise_mask) > 0
        ):
            local_mask[rel_y : rel_y + self.box.height, rel_x : rel_x + self.box.width] = (
                (self.precise_mask > 0).astype(np.uint8) * 255
            )
        else:
            local_mask[rel_y : rel_y + self.box.height, rel_x : rel_x + self.box.width] = 255

        return window_box, local_mask

    def warp_pixels_via_optical_flow(
        self,
        target_patch: np.ndarray,
        source_patch: np.ndarray,
        target_mask: np.ndarray,
        source_mask: np.ndarray,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Warps valid (unmasked) pixels from source_patch into target_patch along optical flow vectors.
        Uses DIS optical flow (with Farneback fallback for tiny patches) and forward-backward
        consistency verification so mismatched motion never smears across object boundaries.
        """
        h, w = target_patch.shape[:2]
        if np.count_nonzero(target_mask) == 0:
            return target_patch.copy(), target_mask.copy()

        gray_target = cv2.cvtColor(target_patch, cv2.COLOR_BGR2GRAY)
        gray_source = cv2.cvtColor(source_patch, cv2.COLOR_BGR2GRAY)

        if h >= 32 and w >= 32 and hasattr(cv2, "DISOpticalFlow_create"):
            dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
            flow_fwd = dis.calc(gray_target, gray_source, None)
            flow_bwd = dis.calc(gray_source, gray_target, None)
        else:
            flow_fwd = cv2.calcOpticalFlowFarneback(
                gray_target, gray_source, None,
                pyr_scale=0.5, levels=3, winsize=15,
                iterations=3, poly_n=5, poly_sigma=1.2, flags=0,
            )
            flow_bwd = cv2.calcOpticalFlowFarneback(
                gray_source, gray_target, None,
                pyr_scale=0.5, levels=3, winsize=15,
                iterations=3, poly_n=5, poly_sigma=1.2, flags=0,
            )

        # Flow completion: extrapolate surrounding background motion vectors across watermark holes
        # so the static watermark graphic does not anchor flow vectors to zero.
        if 0 < np.count_nonzero(target_mask) < (h * w):
            fu = cv2.inpaint(flow_fwd[:, :, 0].astype(np.float32), target_mask, inpaintRadius=7, flags=cv2.INPAINT_TELEA)
            fv = cv2.inpaint(flow_fwd[:, :, 1].astype(np.float32), target_mask, inpaintRadius=7, flags=cv2.INPAINT_TELEA)
            flow_fwd = np.stack([fu, fv], axis=-1)
        if 0 < np.count_nonzero(source_mask) < (h * w):
            bu = cv2.inpaint(flow_bwd[:, :, 0].astype(np.float32), source_mask, inpaintRadius=7, flags=cv2.INPAINT_TELEA)
            bv = cv2.inpaint(flow_bwd[:, :, 1].astype(np.float32), source_mask, inpaintRadius=7, flags=cv2.INPAINT_TELEA)
            flow_bwd = np.stack([bu, bv], axis=-1)

        grid_x, grid_y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        map_x = grid_x + flow_fwd[:, :, 0]
        map_y = grid_y + flow_fwd[:, :, 1]

        # Forward-backward flow consistency check
        bwd_u = cv2.remap(flow_bwd[:, :, 0], map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=1e4)
        bwd_v = cv2.remap(flow_bwd[:, :, 1], map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=1e4)
        fb_err = np.hypot(flow_fwd[:, :, 0] + bwd_u, flow_fwd[:, :, 1] + bwd_v)

        warped_source = cv2.remap(source_patch, map_x, map_y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        warped_source_mask = cv2.remap(
            source_mask, map_x, map_y, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=255
        )

        in_bounds = (map_x >= 0) & (map_x < w - 1) & (map_y >= 0) & (map_y < h - 1)
        donor_valid = (target_mask == 255) & (warped_source_mask == 0) & in_bounds & (fb_err < 2.5)

        result_patch = target_patch.copy()
        result_patch[donor_valid] = warped_source[donor_valid]

        remaining_mask = target_mask.copy()
        remaining_mask[donor_valid] = 0

        return result_patch, remaining_mask

    def exemplar_inpaint(
        self,
        img: np.ndarray,
        mask: np.ndarray,
        patch_size: int = 7,
    ) -> np.ndarray:
        """
        Zero-blur Criminisi exemplar-based texture and structure synthesis.
        Copies sharp real patches from the unmasked surrounding background,
        prioritizing strong linear edges (isophotes) so lines and textures continue cleanly.
        """
        hole = (mask > 0).astype(np.uint8)
        if np.count_nonzero(hole) == 0:
            return img.copy()

        result = img.copy()
        h, w = hole.shape
        patch_size = max(5, patch_size | 1)  # ensure odd
        half = patch_size // 2
        conf = (1 - hole).astype(np.float32)

        known = (1 - hole).astype(np.uint8)
        k_erode = np.ones((patch_size, patch_size), np.uint8)
        valid_centers = cv2.erode(known, k_erode)
        valid_centers[:half, :] = 0
        valid_centers[-half:, :] = 0
        valid_centers[:, :half] = 0
        valid_centers[:, -half:] = 0

        # Restrict candidate search ring near the hole for locality & speed
        ys_h, xs_h = np.where(hole > 0)
        hy1, hy2 = max(0, int(ys_h.min()) - 40), min(h, int(ys_h.max()) + 41)
        hx1, hx2 = max(0, int(xs_h.min()) - 40), min(w, int(xs_h.max()) + 41)
        ring_mask = np.zeros_like(valid_centers)
        ring_mask[hy1:hy2, hx1:hx2] = 1
        local_centers = valid_centers & ring_mask
        if np.count_nonzero(local_centers) >= 25:
            valid_centers = local_centers

        vy, vx = np.where(valid_centers > 0)
        if len(vy) == 0:
            return cv2.inpaint(img, mask, inpaintRadius=3, flags=cv2.INPAINT_TELEA)

        if len(vy) > 900:
            step = len(vy) // 900 + 1
            vy, vx = vy[::step], vx[::step]

        src_patches = np.empty((len(vy), patch_size, patch_size, 3), dtype=np.float32)
        for i, (cy, cx) in enumerate(zip(vy, vx)):
            src_patches[i] = img[cy - half : cy + half + 1, cx - half : cx + half + 1]

        # Tight work ROI around the hole for gradient & priority computation
        ry1, ry2 = max(0, int(ys_h.min()) - patch_size), min(h, int(ys_h.max()) + patch_size + 1)
        rx1, rx2 = max(0, int(xs_h.min()) - patch_size), min(w, int(xs_h.max()) + patch_size + 1)

        k3 = np.ones((3, 3), np.uint8)
        max_iters = int(np.count_nonzero(hole)) + 10
        iters = 0

        while np.any(hole) and iters < max_iters:
            iters += 1
            hole_roi = hole[ry1:ry2, rx1:rx2]
            front_roi = (hole_roi > 0) & (cv2.dilate(1 - hole_roi, k3) > 0)
            fy_r, fx_r = np.where(front_roi)
            if len(fy_r) == 0:
                break

            # Vectorized confidence & isophote priority over the tight ROI
            conf_map_roi = cv2.boxFilter(conf[ry1:ry2, rx1:rx2], -1, (patch_size, patch_size), normalize=True)
            gray_roi = cv2.cvtColor(result[ry1:ry2, rx1:rx2], cv2.COLOR_BGR2GRAY).astype(np.float32)
            known_roi = (1 - hole_roi).astype(np.float32)
            gx_roi = cv2.Sobel(gray_roi, cv2.CV_32F, 1, 0, ksize=3) * known_roi
            gy_roi = cv2.Sobel(gray_roi, cv2.CV_32F, 0, 1, ksize=3) * known_roi
            iso_x_roi = -cv2.boxFilter(gy_roi, -1, (patch_size, patch_size), normalize=False)
            iso_y_roi = cv2.boxFilter(gx_roi, -1, (patch_size, patch_size), normalize=False)
            nx_roi = cv2.Sobel(hole_roi.astype(np.float32), cv2.CV_32F, 1, 0, ksize=3)
            ny_roi = cv2.Sobel(hole_roi.astype(np.float32), cv2.CV_32F, 0, 1, ksize=3)

            nrm = np.hypot(nx_roi[fy_r, fx_r], ny_roi[fy_r, fx_r]) + 1e-6
            dot = np.abs(
                iso_x_roi[fy_r, fx_r] * (nx_roi[fy_r, fx_r] / nrm)
                + iso_y_roi[fy_r, fx_r] * (ny_roi[fy_r, fx_r] / nrm)
            )
            data = dot / (255.0 * patch_size * patch_size) + 0.01
            scores = conf_map_roi[fy_r, fx_r] * data
            best_f = int(np.argmax(scores))
            best_py = int(fy_r[best_f]) + ry1
            best_px = int(fx_r[best_f]) + rx1

            y1 = max(0, best_py - half)
            y2 = min(h, best_py + half + 1)
            x1 = max(0, best_px - half)
            x2 = min(w, best_px + half + 1)
            ph, pw = y2 - y1, x2 - x1
            oy1 = y1 - (best_py - half)
            ox1 = x1 - (best_px - half)

            target_p = result[y1:y2, x1:x2].astype(np.float32)
            known_p = (hole[y1:y2, x1:x2] == 0).astype(np.float32)[:, :, None]

            cand = src_patches[:, oy1 : oy1 + ph, ox1 : ox1 + pw, :]
            diff = cand - target_p[None, :, :, :]
            ssd = np.sum((diff * diff) * known_p[None, :, :, :], axis=(1, 2, 3))
            dist2 = ((vy - best_py) ** 2 + (vx - best_px) ** 2).astype(np.float32)
            best_idx = int(np.argmin(ssd + 0.05 * dist2))

            best_src = cand[best_idx].astype(np.uint8)
            fill_mask = hole[y1:y2, x1:x2] > 0
            result[y1:y2, x1:x2][fill_mask] = best_src[fill_mask]
            conf[y1:y2, x1:x2][fill_mask] = float(np.mean(conf[y1:y2, x1:x2]))
            hole[y1:y2, x1:x2] = 0

        return result

    def detect_and_restore_translucent_backdrop(
        self,
        window_patch: np.ndarray,
        rel_box: WatermarkBoundingBox,
    ) -> Tuple[np.ndarray, Optional[float], Optional[np.ndarray]]:
        """
        Detects any uniform translucent backdrop attenuation (e.g. black@0.4)
        using consistent ambient background columns and algebraically inverts it.
        Used only as a single-frame fallback when temporal sequences are unavailable.
        """
        h_win, w_win = window_patch.shape[:2]
        bx1 = max(0, min(w_win - 1, rel_box.x))
        by1 = max(0, min(h_win - 1, rel_box.y))
        bx2 = max(bx1 + 1, min(w_win, rel_box.x2))
        by2 = max(by1 + 1, min(h_win, rel_box.y2))

        margin_y = min(2, by1, h_win - by2)
        if margin_y < 1:
            return window_patch.copy(), None, None

        top_sample = np.median(window_patch[by1 - margin_y : by1, bx1:bx2], axis=0).astype(float)
        bot_sample = np.median(window_patch[by2 : by2 + margin_y, bx1:bx2], axis=0).astype(float)

        valid_cols = (np.mean(top_sample, axis=-1) > 15) & (np.mean(bot_sample, axis=-1) > 15)
        color_diff = np.linalg.norm(top_sample - bot_sample, axis=-1)
        consistent_cols = valid_cols & (color_diff < 25)

        patch = window_patch[by1:by2, bx1:bx2].astype(float)
        ambient_col = (top_sample + bot_sample) / 2.0

        ratio_map = np.mean(patch / np.maximum(ambient_col, 1.0), axis=-1)
        dark_mask = ratio_map < 0.88
        bright_mask = ratio_map > 1.15

        restored_patch = patch.copy()
        backdrop_ratio = None
        backdrop_mask = None

        if np.count_nonzero(consistent_cols) >= 3:
            consistent_ratios = ratio_map[:, consistent_cols]
            dark_ratios = consistent_ratios[(consistent_ratios > 0.15) & (consistent_ratios < 0.88)]
            bright_ratios = consistent_ratios[(consistent_ratios > 1.12) & (consistent_ratios < 4.0)]

            if len(dark_ratios) > (consistent_ratios.size * 0.10):
                T = float(np.median(dark_ratios))
                if 0.15 <= T <= 0.92:
                    backdrop_ratio = T
                    backdrop_mask = dark_mask
                    restored_patch[backdrop_mask] = np.clip(patch[backdrop_mask] / T, 0, 255)
            elif len(bright_ratios) > (consistent_ratios.size * 0.10):
                T = float(np.median(bright_ratios))
                if 1.08 <= T <= 4.0:
                    backdrop_ratio = T
                    backdrop_mask = bright_mask
                    restored_patch[backdrop_mask] = np.clip(patch[backdrop_mask] / T, 0, 255)

        cleaned_window = window_patch.copy()
        cleaned_window[by1:by2, bx1:bx2] = np.clip(restored_patch, 0, 255).astype(np.uint8)
        return cleaned_window, backdrop_ratio, backdrop_mask

    def extract_watermark_stroke_mask(
        self,
        window_patch: np.ndarray,
        rel_box: WatermarkBoundingBox,
    ) -> np.ndarray:
        """
        Extracts watermark foreground strokes inside a single frame's bounding box.
        """
        h_win, w_win = window_patch.shape[:2]
        bx1 = max(0, min(w_win - 1, rel_box.x))
        by1 = max(0, min(h_win - 1, rel_box.y))
        bx2 = max(bx1 + 1, min(w_win, rel_box.x2))
        by2 = max(by1 + 1, min(h_win, rel_box.y2))
        bw = bx2 - bx1
        bh = by2 - by1

        margin = min(6, by1, h_win - by2, bx1, w_win - bx2)
        margin = max(2, margin)

        top_b = window_patch[max(0, by1 - margin) : by1, bx1:bx2]
        bot_b = window_patch[by2 : min(h_win, by2 + margin), bx1:bx2]
        left_b = window_patch[by1:by2, max(0, bx1 - margin) : bx1]
        right_b = window_patch[by1:by2, bx2 : min(w_win, bx2 + margin)]

        top_p = np.median(top_b, axis=0, keepdims=True) if top_b.size > 0 else np.zeros((1, bw, 3))
        bot_p = np.median(bot_b, axis=0, keepdims=True) if bot_b.size > 0 else top_p
        left_p = np.median(left_b, axis=1, keepdims=True) if left_b.size > 0 else np.zeros((bh, 1, 3))
        right_p = np.median(right_b, axis=1, keepdims=True) if right_b.size > 0 else left_p

        y_w = np.linspace(0, 1, bh).reshape(-1, 1, 1)
        x_w = np.linspace(0, 1, bw).reshape(1, -1, 1)
        bg_v = (1.0 - y_w) * top_p + y_w * bot_p
        bg_h = (1.0 - x_w) * left_p + x_w * right_p

        patch = window_patch[by1:by2, bx1:bx2].astype(float)

        dist_v = np.minimum(np.linalg.norm(patch - top_p, axis=-1), np.linalg.norm(patch - bot_p, axis=-1))
        dist_v_min = np.minimum(dist_v, np.linalg.norm(patch - bg_v, axis=-1))

        dist_h = np.minimum(np.linalg.norm(patch - left_p, axis=-1), np.linalg.norm(patch - right_p, axis=-1))
        dist_h_min = np.minimum(dist_h, np.linalg.norm(patch - bg_h, axis=-1))

        bg_dist = np.minimum(dist_v_min, dist_h_min)

        gray_patch = cv2.cvtColor(window_patch[by1:by2, bx1:bx2], cv2.COLOR_BGR2GRAY)
        top_gray = cv2.cvtColor(top_b, cv2.COLOR_BGR2GRAY) if top_b.size > 0 else np.zeros((1, bw), dtype=np.uint8)
        bot_gray = cv2.cvtColor(bot_b, cv2.COLOR_BGR2GRAY) if bot_b.size > 0 else top_gray
        gray_bg_v = (1.0 - y_w[:, :, 0]) * np.median(top_gray, axis=0, keepdims=True) + y_w[:, :, 0] * np.median(bot_gray, axis=0, keepdims=True)
        lum_diff = np.abs(gray_patch.astype(float) - gray_bg_v)

        stroke = ((bg_dist > 22) | (lum_diff > 25)).astype(np.uint8) * 255
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        dil_stroke = cv2.dilate(stroke, kernel, iterations=1)

        stroke_ratio = np.sum(dil_stroke > 0) / dil_stroke.size
        local_stroke_mask = np.zeros((h_win, w_win), dtype=np.uint8)
        if stroke_ratio < 0.005 or stroke_ratio > 0.90:
            local_stroke_mask[by1:by2, bx1:bx2] = 255
        else:
            local_stroke_mask[by1:by2, bx1:bx2] = dil_stroke

        return local_stroke_mask

    def restore_stationary_domain_features(
        self,
        cleaned_window: np.ndarray,
        rel_box: WatermarkBoundingBox,
    ) -> np.ndarray:
        """
        Single-frame stationary fallback: restores clean vertical patterns or runs zero-blur
        exemplar synthesis on isolated foreground strokes.
        """
        h_win, w_win = cleaned_window.shape[:2]
        bx1 = max(0, min(w_win - 1, rel_box.x))
        by1 = max(0, min(h_win - 1, rel_box.y))
        bx2 = max(bx1 + 1, min(w_win, rel_box.x2))
        by2 = max(by1 + 1, min(h_win, rel_box.y2))
        bw = bx2 - bx1
        bh = by2 - by1

        margin_y = min(2, by1, h_win - by2)
        if margin_y >= 1:
            top_clean = np.median(cleaned_window[by1 - margin_y : by1, bx1:bx2], axis=0).astype(float)
            bot_clean = np.median(cleaned_window[by2 : by2 + margin_y, bx1:bx2], axis=0).astype(float)
            col_diff = np.linalg.norm(top_clean - bot_clean, axis=-1)
            is_vertical_pattern = np.mean(col_diff < 15) > 0.85

            if is_vertical_pattern:
                patch = cleaned_window[by1:by2, bx1:bx2].astype(float)
                for x in range(bw):
                    c_top = top_clean[x]
                    c_bot = bot_clean[x]
                    if np.linalg.norm(c_top - c_bot) < 25:
                        expected_bg = (c_top + c_bot) / 2.0
                        col_pixels = patch[:, x]
                        diff_from_bg = np.linalg.norm(col_pixels - expected_bg, axis=-1)
                        is_text = diff_from_bg > 15
                        patch[is_text, x] = expected_bg
                    else:
                        for y in range(bh):
                            curr_val = patch[y, x]
                            d_top = np.linalg.norm(curr_val - c_top)
                            d_bot = np.linalg.norm(curr_val - c_bot)
                            if min(d_top, d_bot) > 22:
                                patch[y, x] = c_top if d_top < d_bot else c_bot
                out_win = cleaned_window.copy()
                out_win[by1:by2, bx1:bx2] = np.clip(patch, 0, 255).astype(np.uint8)
                return out_win

        hole_mask = self.extract_watermark_stroke_mask(cleaned_window, rel_box)
        return self.exemplar_inpaint(cleaned_window, hole_mask, patch_size=7)

    def inpaint_window_sequence(
        self,
        window_frames: List[np.ndarray],
        local_mask: np.ndarray,
        temporal_radius: int = 18,
        target_indices: Optional[List[int]] = None,
    ) -> List[np.ndarray]:
        """
        Performs bidirectional optical-flow propagation across neighboring frames followed by
        zero-blur Criminisi exemplar synthesis for any remaining occluded pixels.

        Args:
            window_frames: List of cropped window frames (H_w, W_w, 3).
            local_mask: uint8 (H_w, W_w) where 255 indicates watermark pixels.
            temporal_radius: Maximum temporal offset for donor frames.
            target_indices: Optional subset of indices in `window_frames` to clean and return.
                            When omitted, cleans and returns all frames in `window_frames`.
        """
        n = len(window_frames)
        if n == 0:
            return []

        rows = np.any(local_mask > 0, axis=1)
        cols = np.any(local_mask > 0, axis=0)
        if not np.any(rows) or not np.any(cols):
            if target_indices is not None:
                return [window_frames[i].copy() for i in target_indices]
            return [f.copy() for f in window_frames]

        y_min, y_max = np.where(rows)[0][[0, -1]]
        x_min, x_max = np.where(cols)[0][[0, -1]]
        rel_box = WatermarkBoundingBox(
            x=int(x_min),
            y=int(y_min),
            width=int(x_max - x_min + 1),
            height=int(y_max - y_min + 1),
        )

        # Single-frame stationary path (preserves test_stationary_zero_blur_preserves_sharp_color_boundaries)
        if n == 1:
            wf = window_frames[0]
            if self.is_flat_black(wf):
                return [wf.copy()]
            cw, _, _ = self.detect_and_restore_translucent_backdrop(wf, rel_box)
            return [self.restore_stationary_domain_features(cw, rel_box)]

        # Multi-frame path: use bidirectional DIS optical flow + exemplar synthesis
        effective_mask = ((local_mask > 0).astype(np.uint8) * 255)
        ring_outside = effective_mask == 0
        has_ring = bool(np.any(ring_outside))

        # Offsets ordered nearest-first for crispest temporal alignment
        offsets: list[int] = []
        step = 1
        d = 1
        while d <= temporal_radius:
            offsets.append(d)
            offsets.append(-d)
            if d >= 4:
                step = 2
            if d >= 10:
                step = 3
            d += step

        indices_to_clean = target_indices if target_indices is not None else list(range(n))
        cleaned_frames: List[np.ndarray] = []

        for idx in indices_to_clean:
            target = window_frames[idx]
            if self.is_flat_black(target):
                cleaned_frames.append(target.copy())
                continue

            current_patch = target.copy()
            remaining_mask = effective_mask.copy()

            for off in offsets:
                if np.count_nonzero(remaining_mask) == 0:
                    break
                s_idx = idx + off
                if s_idx < 0 or s_idx >= n:
                    continue
                donor = window_frames[s_idx]
                if self.is_flat_black(donor):
                    continue

                if has_ring:
                    mad = float(np.mean(np.abs(
                        target[ring_outside].astype(np.float32) - donor[ring_outside].astype(np.float32)
                    )))
                    # Skip identical static frames (no new unmasked background exposed) and scene cuts
                    if mad < 1.2 or mad > 38.0:
                        continue

                current_patch, remaining_mask = self.warp_pixels_via_optical_flow(
                    current_patch, donor, remaining_mask, effective_mask
                )

            if np.count_nonzero(remaining_mask) > 0:
                current_patch = self.exemplar_inpaint(current_patch, remaining_mask, patch_size=7)

            cleaned_frames.append(current_patch)

        return cleaned_frames

    def composite_patch(
        self,
        full_frame: np.ndarray,
        cleaned_patch: np.ndarray,
        window_box: WatermarkBoundingBox,
    ) -> np.ndarray:
        """
        Composites the cleaned window patch back onto the full frame with edge feathering.
        95%+ of the full frame outside the window remains 100% byte-identical.
        """
        h, w = cleaned_patch.shape[:2]
        x1, y1 = window_box.x, window_box.y
        x2, y2 = x1 + w, y1 + h

        result = full_frame.copy()

        if self.feather_px > 0 and w > self.feather_px * 2 and h > self.feather_px * 2:
            alpha = np.ones((h, w), dtype=np.float32)
            f = self.feather_px
            for p in range(f):
                weight = float(p + 1) / float(f + 1)
                alpha[p, :] = np.minimum(alpha[p, :], weight)
                alpha[h - 1 - p, :] = np.minimum(alpha[h - 1 - p, :], weight)
                alpha[:, p] = np.minimum(alpha[:, p], weight)
                alpha[:, w - 1 - p] = np.minimum(alpha[:, w - 1 - p], weight)
            alpha = alpha[:, :, np.newaxis]

            target_region = result[y1:y2, x1:x2].astype(np.float32)
            blended = (cleaned_patch.astype(np.float32) * alpha) + (target_region * (1.0 - alpha))
            result[y1:y2, x1:x2] = np.clip(blended, 0, 255).astype(np.uint8)
        else:
            result[y1:y2, x1:x2] = cleaned_patch

        return result
