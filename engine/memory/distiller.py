"""Idle-GPU local Ollama (qwen3.5:9b) capsule distiller respecting VRAM admission."""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Dict, Optional

import httpx
from sqlalchemy.orm import Session

from engine.memory.capsule import apply_state_delta
from engine.memory.store import get_capsule, get_thread, list_turns
from engine.studio_team.json_extract import extract_json

logger = logging.getLogger("panelflow.memory.distiller")

OLLAMA_CHAT_URL = "http://127.0.0.1:11434/v1/chat/completions"
DEFAULT_DISTILL_MODEL = "qwen3.5:9b"
DISTILL_VRAM_MB = 5500.0

DistillSummarizer = Callable[[str], Awaitable[Dict[str, Any]]]


async def _default_ollama_summarizer(prompt: str) -> Dict[str, Any]:
    payload = {
        "model": DEFAULT_DISTILL_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.1,
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(OLLAMA_CHAT_URL, json=payload)
        resp.raise_for_status()
        data = resp.json()
    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    parsed = extract_json(content)
    return parsed if isinstance(parsed, dict) else {}


def _gpu_is_idle_for_distill() -> bool:
    """Check VRAM headroom cleanly without evicting ComfyUI."""
    try:
        from engine.system.resources import resource_manager

        admitted, _reason = resource_manager.can_admit_gpu_job(DISTILL_VRAM_MB, is_comfyui=False)
        return bool(admitted)
    except Exception:
        return False


async def distill_thread_capsule(
    db: Session,
    thread_id: str,
    *,
    summarizer: Optional[DistillSummarizer] = None,
    check_gpu: bool = True,
) -> Dict[str, Any]:
    """Compact recent canonical turns into the thread Capsule when GPU is idle (or custom summarizer injected)."""
    thread = get_thread(db, thread_id)
    if thread is None:
        raise KeyError(f"Unknown chat thread: {thread_id}")

    if check_gpu and summarizer is None and not _gpu_is_idle_for_distill():
        return {"distilled": False, "reason": "gpu_busy", "capsule": get_capsule(db, thread_id)}

    turns = [t for t in list_turns(db, thread_id, after_seq=0, limit=120) if t.get("status") == "ok"]
    if not turns:
        return {"distilled": False, "reason": "no_turns", "capsule": get_capsule(db, thread_id)}

    capsule = get_capsule(db, thread_id) or {}
    recent = turns[-16:]
    transcript = "\n".join(
        f"[#{t['seq']} {(t['provider_id'] or t['role']).upper()}] {t['content'][:900]}"
        for t in recent
    )
    prompt = (
        "Compress the conversation below into ONE strict JSON object with keys: "
        '"objective" (string), "summary" (concise markdown bullet summary), '
        '"decisions" (list of short locked decisions), '
        '"constraints" (list of constraints/rejected approaches), '
        '"open_questions" (list of unresolved items). Reply with JSON only.\n\n'
        f"Existing objective: {capsule.get('objective', '')}\n"
        f"Existing decisions: {capsule.get('decisions', [])}\n\n"
        f"Turns:\n{transcript}"
    )

    fn = summarizer or _default_ollama_summarizer
    try:
        delta = await fn(prompt)
    except Exception as exc:
        logger.warning("Capsule distillation skipped (%s)", type(exc).__name__)
        return {"distilled": False, "reason": f"error:{type(exc).__name__}", "capsule": capsule}

    if not delta:
        return {"distilled": False, "reason": "empty_delta", "capsule": capsule}

    updated = apply_state_delta(
        db,
        thread_id,
        delta,
        last_turn_seq=turns[-1]["seq"],
        provider_id="distiller:qwen3.5",
    )
    return {"distilled": True, "turns_compacted": len(recent), "capsule": updated}
