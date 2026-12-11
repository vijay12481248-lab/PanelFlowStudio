"""Film stage: Wan clip lengths, shot spec rules, motion prompts, and the integrity of the authored Dawn Gate story."""
import importlib.util
from pathlib import Path

import pytest

from engine.original import film
from engine.original.models import OriginalStory

SRC = Path(__file__).resolve().parents[2] / "stories" / "dawn_gate_source.py"


@pytest.fixture(scope="module")
def story() -> OriginalStory:
    spec = importlib.util.spec_from_file_location("dawn_gate_source", SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.story


def test_clip_seconds_covers_the_line_on_the_4k_plus_1_grid_and_stops_at_one_clip():
    for s in (0.1, 0.9, 2.3, 3.0, 3.75, 4.5):
        frames = round(film.clip_seconds(s) * 16)
        assert frames % 4 == 1 and frames >= round(s * 16) and film.clip_seconds(s) <= film.clip_seconds(s + 1)
    assert film.clip_seconds(9) == film.clip_seconds(film.wan_video.MAX_SECONDS)


def test_line_rate_shouts_faster_and_hesitations_slower():
    assert film.line_rate("Run!", 1.0) > 1.0 > film.line_rate("I... don't know.", 1.0)
    assert film.line_rate("Fine.", 1.0) == 1.0


def test_every_shot_has_one_speaker_who_is_in_frame_and_every_spec_is_complete(story):
    ids = [p.id for p in story.panels]
    assert len(ids) == len(set(ids))
    cast = {c.id for c in story.bible.characters}
    for p in story.panels:
        assert len(p.dialogue) <= 1, f"{p.id}: one speaker per shot so one voice is anchored to one face"
        assert p.motion.strip(), f"{p.id}: a shot with nothing moving is a still"
        spec = film.film_spec(story, p)
        assert len(spec.characters) <= 3 and {c.id for c in spec.characters} <= cast
        if p.dialogue:
            speaker = next((c for c in spec.characters if c.id == p.dialogue[0].speaker_id), None)
            assert speaker is not None and "mouth" in speaker.expression
            assert len(p.dialogue[0].text) <= 130, f"{p.id}: a long line makes a long, static clip"


def test_pip_never_speaks_and_every_scene_has_a_score(story):
    assert all(ln.speaker_id != "pip" for p in story.panels for ln in p.dialogue)
    assert all(s.score and s.bpm and s.key for s in story.scenes)


def test_motion_prompt_describes_motion_only_and_never_quotes_the_line(story):
    talk = next(p for p in story.panels if p.dialogue and p.dialogue[0].speaker_id not in film.FACELESS)
    faceless = next(p for p in story.panels if p.dialogue and p.dialogue[0].speaker_id in film.FACELESS)
    t, f = film.motion_prompt(story, talk), film.motion_prompt(story, faceless)
    assert "is talking, mouth moving" in t and talk.dialogue[0].text not in t  # the voice is mixed over the silent clip
    assert "mouth moving" not in f and faceless.dialogue[0].text not in f  # no mouth on a crystal
    assert "copper-red" not in t  # the picture carries the look; re-describing it makes faces melt


def test_a_quiet_faceless_voice_is_lifted_to_the_level_of_the_other_voices(tmp_path):
    import numpy as np
    import soundfile as sf

    from engine.original import film_master

    wav = tmp_path / "v.wav"
    sf.write(str(wav), (0.5 * np.sin(np.linspace(0, 2000, 24000))).astype("float32") * 10 ** (-31 / 20) / 0.354, 24000)  # about -31 dB RMS
    assert 7.0 < film_master.voice_gain_db(wav) < 9.0
    sf.write(str(wav), np.full(24000, 0.5, dtype="float32"), 24000)  # already loud: never turned down
    assert film_master.voice_gain_db(wav) == 0.0


def test_inserted_shots_keep_every_other_shots_id(story):
    ids = [p.id for p in story.panels]
    assert ids.index("q01") == ids.index("p070") + 1 and ids.index("p071") == ids.index("q18") + 1
    assert len(ids) == len(set(ids)) == 158


def test_camera_is_static_unless_the_panel_asks_for_a_move(story):
    p = story.panels[0]
    assert "Static Shot" in film.motion_prompt(story, p) and "push-in" not in film.motion_prompt(story, p)
    moved = p.model_copy(update={"camera": "a slow, steady push-in"})
    assert "The camera does a slow, steady push-in." in film.motion_prompt(story, moved)
    assert "Static Shot" in film.motion_prompt(story, moved, camera=film.STATIC_CAMERA)  # an explicit override (the correction loop) wins
