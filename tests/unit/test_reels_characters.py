"""tools/reels/characters: a reusable character entry feeds every picture/clip prompt; the spec only says where he is and what he does."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "reels"))
import characters  # noqa: E402
import make_reel  # noqa: E402
import publish  # noqa: E402
import spec_gta6_fever_v2 as v2  # noqa: E402


def test_gamer_boy_entry_has_refs_and_master_prompt():
    assert [p.name for p in characters.refs("gamer_boy")] == ["ref1_happy_gaming.webp", "ref2_shocked.webp"]
    assert all(p.exists() for p in characters.refs("gamer_boy"))
    master = (characters.HERE / "gamer_boy" / "master_prompt.txt").read_text(encoding="utf-8")
    assert "Pixar + anime inspired" in master and "entity" not in master.split("(Owner's")[0]


def test_character_description_is_repeated_in_every_picture_and_clip_prompt():
    r = v2.FEVER_V2
    fields = characters.reel_fields("gamer_boy")
    assert r["chars"] == fields["chars"] and r["style"] == fields["style"]
    for s in r["scenes"]:
        assert fields["chars"] in make_reel.still_prompt(r, s)
        assert fields["chars"] in make_reel.turbo_prompt(r, s)


def test_art_prompt_has_no_text_negations():  # the art models ignore negatives (AGENTS.md): everything is stated positively
    style = characters.load("gamer_boy")["style"].lower()
    for bad in (" no ", "without", "don't", "not photorealistic"):
        assert bad not in f" {style} "


def test_unknown_character_is_an_error():
    with pytest.raises(FileNotFoundError):
        characters.load("nobody")


def test_copy_block_can_replace_the_stick_figure_tags():
    _, md = publish.build(v2.FEVER_V2, v2.COPY_V2)
    assert "stick figure" not in md and "2d animation" in md
