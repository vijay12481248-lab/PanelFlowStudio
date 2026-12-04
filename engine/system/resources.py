"""
Hardware resource telemetry and GPU admission controller for PanelFlow Studio.
Provides safe monitoring of RAM, NVIDIA GPU VRAM, active Ollama runtime allocations,
and enforces bounded concurrency across multi-project jobs.
"""
import os
import shutil
import subprocess
import time
import asyncio
import logging
from typing import Dict, Any, Tuple, Optional, Set
import psutil
import httpx
from urllib.parse import urlsplit
from engine.llm.providers.ollama import (
    OllamaEndpointAuthorization,
    load_ollama_endpoint_authorization,
    validate_ollama_endpoint,
)

logger = logging.getLogger("panelflow.system.resources")


def _validated_ollama_url(
    endpoint_url: str,
    authorization: OllamaEndpointAuthorization | None = None,
) -> str:
    """Validate again at the network boundary, independent of API callers."""
    local_ok, _ = validate_ollama_endpoint(endpoint_url)
    remote_ok, _ = validate_ollama_endpoint(
        endpoint_url,
        is_remote=True,
        authorization=authorization or load_ollama_endpoint_authorization(),
    )
    if not (local_ok or remote_ok):
        raise ValueError("Invalid Ollama endpoint")
    parsed = urlsplit(endpoint_url)
    if parsed.username or parsed.password or parsed.fragment or parsed.query or parsed.path not in ("", "/"):
        raise ValueError("Invalid Ollama endpoint: credentials, path, query and fragment are not allowed")
    return endpoint_url.rstrip("/")


VRAM_CONCURRENT_THRESHOLD_MB: float = 24000.0


class SystemResourceManager:
    """
    Manages hardware resource detection, memory telemetry, and admission
    for GPU-intensive inference and rendering tasks.
    """
    VRAM_CONCURRENT_THRESHOLD_MB: float = VRAM_CONCURRENT_THRESHOLD_MB

    def supports_concurrent_gpu(self) -> bool:
        """Checks if physical GPU capacity satisfies the >= 24 GB requirement."""
        gpu = self.get_gpu_memory()
        if not gpu.get("available"):
            return False
        return float(gpu.get("total_mb", 0.0) or 0.0) >= self.VRAM_CONCURRENT_THRESHOLD_MB

    def is_concurrent_pipeline_enabled(self) -> bool:
        """
        Evaluates whether concurrent GPU residency is enabled.
        Strict invariant: If physical VRAM is < 24,000 MB, this method MUST return False
        even if PANELFLOW_CONCURRENT_GPU_PIPELINE=1 is set, falling back to time-sliced eviction.
        """
        flag_val = os.environ.get("PANELFLOW_CONCURRENT_GPU_PIPELINE", "0").strip().lower()
        if flag_val not in ("1", "true", "yes"):
            return False
        if self.supports_concurrent_gpu():
            return True
        gpu = self.get_gpu_memory()
        total_mb = float(gpu.get("total_mb", 0.0) or 0.0)
        logger.warning(
            f"PANELFLOW_CONCURRENT_GPU_PIPELINE=1 requested, but physical GPU VRAM ({total_mb:.0f} MB) < "
            f"{self.VRAM_CONCURRENT_THRESHOLD_MB:.0f} MB. Falling back to time-sliced active eviction."
        )
        return False


    def __init__(self):
        self._concurrency_mode: str = "MANUAL"  # "AUTO" or "MANUAL"
        self._max_gpu_concurrency: int = 1      # Default: exactly 1 active Ollama/GPU request
        self._active_gpu_jobs: Set[str] = set()
        self._lock = asyncio.Lock()

    @property
    def concurrency_mode(self) -> str:
        return self._concurrency_mode

    @property
    def max_gpu_concurrency(self) -> int:
        return self._max_gpu_concurrency

    @property
    def active_gpu_jobs_count(self) -> int:
        return len(self._active_gpu_jobs)

    def set_concurrency(self, mode: str, max_concurrency: int = 1) -> Dict[str, Any]:
        mode_upper = mode.upper()
        if mode_upper not in ("AUTO", "MANUAL"):
            raise ValueError(f"Invalid concurrency mode: {mode}. Must be 'AUTO' or 'MANUAL'.")
        clamped = max(1, min(4, int(max_concurrency)))
        self._concurrency_mode = mode_upper
        self._max_gpu_concurrency = clamped
        logger.info(f"Updated GPU inference concurrency: mode={self._concurrency_mode}, limit={self._max_gpu_concurrency}")
        return {
            "concurrency_mode": self._concurrency_mode,
            "max_gpu_concurrency": self._max_gpu_concurrency,
        }

    def get_system_memory(self) -> Dict[str, Any]:
        """Reads host RAM usage via psutil."""
        try:
            vm = psutil.virtual_memory()
            return {
                "total_bytes": vm.total,
                "available_bytes": vm.available,
                "used_bytes": vm.used,
                "total_gb": round(vm.total / (1024**3), 2),
                "available_gb": round(vm.available / (1024**3), 2),
                "used_percent": round(vm.percent, 1),
                "sufficient_for_inference": vm.available >= 1.5 * (1024**3),
            }
        except Exception as e:
            logger.warning(f"Failed to read system memory: {e}")
            return {
                "total_gb": 0.0,
                "available_gb": 0.0,
                "used_percent": 0.0,
                "sufficient_for_inference": True,
            }

    def get_gpu_memory(self) -> Dict[str, Any]:
        """
        Reads dedicated GPU VRAM using nvidia-smi with safe fallback to CPU-only telemetry.
        """
        smi = shutil.which("nvidia-smi")
        if smi:
            try:
                res = subprocess.run(
                    [
                        smi,
                        "--query-gpu=name,memory.total,memory.free,memory.used",
                        "--format=csv,noheader,nounits",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                )
                if res.returncode == 0 and res.stdout.strip():
                    parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
                    name = parts[0]
                    total_mb = float(parts[1])
                    free_mb = float(parts[2])
                    used_mb = float(parts[3])
                    return {
                        "available": True,
                        "device_name": name,
                        "total_mb": total_mb,
                        "free_mb": free_mb,
                        "used_mb": used_mb,
                        "used_percent": round((used_mb / max(1.0, total_mb)) * 100, 1),
                        "headroom_mb": free_mb,
                    }
            except Exception as e:
                logger.debug(f"nvidia-smi query failed: {e}")

        # Fallback PyTorch CUDA detection if available
        try:
            import torch
            if torch.cuda.is_available():
                device_name = torch.cuda.get_device_name(0)
                total_b = torch.cuda.get_device_properties(0).total_memory
                allocated_b = torch.cuda.memory_allocated(0)
                reserved_b = torch.cuda.memory_reserved(0)
                total_mb = round(total_b / (1024**2), 1)
                used_mb = round(allocated_b / (1024**2), 1)
                free_mb = max(0.0, total_mb - round(reserved_b / (1024**2), 1))
                return {
                    "available": True,
                    "device_name": device_name,
                    "total_mb": total_mb,
                    "free_mb": free_mb,
                    "used_mb": used_mb,
                    "used_percent": round((used_mb / max(1.0, total_mb)) * 100, 1),
                    "headroom_mb": free_mb,
                }
        except Exception:
            pass

        return {
            "available": False,
            "device_name": "CPU / System Integrated",
            "total_mb": 0.0,
            "free_mb": 0.0,
            "used_mb": 0.0,
            "used_percent": 0.0,
            "headroom_mb": 0.0,
        }

    async def get_ollama_runtime(
        self,
        endpoint_url: str = "http://127.0.0.1:11434",
        auth_token: Optional[str] = None,
        authorization: OllamaEndpointAuthorization | None = None,
    ) -> Dict[str, Any]:
        """
        Inspects running models, allocated VRAM, and context sizes via Ollama GET /api/ps.
        """
        headers = {}
        if auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"

        try:
            clean_url = _validated_ollama_url(endpoint_url, authorization)
            async with httpx.AsyncClient(timeout=3.0, headers=headers, follow_redirects=False) as client:
                res = await client.get(f"{clean_url}/api/ps")
                if res.status_code == 200:
                    data = res.json()
                    models = []
                    total_vram_bytes = 0
                    for m in data.get("models", []):
                        vram_bytes = m.get("size_vram", m.get("size", 0))
                        total_vram_bytes += vram_bytes
                        models.append({
                            "name": m.get("name", ""),
                            "model": m.get("model", ""),
                            "size_mb": round(m.get("size", 0) / (1024**2), 1),
                            "vram_mb": round(vram_bytes / (1024**2), 1),
                            "context_length": m.get("context_length", 0),
                            "runner": m.get("runner", "llamacpp"),
                            "expires_at": m.get("expires_at", ""),
                        })
                    return {
                        "online": True,
                        "loaded_models_count": len(models),
                        "total_ollama_vram_mb": round(total_vram_bytes / (1024**2), 1),
                        "models": models,
                    }
        except Exception as e:
            logger.debug(f"Failed to inspect Ollama /api/ps: {e}")

        return {
            "online": False,
            "loaded_models_count": 0,
            "total_ollama_vram_mb": 0.0,
            "models": [],
        }

    async def get_full_telemetry(
        self,
        ollama_endpoint: str = "http://127.0.0.1:11434",
        auth_token: Optional[str] = None,
        authorization: OllamaEndpointAuthorization | None = None,
    ) -> Dict[str, Any]:
        """Aggregates host RAM, GPU VRAM, active scheduler jobs, and Ollama runtime telemetry."""
        ram = self.get_system_memory()
        gpu = self.get_gpu_memory()
        ollama = await self.get_ollama_runtime(ollama_endpoint, auth_token, authorization)

        # Dynamic Auto-concurrency adjustment
        effective_concurrency = self._max_gpu_concurrency
        if self._concurrency_mode == "AUTO":
            # If GPU has >= 8GB free VRAM and RAM available >= 8GB, allow 2 parallel requests
            if gpu.get("available") and gpu.get("free_mb", 0) >= 8000 and ram.get("available_gb", 0) >= 8.0:
                effective_concurrency = 2
            else:
                effective_concurrency = 1

        return {
            "ram": ram,
            "gpu": gpu,
            "ollama": ollama,
            "scheduler": {
                "concurrency_mode": self._concurrency_mode,
                "configured_limit": self._max_gpu_concurrency,
                "effective_limit": effective_concurrency,
                "active_gpu_jobs": list(self._active_gpu_jobs),
                "active_count": len(self._active_gpu_jobs),
                "available_slots": max(0, effective_concurrency - len(self._active_gpu_jobs)),
            },
        }

    def can_admit_gpu_job(self, required_vram_mb: float = 0.0, is_comfyui: bool = False) -> Tuple[bool, str]:
        """
        Determines whether a GPU-bound job (VLM, LLM, TTS, or GPU render) can be admitted.
        Returns (True, 'Admitted') or (False, 'Reason').
        """
        if self.is_concurrent_pipeline_enabled():
            effective_limit = max(2, self._max_gpu_concurrency)
        elif self._concurrency_mode == "AUTO":
            gpu = self.get_gpu_memory()
            ram = self.get_system_memory()
            if (
                gpu.get("available")
                and gpu.get("total_mb", 0) >= self.VRAM_CONCURRENT_THRESHOLD_MB
                and gpu.get("free_mb", 0) >= 8000
                and ram.get("available_gb", 0) >= 8.0
            ):
                effective_limit = 2
            else:
                effective_limit = 1
        else:
            effective_limit = self._max_gpu_concurrency

        if len(self._active_gpu_jobs) >= effective_limit:
            return False, f"GPU inference queue busy ({len(self._active_gpu_jobs)}/{effective_limit} active slots)."

        # Check VRAM headroom if specified and GPU is available
        if required_vram_mb > 0:
            gpu = self.get_gpu_memory()
            if gpu.get("available"):
                if is_comfyui:
                    # ComfyUI retains model weights in its CUDA allocator across runs to accelerate
                    # subsequent generations, so nvidia-smi free_mb reflects ComfyUI's resident memory
                    # rather than external starvation. Verify physical GPU total capacity supports it.
                    if gpu.get("total_mb", 0) < required_vram_mb:
                        return False, f"GPU total VRAM {gpu.get('total_mb', 0):.0f}MB is below required {required_vram_mb:.0f}MB."
                elif gpu.get("free_mb", 0) < required_vram_mb:
                    return False, f"Insufficient GPU VRAM: {gpu.get('free_mb', 0):.0f}MB free, required {required_vram_mb:.0f}MB."

        return True, "Admitted"

    async def _try_free_comfyui_cache(self) -> None:
        """Asks ComfyUI to release model weights and free CUDA memory pool if running."""
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                await client.post("http://127.0.0.1:8188/free", json={"unload_models": True, "free_memory": True})
        except Exception:
            pass

    async def _try_evict_ollama(
        self,
        endpoint_url: str = "http://127.0.0.1:11434",
        models: list[str] | None = None,
        authorization: OllamaEndpointAuthorization | None = None,
    ) -> bool:
        """Issues an immediate eviction request (keep_alive: 0) to release Ollama VRAM."""
        try:
            clean_url = _validated_ollama_url(endpoint_url, authorization)
            targets: list[str] = list(models) if models else []
            if not targets:
                targets = ["qwen3.5:9b"]
            elif "qwen3.5:9b" not in targets:
                targets.append("qwen3.5:9b")

            async with httpx.AsyncClient(timeout=5.0, follow_redirects=False) as client:
                for m in targets:
                    logger.info(f"Evicting Ollama model '{m}' via keep_alive: 0")
                    await client.post(
                        f"{clean_url}/api/generate",
                        json={"model": m, "keep_alive": 0},
                    )
            return True
        except Exception as exc:
            logger.debug(f"Failed to evict Ollama model(s): {exc}")
            return False

    async def acquire_gpu_slot(self, job_id: str, required_vram_mb: float = 0.0, is_comfyui: bool = False) -> bool:
        """Atomically claims a GPU inference execution slot."""
        async with self._lock:
            if is_comfyui and required_vram_mb > 0:
                try:
                    ollama_state = await self.get_ollama_runtime()
                    ollama_vram = float(ollama_state.get("total_ollama_vram_mb", 0.0) or 0.0)
                    gpu = self.get_gpu_memory()
                    if gpu.get("available") and ollama_vram > 0:
                        concurrent_allowed = self.is_concurrent_pipeline_enabled()
                        available_for_comfy = gpu.get("total_mb", 0.0) - ollama_vram - 4000.0

                        if not concurrent_allowed or available_for_comfy < required_vram_mb:
                            logger.info(
                                f"Ollama is using {ollama_vram:.0f}MB VRAM (concurrent_allowed={concurrent_allowed}, "
                                f"available={available_for_comfy:.0f}MB < required={required_vram_mb:.0f}MB). "
                                "Triggering active Ollama eviction."
                            )
                            loaded_models = [
                                m.get("name") or m.get("model")
                                for m in ollama_state.get("models", [])
                                if (m.get("name") or m.get("model"))
                            ]
                            await self._try_evict_ollama(models=loaded_models or ["qwen3.5:9b"])

                            # Low-latency verification loop: up to 3 checks (50ms, 100ms, 150ms)
                            for attempt in range(3):
                                await asyncio.sleep(0.05 * (attempt + 1))
                                ollama_state = await self.get_ollama_runtime()
                                ollama_vram = float(ollama_state.get("total_ollama_vram_mb", 0.0) or 0.0)
                                if ollama_vram == 0:
                                    break

                            gpu = self.get_gpu_memory()
                            available_for_comfy = gpu.get("total_mb", 0.0) - ollama_vram - 4000.0
                            if available_for_comfy < required_vram_mb:
                                logger.info(f"Holding ComfyUI job: Ollama still using {ollama_vram:.0f}MB VRAM after eviction")
                                return False
                except Exception as exc:
                    logger.debug(f"Error during Ollama VRAM eviction check: {exc}")

            admitted, reason = self.can_admit_gpu_job(required_vram_mb, is_comfyui=is_comfyui)
            if not admitted and not is_comfyui and required_vram_mb > 0:
                await self._try_free_comfyui_cache()
                try:
                    ollama_state = await self.get_ollama_runtime()
                    if float(ollama_state.get("total_ollama_vram_mb", 0.0) or 0.0) > 0:
                        loaded_models = [
                            m.get("name") or m.get("model")
                            for m in ollama_state.get("models", [])
                            if (m.get("name") or m.get("model"))
                        ]
                        await self._try_evict_ollama(models=loaded_models or ["qwen3.5:9b"])
                except Exception:
                    pass
                # Brief WDDM/CUDA memory-release barrier before re-checking VRAM admission
                for attempt in range(4):
                    admitted, reason = self.can_admit_gpu_job(required_vram_mb, is_comfyui=is_comfyui)
                    if admitted:
                        break
                    await asyncio.sleep(0.15 * (attempt + 1))
                else:
                    admitted, reason = self.can_admit_gpu_job(required_vram_mb, is_comfyui=is_comfyui)

            if admitted:
                self._active_gpu_jobs.add(job_id)
                logger.info(f"GPU slot acquired for job {job_id} ({len(self._active_gpu_jobs)} active)")
                return True
            return False

    async def release_gpu_slot(self, job_id: str) -> None:
        """Atomically releases a claimed GPU inference slot."""
        async with self._lock:
            if job_id in self._active_gpu_jobs:
                self._active_gpu_jobs.remove(job_id)
                logger.info(f"GPU slot released for job {job_id} ({len(self._active_gpu_jobs)} active)")

    async def prepare_vram_for(
        self,
        target: str,
        *,
        min_free_mb: float = 0.0,
        free_comfy: bool = False,
        wait_s: float = 3.5,
    ) -> Dict[str, Any]:
        """Coordinate mutually-exclusive 16GB GPU residency across ComfyUI, Ollama, ACE-Step, and Qwen3-TTS."""
        target_norm = (target or "comfyui").strip().lower()
        defaults = {"comfyui": 8000.0, "audio_music": 5500.0, "tts": 3500.0, "ollama": 6000.0}
        need_mb = float(min_free_mb if min_free_mb > 0 else defaults.get(target_norm, 4000.0))

        before_gpu = self.get_gpu_memory()
        before_free = float(before_gpu.get("free_mb", 0.0) or 0.0)
        actions: list[str] = []

        if target_norm == "comfyui":
            ollama_state = await self.get_ollama_runtime()
            if float(ollama_state.get("total_ollama_vram_mb", 0.0) or 0.0) > 0:
                loaded = [
                    m.get("name") or m.get("model")
                    for m in ollama_state.get("models", [])
                    if (m.get("name") or m.get("model"))
                ]
                if await self._try_evict_ollama(models=loaded or ["qwen3.5:9b"]):
                    actions.append("evict_ollama")
            if free_comfy:
                await self._try_free_comfyui_cache()
                actions.append("free_comfyui")
        elif target_norm in ("audio_music", "tts", "ollama"):
            if free_comfy or not before_gpu.get("available") or before_free < need_mb:
                await self._try_free_comfyui_cache()
                actions.append("free_comfyui")
            if target_norm in ("audio_music", "tts"):
                ollama_state = await self.get_ollama_runtime()
                if float(ollama_state.get("total_ollama_vram_mb", 0.0) or 0.0) > 0:
                    loaded = [
                        m.get("name") or m.get("model")
                        for m in ollama_state.get("models", [])
                        if (m.get("name") or m.get("model"))
                    ]
                    if await self._try_evict_ollama(models=loaded or ["qwen3.5:9b"]):
                        actions.append("evict_ollama")

        after_gpu = self.get_gpu_memory()
        after_free = float(after_gpu.get("free_mb", 0.0) or 0.0)
        deadline = time.monotonic() + max(0.0, wait_s)
        while after_gpu.get("available") and after_free < need_mb and time.monotonic() < deadline:
            await asyncio.sleep(0.25)
            after_gpu = self.get_gpu_memory()
            after_free = float(after_gpu.get("free_mb", 0.0) or 0.0)

        return {
            "target": target_norm,
            "required_free_mb": need_mb,
            "before_free_mb": before_free,
            "after_free_mb": after_free,
            "satisfied": (not after_gpu.get("available")) or (after_free >= need_mb),
            "actions": actions,
        }

    def prepare_vram_for_sync(
        self,
        target: str,
        *,
        min_free_mb: float = 0.0,
        free_comfy: bool = False,
        wait_s: float = 3.5,
    ) -> Dict[str, Any]:
        """Thread-safe synchronous wrapper for prepare_vram_for() usable inside worker threads."""
        try:
            asyncio.get_running_loop()
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(
                    lambda: asyncio.run(
                        self.prepare_vram_for(target, min_free_mb=min_free_mb, free_comfy=free_comfy, wait_s=wait_s)
                    )
                ).result(timeout=max(10.0, wait_s + 6.0))
        except RuntimeError:
            return asyncio.run(
                self.prepare_vram_for(target, min_free_mb=min_free_mb, free_comfy=free_comfy, wait_s=wait_s)
            )

    async def benchmark_concurrency(
        self,
        endpoint_url: str = "http://127.0.0.1:11434",
        model: str = "qwen3.5:9b",
        auth_token: Optional[str] = None,
        authorization: OllamaEndpointAuthorization | None = None,
    ) -> Dict[str, Any]:
        """
        Benchmarks sequential vs 2-request concurrent performance under identical workloads.
        """
        headers = {}
        if auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"

        clean_url = _validated_ollama_url(endpoint_url, authorization)
        test_payload = {
            "model": model,
            "prompt": "Summarize the essence of courage in exactly two sentences.",
            "stream": False,
            "options": {"num_predict": 64, "temperature": 0.1},
        }

        # 1. Measure sequential execution (2 requests back-to-back)
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=60.0, headers=headers, follow_redirects=False) as client:
            r1 = await client.post(f"{clean_url}/api/generate", json=test_payload)
            if r1.status_code != 200:
                raise RuntimeError(f"Ollama benchmark failed: HTTP {r1.status_code}")
            r2 = await client.post(f"{clean_url}/api/generate", json=test_payload)
            if r2.status_code != 200:
                raise RuntimeError(f"Ollama benchmark failed: HTTP {r2.status_code}")
        seq_duration = time.perf_counter() - t0

        # 2. Measure concurrent execution (2 requests simultaneously via asyncio.gather)
        t1 = time.perf_counter()
        async with httpx.AsyncClient(timeout=60.0, headers=headers, follow_redirects=False) as client:
            c1, c2 = await asyncio.gather(
                client.post(f"{clean_url}/api/generate", json=test_payload),
                client.post(f"{clean_url}/api/generate", json=test_payload),
            )
            for response in (c1, c2):
                if response.status_code != 200:
                    raise RuntimeError(f"Ollama benchmark failed: HTTP {response.status_code}")
        concurrent_duration = time.perf_counter() - t1

        speedup_ratio = round(seq_duration / max(0.001, concurrent_duration), 2)
        recommendation = "2 concurrent requests supported with positive throughput scaling." if speedup_ratio >= 1.25 else "Sequential execution recommended (concurrency did not scale or caused compute bottleneck)."

        return {
            "model_tested": model,
            "sequential_duration_sec": round(seq_duration, 3),
            "concurrent_duration_sec": round(concurrent_duration, 3),
            "speedup_ratio": speedup_ratio,
            "recommendation": recommendation,
        }


resource_manager = SystemResourceManager()
