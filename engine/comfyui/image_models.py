"""Unified image-model registry: model name -> approved ComfyUI workflow(s), with licensing status.

The workflow registry (workflow_registry.json) stays the source of truth for graphs, checksums
and patch slots; this module maps product-level model names ("z-image-turbo", "qwen-image-edit-2509")
to those workflow ids per capability, and encodes the licensing gate:

- status=production     -> may be a production default (currently only z-image-turbo)
- status=candidate      -> Apache-2.0, benchmark-selectable, NOT default until promoted by benchmark + owner decision
- status=benchmark_only -> commercial-OK license but outside the Apache-only production policy (SDXL/OpenRAIL)
- status=retired/rejected -> commercial_ok=False; resolve() refuses

Callers that want a model rather than a workflow resolve here first, then pass the workflow_id
to ArtEngine.generate/edit - so switching models never touches call sites (mission §9).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

_REGISTRY_FILE = Path(__file__).with_name("image_model_registry.json")


class ImageModelError(RuntimeError):
    """Unknown model, unsupported capability, or a licensing-gate refusal."""


@dataclass(frozen=True)
class ImageModel:
    name: str
    display_name: str
    status: str
    license: str
    commercial_ok: bool
    workflows: dict[str, str] = field(default_factory=dict)
    vram_tier: str = ""
    repository: str = ""
    license_url: str = ""

    @property
    def production_allowed(self) -> bool:
        return self.status == "production" and self.commercial_ok


class ImageModelRegistry:
    def __init__(self, models: list[ImageModel] | None = None):
        self._models = {m.name: m for m in models} if models is not None else self._load()

    @staticmethod
    def _load() -> dict[str, ImageModel]:
        raw = json.loads(_REGISTRY_FILE.read_text(encoding="utf-8"))
        models = {}
        for entry in raw["models"]:
            models[entry["name"]] = ImageModel(
                name=entry["name"],
                display_name=entry.get("display_name", entry["name"]),
                status=entry["status"],
                license=entry.get("license", ""),
                commercial_ok=bool(entry.get("commercial_ok", False)),
                workflows=dict(entry.get("workflows", {})),
                vram_tier=entry.get("vram_tier", ""),
                repository=entry.get("repository", ""),
                license_url=entry.get("license_url", ""),
            )
        return models

    def list(self) -> list[ImageModel]:
        return list(self._models.values())

    def get(self, name: str) -> ImageModel:
        try:
            return self._models[name]
        except KeyError:
            raise ImageModelError(f"Unknown image model {name!r}; known: {sorted(self._models)}") from None

    def production_default(self) -> ImageModel:
        for model in self._models.values():
            if model.production_allowed:
                return model
        raise ImageModelError("No production_allowed image model in the registry")

    def resolve(self, name: str, capability: str, *, allow_benchmark_only: bool = False) -> str:
        """Workflow id for (model, capability) - e.g. ("z-image-turbo", "text_to_image").

        Refuses non-commercial models outright, and benchmark_only models unless the caller
        explicitly opts in (the measurement harness does; production code never passes this).
        """
        model = self.get(name)
        if not model.commercial_ok:
            raise ImageModelError(
                f"Model {name!r} fails the commercial licensing gate ({model.license}); refusing to resolve")
        if model.status == "benchmark_only" and not allow_benchmark_only:
            raise ImageModelError(
                f"Model {name!r} is benchmark_only (outside the Apache-only production policy); "
                "pass allow_benchmark_only=True only from measurement code")
        try:
            return model.workflows[capability]
        except KeyError:
            raise ImageModelError(
                f"Model {name!r} has no workflow for capability {capability!r}; available: {sorted(model.workflows)}") from None

    def validate_against(self, workflow_ids: set[str]) -> list[str]:
        """Every workflow id referenced here must exist in the workflow registry. Returns problems."""
        problems = []
        for model in self._models.values():
            for capability, workflow_id in model.workflows.items():
                if workflow_id not in workflow_ids:
                    problems.append(f"{model.name}:{capability} -> {workflow_id} not in workflow registry")
        return problems
