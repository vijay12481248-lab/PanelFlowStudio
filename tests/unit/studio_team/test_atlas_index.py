"""Atlas BM25 retrieval."""
from __future__ import annotations

import pytest

from engine.studio_team.atlas.index import Bm25Index, search, tokenize
from engine.studio_team.atlas.models import AtlasEntry


def _e(id, title, text, roles=("editor",), kind="doc", tags=()):
    return AtlasEntry(id=id, kind=kind, title=title, text=text, summary=text[:60], roles=list(roles), source="x.md", tags=list(tags))


ENTRIES = [
    _e("a", "Watermark removal", "Remove a logo watermark from a video with optical flow inpainting.", ("editor",)),
    _e("b", "Music ducking", "Music is ducked under the narration by 5.5 dB on average.", ("voice_audio",)),
    _e("c", "Image models", "HiDream draws pictures; Z-Image kept the stickman style.", ("image_artist",)),
    _e("d", "Upload", "Everything uploads private to YouTube by default.", ("compliance_publisher",)),
    _e("e", "Old model", "Qwen Image draws pictures of a stickman.", ("image_artist",), tags=("retired",)),
]


def test_exact_term_ranks_first():
    r = search(Bm25Index(ENTRIES), "how do I remove a watermark?")
    assert r[0]["id"] == "a"


def test_role_boost_prefers_owner():
    entries = [_e("x", "Shared one", "ducking music voice mix", ("editor",)), _e("y", "Shared two", "ducking music voice mix", ("voice_audio",))]
    idx = Bm25Index(entries)
    assert search(idx, "ducking music", role="voice_audio")[0]["id"] == "y"
    assert search(idx, "ducking music", role="editor")[0]["id"] == "x"


def test_unknown_question_returns_nothing():
    idx = Bm25Index(ENTRIES)
    assert search(idx, "quantum chromodynamics") == []
    assert search(idx, "   ") == []
    assert search(idx, "the a of") == []


def test_unknown_role_is_refused():
    with pytest.raises(ValueError):
        search(Bm25Index(ENTRIES), "music", role="wizard")


def test_retired_entry_ranks_below_live_one():
    r = search(Bm25Index(ENTRIES), "which model draws a stickman picture")
    ids = [x["id"] for x in r]
    assert ids.index("c") < ids.index("e")


def test_answer_is_small():
    big = _e("big", "Big", "\n".join(f"stickman line {i} with a lot of padding words to be long" for i in range(300)), kind="guide")
    r = search(Bm25Index([big]), "stickman", k=4)
    assert len(r) == 1 and len(r[0]["snippet"]) <= 1500
    assert len(search(Bm25Index(ENTRIES * 1), "picture upload music watermark", k=2)) <= 2


def test_tokenizer_stems_and_expands_question_words():
    assert tokenize("Uploading pictures") == ["upload", "picture"]
    assert "youtube" in tokenize("upload", expand=True)
