"""Probe the vision model with a direct binary question about a hit reaction (is the figure being hit, or hitting?).

  .venv\\Scripts\\python.exe tools/reels/hit_probe.py <image> [<image> ...]
"""
import asyncio
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from engine.llm.registry import llm_registry  # noqa: E402

QUESTION = (
    "Look only at the person in the picture and answer in one word.\n"
    "Is this person TAKING a hit - knocked backward, off balance, head thrown back by a blow that already landed - "
    "or is this person GIVING a hit - throwing a punch or kick outward, driving forward, on the attack?\n"
    "Answer 'taking' or 'giving'."
)


async def main(paths: list[Path]) -> None:
    provider = llm_registry.get_ollama_provider()
    if not await provider.health_check():
        raise SystemExit("Ollama is not answering: start it before probing")
    for p in paths:
        raw = await provider.analyze_vision(p, QUESTION, max_tokens=40, temperature=0.0)
        print(f"{p.name:22s} {str(raw).strip()[:80]}", flush=True)


if __name__ == "__main__":
    asyncio.run(main([Path(a) for a in sys.argv[1:]]))
