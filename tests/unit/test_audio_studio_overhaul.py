"""Unit tests for PanelFlow Studio Audio Studio Overhaul (loops, QA, game SFX, ACE-Step containment)."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.audio.library import ops
from engine.audio.library.store import SoundStore
from engine.audio.studio.loop import analyze_audio_quality, create_seamless_loop, trim_dead_silence
from engine.audio.studio.plan import Provenance
from engine.audio.studio.sources.ambient_synth import render_ambient
from engine.audio.studio.sources.foley_synth import render_foley
from engine.audio.studio.sources.synth import render as render_synth
from engine.game_assets.pipeline import audit_game_audio_directory, generate_game_sfx_batch


def test_create_seamless_loop_removes_trailing_silence_and_eliminates_click(tmp_path):
    sr = 48000
    t = np.arange(int(8.0 * sr), dtype=np.float32) / sr
    # 6s musical sine chord + 2.0s dead silence tail (mimics ACE-Step silent outro)
    sig = 0.5 * np.sin(2 * np.pi * 220.0 * t) + 0.3 * np.sin(2 * np.pi * 330.0 * t)
    sig[int(6.0 * sr):] = 0.0
    stereo = np.column_stack([sig, sig])
    src = tmp_path / "raw_music.wav"
    dst = tmp_path / "loop_music.wav"
    sf.write(str(src), stereo, sr, subtype="PCM_16")

    raw_qa = analyze_audio_quality(src)
    assert raw_qa["trailing_silence_ms"] > 1500.0
    assert raw_qa["passed"] is False

    create_seamless_loop(src, dst, crossfade_sec=1.2, bpm=120.0, trim_silence=True)
    loop_qa = analyze_audio_quality(dst)
    assert loop_qa["trailing_silence_ms"] < 50.0
    assert loop_qa["loop_seam_error"] < 0.01
    assert loop_qa["clipped_samples"] == 0
    assert loop_qa["passed"] is True


def test_trim_dead_silence_and_ops_seamless_loop(tmp_path):
    sr = 48000
    t = np.arange(int(3.0 * sr), dtype=np.float32) / sr
    tone = 0.4 * np.sin(2 * np.pi * 440.0 * t)
    padded = np.concatenate([np.zeros(int(0.5 * sr), np.float32), tone, np.zeros(int(0.8 * sr), np.float32)])
    x = np.column_stack([padded, padded])

    trimmed = trim_dead_silence(x, sr)
    assert len(trimmed) < int(3.3 * sr)

    store = SoundStore(tmp_path / "lib")
    snd = store.create(x, "Test Tone", "music", Provenance(source="test", licence="CC0"))
    snd = store.edit(snd.id, "trim_silence", {})
    assert snd.duration_s < 3.3
    snd = store.edit(snd.id, "seamless_loop", {"crossfade_sec": 0.5, "bpm": 120.0})
    qa = analyze_audio_quality(store.file(snd.id))
    assert qa["trailing_silence_ms"] < 50.0
    assert qa["loop_seam_error"] < 0.01


def test_procedural_foley_ambient_and_synth_pass_qa(tmp_path):
    for surf in ("stone", "wood", "grass", "water", "metal", "crystal"):
        y = render_foley("footstep", 0.24, 101, surface=surf)
        p = tmp_path / f"step_{surf}.wav"
        sf.write(str(p), y, 48000, subtype="PCM_16")
        qa = analyze_audio_quality(p)
        assert qa["clipped_samples"] == 0
        assert qa["loop_seam_jump"] < 0.02, f"{surf} step jump {qa['loop_seam_jump']}"

    for kind in ("jump", "land", "slash", "parry", "heavy_impact", "explosion"):
        y = render_foley(kind, 0.4, 202)
        p = tmp_path / f"foley_{kind}.wav"
        sf.write(str(p), y, 48000, subtype="PCM_16")
        qa = analyze_audio_quality(p)
        assert qa["clipped_samples"] == 0
        assert qa["loop_seam_jump"] < 0.02

    for akind in ("wind", "cavern_water", "forge_ambience", "astral_wind"):
        y = render_ambient(akind, 6.0, 303)
        p = tmp_path / f"amb_{akind}.wav"
        sf.write(str(p), y, 48000, subtype="PCM_16")
        qa = analyze_audio_quality(p)
        assert qa["channels"] == 2
        assert qa["passed"] is True, f"{akind} warnings: {qa['warnings']}"

    for skind in ("ui_click", "ui_hover", "magic_chime", "portal"):
        y = render_synth(skind, 0.25, 404)
        p = tmp_path / f"synth_{skind}.wav"
        sf.write(str(p), y, 48000, subtype="PCM_16")
        qa = analyze_audio_quality(p)
        assert qa["clipped_samples"] == 0
        assert qa["loop_seam_jump"] < 0.02


def test_game_sfx_batch_and_audio_qa_endpoints(tmp_path):
    from engine.api.routers import game_assets

    app = FastAPI()
    app.include_router(game_assets.router)
    client = TestClient(app)

    out_dir = tmp_path / "game_audio"
    resp = client.post("/api/game-assets/generate-sfx", json={
        "game_name": "Helios Drift",
        "out_dir": str(out_dir),
        "items": [
            {"event_id": "step_stone", "category": "sfx/player", "kind": "footstep", "surface": "stone", "variations": 3},
            {"event_id": "b3_forge", "category": "ambience", "kind": "forge_ambience", "duration_sec": 4.0, "variations": 1},
        ],
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] == 4
    assert all(a["qa"]["passed"] for a in data["assets"])

    audit_resp = client.post("/api/game-assets/audio-qa", json={"root_dir": str(out_dir)})
    assert audit_resp.status_code == 200
    audit = audit_resp.json()
    assert audit["total"] == 4
    assert audit["passed"] == 4
    assert audit["failed"] == 0


def test_ace_step_does_not_create_stray_nested_audio_dir(tmp_path, monkeypatch):
    import io
    import json
    from engine.audio.providers import ace_step

    music_dir = tmp_path / "staging"
    music_dir.mkdir()

    # Fake WAV bytes at 44100Hz mono (to also test 48kHz stereo resampling)
    sr_in = 44100
    t = np.arange(sr_in * 2, dtype=np.float32) / sr_in
    buf = io.BytesIO()
    sf.write(buf, 0.5 * np.sin(2 * np.pi * 220.0 * t), sr_in, format="WAV", subtype="PCM_16")
    wav_bytes = buf.getvalue()

    class FakeResp:
        def __init__(self, body: bytes):
            self._body = body
        def read(self):
            return self._body
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=10):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if url.endswith("/health"):
            return FakeResp(json.dumps({"data": {"status": "ok"}}).encode())
        if url.endswith("/release_task"):
            return FakeResp(json.dumps({"data": {"task_id": "t123"}}).encode())
        if url.endswith("/query_result"):
            return FakeResp(json.dumps({"data": [{"status": 1, "result": [{"file": "/audio/out.wav"}]}]}).encode())
        if "/v1/" in url:  # init, lora status/switch: the provider only needs an OK body
            return FakeResp(json.dumps({"data": {"status": "ok", "success": True, "models_initialized": True}}).encode())
        return FakeResp(wav_bytes)

    monkeypatch.setattr(ace_step.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(ace_step.time, "sleep", lambda *_: None)

    prov = ace_step.ACEStepProvider("http://127.0.0.1:8001")
    rec = prov.generate_music_take(
        project_id="game_assets",
        cue_id="test_cue",
        workspace_music_dir=music_dir,
        prompt="test fantasy flute",
        audio_duration=5.0,
        bpm=100,
        seamless_loop=True,
    )
    assert rec.sample_rate == 48000
    assert rec.channels == 2
    assert rec.is_loopable is True
    assert not (tmp_path / "audio").exists()
    assert Path(rec.audio_file_path).parent == music_dir.resolve()


def test_ace_step_provider_uses_multipart_upload_for_local_src_audio(tmp_path):
    from engine.audio.providers import ace_step

    src_wav = tmp_path / "base.wav"
    sf.write(str(src_wav), np.zeros((480, 2), dtype=np.float32), 48000)

    prov = ace_step.ACEStepProvider("http://127.0.0.1:8001")
    req_json = prov._build_release_task_request({"prompt": "test", "task_type": "text2music"})
    assert req_json.headers.get("Content-type") == "application/json"

    req_mp = prov._build_release_task_request({
        "prompt": "cover test",
        "task_type": "cover",
        "src_audio_path": str(src_wav),
        "audio_cover_strength": 0.6,
    })
    ct = req_mp.headers.get("Content-type", "")
    assert ct.startswith("multipart/form-data; boundary=")
    assert b'name="src_audio"; filename="base.wav"' in req_mp.data
    assert b'name="src_audio_path"' not in req_mp.data
