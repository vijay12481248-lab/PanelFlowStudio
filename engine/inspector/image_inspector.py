"""Unified Image Visual Quality Inspector combining CPU CV and Multi-Tile VLM Review."""
from __future__ import annotations

import asyncio
import io
import logging
from pathlib import Path
import time
from typing import List, Optional
import cv2
import numpy as np
from PIL import Image

from engine.inspector.decision import QualityDecisionEngine
from engine.inspector.face_engine import OpenFaceEngine
from engine.inspector.schema import DefectRecord, InspectorConfig, QualityDecision
from engine.inspector.topology import SkeletonTopologyValidator
from engine.motion_bank.dwpose_extractor import DWPoseExtractor
from engine.original.anatomy.tiles import tile_box

logger = logging.getLogger("panelflow.inspector.image")


def _locate(tiles: List[str], width: int, height: int) -> tuple[str, Optional[tuple[float, float, float, float]]]:
    """(most specific tile name, normalised bbox) from the views a defect was seen in: the union of the zoomed views, ('whole', None) when it was only seen
    on the whole picture."""
    named = [(t, box) for t in tiles if (box := tile_box(t, width, height)) is not None]
    if not named:
        return "whole", None
    bbox = (min(b[0] for _, b in named), min(b[1] for _, b in named), max(b[2] for _, b in named), max(b[3] for _, b in named))
    return named[0][0], bbox


class ImageInspector:
    """
    Independent Image Visual Quality Inspector.
    Fuses:
    1. DWPose 133-keypoint skeletal topology (CPU ONNX, Apache 2.0).
    2. OpenCV YuNet + SFace face analysis (CPU, Apache 2.0).
    3. Multi-tile blind VLM hand enumeration and text checking (Ollama qwen3.5:9b).
    """

    def __init__(
        self,
        config: Optional[InspectorConfig] = None,
        judges: Optional[list] = None,
    ):
        self.config = config or InspectorConfig()
        self.judges = judges
        if self.judges is None and self.config.enable_vlm:
            try:
                from engine.llm.registry import llm_registry
                from engine.original.judges import OllamaJudge
                ollama = llm_registry.get_ollama_provider()
                if ollama:
                    self.judges = [OllamaJudge(provider=ollama, name="qwen3.5:9b")]
            except Exception:
                self.judges = []
        if self.judges is None:
            self.judges = []

        self.dwpose = DWPoseExtractor()
        self.face_engine = OpenFaceEngine(conf_threshold=self.config.face_confidence)
        self.topology_validator = SkeletonTopologyValidator()
        self.decision_engine = QualityDecisionEngine(self.config)

    def is_ready(self) -> bool:
        """Checks if local ONNX and OpenCV model weights are present."""
        return self.dwpose.is_ready() and self.face_engine.is_ready()

    def inspect_image(
        self,
        image_data: bytes | str | Path,
        prompt: str = "",
        expected_people: Optional[int] = None,
    ) -> QualityDecision:
        """Alias for inspect(), providing uniform method naming."""
        return self.inspect(image_data=image_data, prompt=prompt, expected_people=expected_people)

    def inspect(
        self,
        image_data: bytes | str | Path,
        prompt: str = "",
        expected_people: Optional[int] = None,
    ) -> QualityDecision:
        """
        Executes full inspection across an image PNG/JPEG buffer or file path.
        """
        t0 = time.monotonic()
        all_defects: List[DefectRecord] = []

        if isinstance(image_data, (str, Path)):
            with open(image_data, "rb") as f:
                image_bytes = f.read()
        else:
            image_bytes = image_data

        # 1. Decode image bytes to NumPy arrays
        pil_img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        img_rgb = np.array(pil_img)
        img_bgr = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR)

        # 2. Stage 1: Computer Vision on CPU (Zero VRAM impact)
        # A stage the config enables but that gives no result is recorded in `incomplete` (never swallowed): the decision cannot be PASS.
        faces = []
        pose = None
        people_count = expected_people
        incomplete: List[str] = []

        if self.config.enable_face_check:
            if not self.face_engine.is_ready():
                incomplete.append("face_check: model weights missing")
            else:
                try:
                    faces = self.face_engine.detect_and_embed(img_bgr)
                except Exception as exc:
                    logger.warning("face_check stage failed: %s", exc)
                    incomplete.append(f"face_check: {type(exc).__name__}: {exc}")

        if self.config.enable_cv_topology:
            if not self.dwpose.is_ready():
                incomplete.append("cv_topology: DWPose model weights missing")
            else:
                try:
                    pose = self.dwpose.extract_frame_pose(img_rgb, frame_index=0, timestamp_sec=0.0)
                except Exception as exc:
                    logger.warning("cv_topology stage failed: %s", exc)
                    incomplete.append(f"cv_topology: {type(exc).__name__}: {exc}")

        # 3. Stage 2: Semantic VLM Review (if judges provided)
        hands_count = None
        if self.config.enable_vlm and not self.judges:
            incomplete.append("vlm: no judge available (Ollama not reachable or no provider registered)")
        elif self.config.enable_vlm:
            try:
                from engine.original.anatomy.review import review_picture
                report = asyncio.run(review_picture(self.judges, image_bytes, prompt))
                if report.status == "unverified":
                    incomplete.append("vlm: no judge gave a usable answer for the whole picture")
                if report.people is not None:
                    people_count = report.people

                # Map confirmed VLM defects to DefectRecords. The bbox is the union of the zoomed views the defect was seen in (None when it was
                # only seen on the whole picture: no location, so no local repair).
                height, width = img_rgb.shape[:2]
                for vlm_d in report.confirmed:
                    sev = "severe" if vlm_d.kind in ("extra_hands", "merged_bodies") else "moderate"
                    tile, bbox = _locate(vlm_d.tiles or [vlm_d.tile], width, height)
                    all_defects.append(
                        DefectRecord(
                            category=vlm_d.kind,
                            confidence=0.92,
                            severity=sev,
                            evidence=vlm_d.detail,
                            tile=tile,
                            bbox=bbox,
                            details={"bbox_source": "tile", "tiles": vlm_d.tiles} if bbox else {},
                            recommended_action="inpaint" if vlm_d.kind in ("extra_hands", "stray_text", "duplicate_object") else "redraw",
                        )
                    )
                for vlm_s in report.suspected:
                    tile, bbox = _locate(vlm_s.tiles or [vlm_s.tile], width, height)
                    all_defects.append(
                        DefectRecord(
                            category=vlm_s.kind,
                            confidence=0.65,
                            severity="minor",
                            evidence=f"Suspected: {vlm_s.detail}",
                            tile=tile,
                            bbox=bbox,
                            details={"bbox_source": "tile", "tiles": vlm_s.tiles} if bbox else {},
                            recommended_action="inpaint" if vlm_s.kind in ("extra_hands", "stray_text", "duplicate_object") else "redraw",
                        )
                    )
            except Exception as exc:
                logger.warning("vlm stage failed: %s", exc)
                incomplete.append(f"vlm: {type(exc).__name__}: {exc}")

        # 4. Rules that depend on HOW MANY PEOPLE are in the picture run last, with the best count there is (the VLM's, else the caller's). They never guess
        # "one person": two faces are an extra head and a hidden elbow is a floating wrist only when there really is one body. No count = not judged, and said so.
        skipped_rules: List[str] = []
        count_known = people_count is not None
        if pose is not None and pose.body:
            try:
                all_defects.extend(self.topology_validator.validate_pose(pose, people_count=people_count, count_known=count_known))
            except Exception as exc:
                logger.warning("topology rules failed: %s", exc)
                incomplete.append(f"cv_topology: {type(exc).__name__}: {exc}")
        if faces and self.config.enable_face_check:
            all_defects.extend(
                self.face_engine.check_face_defects(faces, people_count=people_count, identity_threshold=self.config.identity_similarity_threshold)
            )
        if not count_known and ((pose is not None and pose.body) or faces):
            skipped_rules.append("floating_wrist, extra_head: people count unknown (no VLM answer and none given)")

        elapsed = time.monotonic() - t0
        decision = self.decision_engine.evaluate(
            defects=all_defects,
            people_count=people_count,
            faces_count=len(faces),
            hands_count=hands_count,
            seconds=elapsed,
            incomplete=incomplete,
        )
        if skipped_rules:
            decision.metadata["skipped_rules"] = skipped_rules
        return decision

    # Alias for API uniformity
    inspect_image = inspect

