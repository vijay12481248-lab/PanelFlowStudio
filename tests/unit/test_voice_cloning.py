import io
import json
import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from engine import studio_audio
from engine.api.app import app


def test_qwen3_profiles_lists_canonical_voices():
    profiles = studio_audio.get_qwen3_voice_profiles()
    assert isinstance(profiles, list)
    ids = {p["id"] for p in profiles}
    assert "marcus_male" in ids
    assert "aria_female" in ids
    marcus = next(p for p in profiles if p["id"] == "marcus_male")
    assert marcus["is_custom"] is False
    assert marcus["gender"] == "Male"
    assert "/api/audio/studio/stream?path=" in marcus["sample_url"]


def test_register_and_delete_cloned_voice(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_audio, "VOICE_REFERENCE_DIR", tmp_path)
    
    # Generate 1 sec of dummy audio bytes
    import numpy as np
    import soundfile as sf
    buf = io.BytesIO()
    sf.write(buf, np.zeros(24000, dtype=np.float32), 24000, format="WAV", subtype="PCM_16")
    wav_bytes = buf.getvalue()

    # 1. Register custom voice
    profile = studio_audio.register_cloned_voice(
        file_bytes=wav_bytes,
        name="test_hero",
        transcript="I am the master of starlight.",
        gender="Male",
        description="Epic protagonist voice",
    )
    assert profile["id"] == "test_hero"
    assert profile["name"] == "test_hero"
    assert profile["is_custom"] is True
    assert profile["ref_text"] == "I am the master of starlight."
    assert (tmp_path / "test_hero.wav").exists()

    # Verify it appears in get_qwen3_voice_profiles
    profiles = studio_audio.get_qwen3_voice_profiles()
    assert any(p["id"] == "test_hero" for p in profiles)

    # 2. Refuse to delete canonical voice
    with pytest.raises(ValueError, match="Cannot delete built-in canonical voice"):
        studio_audio.delete_cloned_voice("marcus_male")

    # 3. Delete custom voice
    deleted = studio_audio.delete_cloned_voice("test_hero")
    assert deleted is True
    assert not (tmp_path / "test_hero.wav").exists()

    # Verify removed from profiles
    profiles_after = studio_audio.get_qwen3_voice_profiles()
    assert not any(p["id"] == "test_hero" for p in profiles_after)


def test_audio_studio_voice_routes(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_audio, "VOICE_REFERENCE_DIR", tmp_path)
    client = TestClient(app)

    # 1. GET /api/audio/studio/voices
    res = client.get("/api/audio/studio/voices")
    assert res.status_code == 200
    data = res.json()
    assert "voices" in data
    assert "qwen3_profiles" in data

    # 2. POST /api/audio/studio/voices/clone
    import numpy as np
    import soundfile as sf
    buf = io.BytesIO()
    sf.write(buf, np.zeros(24000, dtype=np.float32), 24000, format="WAV", subtype="PCM_16")
    wav_bytes = buf.getvalue()

    files = {"file": ("my_voice.wav", wav_bytes, "audio/wav")}
    data = {
        "name": "cloned_sorcerer",
        "transcript": "By the flames of Sol.",
        "gender": "Male",
        "description": "Powerful sorcerer",
    }
    clone_res = client.post("/api/audio/studio/voices/clone", files=files, data=data)
    assert clone_res.status_code == 200
    cloned = clone_res.json()
    assert cloned["id"] == "cloned_sorcerer"
    assert cloned["is_custom"] is True

    # Check that it appears in voices list
    voices_after = client.get("/api/audio/studio/voices").json()
    assert any(p["id"] == "cloned_sorcerer" for p in voices_after["qwen3_profiles"])

    # 3. DELETE /api/audio/studio/voices/cloned_sorcerer
    del_res = client.delete("/api/audio/studio/voices/cloned_sorcerer")
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] == "cloned_sorcerer"
