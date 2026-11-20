"""Regression tests for the Opus review of Plan E."""
from __future__ import annotations

import json
import shutil
import subprocess

import numpy as np
import pytest
import soundfile as sf
from sqlalchemy import text

from engine.database import session as db_session
from engine.studio_team.approvals import ApprovalStore, InvalidApproval, NotReady
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.gates import loudness as L
from engine.studio_team.gates import watch
from engine.studio_team.gates.aggregate import VideoSpec, run_gates, submit_for_approval
from engine.studio_team.gates.policy import CHECKLIST, fetch_policy, run_policy_gate
from engine.studio_team.gates.schema import GateResult
from engine.studio_team.gates.watch import PictureVerdict, RenderProfile, run_watch_gate

NOW = 1_800_000_000.0
FFMPEG = shutil.which("ffmpeg")


@pytest.fixture()
def store():
    ensure_collab_tables()
    with db_session.engine.begin() as conn:
        conn.execute(text("DELETE FROM studio_approvals"))
    return ApprovalStore()


def test_spoofed_ready_flag_is_refused_and_gates_decide(store):
    gates = [{"gate_id": "loudness", "status": "fail"}]
    with pytest.raises(InvalidApproval):
        store.submit(kind="finished_video", channel_id="c", title="t", payload={"gates": gates, "ready": True}, requested_by="producer")
    with pytest.raises(InvalidApproval):
        store.submit(kind="finished_video", channel_id="c", title="t",
                     payload={"gates": gates, "ready": False, "overrides": [{"gate_id": "loudness"}]}, requested_by="producer")
    aid = store.submit(kind="finished_video", channel_id="c", title="t", payload={"gates": gates, "ready": False}, requested_by="producer")
    with pytest.raises(NotReady):
        store.decide(aid, "approved", source="desktop")


def test_repeat_override_is_not_duplicated(tmp_path, store):
    def fake(s):
        return GateResult("loudness", "not_verified", "x")

    spec = VideoSpec(video=tmp_path / "v.mp4", channel_id="c", profile=RenderProfile("t", 1, 1, 1, 2), workdir=tmp_path, cache_path=tmp_path / "c")
    ok = {g: (lambda s, g=g: GateResult(g, "pass", "")) for g in ("final_watch", "sync_captions", "youtube_policy")}
    rep = run_gates(spec, runners=dict(ok, loudness=fake))
    aid = submit_for_approval(rep, store=store, channel_id="c")
    store.record_override(aid, ["loudness"], "first reason that is long enough", source="desktop")
    out = store.record_override(aid, ["loudness"], "second reason that is long enough", source="desktop")
    assert len(out["payload"]["overrides"]) == 1 and out["payload"]["ready"] is True


def good_page(url):
    return "intro mass-produced content. disclose AI-generated or altered content. Creative Commons license. legally required to comply with the Children"


DECL = {"original_content_added": True, "realistic_synthetic_media": False, "audio_sources_recorded": True, "made_for_kids_declared": False}


def test_string_declarations_are_not_booleans(tmp_path):
    r = run_policy_gate(dict(DECL, original_content_added="no", audio_sources_recorded="false"), fetcher=good_page, cache_path=tmp_path / "c.json", now=NOW)
    assert r.status == "not_verified"


def test_poisoned_cache_entry_is_refetched(tmp_path):
    cache = tmp_path / "c.json"
    fetch_policy(CHECKLIST, fetcher=good_page, cache_path=cache, now=NOW)
    data = json.loads(cache.read_text())
    data["made_for_kids"]["snippet"] = "planted text " * 30
    data["music_rights"]["needle"] = "something else"
    cache.write_text(json.dumps(data))
    got = fetch_policy(CHECKLIST, fetcher=good_page, cache_path=cache, now=NOW + 60)
    assert not got["made_for_kids"]["from_cache"] and not got["music_rights"]["from_cache"] and got["inauthentic_content"]["from_cache"]


def _video(path):
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=6", "-f", "lavfi", "-t", "6", "-i", "sine=f=997:r=48000",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)
    return path


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg")
def test_partial_picture_verdicts_and_failed_scan_are_not_verified(tmp_path, monkeypatch):
    p = _video(tmp_path / "a.mp4")
    prof = RenderProfile("t", 320, 240, 2, 30)
    one = lambda fr: [PictureVerdict(str(fr[0]), 0.0, "pass")]
    assert run_watch_gate(p, profile=prof, frames=3, workdir=tmp_path / "w", picture_check=one).status == "not_verified"
    allpass = lambda fr: [PictureVerdict(str(f), 0.0, "pass") for f in fr]
    monkeypatch.setattr(watch, "_detect", lambda path, a: (1, ""))
    r = run_watch_gate(p, profile=prof, frames=2, workdir=tmp_path / "w2", picture_check=allpass)
    assert r.status == "not_verified" and any("scan failed" in x for x in r.not_verified)


def test_clipped_run_across_chunk_edge_is_counted(tmp_path):
    sr = 48000
    x = np.zeros(sr * 22, dtype="float32")
    edge = sr * 10  # the first read is 10 s: a 3-sample run with 2 samples before the edge and 1 after
    x[edge - 2: edge + 1] = 1.0
    p = tmp_path / "edge.wav"
    sf.write(str(p), x, sr, subtype="PCM_16")
    assert L._clipped_runs(p, 1) == 1


def test_garbage_file_is_not_verified(tmp_path):
    p = tmp_path / "bad.wav"
    p.write_bytes(b"this is not audio")
    assert L.run_loudness_gate(p).status == "not_verified"
