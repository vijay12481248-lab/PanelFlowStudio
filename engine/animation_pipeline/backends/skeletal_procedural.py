"""Deterministic 2D Skeletal + Procedural Animation Backend (CPU, 0 MB GPU VRAM)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from engine.animation_pipeline.backends.base import AnimationBackend
from engine.animation_pipeline.schemas import (
    AnimationClipSpec,
    AnimationEventMarker,
    AnimationPackage,
    BoneSpec,
)

DEFAULT_PLAYER_PALETTE = {
    "outline": "#0D101B",
    "armor_dark": "#263345",
    "armor_mid": "#4E637A",
    "armor_light": "#A8BACB",
    "cloak": "#7A1026",
    "cloak_hi": "#B8324F",
    "brass": "#C98B40",
    "brass_hi": "#F5C469",
    "visor": "#2CE8F5",
    "visor_core": "#A6FCFF",
}

DEFAULT_ENEMY_PALETTE = {
    "outline": "#0D101B",
    "armor_dark": "#1D2738",
    "armor_mid": "#3B4D5E",
    "armor_light": "#7B90A6",
    "cloak": "#5B3B28",
    "cloak_hi": "#9E6B43",
    "brass": "#C98B40",
    "brass_hi": "#FFD147",
    "visor": "#FF5C77",
    "visor_core": "#FFD147",
}

PLAYER_SKELETON = [
    BoneSpec("pelvis", None, 4.0, 0.0, -24.0, 0.0, "root"),
    BoneSpec("torso", "pelvis", 14.0, 0.0, 0.0, 0.0, "torso"),
    BoneSpec("head", "torso", 10.0, 0.0, -14.0, 0.0, "head"),
    BoneSpec("cloak", "torso", 14.0, -3.0, -12.0, 12.0, "secondary"),
    BoneSpec("arm_r", "torso", 11.0, 3.0, -11.0, 0.0, "arm"),
    BoneSpec("weapon", "arm_r", 15.0, 0.0, 11.0, 0.0, "weapon"),
    BoneSpec("arm_l", "torso", 11.0, -3.0, -11.0, 0.0, "arm"),
    BoneSpec("leg_r", "pelvis", 12.0, 3.0, 2.0, 0.0, "leg"),
    BoneSpec("foot_r", "leg_r", 6.0, 0.0, 12.0, 0.0, "foot"),
    BoneSpec("leg_l", "pelvis", 12.0, -3.0, 2.0, 0.0, "leg"),
    BoneSpec("foot_l", "leg_l", 6.0, 0.0, 12.0, 0.0, "foot"),
]

PLAYER_ANIMATION_SPECS: list[dict[str, Any]] = [
    {"name": "idle", "fps": 8.0, "frames": 6, "loop": True, "grounded": True},
    {"name": "walk", "fps": 10.0, "frames": 8, "loop": True, "grounded": True},
    {"name": "run", "fps": 12.0, "frames": 8, "loop": True, "grounded": True},
    {"name": "jump", "fps": 12.0, "frames": 4, "loop": False, "grounded": False},
    {"name": "fall", "fps": 12.0, "frames": 4, "loop": True, "grounded": False},
    {"name": "land", "fps": 12.0, "frames": 4, "loop": False, "grounded": True},
    {"name": "attack", "fps": 14.0, "frames": 6, "loop": False, "grounded": True},
    {"name": "hurt", "fps": 12.0, "frames": 4, "loop": False, "grounded": True},
    {"name": "death", "fps": 10.0, "frames": 8, "loop": False, "grounded": True},
    {"name": "collect_item", "fps": 10.0, "frames": 6, "loop": False, "grounded": True},
    {"name": "vine_swing", "fps": 12.0, "frames": 8, "loop": True, "grounded": False},
]

ENEMY_ANIMATION_SPECS: list[dict[str, Any]] = [
    {"name": "idle", "fps": 8.0, "frames": 6, "loop": True, "grounded": True},
    {"name": "patrol", "fps": 10.0, "frames": 8, "loop": True, "grounded": True},
    {"name": "run", "fps": 12.0, "frames": 8, "loop": True, "grounded": True},
    {"name": "attack", "fps": 12.0, "frames": 6, "loop": False, "grounded": True},
    {"name": "hurt", "fps": 12.0, "frames": 4, "loop": False, "grounded": True},
    {"name": "death", "fps": 10.0, "frames": 8, "loop": False, "grounded": True},
]


def _hex_rgba(hex_str: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = hex_str.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha


def _rot_pt(x: float, y: float, deg: float) -> tuple[float, float]:
    rad = math.radians(deg)
    c, s = math.cos(rad), math.sin(rad)
    return x * c - y * s, x * s + y * c


def _draw_capsule(
    draw: ImageDraw.ImageDraw,
    p0: tuple[float, float],
    p1: tuple[float, float],
    width: int,
    fill: tuple[int, int, int, int],
) -> None:
    draw.line([p0, p1], fill=fill, width=width)
    r = max(1, width // 2)
    for px, py in (p0, p1):
        draw.ellipse([px - r, py - r, px + r, py + r], fill=fill)


def _add_1px_outline(img: Image.Image, outline_rgba: tuple[int, int, int, int]) -> Image.Image:
    w, h = img.size
    src = img.load()
    out = img.copy()
    dst = out.load()
    for y in range(h):
        for x in range(w):
            if src[x, y][3] == 0:
                has_neighbor = False
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and src[nx, ny][3] > 0:
                        has_neighbor = True
                        break
                if has_neighbor:
                    dst[x, y] = outline_rgba
    return out


class SkeletalProceduralBackend(AnimationBackend):
    """CPU-only hierarchical 2D FK + procedural secondary motion backend."""

    backend_id = "skeletal_procedural"
    requires_gpu_vram_mb = 0

    def is_available(self) -> tuple[bool, str]:
        return True, "CPU Skeletal+Procedural backend ready (0 MB VRAM)."

    def _evaluate_pose(self, anim_name: str, idx: int, count: int, role: str) -> dict[str, float]:
        phase = (idx / max(1, count)) * 2.0 * math.pi
        u = idx / max(1, count - 1) if count > 1 else 0.0
        enemy_lean = 8.0 if role == "enemy" else 0.0

        pose = {
            "pelvis_x": 0.0,
            "pelvis_y": -23.0,
            "torso_deg": enemy_lean,
            "head_deg": 0.0,
            "cloak_deg": 14.0,
            "arm_l_deg": 18.0,
            "arm_r_deg": -22.0,
            "weapon_deg": -18.0,
            "leg_l_deg": 6.0,
            "leg_r_deg": -6.0,
            "squash_x": 1.0,
            "squash_y": 1.0,
            "flash": 0.0,
            "swing_arc": 0.0,
            "item_glow": 0.0,
            "vine_angle": 0.0,
        }

        if anim_name == "idle":
            bob = math.sin(phase) * 1.4
            pose["pelvis_y"] += bob
            pose["torso_deg"] += math.sin(phase) * 2.5
            pose["cloak_deg"] = 14.0 + math.sin(phase + 0.8) * 6.0
            pose["arm_l_deg"] += math.sin(phase) * 4.0
            pose["arm_r_deg"] -= math.sin(phase) * 4.0
        elif anim_name in ("walk", "patrol"):
            stride = 26.0 if anim_name == "walk" else 22.0
            s = math.sin(phase)
            c = math.cos(phase)
            pose["pelvis_y"] += abs(c) * 1.8 - 0.9
            pose["torso_deg"] += 7.0 + s * 3.0
            pose["leg_l_deg"] = s * stride
            pose["leg_r_deg"] = -s * stride
            pose["arm_l_deg"] = -s * 24.0
            pose["arm_r_deg"] = s * 22.0
            pose["cloak_deg"] = 22.0 + math.sin(phase + 0.5) * 9.0
        elif anim_name == "run":
            s = math.sin(phase)
            c = math.cos(phase)
            pose["pelvis_y"] += abs(c) * 2.6 - 1.5
            pose["torso_deg"] += 16.0 + s * 4.0
            pose["head_deg"] = -8.0
            pose["leg_l_deg"] = s * 42.0
            pose["leg_r_deg"] = -s * 42.0
            pose["arm_l_deg"] = -s * 40.0
            pose["arm_r_deg"] = s * 38.0
            pose["weapon_deg"] = -35.0 + s * 10.0
            pose["cloak_deg"] = 42.0 + math.sin(phase + 0.6) * 12.0
        elif anim_name == "jump":
            pose["pelvis_y"] = -27.0 - math.sin(u * math.pi * 0.5) * 8.0
            pose["torso_deg"] = -8.0 + u * 6.0
            pose["leg_l_deg"] = -18.0 + u * 10.0
            pose["leg_r_deg"] = 20.0 - u * 8.0
            pose["arm_l_deg"] = -110.0 + u * 20.0
            pose["arm_r_deg"] = -125.0 + u * 25.0
            pose["cloak_deg"] = 32.0 + u * 18.0
            pose["squash_x"] = 0.92
            pose["squash_y"] = 1.08
        elif anim_name == "fall":
            pose["pelvis_y"] = -29.0 + math.sin(phase) * 1.5
            pose["torso_deg"] = 10.0
            pose["leg_l_deg"] = -14.0 + math.sin(phase) * 6.0
            pose["leg_r_deg"] = 16.0 - math.sin(phase) * 6.0
            pose["arm_l_deg"] = -130.0 + math.sin(phase) * 8.0
            pose["arm_r_deg"] = -140.0 - math.sin(phase) * 8.0
            pose["cloak_deg"] = 68.0 + math.sin(phase) * 10.0
        elif anim_name == "land":
            impact = math.sin(u * math.pi)
            settle = u * 0.35
            pose["pelvis_y"] = -22.0 + impact * 5.0 - settle * 1.5
            pose["torso_deg"] = 14.0 * impact - settle * 4.0
            pose["leg_l_deg"] = 22.0 * impact + settle * 3.0
            pose["leg_r_deg"] = -22.0 * impact - settle * 3.0
            pose["arm_l_deg"] = 18.0 + impact * 12.0 + settle * 8.0
            pose["squash_x"] = 1.0 + 0.16 * impact - settle * 0.04
            pose["squash_y"] = 1.0 - 0.14 * impact + settle * 0.04
            pose["cloak_deg"] = 18.0 + impact * 20.0 + u * 8.0
        elif anim_name == "attack":
            if u < 0.3:
                wind = u / 0.3
                pose["torso_deg"] = -16.0 * wind
                pose["arm_r_deg"] = -135.0 * wind
                pose["weapon_deg"] = -60.0
                pose["leg_l_deg"] = 14.0
                pose["leg_r_deg"] = -14.0
            elif u < 0.65:
                strike = (u - 0.3) / 0.35
                pose["torso_deg"] = -16.0 + 38.0 * strike
                pose["arm_r_deg"] = -135.0 + 185.0 * strike
                pose["weapon_deg"] = -60.0 + 95.0 * strike
                pose["swing_arc"] = 1.0
                pose["leg_l_deg"] = 24.0
                pose["leg_r_deg"] = -22.0
            else:
                rec = (u - 0.65) / 0.35
                pose["torso_deg"] = 22.0 * (1.0 - rec)
                pose["arm_r_deg"] = 50.0 * (1.0 - rec) - 22.0 * rec
                pose["weapon_deg"] = 35.0 * (1.0 - rec) - 18.0 * rec
        elif anim_name == "hurt":
            recoil = math.sin(u * math.pi)
            pose["pelvis_x"] = -3.5 * recoil - u * 1.5
            pose["torso_deg"] = -22.0 * recoil - u * 4.0
            pose["head_deg"] = -14.0 * recoil
            pose["arm_l_deg"] = -40.0 * recoil - u * 8.0
            pose["arm_r_deg"] = -55.0 * recoil + u * 6.0
            pose["flash"] = 0.0
        elif anim_name == "death":
            fall_t = min(1.0, u * 1.15)
            pose["pelvis_y"] = -23.0 + fall_t * 17.0
            pose["torso_deg"] = -82.0 * fall_t
            pose["head_deg"] = -20.0 * fall_t
            pose["arm_l_deg"] = -75.0 * fall_t
            pose["arm_r_deg"] = 60.0 * fall_t
            pose["leg_l_deg"] = -45.0 * fall_t
            pose["leg_r_deg"] = 35.0 * fall_t
            pose["cloak_deg"] = 10.0 + 65.0 * fall_t
        elif anim_name == "collect_item":
            lift = math.sin(u * math.pi * 0.85)
            pose["pelvis_y"] = -23.0 - lift * 3.5
            pose["torso_deg"] = -6.0 * lift + u * 3.0
            pose["arm_l_deg"] = -140.0 * lift - u * 12.0
            pose["arm_r_deg"] = -155.0 * lift + u * 10.0
            pose["cloak_deg"] = 14.0 + u * 14.0
            pose["item_glow"] = lift
        elif anim_name == "vine_swing":
            swing = math.sin(phase)
            pose["vine_angle"] = swing * 9.0
            pose["pelvis_x"] = swing * 2.0
            pose["pelvis_y"] = -25.0 + abs(swing) * 1.2
            pose["torso_deg"] = swing * 10.0
            pose["arm_l_deg"] = -165.0 + swing * 6.0
            pose["arm_r_deg"] = -160.0 + swing * 6.0
            pose["leg_l_deg"] = 12.0 + swing * 12.0
            pose["leg_r_deg"] = -6.0 + swing * 12.0
            pose["cloak_deg"] = 20.0 - swing * 12.0
        return pose

    def _render_frame(
        self,
        pose: dict[str, float],
        frame_w: int,
        frame_h: int,
        grounded: bool,
        pal: dict[str, str],
    ) -> Image.Image:
        img = Image.new("RGBA", (frame_w, frame_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        cx = frame_w * 0.5 + pose["pelvis_x"]
        cy = float(frame_h - 1) + pose["pelvis_y"]
        sx = pose["squash_x"]
        sy = pose["squash_y"]

        def pt(lx: float, ly: float, deg: float, ox: float, oy: float) -> tuple[float, float]:
            rx, ry = _rot_pt(lx * sx, ly * sy, deg)
            return ox + rx, oy + ry

        t_deg = pose["torso_deg"]
        hip = (cx, cy)
        shoulder = pt(0.0, -13.0, t_deg, cx, cy)
        head_c = pt(0.0, -19.0, t_deg + pose["head_deg"] * 0.4, cx, cy)

        # Cloak (back)
        cloak_tip = pt(-4.0, 14.0, t_deg + pose["cloak_deg"], shoulder[0] - 2.0, shoulder[1] + 2.0)
        _draw_capsule(draw, (shoulder[0] - 1.0, shoulder[1] + 1.0), cloak_tip, 5, _hex_rgba(pal["cloak"]))

        # Back leg & arm
        knee_l = pt(0.0, 11.0, pose["leg_l_deg"], hip[0] - 2.0, hip[1] + 1.0)
        _draw_capsule(draw, (hip[0] - 2.0, hip[1] + 1.0), knee_l, 4, _hex_rgba(pal["armor_dark"]))
        _draw_capsule(draw, knee_l, (knee_l[0] + 2.0, knee_l[1]), 3, _hex_rgba(pal["brass"]))

        hand_l = pt(0.0, 10.0, t_deg + pose["arm_l_deg"], shoulder[0] - 2.0, shoulder[1] + 2.0)
        _draw_capsule(draw, (shoulder[0] - 2.0, shoulder[1] + 2.0), hand_l, 3, _hex_rgba(pal["armor_dark"]))

        # Torso & head
        _draw_capsule(draw, hip, shoulder, 7, _hex_rgba(pal["armor_mid"]))
        _draw_capsule(draw, (hip[0], hip[1] - 2.0), (shoulder[0], shoulder[1] + 2.0), 3, _hex_rgba(pal["brass"]))
        draw.ellipse([head_c[0] - 5, head_c[1] - 5, head_c[0] + 5, head_c[1] + 5], fill=_hex_rgba(pal["armor_light"]))
        draw.rectangle([head_c[0], head_c[1] - 2, head_c[0] + 4, head_c[1]], fill=_hex_rgba(pal["visor"]))
        draw.point((int(head_c[0] + 2), int(head_c[1] - 1)), fill=_hex_rgba(pal["visor_core"]))

        # Front leg
        knee_r = pt(0.0, 11.0, pose["leg_r_deg"], hip[0] + 2.0, hip[1] + 1.0)
        _draw_capsule(draw, (hip[0] + 2.0, hip[1] + 1.0), knee_r, 4, _hex_rgba(pal["armor_light"]))
        _draw_capsule(draw, knee_r, (knee_r[0] + 2.5, knee_r[1]), 3, _hex_rgba(pal["brass_hi"]))

        # Front arm + weapon
        hand_r = pt(0.0, 10.0, t_deg + pose["arm_r_deg"], shoulder[0] + 2.0, shoulder[1] + 2.0)
        _draw_capsule(draw, (shoulder[0] + 2.0, shoulder[1] + 2.0), hand_r, 3, _hex_rgba(pal["armor_light"]))
        w_tip = pt(0.0, 14.0, t_deg + pose["arm_r_deg"] + pose["weapon_deg"], hand_r[0], hand_r[1])
        _draw_capsule(draw, hand_r, w_tip, 2, _hex_rgba(pal["brass_hi"]))

        # Attack slash arc / item glow / vine rope
        if pose["swing_arc"] > 0.0:
            draw.arc([cx - 6, cy - 28, cx + 28, cy + 4], start=-70, end=55, fill=_hex_rgba(pal["visor_core"], 220), width=2)
        if pose["item_glow"] > 0.1:
            iy = int(head_c[1] - 10 - pose["item_glow"] * 4)
            draw.ellipse([cx - 4, iy - 4, cx + 4, iy + 4], fill=_hex_rgba(pal["brass_hi"]))
        if abs(pose["vine_angle"]) > 0.001 or pose["arm_l_deg"] < -150.0:
            vx = cx - math.sin(math.radians(pose["vine_angle"])) * 16.0
            draw.line([(vx, 0), hand_r], fill=_hex_rgba(pal["cloak_hi"]), width=2)

        outlined = _add_1px_outline(img, _hex_rgba(pal["outline"]))

        # Hurt flash tint (blended so character identity remains recognizable)
        if pose["flash"] > 0.1:
            f = pose["flash"]
            pix = outlined.load()
            outline_rgb = _hex_rgba(pal["outline"])[:3]
            for y in range(frame_h):
                for x in range(frame_w):
                    r, g, b, a = pix[x, y]
                    if a > 0 and (r, g, b) != outline_rgb:
                        pix[x, y] = (
                            int(r + (245 - r) * f),
                            int(g + (248 - g) * f),
                            int(b + (255 - b) * f),
                            a,
                        )

        # Ground-contact pinning: align lowest opaque pixel to frame_h - 2 on grounded clips
        if grounded:
            bbox = outlined.getbbox()
            if bbox:
                dy = (frame_h - 2) - (bbox[3] - 1)
                if dy != 0:
                    shifted = Image.new("RGBA", (frame_w, frame_h), (0, 0, 0, 0))
                    shifted.paste(outlined, (0, dy))
                    outlined = shifted

        return outlined

    def _default_events(self, anim_name: str, frame_count: int) -> list[AnimationEventMarker]:
        if anim_name in ("walk", "patrol", "run"):
            return [
                AnimationEventMarker(frame=1, name="footstep", payload={"foot": "left"}),
                AnimationEventMarker(frame=max(2, frame_count // 2 + 1), name="footstep", payload={"foot": "right"}),
            ]
        if anim_name == "attack":
            return [
                AnimationEventMarker(frame=max(1, frame_count // 3), name="hit_active"),
                AnimationEventMarker(frame=max(2, (frame_count * 2) // 3), name="hit_end"),
            ]
        if anim_name == "land":
            return [AnimationEventMarker(frame=1, name="land_impact")]
        if anim_name == "collect_item":
            return [AnimationEventMarker(frame=max(1, frame_count // 2), name="collect_chime")]
        if anim_name == "death":
            return [AnimationEventMarker(frame=max(1, frame_count - 1), name="death_complete")]
        return []

    def generate_package(
        self,
        character_id: str,
        character_name: str,
        role: str,
        animation_specs: list[dict[str, Any]],
        output_dir: Path,
        palette: dict[str, str] | None = None,
    ) -> AnimationPackage:
        pal = palette or (DEFAULT_PLAYER_PALETTE if role == "player" else DEFAULT_ENEMY_PALETTE)
        frame_w, frame_h = 64, 64
        pivot = [frame_w // 2, frame_h]

        output_dir.mkdir(parents=True, exist_ok=True)
        clips: list[AnimationClipSpec] = []
        sheet_rows: list[tuple[str, list[Image.Image]]] = []

        for spec in animation_specs:
            name = str(spec["name"])
            fps = float(spec.get("fps", 12.0))
            count = int(spec.get("frames", 6))
            loop = bool(spec.get("loop", True))
            grounded = bool(spec.get("grounded", True))

            clip_dir = output_dir / "frames" / name
            clip_dir.mkdir(parents=True, exist_ok=True)
            frames: list[Image.Image] = []

            strip = Image.new("RGBA", (frame_w * count, frame_h), (0, 0, 0, 0))
            for idx in range(count):
                pose = self._evaluate_pose(name, idx, count, role)
                fr = self._render_frame(pose, frame_w, frame_h, grounded, pal)
                fr.save(clip_dir / f"frame_{idx:03d}.png")
                strip.paste(fr, (idx * frame_w, 0))
                frames.append(fr)

            strip_path = output_dir / f"{character_id}_{name}_strip.png"
            strip.save(strip_path)
            sheet_rows.append((name, frames))

            clips.append(
                AnimationClipSpec(
                    name=name,
                    fps=fps,
                    frame_width=frame_w,
                    frame_height=frame_h,
                    frame_count=count,
                    pivot=pivot,
                    loop=loop,
                    grounded=grounded,
                    events=self._default_events(name, count),
                    sheet_path=str(strip_path),
                    frames_dir=str(clip_dir),
                )
            )

        max_cols = max((len(fr) for _, fr in sheet_rows), default=1)
        master_sheet = Image.new("RGBA", (max_cols * frame_w, len(sheet_rows) * frame_h), (0, 0, 0, 0))
        for row_idx, (_, frs) in enumerate(sheet_rows):
            for col_idx, fr in enumerate(frs):
                master_sheet.paste(fr, (col_idx * frame_w, row_idx * frame_h))
        master_sheet_path = output_dir / f"{character_id}_master_sheet.png"
        master_sheet.save(master_sheet_path)

        return AnimationPackage(
            schema_version=1,
            character_id=character_id,
            character_name=character_name,
            role=role,
            rig_type="2d_fk_articulated",
            source_backend=self.backend_id,
            body_parts_detected=["pelvis", "torso", "head", "cloak", "arm_l", "arm_r", "weapon", "leg_l", "leg_r", "foot_l", "foot_r"],
            skeleton=PLAYER_SKELETON,
            animations=clips,
            exported_assets={
                "master_sheet": str(master_sheet_path),
                "rows": [name for name, _ in sheet_rows],
            },
        )
