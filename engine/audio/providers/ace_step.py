"""
ACE-Step 1.5 Local Music Provider Adapter for PanelFlow Studio (Chapter 9).

Connects to the local ACE-Step REST API daemon on port 8001.
Implements task submission, polling, 48 kHz resampling, silence trimming,
seamless loop post-processing, acoustic QA metrics, multi-candidate takes,
and contained persistence.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import os
import random
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from math import gcd
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from engine.audio.models.music_plan import MusicTakeRecord
from engine.audio.studio.loop import (
    analyze_audio_quality,
    create_seamless_loop,
    trim_dead_silence,
)
from engine.security.paths import ensure_contained_directory, write_contained_bytes

logger = logging.getLogger("panelflow.audio.ace_step")

DEFAULT_ACE_STEP_URL = os.environ.get("ACESTEP_API_URL", "http://127.0.0.1:8001")
TOOLS_ROOT = Path(os.environ.get("PANELFLOW_LOCAL_TOOLS_ROOT", r"D:\Tools"))
ACE_STEP_DIR = TOOLS_ROOT / "ACE-Step-1.5"
ACE_STEP_PYTHON = ACE_STEP_DIR / ".venv" / "Scripts" / "python.exe"
LORA_OUTPUT_DIR = ACE_STEP_DIR / "lora_output"
TARGET_SR = 48000

GAME_LORA_PROFILES: Dict[str, Dict[str, Any]] = {
    "gamedev_music": {
        "adapter_name": "gamedev_music",
        "dir_name": "gamedev_music_sft",
        "default_scale": 0.75,
        "compatible_models": ("acestep-v15-sft",),
        "label": "Game Music, Boss, Ambience & Choral (SFT LoRA)",
    },
    "gamedev_sfx": {
        "adapter_name": "gamedev_sfx",
        "dir_name": "gamedev_sfx_sft",
        "default_scale": 0.95,
        "compatible_models": ("acestep-v15-sft",),
        "label": "Game SFX, Foley & UI (SFT LoRA)",
    },
}


class ACEStepProvider:
    """Local AI Music Provider Adapter interfacing with ACE-Step 1.5 REST API."""

    def __init__(self, base_url: str = DEFAULT_ACE_STEP_URL):
        self.base_url = base_url.rstrip("/")
        self._daemon_process: Optional[subprocess.Popen] = None
        self._loaded_lora_key: Optional[str] = None

    def list_lora_profiles(self) -> List[Dict[str, Any]]:
        """Discover installed game-audio LoRA adapters under D:\\Tools\\ACE-Step-1.5\\lora_output."""
        profiles: List[Dict[str, Any]] = []
        for key, meta in GAME_LORA_PROFILES.items():
            final_dir = LORA_OUTPUT_DIR / meta["dir_name"] / "final"
            cfg = final_dir / "adapter_config.json"
            weights = final_dir / "adapter_model.safetensors"
            available = cfg.is_file() and weights.is_file()
            profiles.append({
                "id": key,
                "adapter_name": meta["adapter_name"],
                "label": meta["label"],
                "path": str(final_dir),
                "default_scale": meta["default_scale"],
                "compatible_models": list(meta["compatible_models"]),
                "available": available,
            })
        return profiles

    def get_lora_status(self, timeout: float = 2.0) -> Dict[str, Any]:
        """Query currently loaded LoRA adapter state on the ACE-Step server."""
        try:
            req = urllib.request.Request(f"{self.base_url}/v1/lora/status")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data.get("data", {}) or {}
        except Exception:
            return {}

    def _post_json(self, path: str, payload: Dict[str, Any], timeout: float = 60.0) -> Dict[str, Any]:
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def ensure_model_initialized(self, model: str = "acestep-v15-sft", *, init_llm: bool = True) -> None:
        """Ensure the requested DiT model (and 5Hz LM if requested) is initialized on ACE-Step."""
        health = self.check_health(timeout=2.0)
        if not health.get("available"):
            return
        already_ok = (
            health.get("models_initialized")
            and health.get("loaded_model") == model
            and (not init_llm or health.get("llm_initialized"))
        )
        if already_ok:
            return
        self._post_json(
            "/v1/init",
            {
                "model": model,
                "init_llm": bool(init_llm),
                "lm_model_path": os.environ.get("ACESTEP_LM_MODEL_PATH", "acestep-5Hz-lm-1.7B"),
            },
            timeout=180.0,
        )
        self._loaded_lora_key = None

    def resolve_lora_profile(self, lora_profile: Optional[str], *, prompt: str = "", cue_id: str = "", model: str = "acestep-v15-sft") -> Optional[str]:
        """Resolve 'auto' into gamedev_sfx vs gamedev_music (only for compatible SFT model)."""
        req = (lora_profile or "auto").strip().lower()
        if req in ("none", "off", "disabled", "base"):
            return None
        if model not in ("acestep-v15-sft",):
            return None
        if req == "auto":
            low = f"{cue_id} {prompt}".lower()
            if cue_id.lower().startswith("sfx_") or any(t in low for t in ("[sfx]", "[foley]", "[one-shot]", "sound effect")):
                req = "gamedev_sfx"
            else:
                req = "gamedev_music"
        meta = GAME_LORA_PROFILES.get(req)
        if not meta:
            return None
        final_dir = LORA_OUTPUT_DIR / meta["dir_name"] / "final"
        if (final_dir / "adapter_config.json").is_file() and (final_dir / "adapter_model.safetensors").is_file():
            return req
        return None

    def ensure_lora_loaded(self, lora_profile: Optional[str], *, lora_scale: Optional[float] = None) -> Dict[str, Any]:
        """Load/unload/scale the requested game-audio LoRA adapter cleanly on ACE-Step."""
        if not lora_profile:
            status = self.get_lora_status(timeout=1.5)
            if status.get("lora_loaded") and status.get("use_lora"):
                try:
                    self._post_json("/v1/lora/toggle", {"use_lora": False}, timeout=10.0)
                except Exception:
                    pass
            return {"lora_profile": "none", "lora_scale": 0.0, "active": False}

        meta = GAME_LORA_PROFILES[lora_profile]
        adapter_name = meta["adapter_name"]
        final_dir = str((LORA_OUTPUT_DIR / meta["dir_name"] / "final").resolve())
        scale = float(meta["default_scale"] if lora_scale is None else max(0.0, min(1.0, lora_scale)))

        status = self.get_lora_status(timeout=2.0)
        if status.get("lora_loaded") and status.get("active_adapter") != adapter_name:
            try:
                self._post_json("/v1/lora/unload", {}, timeout=30.0)
                status = {}
            except Exception as exc:
                logger.warning(f"LoRA unload before switch failed: {exc}")

        if not status.get("lora_loaded") or status.get("active_adapter") != adapter_name:
            self._post_json("/v1/lora/load", {"lora_path": final_dir, "adapter_name": adapter_name}, timeout=60.0)
            self._loaded_lora_key = lora_profile

        self._post_json("/v1/lora/toggle", {"use_lora": True}, timeout=10.0)
        self._post_json("/v1/lora/scale", {"scale": scale, "adapter_name": adapter_name}, timeout=10.0)
        return {"lora_profile": lora_profile, "adapter_name": adapter_name, "lora_scale": scale, "active": True}

    def check_health(self, timeout: float = 2.0) -> Dict[str, Any]:
        """Checks whether the ACE-Step API daemon is responding."""
        try:
            req = urllib.request.Request(f"{self.base_url}/health")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            health_data = data.get("data", {})
            lora_info = self.get_lora_status(timeout=min(timeout, 1.5)) if health_data.get("models_initialized") else {}
            return {
                "available": True,
                "status": health_data.get("status", "ok"),
                "service": health_data.get("service", "ACE-Step API"),
                "models_initialized": health_data.get("models_initialized", False),
                "llm_initialized": health_data.get("llm_initialized", False),
                "loaded_model": health_data.get("loaded_model", "acestep-v15-sft"),
                "loaded_lm_model": health_data.get("loaded_lm_model"),
                "lora_status": lora_info,
                "available_loras": self.list_lora_profiles(),
                "base_url": self.base_url,
            }
        except Exception as e:
            return {
                "available": False,
                "status": "offline",
                "error": str(e),
                "available_loras": self.list_lora_profiles(),
                "base_url": self.base_url,
            }

    def ensure_service_running(self, *, init_llm: bool = True) -> bool:
        """Verifies the service is up; if not, attempts to launch it once."""
        health = self.check_health(timeout=1.5)
        if health["available"]:
            return True

        try:
            from engine.system.resources import resource_manager

            resource_manager.prepare_vram_for_sync("audio_music", min_free_mb=5500.0)
        except Exception as exc:
            logger.debug(f"VRAM prepare before ACE-Step launch skipped: {exc}")

        if not ACE_STEP_PYTHON.exists():
            logger.warning(f"ACE-Step Python executable not found at {ACE_STEP_PYTHON}")
            return False

        logger.info("ACE-Step daemon is offline. Attempting automatic start...")
        try:
            env = os.environ.copy()
            env["PYTHONPATH"] = str(ACE_STEP_DIR)
            # Default to high-quality ACE-Step 1.5 SFT model + 5Hz LM composer while allowing on-demand turbo drafts.
            env.setdefault("ACESTEP_CONFIG_PATH", "acestep-v15-sft")
            env.setdefault("ACESTEP_LM_MODEL_PATH", "acestep-5Hz-lm-1.7B")
            if os.name == "nt":
                env.setdefault("ACESTEP_LM_BACKEND", "pt")
            env.setdefault("ACESTEP_ON_DEMAND_MODEL_LOAD", "true")
            # 16GB GPU tier supports 5Hz LM (acestep-5Hz-lm-1.7B) with offload_to_cpu=True for coherent musical planning.
            env.setdefault("ACESTEP_INIT_LLM", "true" if init_llm else "false")
            env.setdefault("ACESTEP_OFFLOAD_TO_CPU", "true")
            env.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
            creationflags = 0
            if os.name == "nt":
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

            log_dir = (
                Path(
                    os.environ.get("PANELFLOW_APP_DATA")
                    or (Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PanelFlow Studio")
                )
                / "logs"
            )
            log_dir.mkdir(parents=True, exist_ok=True)
            log_path = log_dir / "ace_step_daemon.log"
            log_fh = open(log_path, "ab")
            self._daemon_process = subprocess.Popen(
                [
                    str(ACE_STEP_PYTHON),
                    "-m",
                    "acestep.api_server",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8001",
                    "--no-init",
                ],
                cwd=str(ACE_STEP_DIR),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log_fh,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
            try:
                log_fh.close()
            except Exception:
                pass
            for _ in range(90):
                if self._daemon_process.poll() is not None:
                    tail = ""
                    try:
                        tail = log_path.read_text(encoding="utf-8", errors="ignore")[-400:]
                    except Exception:
                        pass
                    logger.error(
                        f"ACE-Step daemon exited early (code {self._daemon_process.returncode}): {tail}"
                    )
                    return False
                time.sleep(1.0)
                h = self.check_health(timeout=1.0)
                if h["available"]:
                    logger.info("ACE-Step daemon launched and listening successfully.")
                    return True
        except Exception as e:
            logger.error(f"Failed to start ACE-Step daemon: {e}")

        return False

    def shutdown_daemon(self) -> bool:
        """Terminate a daemon spawned by this provider to reclaim GPU VRAM."""
        if self._daemon_process is None:
            return False
        try:
            if self._daemon_process.poll() is None:
                self._daemon_process.terminate()
                self._daemon_process.wait(timeout=8)
            self._daemon_process = None
            return True
        except Exception:
            try:
                self._daemon_process.kill()
            except Exception:
                pass
            self._daemon_process = None
            return True

    def get_models(self, timeout: float = 2.0) -> List[Dict[str, Any]]:
        """Lists available models from the ACE-Step server."""
        try:
            req = urllib.request.Request(f"{self.base_url}/v1/models")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data.get("data", [])
        except Exception as e:
            logger.debug(f"Failed to query /v1/models: {e}")
            return []

    def generate_music_take(
        self,
        project_id: str,
        cue_id: str,
        workspace_music_dir: Path,
        prompt: str,
        audio_duration: float = 10.0,
        bpm: int = 85,
        key_scale: str = "D Minor",
        time_signature: str = "4/4",
        seed: Optional[int] = None,
        use_random_seed: bool = True,
        inference_steps: int = 50,
        guidance_scale: float = 7.5,
        model: str = "acestep-v15-sft",
        take_index: int = 1,
        progress_cb: Optional[Callable[[float, str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
        thinking: bool = True,
        lyrics: str = "[Instrumental]",
        task_type: str = "text2music",
        reference_audio_path: Optional[str] = None,
        src_audio_path: Optional[str] = None,
        audio_cover_strength: float = 0.75,
        repainting_start: float = 0.0,
        repainting_end: Optional[float] = None,
        repaint_mode: str = "balanced",
        repaint_strength: float = 0.5,
        lm_negative_prompt: str = "",
        batch_size: int = 1,
        use_adg: bool = True,
        infer_method: str = "ode",
        shift: Optional[float] = None,
        trim_silence: bool = True,
        seamless_loop: bool = False,
        loop_crossfade_sec: float = 1.5,
        lora_profile: str = "auto",
        lora_scale: Optional[float] = None,
    ) -> MusicTakeRecord:
        """Submits, polls, downloads, postprocesses, QA-checks, and persists a music take."""
        records = self.generate_music_candidates(
            project_id=project_id,
            cue_id=cue_id,
            workspace_music_dir=workspace_music_dir,
            prompt=prompt,
            audio_duration=audio_duration,
            bpm=bpm,
            key_scale=key_scale,
            time_signature=time_signature,
            seed=seed,
            use_random_seed=use_random_seed,
            inference_steps=inference_steps,
            guidance_scale=guidance_scale,
            model=model,
            take_index_start=take_index,
            progress_cb=progress_cb,
            cancel_check=cancel_check,
            thinking=thinking,
            lyrics=lyrics,
            task_type=task_type,
            reference_audio_path=reference_audio_path,
            src_audio_path=src_audio_path,
            audio_cover_strength=audio_cover_strength,
            repainting_start=repainting_start,
            repainting_end=repainting_end,
            repaint_mode=repaint_mode,
            repaint_strength=repaint_strength,
            lm_negative_prompt=lm_negative_prompt,
            batch_size=max(1, min(int(batch_size), 4)),
            use_adg=use_adg,
            infer_method=infer_method,
            shift=shift,
            trim_silence=trim_silence,
            seamless_loop=seamless_loop,
            loop_crossfade_sec=loop_crossfade_sec,
            lora_profile=lora_profile,
            lora_scale=lora_scale,
        )
        return records[0]

    def generate_music_candidates(
        self,
        *,
        project_id: str,
        cue_id: str,
        workspace_music_dir: Path,
        prompt: str,
        audio_duration: float = 10.0,
        bpm: int = 85,
        key_scale: str = "D Minor",
        time_signature: str = "4/4",
        seed: Optional[int] = None,
        use_random_seed: bool = True,
        inference_steps: int = 50,
        guidance_scale: float = 7.5,
        model: str = "acestep-v15-sft",
        take_index_start: int = 1,
        progress_cb: Optional[Callable[[float, str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
        thinking: bool = True,
        lyrics: str = "[Instrumental]",
        task_type: str = "text2music",
        reference_audio_path: Optional[str] = None,
        src_audio_path: Optional[str] = None,
        audio_cover_strength: float = 0.75,
        repainting_start: float = 0.0,
        repainting_end: Optional[float] = None,
        repaint_mode: str = "balanced",
        repaint_strength: float = 0.5,
        lm_negative_prompt: str = "",
        batch_size: int = 1,
        use_adg: bool = True,
        infer_method: str = "ode",
        shift: Optional[float] = None,
        trim_silence: bool = True,
        seamless_loop: bool = False,
        loop_crossfade_sec: float = 1.5,
        lora_profile: str = "auto",
        lora_scale: Optional[float] = None,
    ) -> List[MusicTakeRecord]:
        """Generate 1..4 music candidate takes with full ACE-Step 1.5 control and acoustic QA."""
        start_wall_time = time.time()
        try:
            from engine.system.resources import resource_manager

            resource_manager.prepare_vram_for_sync("audio_music", min_free_mb=5500.0)
        except Exception as exc:
            logger.debug(f"VRAM prepare before ACE-Step take skipped: {exc}")

        if progress_cb:
            progress_cb(0.05, "Verifying ACE-Step server connectivity...")

        health = self.check_health(timeout=3.0)
        if not health["available"]:
            if not self.ensure_service_running(init_llm=bool(thinking)):
                raise ConnectionError(
                    f"ACE-Step 1.5 API server is unreachable at {self.base_url}. "
                    f"Please launch ACE-Step in {ACE_STEP_DIR}"
                )

        if cancel_check and cancel_check():
            raise asyncio.CancelledError("Music generation cancelled by user before submission")

        selected_model = (model or "acestep-v15-sft").strip()
        is_turbo = "turbo" in selected_model.lower()
        effective_shift = float(shift) if shift is not None else (3.0 if is_turbo else 1.0)
        if not is_turbo and shift == 3.0:
            # SFT/Base expects shift=1.0; guard against legacy callers passing turbo's 3.0 default
            effective_shift = 1.0
        effective_steps = int(inference_steps)
        if not is_turbo and effective_steps <= 12:
            effective_steps = 50

        self.ensure_model_initialized(selected_model, init_llm=bool(thinking))
        resolved_lora = self.resolve_lora_profile(lora_profile, prompt=prompt, cue_id=cue_id, model=selected_model)
        lora_applied = self.ensure_lora_loaded(resolved_lora, lora_scale=lora_scale)

        final_seed = (
            seed
            if (seed is not None and not use_random_seed)
            else random.randint(10000, 99999999)
        )
        max_dur = 480.0 if thinking else 600.0
        clamped_duration = float(min(max_dur, max(5.0, audio_duration)))
        safe_batch = max(1, min(int(batch_size), 4))

        payload: Dict[str, Any] = {
            "prompt": prompt.strip(),
            "lyrics": (lyrics or "").strip() or "[Instrumental]",
            "audio_duration": clamped_duration,
            "bpm": int(bpm) if bpm else None,
            "key_scale": (key_scale or "").strip(),
            "time_signature": (time_signature or "").strip(),
            "audio_format": "wav",
            "batch_size": safe_batch,
            "thinking": bool(thinking),
            "use_cot_caption": bool(thinking),
            "use_cot_language": bool(thinking),
            "lm_backend": "pt" if os.name == "nt" else "vllm",
            "task_type": task_type or "text2music",
            "inference_steps": effective_steps,
            "guidance_scale": float(guidance_scale),
            "seed": final_seed,
            "use_random_seed": False,
            "model": selected_model,
            "use_adg": bool(use_adg) if not is_turbo else False,
            "infer_method": infer_method or "ode",
            "shift": effective_shift,
            "use_tiled_decode": True,
        }
        if lm_negative_prompt.strip():
            payload["lm_negative_prompt"] = lm_negative_prompt.strip()
        if reference_audio_path:
            payload["reference_audio_path"] = str(reference_audio_path)
        if src_audio_path:
            payload["src_audio_path"] = str(src_audio_path)
            payload["audio_cover_strength"] = float(audio_cover_strength)
        if task_type == "repaint":
            payload["repainting_start"] = float(repainting_start)
            if repainting_end is not None:
                payload["repainting_end"] = float(repainting_end)
            payload["repaint_mode"] = repaint_mode
            payload["repaint_strength"] = float(repaint_strength)

        if progress_cb:
            progress_cb(0.15, f"Submitting {safe_batch} candidate task(s) to ACE-Step ({payload['model']})...")

        req = self._build_release_task_request(payload)
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                resp_json = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            raise RuntimeError(f"ACE-Step /release_task submission failed: {e}")

        task_id = resp_json.get("data", {}).get("task_id")
        if not task_id:
            raise RuntimeError(f"ACE-Step did not return a valid task_id: {resp_json}")

        logger.info(f"ACE-Step task released: task_id={task_id}, cue={cue_id}, batch={safe_batch}")

        max_poll_iterations = int(os.environ.get("ACESTEP_MAX_POLL", "600"))
        stall_limit_polls = int(os.environ.get("ACESTEP_STALL_POLLS", "160"))
        download_urls: List[str] = []
        poll_count = 0
        last_progress_sig: tuple[Any, str] | None = None
        stalled_polls = 0

        while poll_count < max_poll_iterations:
            if cancel_check and cancel_check():
                raise asyncio.CancelledError(f"Music generation cancelled by user for task {task_id}")

            time.sleep(1.5)
            poll_count += 1

            query_data = json.dumps({"task_id_list": [task_id]}).encode("utf-8")
            q_req = urllib.request.Request(
                f"{self.base_url}/query_result",
                data=query_data,
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(q_req, timeout=10) as q_resp:
                    query_json = json.loads(q_resp.read().decode("utf-8"))
            except Exception as e:
                logger.warning(f"Error during query_result poll: {e}")
                continue

            rows = query_json.get("data", [])
            if not rows:
                continue

            row = rows[0]
            status = row.get("status")
            progress_text = row.get("progress_text", "Synthesizing...")
            sig = (status, str(progress_text))
            if sig == last_progress_sig and status == 0:
                stalled_polls += 1
                if stalled_polls >= stall_limit_polls:
                    raise RuntimeError(
                        f"ACE-Step worker stalled with no progress for {stalled_polls * 1.5:.0f}s (task {task_id})"
                    )
            else:
                last_progress_sig = sig
                stalled_polls = 0

            est_progress = min(0.85, 0.20 + (poll_count / max_poll_iterations) * 0.65)
            if progress_cb:
                progress_cb(est_progress, f"ACE-Step: {progress_text[:50]}")

            if status == 1:
                result_raw = row.get("result")
                if isinstance(result_raw, str):
                    try:
                        result_raw = json.loads(result_raw)
                    except Exception:
                        pass
                items = result_raw if isinstance(result_raw, list) else [result_raw]
                for track_info in items:
                    audio_subpath = track_info.get("file", "") if isinstance(track_info, dict) else ""
                    if audio_subpath:
                        url = (
                            f"{self.base_url}{audio_subpath}"
                            if audio_subpath.startswith("/")
                            else f"{self.base_url}/{audio_subpath}"
                        )
                        download_urls.append(url)
                if not download_urls:
                    raise RuntimeError(f"ACE-Step reported success but returned empty file paths: {row}")
                break
            elif status == 2:
                error_msg = row.get("result", "Generation failed on ACE-Step server")
                raise RuntimeError(f"ACE-Step generation failed for task {task_id}: {error_msg}")

        if not download_urls:
            raise TimeoutError(f"ACE-Step generation timed out after {poll_count * 1.5:.0f}s for task {task_id}")

        if progress_cb:
            progress_cb(0.90, f"Downloading & mastering {len(download_urls)} take(s)...")

        music_dir = Path(workspace_music_dir).resolve()
        music_dir.mkdir(parents=True, exist_ok=True)
        timestamp_str = int(time.time())
        clean_cue = "".join(c for c in cue_id if c.isalnum() or c in ("-", "_")) or "cue"

        records: List[MusicTakeRecord] = []
        for idx, dl_url in enumerate(download_urls):
            take_idx = take_index_start + idx
            target_filename = f"music_{clean_cue}_t{take_idx}_{timestamp_str}.wav"
            target_path = music_dir / target_filename

            dl_req = urllib.request.Request(dl_url, headers={"User-Agent": "PanelFlowStudio/AudioStudio"})
            try:
                with urllib.request.urlopen(dl_req, timeout=30) as dl_resp:
                    raw_bytes = dl_resp.read()
            except Exception as e:
                raise IOError(f"Failed to download audio from {dl_url}: {e}")

            data_np, sr = sf.read(io.BytesIO(raw_bytes), dtype="float32")
            if len(data_np) == 0:
                raise ValueError("ACE-Step output file is empty (0 samples)")

            if data_np.ndim == 1:
                data_np = np.column_stack([data_np, data_np])
            elif data_np.shape[1] > 2:
                data_np = data_np[:, :2]

            # Resample genuinely to 48 kHz master rate if ACE-Step returned another sample rate
            if sr != TARGET_SR and sr > 0:
                g = gcd(TARGET_SR, int(sr))
                up, down = TARGET_SR // g, int(sr) // g
                data_np = resample_poly(data_np, up, down, axis=0).astype(np.float32)
                sr = TARGET_SR

            if trim_silence and len(data_np) > sr:
                data_np = trim_dead_silence(data_np, sr, threshold_db=-48.0, pad_ms=20.0, fade_ms=8.0)

            peak_amp = float(np.max(np.abs(data_np)))
            target_peak = 0.944  # -0.5 dBFS safe broadcast headroom
            if peak_amp > 0.001 and (peak_amp > 0.97 or peak_amp < 0.72):
                data_np = (data_np / peak_amp) * target_peak

            encoded = io.BytesIO()
            sf.write(encoded, data_np.astype(np.float32), sr, format="WAV", subtype="PCM_16")
            normalized_bytes = encoded.getvalue()
            write_contained_bytes(music_dir, Path(target_filename), normalized_bytes)

            if seamless_loop:
                create_seamless_loop(
                    target_path,
                    target_path,
                    crossfade_sec=loop_crossfade_sec,
                    bpm=float(bpm) if bpm else None,
                    trim_silence=False,  # already trimmed above
                )
                normalized_bytes = target_path.read_bytes()
                data_np, sr = sf.read(str(target_path), dtype="float32", always_2d=True)

            qa = analyze_audio_quality(target_path)
            qa["lora_profile"] = lora_applied.get("lora_profile", "none")
            qa["lora_scale"] = lora_applied.get("lora_scale", 0.0)
            qa["shift"] = effective_shift
            waveform_peaks = self._compute_waveform_peaks(data_np, points=100)
            file_sha256 = hashlib.sha256(normalized_bytes).hexdigest()
            duration_sec = round(len(data_np) / float(sr), 3)
            generation_time = round(time.time() - start_wall_time, 2)

            take_id = f"take_{clean_cue}_{timestamp_str}_{take_idx}"
            record = MusicTakeRecord(
                take_id=take_id,
                cue_id=cue_id,
                project_id=project_id,
                take_index=take_idx,
                audio_file_path=str(target_path.resolve()),
                audio_file_uri=f"/api/projects/{project_id}/music/assets/{target_filename}",
                duration_sec=duration_sec,
                sample_rate=sr,
                channels=2,
                format="wav",
                file_size_bytes=len(normalized_bytes),
                checksum_sha256=file_sha256,
                prompt=prompt,
                seed=final_seed + idx,
                bpm=bpm,
                key_scale=key_scale,
                time_signature=time_signature,
                model_id=model,
                inference_steps=inference_steps,
                guidance_scale=guidance_scale,
                task_type=task_type,
                thinking=bool(thinking),
                is_loopable=bool(seamless_loop),
                measured_peak_dbfs=qa["peak_dbfs"],
                measured_rms_dbfs=qa["rms_dbfs"],
                qa_metrics=qa,
                waveform_peaks=waveform_peaks,
                approval_status="DRAFT",
                created_at=time.time(),
                generation_time_sec=generation_time,
            )
            sidecar_filename = f"{target_filename}.music.json"
            write_contained_bytes(
                music_dir,
                Path(sidecar_filename),
                record.model_dump_json(indent=2).encode("utf-8"),
            )
            records.append(record)

        if progress_cb:
            progress_cb(1.0, f"{len(records)} take(s) ready")

        return records

    def _build_release_task_request(self, payload: Dict[str, Any]) -> urllib.request.Request:
        """Build JSON request, or multipart/form-data when local src/reference audio files are uploaded."""
        src_p = payload.get("src_audio_path")
        ref_p = payload.get("reference_audio_path")
        has_src_file = bool(src_p and Path(str(src_p)).is_file())
        has_ref_file = bool(ref_p and Path(str(ref_p)).is_file())

        if not has_src_file and not has_ref_file:
            return urllib.request.Request(
                f"{self.base_url}/release_task",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )

        boundary = f"----PanelFlowACEStep{uuid.uuid4().hex}"
        chunks: List[bytes] = []
        skip_keys = set()
        if has_src_file:
            skip_keys.add("src_audio_path")
        if has_ref_file:
            skip_keys.add("reference_audio_path")

        for k, v in payload.items():
            if k in skip_keys or v is None:
                continue
            val_str = "true" if v is True else "false" if v is False else str(v)
            chunks.append(
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
                    f"{val_str}\r\n"
                ).encode("utf-8")
            )

        for field_name, file_path in (("src_audio", src_p if has_src_file else None), ("ref_audio", ref_p if has_ref_file else None)):
            if not file_path:
                continue
            p = Path(str(file_path))
            raw = p.read_bytes()
            chunks.append(
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{field_name}"; filename="{p.name}"\r\n'
                    f"Content-Type: audio/wav\r\n\r\n"
                ).encode("utf-8")
                + raw
                + b"\r\n"
            )

        chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(chunks)
        return urllib.request.Request(
            f"{self.base_url}/release_task",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )

    def _compute_waveform_peaks(self, audio_data: np.ndarray, points: int = 100) -> List[float]:
        """Calculates normalized peak envelope for fast UI canvas rendering."""
        if audio_data.ndim > 1:
            mono = np.max(np.abs(audio_data), axis=1)
        else:
            mono = np.abs(audio_data)

        total_samples = len(mono)
        if total_samples == 0:
            return [0.0] * points

        chunk_size = max(1, total_samples // points)
        peaks: List[float] = []
        for i in range(points):
            start = i * chunk_size
            end = min(total_samples, start + chunk_size)
            val = float(np.max(mono[start:end])) if start < end else 0.0
            peaks.append(round(min(1.0, val), 3))
        return peaks


local_music_provider = ACEStepProvider()
