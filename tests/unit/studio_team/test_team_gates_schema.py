from __future__ import annotations

import pytest

from engine.studio_team.gates.schema import GateResult, Redo, derive_status


def test_fail_beats_not_verified():
    assert derive_status(["pass", "not_verified", "fail"]) == "fail"
    assert derive_status(["pass", "not_verified"]) == "not_verified"
    assert derive_status(["pass", "pass"]) == "pass"


def test_empty_checks_is_not_verified():
    assert derive_status([]) == "not_verified"


def test_roundtrip_dict():
    g = GateResult("loudness", "fail", "too loud", {"lufs": -8.1}, [Redo("voice_audio", "remaster")], ["ducking"])
    d = g.to_dict()
    assert d["gate_id"] == "loudness" and d["redo"] == [{"role": "voice_audio", "what": "remaster"}]
    assert GateResult.from_dict(d) == g


def test_unknown_status_refused():
    with pytest.raises(ValueError):
        GateResult("x", "maybe", "", {}, [], [])
    with pytest.raises(ValueError):
        derive_status(["pass", "great"])
