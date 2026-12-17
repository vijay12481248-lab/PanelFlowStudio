"""Unified async AudioEngine interface + serial GPU job queue (Voicebox pattern, spec §4).

The serial queue guarantees only one generation runs at a time, preventing GPU OOM
when multiple agents request generations concurrently. CPU-only DSP never enters this queue.
"""
from __future__ import annotations

import asyncio
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class GenerationRequest:
    prompt: str = ""
    duration_sec: float = 5.0
    seed: int | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class GenerationResult:
    job_id: str
    engine_used: str
    raw_files: list[str]
    seeds: list[int]
    duration_sec: float
    license_id: str


class SerialGPUQueue:
    """One GPU job at a time."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue = asyncio.Queue()
        self._worker: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    async def submit(self, coro_factory) -> object:
        async with self._lock:
            if self._worker is None or self._worker.done():
                self._worker = asyncio.create_task(self._run())
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        await self._queue.put((coro_factory, fut))
        return await fut

    async def _run(self) -> None:
        while True:
            factory, fut = await self._queue.get()
            try:
                result = await factory()
                if not fut.done():
                    fut.set_result(result)
            except BaseException as exc:  # propagate to the submitter
                if not fut.done():
                    fut.set_exception(exc)
            finally:
                self._queue.task_done()


class AudioEngine(ABC):
    name: str = "base"
    license_id: str = "MIT"
    capabilities: tuple[str, ...] = ()

    def __init__(self, config: dict | None = None) -> None:
        self.config = config or {}
        self.queue = SerialGPUQueue()

    @abstractmethod
    def available(self) -> tuple[bool, str]:
        """(available, reason). False must carry a recoverable hint — never silently mock."""
        raise NotImplementedError

    @abstractmethod
    async def generate(self, request: GenerationRequest) -> GenerationResult:
        raise NotImplementedError

    def new_job_id(self) -> str:
        return f"job_{self.name}_{uuid.uuid4().hex[:8]}"
