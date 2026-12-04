"""End-to-end video watermark removal pipeline.

Integrates:
- Video-wide persistent-gradient silhouette & alpha profiling
- Exact algebraic inverse-alpha recovery for semi-transparent watermarks (zero blur)
- Bidirectional DIS optical flow propagation + zero-blur Criminisi exemplar synthesis for opaque watermarks
- Scene-cut boundary enforcement and overlapping temporal chunk context
- Non-destructive feathered compositing
- Lossless audio track passthrough and NVENC / x264 encoding
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Optional
import cv2
import numpy as np

from engine.render.encoder import FFmpegEncoder
from engine.video.watermark.flow_inpainter import FlowInpainter
from engine.video.watermark.inverse_alpha import (
    AlphaWatermarkProfile,
    estimate_watermark_profile_from_frames,
    restore_inverse_alpha_patch,
)
from engine.video.watermark.models import (
    WatermarkBoundingBox,
    WatermarkMode,
    WatermarkPreviewResult,
    WatermarkRemovalParams,
)


def _sample_window_profile(
    video_path: str | Path,
    clamped_box: WatermarkBoundingBox,
    window_box: WatermarkBoundingBox,
    num_samples: int = 48,
) -> Optional[AlphaWatermarkProfile]:
    """Samples evenly spaced window crops across the video to profile watermark silhouette & opacity."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None
    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if total_frames < 3:
            return None
        step = max(1, total_frames // num_samples)
        win_frames: list[np.ndarray] = []
        for idx in range(0, total_frames, step):
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ret, frame = cap.read()
            if not ret:
                continue
            win_frames.append(frame[window_box.y : window_box.y2, window_box.x : window_box.x2])
            if len(win_frames) >= num_samples:
                break
        if len(win_frames) < 3:
            return None
        return estimate_watermark_profile_from_frames(
            win_frames,
            rel_x=clamped_box.x - window_box.x,
            rel_y=clamped_box.y - window_box.y,
            box_w=clamped_box.width,
            box_h=clamped_box.height,
        )
    finally:
        cap.release()


def _resolve_opaque_mask(profile: Optional[AlphaWatermarkProfile]) -> Optional[np.ndarray]:
    """Returns a tightly dilated silhouette mask for opaque flow/exemplar inpainting if detected."""
    if profile is None or profile.mask_box is None or np.count_nonzero(profile.mask_box) == 0:
        return None
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    return cv2.dilate(profile.mask_box, k5, iterations=1)


def preview_watermark_removal(
    params: WatermarkRemovalParams,
    time_sec: float = 1.0,
) -> WatermarkPreviewResult:
    """
    Renders a single-frame preview comparing original vs cleaned frame at `time_sec`.
    Uses the same watermark profile and removal strategy as full video export.
    """
    import base64

    cap = cv2.VideoCapture(str(params.video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {params.video_path}")

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        max_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1)
        target_frame_idx = max(0, min(max_frames - 1, int(time_sec * fps)))
        cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame_idx)

        ret, frame = cap.read()
        if not ret:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            target_frame_idx = 0
            ret, frame = cap.read()
            if not ret:
                raise RuntimeError("Failed to read sample frame from video")

        h, w = frame.shape[:2]
        clamped_box = params.box.clamp(w, h)
        base_inpainter = FlowInpainter(
            clamped_box,
            feather_px=params.feather_px,
            context_margin_px=params.context_margin_px,
        )
        window_box, _ = base_inpainter.compute_window(w, h)

        profile = _sample_window_profile(params.video_path, clamped_box, window_box, num_samples=40)

        # Decide strategy
        mode_used = params.mode
        use_inverse_alpha = False
        alpha_map: Optional[np.ndarray] = None
        w_color: tuple[int, int, int] | np.ndarray = params.watermark_color or (255, 255, 255)
        rim_mask: Optional[np.ndarray] = None

        if params.mode == WatermarkMode.INVERSE_ALPHA:
            use_inverse_alpha = True
            if params.alpha_estimate is not None:
                alpha_map = np.full(
                    (clamped_box.height, clamped_box.width, 1), params.alpha_estimate, dtype=np.float32
                )
            elif profile is not None and np.any(profile.alpha_map > 0.02):
                alpha_map = profile.alpha_map
                w_color = profile.watermark_color
                rim_mask = profile.rim_box
            else:
                alpha_map = np.full((clamped_box.height, clamped_box.width, 1), 0.5, dtype=np.float32)
        elif params.mode == WatermarkMode.AUTO and profile is not None and profile.is_translucent:
            use_inverse_alpha = True
            mode_used = WatermarkMode.INVERSE_ALPHA
            alpha_map = profile.alpha_map
            w_color = profile.watermark_color
            rim_mask = profile.rim_box
        else:
            mode_used = WatermarkMode.FLOW_GUIDED if params.mode == WatermarkMode.AUTO else params.mode

        # Build preview mask image
        mask = np.zeros((h, w), dtype=np.uint8)
        if profile is not None and np.count_nonzero(profile.mask_box) > 0:
            mask[clamped_box.y : clamped_box.y2, clamped_box.x : clamped_box.x2] = profile.mask_box
        else:
            mask[clamped_box.y : clamped_box.y2, clamped_box.x : clamped_box.x2] = 255

        cleaned_frame = frame.copy()
        if use_inverse_alpha and alpha_map is not None:
            patch = frame[clamped_box.y : clamped_box.y2, clamped_box.x : clamped_box.x2]
            cleaned_patch = restore_inverse_alpha_patch(
                patch, alpha_map, watermark_color=w_color, rim_mask=rim_mask
            )
            cleaned_frame[clamped_box.y : clamped_box.y2, clamped_box.x : clamped_box.x2] = cleaned_patch
        else:
            precise_mask = _resolve_opaque_mask(profile)
            inpainter = FlowInpainter(
                clamped_box,
                feather_px=params.feather_px,
                context_margin_px=params.context_margin_px,
                precise_mask=precise_mask,
            )
            _, local_mask = inpainter.compute_window(w, h)
            window_patch = frame[window_box.y : window_box.y2, window_box.x : window_box.x2]

            # Read neighboring frames [-12..+12] for real bidirectional optical flow
            offsets = list(range(-12, 13))
            sample_patches: list[np.ndarray] = []
            target_pos = 0
            for off in offsets:
                s_idx = target_frame_idx + off
                if s_idx < 0 or s_idx >= max_frames:
                    continue
                if off == 0:
                    target_pos = len(sample_patches)
                    sample_patches.append(window_patch)
                else:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, s_idx)
                    s_ret, s_frame = cap.read()
                    if s_ret:
                        sample_patches.append(s_frame[window_box.y : window_box.y2, window_box.x : window_box.x2])

            if not sample_patches:
                sample_patches = [window_patch]
                target_pos = 0

            cleaned_windows = inpainter.inpaint_window_sequence(
                sample_patches, local_mask, temporal_radius=12, target_indices=[target_pos]
            )
            cleaned_patch = cleaned_windows[0] if cleaned_windows else window_patch
            cleaned_frame = inpainter.composite_patch(frame, cleaned_patch, window_box)

        _, orig_buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        _, clean_buf = cv2.imencode(".jpg", cleaned_frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        _, mask_buf = cv2.imencode(".png", mask)

        return WatermarkPreviewResult(
            original_frame_base64=base64.b64encode(orig_buf).decode("utf-8"),
            preview_frame_base64=base64.b64encode(clean_buf).decode("utf-8"),
            mask_frame_base64=base64.b64encode(mask_buf).decode("utf-8"),
            box=clamped_box,
            mode_used=mode_used,
            time_sec=round(target_frame_idx / fps, 2),
        )
    finally:
        cap.release()


def _probe_nvenc_support(ffmpeg_bin: str, width: int, height: int) -> bool:
    """Checks whether h264_nvenc is available and supports the video dimensions."""
    if width < 160 or height < 160:
        return False
    try:
        hw_out = subprocess.check_output([ffmpeg_bin, "-encoders"], text=True, timeout=2.0)
        if "h264_nvenc" not in hw_out:
            return False
        probe = subprocess.run(
            [
                ffmpeg_bin, "-y", "-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:d=0.1",
                "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "19", "-frames:v", "1", "-f", "null", "-",
            ],
            capture_output=True,
            timeout=5.0,
        )
        return probe.returncode == 0
    except Exception:
        return False


def remove_video_watermark(
    params: WatermarkRemovalParams,
    progress_callback: Optional[Callable[[float, str], None]] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
    chunk_size: int = 20,
) -> Path:
    """
    Executes non-blur watermark removal across the video with algebraic inverse-alpha recovery
    for semi-transparent watermarks and bidirectional optical flow + exemplar synthesis for opaque ones.
    """
    encoder = FFmpegEncoder()
    ffmpeg_bin = encoder.ffmpeg_path or shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("FFmpeg is required for video watermark removal")

    input_path = Path(params.video_path).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"Input video not found: {input_path}")

    if params.output_path:
        output_path = Path(params.output_path).resolve()
    else:
        output_path = input_path.parent / f"{input_path.stem}_cleaned{input_path.suffix}"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(input_path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video via OpenCV: {input_path}")

    temp_dir = Path(tempfile.mkdtemp(prefix="panelflow-delogo-"))
    try:
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        if total_frames <= 0 or width <= 0 or height <= 0:
            raise RuntimeError(f"Invalid video stream dimensions: {width}x{height}, frames: {total_frames}")

        clamped_box = params.box.clamp(width, height)
        base_inpainter = FlowInpainter(
            clamped_box,
            feather_px=params.feather_px,
            context_margin_px=params.context_margin_px,
        )
        window_box, _ = base_inpainter.compute_window(width, height)

        if progress_callback:
            progress_callback(0.03, "Analyzing watermark silhouette and opacity across video...")

        profile = _sample_window_profile(input_path, clamped_box, window_box, num_samples=50)

        # Resolve mode and parameters
        use_inverse_alpha = False
        alpha_mask: Optional[np.ndarray] = None
        watermark_color: tuple[int, int, int] | np.ndarray = params.watermark_color or (255, 255, 255)
        rim_mask: Optional[np.ndarray] = None

        if params.mode == WatermarkMode.INVERSE_ALPHA:
            use_inverse_alpha = True
            if params.alpha_estimate is not None:
                alpha_mask = np.full(
                    (clamped_box.height, clamped_box.width, 1), params.alpha_estimate, dtype=np.float32
                )
            elif profile is not None and np.any(profile.alpha_map > 0.02):
                alpha_mask = profile.alpha_map
                watermark_color = profile.watermark_color
                rim_mask = profile.rim_box
            else:
                alpha_mask = np.full((clamped_box.height, clamped_box.width, 1), 0.5, dtype=np.float32)
        elif params.mode == WatermarkMode.AUTO and profile is not None and profile.is_translucent:
            use_inverse_alpha = True
            alpha_mask = profile.alpha_map
            watermark_color = profile.watermark_color
            rim_mask = profile.rim_box

        precise_mask = None if use_inverse_alpha else _resolve_opaque_mask(profile)
        inpainter = FlowInpainter(
            clamped_box,
            feather_px=params.feather_px,
            context_margin_px=params.context_margin_px,
            precise_mask=precise_mask,
        )
        _, local_mask = inpainter.compute_window(width, height)

        temp_video_pipe = temp_dir / "clean_stream.mp4"

        use_nvenc = params.use_gpu and _probe_nvenc_support(ffmpeg_bin, width, height)
        vcodec = "h264_nvenc" if use_nvenc else "libx264"
        quality_args = ["-cq", "19"] if use_nvenc else ["-crf", "18"]

        ffmpeg_cmd = [
            ffmpeg_bin, "-y",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-s", f"{width}x{height}",
            "-pix_fmt", "bgr24",
            "-r", str(fps),
            "-i", "-",
            "-c:v", vcodec,
            "-pix_fmt", "yuv420p",
            "-preset", "p4" if use_nvenc else "fast",
            *quality_args,
            str(temp_video_pipe),
        ]

        pipe_proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

        frames_processed = 0
        temporal_radius = 18

        # Sliding buffers for overlapping temporal flow context
        prev_tail_patches: list[np.ndarray] = []
        chunk_full_frames: list[np.ndarray] = []
        chunk_window_patches: list[np.ndarray] = []

        # Read-ahead buffer of `temporal_radius` frames for forward flow context
        next_full_frames: list[np.ndarray] = []
        next_window_patches: list[np.ndarray] = []

        try:
            def _read_next_frame() -> Optional[tuple[np.ndarray, np.ndarray]]:
                ret, frm = cap.read()
                if not ret:
                    return None
                return frm, frm[window_box.y : window_box.y2, window_box.x : window_box.x2].copy()

            # Prime read-ahead buffer when using optical flow
            if not use_inverse_alpha:
                for _ in range(temporal_radius):
                    item = _read_next_frame()
                    if item is None:
                        break
                    next_full_frames.append(item[0])
                    next_window_patches.append(item[1])

            while True:
                if is_cancelled and is_cancelled():
                    pipe_proc.kill()
                    raise RuntimeError("Watermark removal job was cancelled")

                if use_inverse_alpha:
                    item = _read_next_frame()
                    if item is None:
                        break
                    chunk_full_frames.append(item[0])
                    chunk_window_patches.append(item[1])
                else:
                    if not next_full_frames:
                        break
                    chunk_full_frames.append(next_full_frames.pop(0))
                    chunk_window_patches.append(next_window_patches.pop(0))
                    item = _read_next_frame()
                    if item is not None:
                        next_full_frames.append(item[0])
                        next_window_patches.append(item[1])

                if len(chunk_full_frames) >= chunk_size:
                    prev_tail_patches = _process_and_write_chunk(
                        chunk_full_frames,
                        chunk_window_patches,
                        prev_tail_patches,
                        next_window_patches,
                        inpainter,
                        window_box,
                        local_mask,
                        clamped_box,
                        use_inverse_alpha,
                        alpha_mask,
                        watermark_color,
                        rim_mask,
                        temporal_radius,
                        pipe_proc.stdin,
                    )
                    frames_processed += len(chunk_full_frames)
                    chunk_full_frames.clear()
                    chunk_window_patches.clear()

                    if progress_callback:
                        frac = min(0.92, 0.05 + 0.87 * (float(frames_processed) / max(1.0, float(total_frames))))
                        pct_int = int((frames_processed / max(1, total_frames)) * 100)
                        progress_callback(frac, f"Cleaning frames: {frames_processed}/{total_frames} ({pct_int}%)")

            if chunk_full_frames:
                _process_and_write_chunk(
                    chunk_full_frames,
                    chunk_window_patches,
                    prev_tail_patches,
                    next_window_patches,
                    inpainter,
                    window_box,
                    local_mask,
                    clamped_box,
                    use_inverse_alpha,
                    alpha_mask,
                    watermark_color,
                    rim_mask,
                    temporal_radius,
                    pipe_proc.stdin,
                )
                frames_processed += len(chunk_full_frames)
                chunk_full_frames.clear()
                chunk_window_patches.clear()
                if progress_callback:
                    pct_int = int((frames_processed / max(1, total_frames)) * 100)
                    progress_callback(0.93, f"Cleaning frames: {frames_processed}/{total_frames} ({pct_int}%)")

            pipe_proc.stdin.close()
            _, stderr_bytes = pipe_proc.communicate(timeout=120)

            if pipe_proc.returncode != 0:
                err = stderr_bytes.decode("utf-8", errors="replace") if stderr_bytes else ""
                raise RuntimeError(f"FFmpeg encoding failed (exit code {pipe_proc.returncode}): {err[-400:]}")

        except Exception:
            pipe_proc.kill()
            raise

        if progress_callback:
            progress_callback(0.96, "Muxing audio track and finalizing video container...")

        mux_cmd = [
            ffmpeg_bin, "-y",
            "-i", str(temp_video_pipe),
            "-i", str(input_path),
            "-map", "0:v:0",
            "-map", "1:a?",
            "-c:v", "copy",
            "-c:a", "copy",
            "-movflags", "+faststart",
            str(output_path),
        ]
        subprocess.run(mux_cmd, check=True, capture_output=True, timeout=300)

        if progress_callback:
            progress_callback(1.0, "Watermark removal completed successfully.")

        return output_path

    finally:
        cap.release()
        shutil.rmtree(temp_dir, ignore_errors=True)


def _process_and_write_chunk(
    full_frames: list[np.ndarray],
    window_patches: list[np.ndarray],
    prev_tail_patches: list[np.ndarray],
    next_head_patches: list[np.ndarray],
    inpainter: FlowInpainter,
    window_box: WatermarkBoundingBox,
    local_mask: np.ndarray,
    clamped_box: WatermarkBoundingBox,
    use_inverse_alpha: bool,
    alpha_mask: Optional[np.ndarray],
    watermark_color: tuple[int, int, int] | np.ndarray,
    rim_mask: Optional[np.ndarray],
    temporal_radius: int,
    pipe_stdin,
) -> list[np.ndarray]:
    """Processes a chunk of windowed frames and writes full composited frames to FFmpeg stdin."""
    if use_inverse_alpha and alpha_mask is not None:
        rel_x = clamped_box.x - window_box.x
        rel_y = clamped_box.y - window_box.y
        for frame, patch in zip(full_frames, window_patches):
            if inpainter.is_flat_black(patch):
                pipe_stdin.write(frame.tobytes())
                continue
            sub_patch = patch[rel_y : rel_y + clamped_box.height, rel_x : rel_x + clamped_box.width]
            cleaned_sub = restore_inverse_alpha_patch(
                sub_patch,
                alpha_mask,
                watermark_color=watermark_color,
                rim_mask=rim_mask,
            )
            cleaned_win = patch.copy()
            cleaned_win[rel_y : rel_y + clamped_box.height, rel_x : rel_x + clamped_box.width] = cleaned_sub
            # Inverse alpha touches only the watermark silhouette inside clamped_box,
            # so composite directly without box-border feather bleed.
            result = frame.copy()
            result[window_box.y : window_box.y2, window_box.x : window_box.x2] = cleaned_win
            pipe_stdin.write(result.tobytes())
        return []

    combined_seq = prev_tail_patches + window_patches + next_head_patches
    start_idx = len(prev_tail_patches)
    target_indices = list(range(start_idx, start_idx + len(window_patches)))
    cleaned_patches = inpainter.inpaint_window_sequence(
        combined_seq,
        local_mask,
        temporal_radius=temporal_radius,
        target_indices=target_indices,
    )
    for frame, cleaned_patch in zip(full_frames, cleaned_patches):
        composited = inpainter.composite_patch(frame, cleaned_patch, window_box)
        pipe_stdin.write(composited.tobytes())

    return window_patches[-temporal_radius:] if temporal_radius > 0 else []
