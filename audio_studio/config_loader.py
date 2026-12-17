"""Config + QA-profile loading (config/models.yaml, config/qa_profiles.yaml)."""
from __future__ import annotations

import os
from functools import lru_cache

import yaml

from .paths import CONFIG_DIR


def _expand(value):
    if isinstance(value, str) and "${" in value:
        # Minimal ${VAR:-default} expansion for the few paths in models.yaml.
        import re
        def repl(m):
            expr = m.group(1)
            if ":-" in expr:
                var, default = expr.split(":-", 1)
                return os.environ.get(var, default)
            return os.environ.get(expr, "")
        return re.sub(r"\$\{([^}]+)\}", repl, value)
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand(v) for v in value]
    return value


@lru_cache(maxsize=None)
def load_models() -> dict:
    path = CONFIG_DIR / "models.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    return _expand(data or {})


@lru_cache(maxsize=None)
def load_qa_profiles() -> dict:
    path = CONFIG_DIR / "qa_profiles.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    return data or {"buses": {}, "max_retries": 3}
