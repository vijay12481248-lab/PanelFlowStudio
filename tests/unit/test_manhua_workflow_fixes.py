import uuid
from types import SimpleNamespace

import numpy as np
from PIL import Image

from engine.database.models import (
    CharacterRecord,
    OCRRecord,
    PageRecord,
    PanelRecord,
    ProjectRecord,
    SceneRecord,
    TextRegionRecord,
)
from engine.database.session import SessionLocal, init_db
from engine.imaging.panel_quality_reviewer import PanelQualityReviewer
from engine.imaging.panels import strip_detector as sd
from engine.pipeline.autopilot import AutoPilotRunner
from engine.story.models import (
    AdaptationProfile,
    BoundaryReason,
    DramaticFunction,
    EmotionType,
    NarrativeDocument,
    ProvenanceReference,
    SceneEntity,
    SegmentType,
    StoryBeatEntity,
    UtteranceEntity,
    UtteranceType,
)
from engine.story.packaging import generate_heuristic_packaging
from engine.story.script.adapter import script_adapter


def test_resolve_promotional_cleanup_keeps_blurred_story_panel(tmp_path):
    init_db()
    pid = str(uuid.uuid4())
    ws = tmp_path / pid
    (ws / "panels").mkdir(parents=True)
    Image.new("RGB", (1800, 2400), "white").save(ws / "panels" / "p_story.jpg")
    Image.new("RGB", (1800, 2400), "white").save(ws / "panels" / "p_outro.jpg")

    with SessionLocal() as db:
        story_panel_id = str(uuid.uuid4())
        outro_panel_id = str(uuid.uuid4())
        page_id = str(uuid.uuid4())

        proj = ProjectRecord(
            id=pid,
            title="Cleanup Regression",
            source_type="local",
            workspace_path=str(ws),
            settings={
                "content_cleanup_report": {
                    "panels": {
                        story_panel_id: {"action": "BLUR", "reason": "Promotional text in a story panel"},
                    }
                }
            },
        )
        db.add(proj)
        db.add(PageRecord(id=page_id, project_id=pid, sequence=1, filename="p1.jpg", width=1800, height=4800))
        db.add(PanelRecord(
            id=story_panel_id, project_id=pid, page_id=page_id, sequence=1, page_sequence=1,
            crop_filename="p_story.jpg", x=0, y=0, width=1800, height=2400, status="DETECTED",
        ))
        db.add(PanelRecord(
            id=outro_panel_id, project_id=pid, page_id=page_id, sequence=2, page_sequence=2,
            crop_filename="p_outro.jpg", x=0, y=2400, width=1800, height=2400, status="DETECTED",
        ))
        db.add(OCRRecord(
            id=str(uuid.uuid4()), project_id=pid, panel_id=story_panel_id,
            full_text="MANHUAPLUS.COM GU YIFAN?", engine_name="rapidocr",
        ))
        db.add(TextRegionRecord(
            id=str(uuid.uuid4()), project_id=pid, page_id=page_id, panel_id=story_panel_id,
            x=0, y=0, width=400, height=100, raw_text="MANHUAPLUS.COM",
            corrected_text="[BLURRED / REDACTED]", region_type="REDACTED",
            status="BLURRED", detection_method="AUTO_CLEANUP", sequence_global=1,
        ))
        db.add(TextRegionRecord(
            id=str(uuid.uuid4()), project_id=pid, page_id=page_id, panel_id=outro_panel_id,
            x=100, y=100, width=800, height=200, raw_text="UPDATES IN REAL TIME https://discord.gg/abc123",
            corrected_text="UPDATES IN REAL TIME https://discord.gg/abc123", region_type="DIALOGUE",
            status="CONFIRMED", detection_method="OCR", sequence_global=2,
        ))
        db.commit()

        runner = AutoPilotRunner(pid)
        runner._resolve_promotional_cleanup(db, proj)

        db.refresh(proj)
        p_story = db.get(PanelRecord, story_panel_id)
        p_outro = db.get(PanelRecord, outro_panel_id)
        assert p_story.status != "IGNORED"
        assert p_outro.status == "IGNORED"

        db.delete(proj)
        db.commit()


def test_fill_uncovered_does_not_slice_through_bubble():
    strip = np.full((1200, 1920, 3), 255, dtype=np.uint8)
    # Artwork band from y=200..900, with a speech bubble spanning y=150..320.
    strip[200:900, 100:1820] = 60
    strip[150:320, 400:900] = 250
    result = sd.StripResult(
        pages=[sd.StripPage("p1", None, 0, 1200)],
        panels=[],
        bubbles=[sd.StripBox("bubble", [400.0, 150.0, 500.0, 170.0], 0.9)],
        promos=[],
    )
    added = sd.fill_uncovered(result, strip, 1.0, min_height=200, max_height=2400)
    assert added
    for box in added:
        top, bottom = box.box[1], box.box[1] + box.box[3]
        assert not (150.0 < top < 320.0), f"Top {top} cut through bubble"
        assert not (150.0 < bottom < 320.0), f"Bottom {bottom} cut through bubble"


def test_script_adapter_filters_ocr_gibberish_and_dedups_scene_beat_intro():
    narrative = NarrativeDocument(
        project_id="p_clean",
        scenes=[SceneEntity(
            scene_id="s1", sequence=1, title="Gate",
            panel_start="pan1", panel_end="pan1",
            summary="A tense interrogation unfolds in the hall.",
            boundary_reason=BoundaryReason.NARRATIVE_SHIFT,
        )],
        beats=[StoryBeatEntity(
            beat_id="b1", scene_id="s1", sequence=1, panel_ids=["pan1"],
            summary="A tense interrogation unfolds in the hall.",
            dramatic_function=DramaticFunction.CONFLICT,
        )],
        utterances=[
            UtteranceEntity(
                utterance_id="u1", text_region_id="r1", panel_id="pan1",
                speaker_character_id="NARRATOR",
                source_text="$1xrg ELDER T PEAT INC HIM LIKE A SACPED",
                corrected_text="$1xrg ELDER T PEAT INC HIM LIKE A SACPED",
                utterance_type=UtteranceType.DIALOGUE,
                emotion=EmotionType.NEUTRAL,
                sequence=1,
                provenance=ProvenanceReference(panel_ids=["pan1"], text_region_ids=["r1"]),
            ),
            UtteranceEntity(
                utterance_id="u2", text_region_id="r2", panel_id="pan1",
                speaker_character_id="NARRATOR",
                source_text="Hold your fire and step back!",
                corrected_text="Hold your fire and step back!",
                utterance_type=UtteranceType.DIALOGUE,
                emotion=EmotionType.DETERMINED,
                sequence=2,
                provenance=ProvenanceReference(panel_ids=["pan1"], text_region_ids=["r2"]),
            ),
        ],
    )
    script = script_adapter.adapt(narrative, profile=AdaptationProfile.DRAMATIC_NARRATION)
    texts = [s.text for s in script.segments if s.type != SegmentType.PAUSE]
    assert texts.count("A tense interrogation unfolds in the hall.") == 1
    assert all("$1xrg" not in t for t in texts)
    assert "Hold your fire and step back!" in texts


def test_packaging_uses_measured_scene_times_and_strips_scanlator_suffix(tmp_path):
    init_db()
    pid = str(uuid.uuid4())
    ws = tmp_path / pid
    ws.mkdir()
    with SessionLocal() as db:
        proj = ProjectRecord(
            id=pid,
            title="Magic Emperor - Chapter 948 - Leading - ManhuaPlus",
            source_type="local",
            workspace_path=str(ws),
            settings={
                "story_editor_state": {
                    "scenes": [
                        {"id": "s1", "start_time_sec": 0.0, "duration_sec": 62.5},
                        {"id": "s2", "start_time_sec": 62.5, "duration_sec": 95.0},
                    ]
                }
            },
        )
        db.add(proj)
        db.add(CharacterRecord(id=str(uuid.uuid4()), project_id=pid, display_name="Sixth Elder", role="SUPPORTING"))
        db.add(CharacterRecord(id=str(uuid.uuid4()), project_id=pid, display_name="Zhuo Fan", role="PROTAGONIST"))
        db.add(SceneRecord(id="s1", project_id=pid, sequence=1, title="Opening", panel_start="p1", panel_end="p2"))
        db.add(SceneRecord(id="s2", project_id=pid, sequence=2, title="Climax", panel_start="p3", panel_end="p4"))
        db.commit()

        pkg = generate_heuristic_packaging(proj, profile_name="standard_1080p")
        assert "ManhuaPlus" not in pkg.selected_title
        assert "Zhuo Fan" in pkg.thumbnail.prompt
        assert pkg.chapters[0].timestamp == "00:00"
        assert pkg.chapters[1].timestamp == "01:02"

        db.delete(proj)
        db.commit()


def test_quality_reviewer_heals_landscape_vertical_pan_via_disk_path_preserving_timing(tmp_path):
    img_path = tmp_path / "wide.jpg"
    Image.new("RGB", (1600, 900), "blue").save(img_path)
    scenes = [{
        "id": "s1",
        "duration_sec": 3.0,
        "layers": [
            {"id": "l1", "source_panel_id": "p1", "disk_image_path": str(img_path),
             "motion_preset": "cinematic_vertical_pan", "start_offset_sec": 0.0, "duration_sec": 1.5},
            {"id": "l2", "source_panel_id": "p1", "disk_image_path": str(img_path),
             "motion_preset": "cinematic_vertical_pan", "start_offset_sec": 1.5, "duration_sec": 1.5},
        ],
    }]
    report, healed = PanelQualityReviewer.audit_and_heal_timeline(scenes, auto_heal=True, preserve_timing=True)
    assert report.auto_healed is True
    assert len(healed[0]["layers"]) == 1
    assert healed[0]["layers"][0]["duration_sec"] == 3.0
    assert healed[0]["layers"][0]["motion_preset"] == "slow_zoom_in"


def test_section_planner_receives_panel_dialogue_and_resolves_names(tmp_path):
    from engine.story.section_planner import SectionPlanner, Section
    from engine.story.models import PanelObservationEntity

    class _RecordingProvider:
        def __init__(self):
            self.prompts = []

        async def generate_structured(self, prompt, response_model, **_):
            self.prompts.append(prompt)
            return response_model.model_validate({
                "actors": [{"key": 1, "name": "Young Master Gu", "canonical_name": "Young Master Gu",
                            "appearance": "calm youth in white robes", "role": "PROTAGONIST", "panels": [1]}],
                "locations": [{"key": 1, "name": "Clan Courtyard"}],
                "scenes": [{"end": 1, "title": "Arrival", "location": 1, "summary": "Young Master Gu sits calmly.", "characters": [1]}],
                "beats": [{"scene": 1, "panels": [1], "summary": "Elders greet Young Master Gu."}],
                "events": [],
                "relationships": [],
                "summary": "Elders greet Young Master Gu in the courtyard.",
            })

    obs = [PanelObservationEntity(
        panel_id="p1", sequence_global=1,
        visual_summary="A calm youth sits while elders bow.",
        visible_character_candidates=["calm youth", "elder"],
        actions=["sitting", "bowing"],
        location_hints=["Clan Courtyard"],
    )]
    prov = _RecordingProvider()
    import asyncio
    result = asyncio.run(SectionPlanner().reconstruct(
        obs, prov, tmp_path,
        dialogue_by_panel={"p1": ["Welcome, Young Master Gu!", "Sixth Elder, bring tea."]},
    ))
    assert prov.prompts
    assert "Welcome, Young Master Gu!" in prov.prompts[0]
    assert result["characters"][0]["canonical_name"] == "Young Master Gu"


def test_visual_narrate_chunks_long_chapters_and_includes_all_panel_dialogue():
    import asyncio
    from engine.story.models import SceneEntity, StoryBeatEntity, CharacterEntity, CharacterRole, UtteranceEntity, ProvenanceReference
    from engine.story.visual import ChapterNarration, NarratorBeat, VisualStoryEngine, PanelObservationEntity

    words_tag = [
        "amber", "basalt", "cedar", "dusk", "ember", "falcon", "granite", "harbor", "ivory", "jasper",
        "kestrel", "lantern", "marble", "nebula", "obsidian", "pebble", "quartz", "raven", "saffron", "topaz",
    ]
    obs = []
    utterances = []
    for idx in range(1, 21):
        pid = f"p{idx}"
        tag = words_tag[idx - 1]
        obs.append(PanelObservationEntity(
            panel_id=pid,
            sequence_global=idx,
            visual_summary=f"A manga panel showing fighter Gu Yifan confronts rival {tag}strike.",
            actions=[f"{tag}strike"],
        ))
        utterances.append(UtteranceEntity(
            utterance_id=f"u{idx}",
            text_region_id=f"r{idx}",
            panel_id=pid,
            speaker_character_id="c1",
            source_text=f"Line with clue{tag} spoken aloud!",
            corrected_text=f"Line with clue{tag} spoken aloud!",
            utterance_type=UtteranceType.DIALOGUE,
            sequence=idx,
            provenance=ProvenanceReference(panel_ids=[pid], text_region_ids=[f"r{idx}"]),
        ))

    narrative = NarrativeDocument(
        project_id="proj_chunk",
        characters=[CharacterEntity(character_id="c1", display_name="Gu Yifan", canonical_name="Gu Yifan", role=CharacterRole.PROTAGONIST)],
        scenes=[
            SceneEntity(scene_id="sc1", sequence=1, title="Opening", panel_start="p1", panel_end="p10", summary="Gu Yifan arrives."),
            SceneEntity(scene_id="sc2", sequence=2, title="Clash", panel_start="p11", panel_end="p20", summary="Gu Yifan clashes with rivals."),
        ],
        beats=[StoryBeatEntity(beat_id="b1", scene_id="sc2", sequence=1, panel_ids=["p20"], summary="Climax clashes at the end.")],
        observations=obs,
        utterances=utterances,
    )

    class _ChunkedProvider:
        provider_id = "fake_llm"

        def __init__(self):
            self.prompts = []

        async def generate_structured(self, prompt, response_model, **_):
            self.prompts.append(prompt)
            import json as _json, re as _re
            m = _re.search(r"Valid Panel IDs for Citation:\s*(\[.*?\])", prompt, _re.S)
            if m:
                pids = _json.loads(m.group(1))
                beats = []
                for pid in pids:
                    idx = int(pid[1:])
                    tag = words_tag[idx - 1]
                    beats.append(NarratorBeat(
                        scene_id="sc1" if idx <= 10 else "sc2",
                        panel_ids=[pid],
                        narration=f"Gu Yifan delivers clue{tag} during {tag}strike.",
                    ))
                return ChapterNarration(segments=beats)
            return ChapterNarration(segments=[
                NarratorBeat(scene_id="sc1", panel_ids=["p1"], narration="Gu Yifan speaks at opening.")
            ])

    prov = _ChunkedProvider()
    script = asyncio.run(VisualStoryEngine().narrate(narrative, prov))
    assert len(prov.prompts) == 2
    # Utterance #20 (beyond the old [:25] slice in multi-utterance chapters) and per-panel visuals are present and caption-cleaned
    assert "cluetopaz" in prov.prompts[1]
    assert "Visual: Fighter Gu Yifan confronts rival amberstrike." in prov.prompts[0]
    assert "Visual: Fighter Gu Yifan confronts rival topazstrike." in prov.prompts[1]
    assert "A manga panel showing" not in prov.prompts[0].split("Per-Panel Grounding", 1)[1]
    assert "A manga panel showing" not in prov.prompts[1].split("Per-Panel Grounding", 1)[1]
    assert "Previous Narration Lines" in prov.prompts[1]
    assert len(script.segments) == 20


def test_editorial_sanitizes_manga_panel_captions_and_premature_endings():
    from engine.story.script.editorial import NarrativeEditor
    from engine.story.visual import PanelObservationEntity

    narrative = NarrativeDocument(
        project_id="proj_ed",
        observations=[PanelObservationEntity(panel_id=f"p{i}", sequence_global=i, visual_summary=f"Step {i}") for i in range(1, 7)],
    )
    beats = [
        {"scene_id": "s1", "panel_ids": ["p1"], "narration": "A close-up manga panel showing Gu steps forward calmly."},
        {"scene_id": "s1", "panel_ids": ["p2"], "narration": "A manga panel featuring elders whispering behind his back."},
        {"scene_id": "s1", "panel_ids": ["p3"], "narration": "The chapter concludes with everyone staring in silence."},
        {"scene_id": "s1", "panel_ids": ["p4"], "narration": "A tall guard steps in front of the door."},
        {"scene_id": "s1", "panel_ids": ["p5"], "narration": "A tall guard steps in front of the door."},
        {"scene_id": "s1", "panel_ids": ["p6"], "narration": "Energy ripples as their blades meet cleanly."},
    ]
    refined, report = NarrativeEditor.audit_and_refine(narrative, beats)
    texts = [b["narration"] for b in refined]
    assert all("manga panel" not in t.lower() for t in texts)
    assert all("chapter concludes" not in t.lower() for t in texts[:-2])
    assert texts.count("A tall guard steps in front of the door.") == 1
    assert report.captions_sanitized_count >= 1
