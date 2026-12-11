from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch
from pathlib import Path
from engine.audio.providers.ace_step import ACEStepProvider, local_music_provider, ACE_STEP_DIR, ACE_STEP_PYTHON


class TestACEStepProvider(unittest.TestCase):
    def test_init_and_paths(self):
        provider = ACEStepProvider("http://127.0.0.1:8001")
        self.assertEqual(provider.base_url, "http://127.0.0.1:8001")
        self.assertTrue(ACE_STEP_DIR.exists(), "ACE_STEP_DIR should exist in C:\\Tools\\ACE-Step-1.5")
        self.assertTrue(ACE_STEP_PYTHON.exists(), "ACE-Step Python executable must exist in .venv")

    def test_check_health_offline(self):
        provider = ACEStepProvider("http://127.0.0.1:9999")
        health = provider.check_health(timeout=0.1)
        self.assertFalse(health["available"])
        self.assertEqual(health["status"], "offline")

    def test_lumina_audio_director_integration(self):
        from lumina_audio_director.adapters.ace_step_adapter import ACEStepAdapter
        adapter = ACEStepAdapter()
        self.assertEqual(adapter.adapter_id, "acestep_15_turbo")
        self.assertEqual(adapter.adapter_name, "ACE-Step 1.5 Turbo")

    @patch("urllib.request.urlopen")
    def test_check_health_mock_online(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.read.return_value = b'{"code": 200, "data": {"status": "ok", "service": "ACE-Step API", "models_initialized": true, "loaded_model": "acestep-v15-turbo"}}'
        mock_resp.__enter__.return_value = mock_resp
        mock_urlopen.return_value = mock_resp

        provider = ACEStepProvider("http://127.0.0.1:8001")
        health = provider.check_health(timeout=1.0)
        self.assertTrue(health["available"])
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["loaded_model"], "acestep-v15-turbo")

    def test_lora_profile_discovery_and_resolution(self):
        provider = ACEStepProvider("http://127.0.0.1:8001")
        profiles = {p["id"]: p for p in provider.list_lora_profiles()}
        self.assertIn("gamedev_music", profiles)
        self.assertIn("gamedev_sfx", profiles)
        self.assertTrue(profiles["gamedev_music"]["available"])
        self.assertTrue(profiles["gamedev_sfx"]["available"])

        self.assertEqual(
            provider.resolve_lora_profile("auto", prompt="orchestral boss battle", cue_id="boss_01", model="acestep-v15-sft"),
            "gamedev_music",
        )
        self.assertEqual(
            provider.resolve_lora_profile("auto", prompt="sword slash [sfx]", cue_id="sfx_sword", model="acestep-v15-sft"),
            "gamedev_sfx",
        )
        self.assertIsNone(provider.resolve_lora_profile("none", prompt="boss", model="acestep-v15-sft"))
        self.assertIsNone(provider.resolve_lora_profile("auto", prompt="boss", model="acestep-v15-turbo"))

    @patch("urllib.request.urlopen")
    def test_ensure_lora_loaded_calls_api_lifecycle(self, mock_urlopen):
        calls = []

        def fake_urlopen(req, timeout=10):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            body = json.loads(req.data.decode("utf-8")) if getattr(req, "data", None) else {}
            calls.append((url, body))
            resp = MagicMock()
            if url.endswith("/v1/lora/status"):
                resp.read.return_value = b'{"code": 200, "data": {"lora_loaded": false, "active_adapter": null}}'
            else:
                resp.read.return_value = b'{"code": 200, "data": {"message": "ok"}}'
            resp.__enter__.return_value = resp
            return resp

        import json
        mock_urlopen.side_effect = fake_urlopen
        provider = ACEStepProvider("http://127.0.0.1:8001")
        out = provider.ensure_lora_loaded("gamedev_music", lora_scale=0.75)
        self.assertTrue(out["active"])
        self.assertEqual(out["lora_scale"], 0.75)
        urls = [c[0] for c in calls]
        self.assertTrue(any(u.endswith("/v1/lora/load") for u in urls))
        self.assertTrue(any(u.endswith("/v1/lora/toggle") for u in urls))
        self.assertTrue(any(u.endswith("/v1/lora/scale") for u in urls))


if __name__ == "__main__":
    unittest.main()
