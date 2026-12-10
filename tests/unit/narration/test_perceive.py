import asyncio

import pytest

from engine.narration.artifacts import BibleCharacter, SeriesBible
from engine.narration.cache import ArtifactCache
from engine.narration.inputs import ChapterInputs, OcrRegionInput, PanelInput
from engine.narration.runtime.client import StepModelError
from engine.narration.runtime.roles import RoleConfig
from engine.narration.runtime.scheduler import ModelScheduler
from engine.narration.steps.perceive import PanelFactsDraft, SpeakerGuess, perceive_chapter
from tests.unit.narration.fakes import FakeModelClient, RecordingUnloader, make_chapter_inputs


def _draft(**kw):
    base = dict(is_story=True, shot="medium", characters_visible=[], action="A man stands.",
                emotion="tense", speakers=[], sfx=[], setting="hall", importance=3, confidence=0.9)
    base.update(kw)
    return PanelFactsDraft(**base)


def _sched(concurrency=3):
    role = RoleConfig(model="m", temperature=0.1, max_tokens=512, concurrency=concurrency)
    return ModelScheduler({"vision": role}, RecordingUnloader())


def _bible():
    return SeriesBible(series_key="test-series", characters=[
        BibleCharacter(id="c1", name="Shangguan Yulin", aliases=["Yulin"], appearance_cues=["red robe"])])


def _run(tmp_path, drafts, ocr, concurrency=3, client=None, cache=None, bible=None):
    inputs = make_chapter_inputs(tmp_path, len(drafts), ocr)
    client = client or FakeModelClient({"vision": list(drafts)})
    cache = cache or ArtifactCache(tmp_path / "cache")
    facts = asyncio.run(perceive_chapter(inputs, bible or _bible(), client, _sched(concurrency), cache))
    return facts, client


def test_dialogue_text_is_copied_from_ocr_verbatim(tmp_path):
    d = _draft(speakers=[SpeakerGuess(region_id="p1-r1", speaker="Yulin")])
    facts, _ = _run(tmp_path, [d], {1: ["You dare?!"]})
    assert facts[0].dialogue[0].text == "You dare?!"
    assert facts[0].dialogue[0].speaker_id == "c1"
    assert facts[0].dialogue[0].speaker_confidence is None  # the draft gave none


def test_speakers_for_unknown_regions_are_ignored(tmp_path):
    d = _draft(speakers=[SpeakerGuess(region_id="r-not-in-panel", speaker="Yulin")])
    facts, _ = _run(tmp_path, [d], {1: ["a", "b"]})
    assert len(facts[0].dialogue) == 2
    assert all(x.speaker_id is None and x.speaker_confidence is None for x in facts[0].dialogue)


def test_bible_names_map_to_ids_and_others_become_stable_unknowns(tmp_path):
    d1 = _draft(characters_visible=["yulin", "masked man"])
    d2 = _draft(characters_visible=["masked man"])
    facts, _ = _run(tmp_path, [d1, d2], {})
    assert facts[0].characters_visible == ["c1", "unknown_1"]
    assert facts[1].characters_visible == ["unknown_1"]
    assert facts[0].unknown_cues == {"unknown_1": "masked man"}


def test_bible_ids_echoed_by_model_map_to_known_character(tmp_path):
    d = _draft(characters_visible=["c1"], speakers=[SpeakerGuess(region_id="p1-r1", speaker="C1")])
    facts, _ = _run(tmp_path, [d], {1: ["hi"]})
    assert facts[0].characters_visible == ["c1"]
    assert facts[0].dialogue[0].speaker_id == "c1"
    assert facts[0].unknown_cues == {}


# ---- a speaker the project already holds wins over the vision model's guess ----

def _held(tmp_path, drafts, ocr, held, **kw):
    inputs = make_chapter_inputs(tmp_path, len(drafts), ocr)
    panels = [PanelInput(p.panel_id, p.order, p.image_path,
                         [OcrRegionInput(r.region_id, r.text, r.region_type, *held.get(r.region_id, ("", "")))
                          for r in p.ocr], p.sfx)
              for p in inputs.panels]
    inputs = ChapterInputs(inputs.project_id, inputs.series_key, panels)
    client = FakeModelClient({"vision": list(drafts)})
    facts = asyncio.run(perceive_chapter(inputs, kw.get("bible") or _bible(), client, _sched(), ArtifactCache(tmp_path / "cache")))
    return facts


def test_an_owners_attribution_overrides_the_model_guess(tmp_path):
    """The owner said who speaks; the model's guess must not replace it."""
    d = _draft(speakers=[SpeakerGuess(region_id="p1-r1", speaker="someone else", confidence=0.9)])
    facts = _held(tmp_path, [d], {1: ["You dare?!"]}, {"p1-r1": ("c1", "MANUAL")})
    assert facts[0].dialogue[0].speaker_id == "c1"
    assert facts[0].dialogue[0].speaker_confidence == 1.0


def test_a_geometry_attribution_is_trusted_but_less_than_a_person(tmp_path):
    d = _draft(speakers=[])
    facts = _held(tmp_path, [d], {1: ["a line"]}, {"p1-r1": ("c1", "BALLOON_GEOMETRY")})
    assert facts[0].dialogue[0].speaker_id == "c1"
    assert facts[0].dialogue[0].speaker_confidence == 0.85


def test_an_attribution_to_an_unknown_character_is_not_invented_into_the_bible(tmp_path):
    """A held id the bible does not know is a data problem: flag it, do not create a character."""
    d = _draft(speakers=[SpeakerGuess(region_id="p1-r1", speaker="Yulin")])
    facts = _held(tmp_path, [d], {1: ["a line"]}, {"p1-r1": ("not_in_bible", "MANUAL")})
    assert facts[0].dialogue[0].speaker_id == "c1"  # the model's readable guess still applies
    assert facts[0].needs_review is True
    assert facts[0].unknown_cues == {}


def test_low_confidence_marks_needs_review(tmp_path):
    facts, _ = _run(tmp_path, [_draft(confidence=0.4), _draft(confidence=0.5)], {})
    assert facts[0].needs_review is True
    assert facts[1].needs_review is False


def test_long_action_is_truncated_to_20_words(tmp_path):
    facts, _ = _run(tmp_path, [_draft(action=" ".join(f"w{i}" for i in range(30)))], {})
    assert len(facts[0].action.split()) == 20


def test_previous_chunk_context_is_in_prompt(tmp_path):
    _, client = _run(tmp_path, [_draft(action="Yulin bows."), _draft()], {}, concurrency=1)
    assert "Yulin bows." in client.calls[1][1]
    assert "Yulin bows." not in client.calls[0][1]


def test_second_run_uses_cache_and_calls_no_model(tmp_path):
    cache = ArtifactCache(tmp_path / "cache")
    first, client = _run(tmp_path, [_draft(), _draft()], {1: ["hi"]}, cache=cache)
    n = len(client.calls)
    inputs = make_chapter_inputs(tmp_path, 2, {1: ["hi"]})
    second = asyncio.run(perceive_chapter(inputs, _bible(), client, _sched(), cache))
    assert len(client.calls) == n
    assert second == first


def test_speaker_confidence_comes_from_the_draft():
    from pydantic import ValidationError

    assert SpeakerGuess(region_id="r", speaker="s", confidence=0.7).confidence == 0.7
    with pytest.raises(ValidationError):
        SpeakerGuess(region_id="r", speaker="s", confidence=1.5)


def test_speaker_attribution_forces_story_even_if_model_said_no(tmp_path):
    d = _draft(is_story=False, speakers=[SpeakerGuess(region_id="p1-r1", speaker="Yulin", confidence=0.9)])
    facts, _ = _run(tmp_path, [d], {1: ["You dare?!"]})
    assert facts[0].is_story is True and facts[0].dialogue[0].speaker_confidence == 0.9


def test_characters_without_appearance_cues_are_not_offered_for_recognition(tmp_path):
    from engine.narration.artifacts import BibleCharacter, SeriesBible
    bible = SeriesBible(series_key="s", characters=[
        BibleCharacter(id="seen", name="Gu Yifan", appearance_cues=["red coat"]),
        BibleCharacter(id="heard", name="Shangguan Feixiong")])
    _, client = _run(tmp_path, [_draft()], {}, bible=bible)
    prompt = client.calls[0][1]
    assert "Gu Yifan" in prompt and "Feixiong" not in prompt


def test_bubble_reading_replaces_garbled_ocr(tmp_path):
    from engine.narration.steps.perceive import BubbleRead
    d = _draft(bubble_text=[BubbleRead(region_id="p1-r1", text="  PER THE LORD'S ORDER "),
                            BubbleRead(region_id="nope", text="ignored")])
    facts, _ = _run(tmp_path, [d], {1: ["PEP THE COPD'S OPDEP", "WE KEPT HIM SAFE"]})
    assert [x.text for x in facts[0].dialogue] == ["PER THE LORD'S ORDER", "WE KEPT HIM SAFE"]


def test_model_saying_not_story_is_overruled_without_credit_text(tmp_path):
    d = _draft(is_story=False, characters_visible=["Yulin"])
    facts, _ = _run(tmp_path, [d], {1: ["You dare?!"]})
    assert facts[0].is_story is True


def test_credits_text_stays_non_story_even_with_a_speaker(tmp_path):
    d = _draft(is_story=False, speakers=[SpeakerGuess(region_id="p1-r1", speaker="Yulin")])
    facts, _ = _run(tmp_path, [d], {1: ["Join our Discord for faster updates"]})
    assert facts[0].is_story is False


def test_blank_names_are_skipped_and_repeats_deduped(tmp_path):
    d = _draft(characters_visible=["  ", "masked man", "Masked Man", "Yulin", "c1", ""],
               speakers=[SpeakerGuess(region_id="p1-r1", speaker=" ")])
    facts, _ = _run(tmp_path, [d], {1: ["hi"]})
    assert facts[0].characters_visible == ["unknown_1", "c1"]
    assert facts[0].unknown_cues == {"unknown_1": "masked man"}
    assert facts[0].dialogue[0].speaker_id is None


def test_ocr_sfx_regions_join_panel_sfx(tmp_path):
    inputs = make_chapter_inputs(tmp_path, 1, {})
    inputs.panels[0].sfx.extend(["BOOM", "crash"])
    client = FakeModelClient({"vision": [_draft(sfx=["crash", "whoosh"])]})
    facts = asyncio.run(perceive_chapter(inputs, _bible(), client, _sched(), ArtifactCache(tmp_path / "cache")))
    assert facts[0].sfx == ["crash", "whoosh", "BOOM"]


def test_prompt_label_is_earlier_panel(tmp_path):
    _, client = _run(tmp_path, [_draft()], {})
    assert "Earlier panel:" in client.calls[0][1] and "Previous panel" not in client.calls[0][1]


def test_oversized_vision_prompt_fails_loudly_without_calling_model(tmp_path):
    client = FakeModelClient({"vision": [_draft()]}, params={"num_ctx": 1000, "max_tokens": 500})
    with pytest.raises(StepModelError, match="vision") as e:
        _run(tmp_path, [_draft()], {}, client=client)
    assert "prompt" in str(e.value) and client.calls == []

def test_names_mentioned_are_cleaned_deduped_and_capped(tmp_path):
    d = _draft(names_mentioned=[" Yulin ", "", "Yulin", "A", "B", "C", "D", "E", "F"])
    facts, _ = _run(tmp_path, [d], {1: ["x"]})
    assert facts[0].names_mentioned == ["Yulin", "A", "B", "C", "D", "E"]


def test_names_in_action_text():
    from engine.narration.steps.perceive import names_in
    assert names_in("Man holds map while thinking about Shangguan Feixiong and Yulin.") == ["Shangguan Feixiong", "Yulin"]
    assert names_in("Young man speaks to master about seeking the Soaring Sword.") == ["Soaring Sword"]
    assert names_in("Red demon greets young master with a mocking laugh.") == []
    assert names_in("Yulin draws his sword.") == []  # sentence-initial single word is ambiguous; left to names_mentioned
