"""Agent sound edits: the same rows, limits and shapes as the Sound page, all or nothing, and never lost under the owner's own edit."""
import copy
import threading
import time

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.api.routers import chronoflow_timeline as router_mod
from engine.audio.library.store import SoundStore
from engine.audio.studio.plan import Provenance
from engine.chronoflow import timeline_ops as ops
from engine.chronoflow import timeline_sound as ts


def _a(i, track, start, dur, label, **kw):
    return {"id": f"a{i}", "sound": f"snd_{i}", "version": 1, "url": "", "label": label, "track": track, "start": start, "in": 0, "out": dur, "srcDur": dur,
            "gain_db": 0, "fadeIn": 0, "fadeOut": 0, **kw}


@pytest.fixture
def tl():
    return {"fps": 24, "nextId": 20, "clips": [{"id": "c1", "src": "x.mp4", "in": 0, "out": 20, "speed": 1}], "mutedTracks": [],
            "rows": [{"id": "r1", "name": "Mei's steps", "type": "effect", "gain_db": 0, "mute": False}, {"id": "r2", "name": "Shen's steps", "type": "effect", "gain_db": 0, "mute": False},
                     {"id": "r3", "name": "Flutes", "type": "music", "gain_db": -2, "mute": False}],
            "audio": [_a(1, "effect", 1, 0.5, "Mei step 1", row="r1"), _a(2, "effect", 2, 0.5, "Mei step 2", row="r1", gain_db=-38),
                      _a(3, "effect", 3, 0.5, "Shen runs 1", row="r2"), _a(4, "music", 0, 10, "Flute", row="r3"), _a(5, "music", 8, 4, "Low flute", row="r3")]}


def _by(tl):
    return {a["id"]: a for a in tl["audio"]}


def test_softer_steps_touch_only_that_row_and_stop_at_the_limit(tl):
    before = copy.deepcopy(tl)
    new, said = ts.apply_changes(tl, [{"op": "sound_set", "which": {"row": "mei's steps"}, "change_db": -4}])
    assert [_by(new)[i]["gain_db"] for i in ("a1", "a2", "a3")] == [-4, -40, 0]
    assert said == ["2 sounds on Mei's steps -4 dB"] and tl == before, "the given timeline is not touched"


def test_fade_the_music_out_at_a_time(tl):
    new, said = ts.apply_changes(tl, [{"op": "sound_fade", "which": {"kind": "music"}, "at": 6, "seconds": 2}])
    f = _by(new)["a4"]
    assert (f["out"], f["fadeOut"]) == (8, 2) and _by(new)["a5"] == tl["audio"][4]
    assert "1 matching sound starts after that and still plays" in said[0]
    new, _ = ts.apply_changes(tl, [{"op": "sound_fade", "which": {"ids": ["a4"]}, "at": 4, "seconds": 1, "direction": "in"}])
    f = _by(new)["a4"]
    assert (f["start"], f["in"], f["out"], f["fadeIn"]) == (4, 4, 10, 1)


def test_split_move_trim_and_fades_never_pass_half(tl):
    new, _ = ts.apply_changes(tl, [{"op": "sound_split", "which": {"label": "low"}, "at": 9}, {"op": "sound_set", "which": {"ids": ["a1"]}, "start": 5.25, "out": 0.2, "fade_out": 3, "row": "Shen"}])
    b = _by(new)
    assert (b["a5"]["out"], b["a20"]["start"], b["a20"]["in"], b["a20"]["out"]) == (1, 9, 1, 4) and new["nextId"] == 21
    assert b["a1"]["start"] == 5.25 and b["a1"]["fadeOut"] == 0.1 and b["a1"]["row"] == "r2"


def test_rows_add_rename_mute_remove(tl):
    new, _ = ts.apply_changes(tl, [{"op": "row_add", "name": "Birds", "kind": "effect"}, {"op": "row_set", "row": "Flutes", "change_db": -3, "mute": True, "name": "Wind parts"},
                                   {"op": "row_remove", "row": "Shen's steps"}])
    assert [(r["name"], r["gain_db"], r["mute"]) for r in new["rows"]] == [("Mei's steps", 0, False), ("Wind parts", -5, True), ("Birds", 0, False)]
    assert "a3" not in _by(new)


def test_an_older_timeline_gets_its_rows_like_in_the_studio(tl):
    del tl["rows"]
    tl["mutedTracks"] = ["music"]
    for a in tl["audio"]:
        del a["row"]
    new, _ = ts.apply_changes(tl, [{"op": "row_set", "row": "Effects", "gain_db": -1}])
    assert [(r["id"], r["gain_db"], r["mute"]) for r in new["rows"]] == [("voice", 0, False), ("music", 0, True), ("effect", -1, False)]
    assert new["mutedTracks"] == [] and _by(new)["a1"]["row"] == "effect"


def test_add_from_the_library(tl, tmp_path, monkeypatch):
    store = SoundStore(tmp_path)
    s = store.create(np.zeros(48000, np.float32), "Owl", "effect", Provenance(source="test", licence="CC0"))
    monkeypatch.setattr("engine.audio.library.store.SoundStore", lambda: store)
    new, _ = ts.apply_changes(tl, [{"op": "sound_add", "sound": s.id, "start": 4.5, "row": "Shen's steps", "gain_db": -6}])
    a = new["audio"][-1]
    assert (a["id"], a["row"], a["start"], a["out"], a["gain_db"], a["label"]) == ("a20", "r2", 4.5, 1, -6, "Owl")
    assert set(a) == set(tl["audio"][0]), "the same shape as a sound added by hand"
    store.trash(s.id)
    with pytest.raises(ops.TimelineError, match="trash"):
        ts.apply_changes(tl, [{"op": "sound_add", "sound": s.id, "start": 1}])


@pytest.mark.parametrize("change, says", [
    ({"op": "sound_set", "which": {"row": "steps"}, "change_db": -1}, "more than one row"),
    ({"op": "sound_set", "which": {"row": "Dog"}, "change_db": -1}, "the rows are: Mei's steps"),
    ({"op": "sound_set", "which": {}, "change_db": -1}, "which"),
    ({"op": "sound_set", "which": {"all": True}, "gain_db": 40}, "between -40 and 12"),
    ({"op": "sound_set", "which": {"all": True}, "gain_db": float("nan")}, "between"),
    ({"op": "sound_set", "which": {"all": True}, "volume": 3}, "does not take volume"),
    ({"op": "sound_set", "which": {"all": True}, "start": 3}, "exactly one sound"),
    ({"op": "sound_set", "which": {"all": True}}, "nothing to change"),
    ({"op": "sound_fade", "which": {"row": "Flutes"}, "at": 19}, "is playing at 19"),
    ({"op": "sound_split", "which": {"ids": ["a1"]}, "at": 9}, "not inside"),
    ({"op": "row_add", "name": "flutes", "kind": "music"}, "already a row"),
    ({"op": "sound_remove", "which": {"ids": ["zz"]}}, "no sound with id zz"),
    ({"op": "dance"}, "unknown op"), ("x", "unknown op")])
def test_a_bad_change_refuses_everything_and_says_why(tl, change, says):
    before = copy.deepcopy(tl)
    with pytest.raises(ops.TimelineError, match="change 2: .*" + says):
        ts.apply_changes(tl, [{"op": "row_set", "row": "Flutes", "mute": True}, change])
    assert tl == before


def test_saved_as_one_agent_version_with_a_note(tl, tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "TIMELINE_DIR", tmp_path)
    ops.save("j", tl, "ui:x")
    r = ts.edit("j", [{"op": "row_set", "row": "Flutes", "mute": True}, {"op": "sound_remove", "which": {"label": "Shen"}}], settle=0)
    rec = ops.load("j")
    assert r["version"] == rec["version"] == 2 and rec["source"] == "agent" and rec["timeline"]["agentEdit"]["note"] == 'row Flutes muted; removed "Shen runs 1"'
    with pytest.raises(ops.TimelineError, match="open the job once"):
        ts.edit("other", [{"op": "row_set", "row": "x", "mute": True}], settle=0)


def test_an_owner_edit_saved_over_it_in_the_same_moment_keeps_both(tl, tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "TIMELINE_DIR", tmp_path)
    ops.save("j", tl, "ui:x")
    mine = copy.deepcopy(tl)
    mine["rows"][1]["gain_db"] = 5   # the owner moved a slider before the agent's version reached the page
    threading.Thread(target=lambda: (time.sleep(0.15), ops.save("j", mine, "ui:x"))).start()
    r = ts.edit("j", [{"op": "sound_set", "which": {"row": "Mei"}, "change_db": -4}], settle=0.4)
    now = ops.load("j")["timeline"]
    assert r["reapplied"] == 1 and now["rows"][1]["gain_db"] == 5 and _by(now)["a1"]["gain_db"] == -4, "applied once on top, not twice"


def test_an_undo_in_the_studio_is_respected(tl, tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "TIMELINE_DIR", tmp_path)
    ops.save("j", tl, "ui:x")
    threading.Thread(target=lambda: (time.sleep(0.15), ops.save("j", copy.deepcopy(tl), "ui:x"))).start()
    r = ts.edit("j", [{"op": "sound_set", "which": {"row": "Mei"}, "change_db": -4}], settle=0.5)
    assert r["undone_by_owner"] and _by(ops.load("j")["timeline"])["a1"]["gain_db"] == 0


def test_over_http_and_a_later_colour_edit_drops_the_note(tl, tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "TIMELINE_DIR", tmp_path)
    monkeypatch.setattr(ts.edit, "__defaults__", (0,))
    app = FastAPI()
    app.include_router(router_mod.router)
    c = TestClient(app)
    assert c.get("/api/chronoflow/timeline/j/sounds").json()["rows"] == []
    c.put("/api/chronoflow/timeline/j", json={"timeline": tl, "source": "ui:x"})
    rows = c.get("/api/chronoflow/timeline/j/sounds").json()["rows"]
    assert [(r["name"], len(r["sounds"])) for r in rows] == [("Mei's steps", 2), ("Shen's steps", 1), ("Flutes", 2)]
    r = c.post("/api/chronoflow/timeline/j/op", json={"op": "sound_edit", "args": {"changes": [{"op": "row_set", "row": "Flutes", "mute": True}]}})
    assert r.json()["did"] == ["row Flutes muted"]
    r = c.post("/api/chronoflow/timeline/j/op", json={"op": "sound_edit", "args": {"changes": [{"op": "row_set", "row": "Dog", "mute": True}]}})
    assert r.status_code == 400 and "the rows are" in r.json()["detail"]
    c.post("/api/chronoflow/timeline/j/op", json={"op": "color_set", "args": {"clip": 1, "controls": {"saturation": 0.5}}})
    now = ops.load("j")["timeline"]
    assert "agentEdit" not in now and now["rows"][2]["mute"]


def test_the_agent_tools_are_registered():
    from engine.mcp.tools import chronoflow_tools
    assert callable(chronoflow_tools.panelflow_chronoflow_sound_edit) and callable(chronoflow_tools.panelflow_chronoflow_sound_get)


@pytest.fixture
def lib(tmp_path, monkeypatch):
    """A library whose sounds are a click: silence, then a strike at `hit`."""
    store = SoundStore(tmp_path / "lib")
    monkeypatch.setattr("engine.audio.library.store.SoundStore", lambda: store)

    def click(hit, dur, name="Click"):
        x = np.zeros(int(dur * 48000), np.float32)
        x[int(hit * 48000):int((hit + 0.05) * 48000)] = 0.5
        return store.create(x, name, "effect", Provenance(source="test", licence="CC0"))
    return click


def test_side_tone_and_curve(tl):
    new, said = ts.apply_changes(tl, [{"op": "sound_set", "which": {"label": "Shen"}, "pan": -0.4, "low": 3, "muffle": 0.5}])
    a = _by(new)["a3"]
    assert (a["pan"], a["tone"]) == (-0.4, {"low": 3, "muffle": 0.5}) and "40% left" in said[0]
    new, _ = ts.apply_changes(new, [{"op": "sound_set", "which": {"label": "Shen"}, "pan": 0, "low": 0, "muffle": 0}])
    assert "pan" not in _by(new)["a3"] and "tone" not in _by(new)["a3"]
    # one curve in film time over two sounds: a5 starts at 8 s and is 4 s long
    new, _ = ts.apply_changes(tl, [{"op": "sound_set", "which": {"kind": "music"}, "curve": [[4, 0], [9, -10], [20, -10]]}])
    assert _by(new)["a4"]["curve"] == [[4, 0], [9, -10], [10, -10]] and _by(new)["a5"]["curve"] == [[0, -8], [1, -10], [4, -10]]
    assert next(s for r in ts.summary(new) for s in r["sounds"] if s["id"] == "a5")["curve"][1] == [9, -10]
    with pytest.raises(ops.TimelineError, match="curve must be"):
        ts.apply_changes(tl, [{"op": "sound_set", "which": {"all": True}, "curve": [3]}])


def test_copies(tl):
    new, _ = ts.apply_changes(tl, [{"op": "sound_copy", "which": {"row": "Mei"}, "at": 6, "row": "Shen"}])
    assert [(a["id"], a["start"], a["row"]) for a in new["audio"][-2:]] == [("a20", 6, "r2"), ("a21", 7, "r2")]


def test_hit_lands_on_the_frame_and_a_swap_keeps_it(tl, lib):
    old, better = lib(0.1, 0.5), lib(0.25, 0.8, "Better")
    a = _by(tl)["a3"]
    a.update({"sound": old.id, "version": 1})
    new, said = ts.apply_changes(tl, [{"op": "sound_hit", "which": {"ids": ["a3"]}, "at": 5.01}])
    assert _by(new)["a3"]["start"] == pytest.approx(120 / 24 - 0.1, abs=0.003) and "strikes at 5.000" in said[0]
    new, _ = ts.apply_changes(new, [{"op": "sound_swap", "which": {"ids": ["a3"]}, "sound": better.id}])
    b = _by(new)["a3"]
    assert b["sound"] == better.id and b["start"] + 0.25 == pytest.approx(5.0, abs=0.003) and b["out"] == 0.8
    with pytest.raises(ops.TimelineError, match="before the film"):
        ts.apply_changes(new, [{"op": "sound_hit", "which": {"ids": ["a3"]}, "at": 0.1}])
