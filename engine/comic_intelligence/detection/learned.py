"""Adapter for the fine-tuned RT-DETRv2 panel/bubble/promo model.

The model is optional. When it is not installed the engine says so and the
classical detector runs; it never silently substitutes another model. The
weights live under the existing model store
(``PanelFlow Studio/models/panel_detector``) and were trained on
1920x3840 windows scaled to 512x1024, so this adapter reproduces that window.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import cv2

from ..tiling import merge_tiled_panels, plan_tiles
from ..types import Bubble, CieSettings, PanelCandidate, PanelKind
from .base import DetectorResult, register


CLASSES = ("panel", "bubble", "promo")
THRESHOLDS = {"panel": 0.5, "bubble": 0.4, "promo": 0.4}
MODEL_W, MODEL_H = 512, 1024
WINDOW_W, WINDOW_H = 1920, 3840


class ModelUnavailable(RuntimeError):
    pass


def _model_dir() -> Path:
    from engine.config.settings import settings as app_settings
    from engine.training.registry import ModelStore
    return ModelStore().current_path("panel_detector") or app_settings.app_data_dir / "models" / "panel_detector"


class LearnedPanelDetector:
    name = "rtdetr_panel"
    version = "rtdetr-panel-1"

    def __init__(self, path: Path | None = None, device: str | None = None):
        self._path = Path(path) if path else None
        self._device = device
        self._model = None
        self._torch = None

    def model_path(self) -> Path:
        return self._path or _model_dir()

    def available(self) -> bool:
        return (self.model_path() / "config.json").is_file()

    def _load(self):
        if self._model is not None:
            return self._model, self._torch
        if not self.available():
            raise ModelUnavailable(f"panel detector weights not found at {self.model_path()}")
        try:
            import torch
            from transformers import RTDetrV2ForObjectDetection
        except Exception as error:  # pragma: no cover - optional dependency
            raise ModelUnavailable(f"torch/transformers unavailable: {error}") from error
        device = self._device or ("cuda" if torch.cuda.is_available() else "cpu")
        model = RTDetrV2ForObjectDetection.from_pretrained(str(self.model_path())).to(device).eval()
        self._model, self._torch = model, torch
        self._device = device
        return model, torch

    def unload(self) -> None:
        self._model = None
        if self._torch is not None and self._device == "cuda":
            try:
                self._torch.cuda.empty_cache()
            except Exception:
                pass

    def detect(self, rgb: np.ndarray, page_id: str, *, settings: CieSettings) -> DetectorResult:
        model, torch = self._load()
        height, width = rgb.shape[:2]
        plan = plan_tiles(width, height, max(WINDOW_W, WINDOW_H), WINDOW_H // 2)
        panels: list[PanelCandidate] = []
        bubbles: list[Bubble] = []
        promos: list[tuple[int, int, int, int, float]] = []
        with torch.inference_mode():
            for tile in plan.tiles:
                crop = rgb[tile.y:tile.y + tile.height, tile.x:tile.x + tile.width]
                resized = cv2.resize(crop, (MODEL_W, MODEL_H), interpolation=cv2.INTER_AREA)
                tensor = torch.from_numpy(resized.astype(np.float32) / 255.0).permute(2, 0, 1)[None]
                tensor = tensor.to(self._device)
                output = model(pixel_values=tensor)
                scores, labels = output.logits.sigmoid()[0].max(-1)
                order = scores.argsort(descending=True)[:80].tolist()
                boxes = output.pred_boxes[0].tolist()
                for rank in order:
                    score = float(scores[rank])
                    cls = CLASSES[int(labels[rank])]
                    if score < THRESHOLDS[cls]:
                        continue
                    cx, cy, bw, bh = boxes[rank]
                    x0 = tile.x + (cx - bw / 2) * tile.width
                    y0 = tile.y + (cy - bh / 2) * tile.height
                    x1 = tile.x + (cx + bw / 2) * tile.width
                    y1 = tile.y + (cy + bh / 2) * tile.height
                    x0, y0 = max(0, x0), max(0, y0)
                    x1, y1 = min(width, x1), min(height, y1)
                    box = (int(x0), int(y0), max(1, int(x1 - x0)), max(1, int(y1 - y0)))
                    if cls == "bubble":
                        bubbles.append(Bubble(box, confidence=score, source=self.name))
                    elif cls == "promo":
                        promos.append((*box, score))
                    elif cls == "panel":
                        panels.append(PanelCandidate(
                            id=f"{page_id}:{box[0]}:{box[1]}:{box[2]}:{box[3]}",
                            box=box,
                            detection_confidence=score,
                            boundary_confidence=min(1.0, score + 0.05),
                            panel_kind=PanelKind.STANDARD,
                            source_tile=tile.id,
                            detection_method=self.name,
                        ))
        merged = merge_tiled_panels(panels, plan)
        for panel in merged:
            px, py, pw, ph = panel.box
            p_area = max(1, pw * ph)
            promo_hits = []
            for rx, ry, rw, rh, rscore in promos:
                ix = max(0, min(px + pw, rx + rw) - max(px, rx))
                iy = max(0, min(py + ph, ry + rh) - max(py, ry))
                if ix * iy > 0 and (ix * iy) / p_area >= 0.04:
                    promo_hits.append({"box": [rx, ry, rw, rh], "confidence": round(rscore, 3), "area_share": round((ix * iy) / p_area, 3)})
            if promo_hits:
                panel.evidence["promo_hits"] = promo_hits
        merged.sort(key=lambda p: (p.box[1], p.box[0]))
        return DetectorResult(panels=merged, bubbles=bubbles, notes=[f"model={self.model_path()}", f"promos={len(promos)}"])


detector = LearnedPanelDetector()
register(detector)
