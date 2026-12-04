"""Ask the real vision model the blind staging read on candidate stills, so a picture is judged by the same witness the pipeline uses.

  .venv\\Scripts\\python.exe tools/reels/blind_probe.py <image> [<image> ...]

Prints camera / figures / facing / blow for each picture. Nothing is drawn and nothing is scored by hand.
"""
import asyncio
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from engine.llm.registry import llm_registry  # noqa: E402
from engine.original.scene_check import _blind_read  # noqa: E402


async def main(paths: list[Path]) -> None:
    provider = llm_registry.get_ollama_provider()
    if not await provider.health_check():
        raise SystemExit("Ollama is not answering: start it before probing")
    states = ["striking", "blocking", "readying", "struck", "falling", "dodging", "other"]
    for p in paths:
        read = await _blind_read(provider, p, states)
        print(f"{p.name:24s} {read.model_dump() if read else 'unreadable'}", flush=True)


if __name__ == "__main__":
    asyncio.run(main([Path(a) for a in sys.argv[1:]]))
