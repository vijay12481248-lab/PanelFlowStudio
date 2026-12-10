import uuid

import pytest
from PIL import Image

from engine.database.models import PageRecord, PanelRecord, ProjectRecord, TextRegionRecord
from engine.database.session import SessionLocal, init_db
from engine.narration.inputs import load_chapter_inputs


def _project(tmp_path, panels, regions=(), title="Test - Chapter 1", meta=None):
    """panels: [(sequence, status)]; regions: [(panel_index, seq, raw, corrected, status)]."""
    init_db()
    pid = str(uuid.uuid4())
    (tmp_path / "panels").mkdir(exist_ok=True)
    with SessionLocal() as db:
        db.add(ProjectRecord(id=pid, title=title, source_type="LOCAL_FOLDER",
                             workspace_path=str(tmp_path), source_metadata=meta or {}))
        db.flush()
        page_id = str(uuid.uuid4())
        db.add(PageRecord(id=page_id, project_id=pid, sequence=1, filename="page.jpg"))
        db.flush()
        ids = []
        for i, (seq, status) in enumerate(panels):
            name = f"panel{i}.png"
            Image.new("RGB", (4, 4), "white").save(tmp_path / "panels" / name)
            panel_id = str(uuid.uuid4())
            ids.append(panel_id)
            db.add(PanelRecord(id=panel_id, project_id=pid, page_id=page_id, sequence=seq, page_sequence=i + 1,
                               x=0, y=0, width=4, height=4, crop_filename=name, status=status))
        db.flush()
        for pi, seq, raw, corrected, status, *rtype in regions:
            db.add(TextRegionRecord(project_id=pid, page_id=page_id, panel_id=ids[pi], sequence_global=seq,
                                    x=0, y=0, width=1, height=1, raw_text=raw, corrected_text=corrected,
                                    status=status, region_type=rtype[0] if rtype else "SPEECH"))
        db.commit()
    return pid, ids


def test_loads_panels_in_sequence_and_skips_ignored(tmp_path):
    pid, ids = _project(tmp_path, [(2, "DETECTED"), (1, "DETECTED"), (3, "IGNORED")])
    out = load_chapter_inputs(SessionLocal(), pid)
    assert [p.panel_id for p in out.panels] == [ids[1], ids[0]]
    assert [p.order for p in out.panels] == [1, 2]
    assert out.panels[0].image_path.name == "panel1.png"


def test_ocr_prefers_corrected_text_and_skips_empty_and_ignored(tmp_path):
    pid, _ = _project(tmp_path, [(1, "DETECTED")], [
        (0, 4, "x", "x", "IGNORED"),
        (0, 3, "World", "", "DETECTED"),
        (0, 2, "", "  ", "DETECTED"),
        (0, 1, "Helo", " Hello ", "DETECTED"),
    ])
    out = load_chapter_inputs(SessionLocal(), pid)
    assert [r.text for r in out.panels[0].ocr] == ["Hello", "World"]


def test_series_key_from_project_metadata(tmp_path):
    pid, _ = _project(tmp_path, [(1, "DETECTED")], meta={"series_title": "Magic Emperor"})
    assert load_chapter_inputs(SessionLocal(), pid).series_key == "magic-emperor"


def test_series_key_falls_back_to_project_id_when_title_yields_none(tmp_path):
    pid, _ = _project(tmp_path, [(1, "DETECTED")], title="!!!")
    expected = "project-" + "".join(c for c in pid.lower() if c.isalnum())[:8]
    assert load_chapter_inputs(SessionLocal(), pid).series_key == expected


def test_unknown_project_raises_key_error():
    init_db()
    with pytest.raises(KeyError):
        load_chapter_inputs(SessionLocal(), "missing")


def _ocr_result(pid, panel_id, raw=(), adapted=()):
    from engine.database.models import OCRRecord
    with SessionLocal() as db:
        db.add(OCRRecord(project_id=pid, panel_id=panel_id, engine_name="test",
                         raw_blocks=[{"id": f"r{i}", "detected_text": t} for i, t in enumerate(raw)],
                         adapted_blocks=[{"id": f"a{i}", "text": t, "classification": c} for i, (t, c) in enumerate(adapted)]))
        db.commit()


def test_panel_without_text_regions_uses_its_ocr_result_minus_promotion(tmp_path):
    pid, ids = _project(tmp_path, [(1, "DETECTED")])
    _ocr_result(pid, ids[0], raw=["JADE FALLS IN THE EAST?", "READ FIRST AT", "MANHUAPLUS.COM", "  "])
    panel = load_chapter_inputs(SessionLocal(), pid).panels[0]
    assert [r.text for r in panel.ocr] == ["JADE FALLS IN THE EAST?"]


def test_edited_ocr_blocks_win_and_sfx_is_kept_apart(tmp_path):
    pid, ids = _project(tmp_path, [(1, "DETECTED")])
    _ocr_result(pid, ids[0], raw=["Helo"], adapted=[("Hello", "dialogue"), ("BOOM", "sfx")])
    panel = load_chapter_inputs(SessionLocal(), pid).panels[0]
    assert [r.text for r in panel.ocr] == ["Hello"] and panel.sfx == ["BOOM"]


def test_text_regions_take_priority_over_ocr_result(tmp_path):
    pid, ids = _project(tmp_path, [(1, "DETECTED")], [(0, 1, "Reviewed line", "", "DETECTED")])
    _ocr_result(pid, ids[0], raw=["raw line"])
    assert [r.text for r in load_chapter_inputs(SessionLocal(), pid).panels[0].ocr] == ["Reviewed line"]


def test_redacted_blurred_and_sfx_regions_are_filtered(tmp_path):
    pid, _ = _project(tmp_path, [(1, "DETECTED")], [
        (0, 1, "Hi", "", "DETECTED"),
        (0, 2, "x", "[BLURRED / REDACTED]", "BLURRED", "REDACTED"),
        (0, 3, "secret", "", "DETECTED", "REDACTED"),
        (0, 4, "blurred", "", "BLURRED"),
        (0, 5, "BOOM", "", "DETECTED", "SFX"),
    ])
    panel = load_chapter_inputs(SessionLocal(), pid).panels[0]
    assert [r.text for r in panel.ocr] == ["Hi"] and panel.ocr[0].region_type == "SPEECH"
    assert panel.sfx == ["BOOM"]


def test_a_speaker_the_project_already_holds_is_carried_into_the_inputs(tmp_path):
    """The owner's pick and balloon geometry live on the region; narration must not ignore them."""
    pid, ids = _project(tmp_path, [(1, "DETECTED")], [(0, 1, "You dare?!", "", "DETECTED")])
    with SessionLocal() as db:
        region = db.query(TextRegionRecord).filter(TextRegionRecord.panel_id == ids[0]).first()
        region.speaker_character_id = "c1"
        region.speaker_assignment_method = "MANUAL"
        db.commit()
    held = load_chapter_inputs(SessionLocal(), pid).panels[0].ocr[0]
    assert (held.speaker_id, held.speaker_method) == ("c1", "MANUAL")


def test_inputs_round_trip_keeps_the_held_speaker(tmp_path):
    from engine.narration.inputs import dump_chapter_inputs, load_chapter_inputs_from_dir

    pid, ids = _project(tmp_path, [(1, "DETECTED")], [(0, 1, "You dare?!", "", "DETECTED")])
    with SessionLocal() as db:
        region = db.query(TextRegionRecord).filter(TextRegionRecord.panel_id == ids[0]).first()
        region.speaker_character_id = "c1"
        region.speaker_assignment_method = "BALLOON_GEOMETRY"
        db.commit()
    inputs = load_chapter_inputs(SessionLocal(), pid)
    dump_chapter_inputs(inputs, tmp_path / "dump")
    again = load_chapter_inputs_from_dir(tmp_path / "dump")
    assert again.panels[0].ocr[0].speaker_id == "c1"
    assert again.panels[0].ocr[0].speaker_method == "BALLOON_GEOMETRY"