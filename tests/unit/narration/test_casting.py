import json

import pytest

from engine.narration.artifacts import BibleCharacter, NARRATOR_ID, SeriesBible
from engine.narration.casting import (
    CastPlan, apply_recommendations, cast_for_script, load_cast, resolve_cast, save_cast, speakers_of,
)
from engine.narration.runtime.roles import VoiceProfile
from tests.unit.narration.test_write_speaker import _bible


CATALOG = [
    VoiceProfile(id="narrator", name="The Narrator", voice="am_michael", gender="male"),
    VoiceProfile(id="aria", name="Aria", voice="af_heart", gender="female"),
    VoiceProfile(id="bella", name="Bella", voice="af_bella", gender="female"),
    VoiceProfile(id="adam", name="Adam", voice="am_adam", gender="male"),
]


def _script(*speaker_ids):
    from engine.narration.artifacts import ScriptIR, ScriptLine
    return ScriptIR(project_id="p", lines=[
        ScriptLine(line_id=f"L{i + 1}", panel_id=f"p{i + 1}", text=f"the line number {i + 1} is said out loud",
                   facts_used=["action"], kind="narration", speaker_id=sid)
        for i, sid in enumerate(speaker_ids)
    ])


def test_the_narrator_reads_with_the_configured_voice():
    plan = resolve_cast("s", _bible(), [NARRATOR_ID], CATALOG, {})
    assert [(a.character_id, a.profile_id, a.source) for a in plan.assignments] == [(NARRATOR_ID, "narrator", "narrator")]


def test_an_owners_assignment_is_kept():
    """A voice the owner chose is never replaced by the assistant."""
    bible = SeriesBible(series_key="s", characters=[BibleCharacter(id="c1", name="Kai", pronouns="he")])
    plan = resolve_cast("s", bible, ["c1"], CATALOG, {"c1": "aria"})
    assert [(a.character_id, a.profile_id, a.source) for a in plan.assignments] == [("c1", "aria", "assigned")]
    assert plan.recommendations == []


def test_a_character_without_an_assignment_gets_a_recommendation_not_an_assignment():
    """The assistant proposes; it does not decide on its own."""
    bible = SeriesBible(series_key="s", characters=[BibleCharacter(id="c1", name="Kai", pronouns="she")])
    plan = resolve_cast("s", bible, ["c1"], CATALOG, {})
    assert plan.assignments == []
    assert [(r.character_id, r.profile_id, r.source) for r in plan.recommendations] == [("c1", "aria", "recommended")]


def test_the_recommendation_fits_the_characters_pronouns():
    bible = SeriesBible(series_key="s", characters=[BibleCharacter(id="c1", name="Kai", pronouns="he")])
    plan = resolve_cast("s", bible, ["c1"], CATALOG, {})
    assert plan.recommendations[0].profile_id in {"adam", "narrator"}  # a male voice


def test_a_character_with_no_voice_at_all_is_flagged():
    """Nobody is given a voice that does not exist."""
    bible = SeriesBible(series_key="s", characters=[BibleCharacter(id="c1", name="Kai", pronouns="he")])
    plan = resolve_cast("s", bible, ["c1"], CATALOG[:1], {})  # only the narrator exists
    assert plan.uncast == ["c1"]
    assert plan.recommendations == []


def test_two_characters_are_not_given_the_same_voice():
    bible = SeriesBible(series_key="s", characters=[
        BibleCharacter(id="c1", name="Kai", pronouns="she"),
        BibleCharacter(id="c2", name="Vex", pronouns="she"),
    ])
    plan = resolve_cast("s", bible, ["c1", "c2"], CATALOG, {})
    assert len({r.profile_id for r in plan.recommendations}) == 2


def test_accepted_recommendations_are_kept_for_the_next_chapter(tmp_path, monkeypatch):
    monkeypatch.setattr("engine.narration.casting.settings.app_data_dir", tmp_path)
    bible = SeriesBible(series_key="s", characters=[BibleCharacter(id="c1", name="Kai", pronouns="she")])
    plan = resolve_cast("s", bible, ["c1"], CATALOG)
    apply_recommendations(plan, "s", CATALOG)
    assert load_cast("s") == {"c1": "aria"}
    again = resolve_cast("s", bible, ["c1"], CATALOG)
    assert [(a.character_id, a.profile_id, a.source) for a in again.assignments] == [("c1", "aria", "assigned")]
    assert again.recommendations == []


def test_accepting_a_recommendation_never_overwrites_an_existing_assignment(tmp_path, monkeypatch):
    monkeypatch.setattr("engine.narration.casting.settings.app_data_dir", tmp_path)
    bible = SeriesBible(series_key="s", characters=[BibleCharacter(id="c1", name="Kai", pronouns="she")])
    save_cast("s", {"c1": "bella"})
    plan = resolve_cast("s", bible, ["c1"], CATALOG)  # the stored assignment is what the assistant sees
    assert plan.recommendations == []  # the owner already cast it, so there is nothing to propose
    apply_recommendations(plan, "s", CATALOG)
    assert load_cast("s") == {"c1": "bella"}


def test_the_cast_of_a_script_names_the_voice_of_each_speaker(tmp_path, monkeypatch):
    monkeypatch.setattr("engine.narration.casting.settings.app_data_dir", tmp_path)
    bible = SeriesBible(series_key="s", characters=[BibleCharacter(id="c1", name="Kai", pronouns="she")])
    save_cast("s", {"c1": "aria"})
    script = _script(NARRATOR_ID, "c1")
    assert speakers_of(script) == [NARRATOR_ID, "c1"]
    plan, voices = cast_for_script("s", bible, script, CATALOG)
    assert voices == {"c1": "af_heart"}  # the narrator's voice is the fallback, not in the map
    assert plan.assignment_of("c1").source == "assigned"


def test_a_character_with_no_cast_voice_falls_back_to_the_narrator(tmp_path, monkeypatch):
    monkeypatch.setattr("engine.narration.casting.settings.app_data_dir", tmp_path)
    bible = SeriesBible(series_key="s", characters=[BibleCharacter(id="c1", name="Kai", pronouns="she")])
    script = _script(NARRATOR_ID, "c1")
    _, voices = cast_for_script("s", bible, script, CATALOG)
    assert "c1" not in voices  # the owner has not cast it, so the narrator reads it


def test_a_corrupt_casting_file_is_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr("engine.narration.casting.settings.app_data_dir", tmp_path)
    path = tmp_path / "series" / "s" / "casting.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    assert load_cast("s") == {}


# ---- a reference-cloning engine can only speak the voices it has a clip for ----

REF_CATALOG = [
    VoiceProfile(id="narrator", name="The Narrator", voice="aria_female_narrator", gender="female"),
    VoiceProfile(id="marcus", name="Marcus", voice="marcus_male", gender="male"),
    VoiceProfile(id="adam", name="Adam", voice="am_adam", gender="male"),
]


@pytest.fixture
def ref_dir(tmp_path, monkeypatch):
    folder = tmp_path / "refs"
    folder.mkdir()
    for name in ("aria_female_narrator.wav", "marcus_male.wav", "seraphina_low.wav"):
        (folder / name).write_bytes(b"RIFF")
    monkeypatch.setattr("engine.narration.runtime.voices.reference_dir", lambda: folder)
    return folder


def _men(*ids):
    return SeriesBible(series_key="s", characters=[BibleCharacter(id=i, name=i.title(), pronouns="he") for i in ids])


def test_a_preset_voice_is_not_offered_to_a_cloning_engine(ref_dir):
    """The catalog must not promise a voice the engine cannot clone (am_adam became Marcus)."""
    plan = resolve_cast("s", _men("c1"), ["c1"], REF_CATALOG, {}, engine="qwen3-tts-1.7b")
    assert [r.profile_id for r in plan.recommendations] == ["marcus"]
    assert any("am_adam" in note for note in plan.notes)


def test_an_assignment_the_engine_cannot_speak_is_reported_not_used(ref_dir):
    plan = resolve_cast("s", _men("c1"), ["c1"], REF_CATALOG, {"c1": "adam"}, engine="qwen3-tts-1.7b")
    assert plan.assignments == []
    assert any("c1 is cast to 'adam'" in note for note in plan.notes)
    assert [r.profile_id for r in plan.recommendations] == ["marcus"]


def test_two_characters_on_one_voice_are_reported(ref_dir):
    """Two people sounding identical is a defect the owner should see, not a silent default."""
    plan = resolve_cast("s", _men("c1", "c2"), ["c1", "c2"], REF_CATALOG,
                        {"c1": "marcus", "c2": "marcus"}, engine="qwen3-tts-1.7b")
    assert any("c1, c2 all read with the voice 'marcus'" in note for note in plan.notes)


def test_cast_for_script_omits_a_voice_the_engine_cannot_speak(tmp_path, monkeypatch, ref_dir):
    from engine.narration.runtime.roles import TtsConfig

    monkeypatch.setattr("engine.narration.casting.settings.app_data_dir", tmp_path)
    monkeypatch.setattr("engine.narration.casting.load_tts_config",
                        lambda: TtsConfig(model="qwen3-tts-1.7b", voice="aria_female_narrator"))
    bible = SeriesBible(series_key="s", characters=[BibleCharacter(id="c1", name="Kai", pronouns="he")])
    save_cast("s", {"c1": "adam"})
    _, voices = cast_for_script("s", bible, _script(NARRATOR_ID, "c1"), REF_CATALOG)
    assert "c1" not in voices  # it reads with the narrator until it is re-cast


def test_cast_for_script_keeps_a_voice_with_a_clip(tmp_path, monkeypatch, ref_dir):
    from engine.narration.runtime.roles import TtsConfig

    monkeypatch.setattr("engine.narration.casting.settings.app_data_dir", tmp_path)
    monkeypatch.setattr("engine.narration.casting.load_tts_config",
                        lambda: TtsConfig(model="qwen3-tts-1.7b", voice="aria_female_narrator"))
    bible = SeriesBible(series_key="s", characters=[BibleCharacter(id="c1", name="Kai", pronouns="he")])
    save_cast("s", {"c1": "marcus"})
    _, voices = cast_for_script("s", bible, _script(NARRATOR_ID, "c1"), REF_CATALOG)
    assert voices == {"c1": "marcus_male"}
