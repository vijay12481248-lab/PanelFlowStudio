"""Unit tests for Executive Producer Human-in-the-Loop Mode (Option 3)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from engine.api.app import app
from engine.script_director.interactive_session import (
    ExecutiveProducerSessionManager,
    ProducerGate,
    producer_session_manager,
)
from engine.script_director.models import RawCopyInput, TargetFormat


@pytest.fixture
def manager(tmp_path):
    return ExecutiveProducerSessionManager(storage_dir=tmp_path / "producer_sessions")


@pytest.fixture
def client():
    return TestClient(app)


def test_session_lifecycle_turn_by_turn(manager):
    # 1. Start Session
    state = manager.start_session(
        raw_copy="A cybernetic hacker trapped in an orbital greenhouse with a defective android",
        target_format="cinematic_short_film",
        genre="cyberpunk",
    )
    assert state.current_gate == ProducerGate.BRIEF
    assert state.brief is not None
    assert state.constraints is not None
    assert len(state.turns) == 2
    assert not state.is_complete

    # 2. Advance Brief -> Treatment (with Producer Notes)
    state = manager.advance_gate(
        state.session_id,
        producer_notes="Make the greenhouse feel suffocating and humid, with dripping condensation.",
        overrides={"theme": "Technology cannot replace living breath"},
    )
    assert state.current_gate == ProducerGate.TREATMENT
    assert state.treatment is not None
    assert state.brief.theme == "Technology cannot replace living breath"
    assert "suffocating and humid" in state.brief.directorial_vision_statement
    assert len(state.turns) == 3

    # 3. Request Revision on Treatment
    revised_state = manager.revise_gate(
        state.session_id,
        revision_directives="Give the android a missing optical sensor that exposes internal wiring.",
    )
    assert revised_state.current_gate == ProducerGate.TREATMENT
    assert len(revised_state.turns) == 4

    # 4. Advance Treatment -> Directorial Notes
    state = manager.advance_gate(
        state.session_id,
        producer_notes="Emphasize micro-tremors in the hacker's hand.",
    )
    assert state.current_gate == ProducerGate.DIRECTORIAL_NOTES
    assert state.directorial_notes is not None

    # 5. Advance Notes -> Screenplay
    state = manager.advance_gate(state.session_id)
    assert state.current_gate == ProducerGate.SCREENPLAY
    assert state.screenplay is not None
    assert len(state.screenplay.scenes) >= 1

    # 6. Advance Screenplay -> Blueprint
    state = manager.advance_gate(state.session_id)
    assert state.current_gate == ProducerGate.BLUEPRINT
    assert state.blueprint is not None
    assert len(state.blueprint) >= 1

    # 7. Final Greenlight -> Production Package
    state = manager.advance_gate(state.session_id)
    assert state.current_gate == ProducerGate.GREENLIT
    assert state.is_complete
    assert state.production_package is not None
    assert state.compiled_bundle is not None
    assert "audit_report" in state.compiled_bundle
    assert state.production_package.reel_spec is not None


def test_api_producer_session_endpoints(client):
    # Start session
    resp = client.post(
        "/api/script-director/session/start",
        json={
            "raw_copy": "A lone samurai in a snowstorm protects a cursed child",
            "target_format": "cinematic_short_film",
            "genre": "action",
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    sess_id = data["session_id"]
    assert data["current_gate"] == "brief"
    assert data["brief"]["title"]

    # Get session
    resp_get = client.get(f"/api/script-director/session/{sess_id}")
    assert resp_get.status_code == 200
    assert resp_get.json()["session_id"] == sess_id

    # Advance session with producer notes
    resp_adv = client.post(
        f"/api/script-director/session/{sess_id}/advance",
        json={
            "producer_notes": "The child possesses a glowing golden seal.",
        },
    )
    assert resp_adv.status_code == 200
    adv_data = resp_adv.json()
    assert adv_data["current_gate"] == "treatment"
    assert adv_data["treatment"]["logline"]

    # Revise session
    resp_rev = client.post(
        f"/api/script-director/session/{sess_id}/revise",
        json={
            "revision_directives": "Make the samurai blind in his left eye.",
        },
    )
    assert resp_rev.status_code == 200
    assert resp_rev.json()["current_gate"] == "treatment"
