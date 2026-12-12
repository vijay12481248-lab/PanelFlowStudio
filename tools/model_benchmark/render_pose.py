"""Render COCO-18 skeleton poses (poses.json) to OpenPose-style PNGs for ControlNet input.

OpenPose/DWPose convention: colored limb segments + joint dots on black. The same
render is fed to every pose stack so the comparison is about the models, not the input.
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

# OpenPose limb colors (RGB-ish cycle used by controlnet preprocessors)
LIMB_COLORS = [
    (255, 85, 85), (255, 170, 85), (255, 255, 85), (170, 255, 85), (85, 255, 85),
    (85, 255, 170), (85, 255, 255), (85, 170, 255), (85, 85, 255), (170, 85, 255),
    (255, 85, 255), (255, 85, 170), (255, 85, 85), (255, 170, 85), (255, 255, 85),
    (170, 255, 85), (85, 255, 85),
]
# COCO-18 bone pairs in keypoint_order indexing
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (1, 5), (5, 6), (6, 7), (1, 8), (8, 9), (9, 10),
         (1, 11), (11, 12), (12, 13), (8, 11), (0, 14), (0, 15), (14, 16), (15, 17)]


def render_pose(keypoints: list[list[float]], size: tuple[int, int] = (1024, 1024),
                limb_width: int = 10, joint_radius: int = 7) -> Image.Image:
    img = Image.new("RGB", size, (0, 0, 0))
    draw = ImageDraw.Draw(img)
    w, h = size
    pts = [(x * w, y * h) for x, y in keypoints]
    for i, (a, b) in enumerate(BONES):
        draw.line([pts[a], pts[b]], fill=LIMB_COLORS[i % len(LIMB_COLORS)], width=limb_width)
    for p in pts:
        draw.ellipse([p[0] - joint_radius, p[1] - joint_radius,
                      p[0] + joint_radius, p[1] + joint_radius], fill=(255, 255, 255))
    return img


def render_all(poses_file: Path, out_dir: Path) -> list[Path]:
    data = json.loads(poses_file.read_text(encoding="utf-8"))
    w, h = data["canvas"]
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for pose in data["poses"]:
        img = render_pose(pose["keypoints"], (w, h))
        path = out_dir / f"{pose['id']}.png"
        img.save(path)
        written.append(path)
    return written


if __name__ == "__main__":
    here = Path(__file__).parent
    paths = render_all(here / "poses.json", here / "assets" / "poses")
    print(f"rendered {len(paths)} pose maps to {here / 'assets' / 'poses'}")
