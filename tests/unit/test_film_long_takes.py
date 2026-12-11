"""A shot longer than one Wan clip is refused, never silently cut short."""
from types import SimpleNamespace

import pytest

from engine.original import film


def test_a_silent_shot_longer_than_one_clip_is_refused():
    with pytest.raises(ValueError, match="split it into more shots"):
        film.silent_seconds(SimpleNamespace(id="p9", seconds=8.0, shot="wide"))


@pytest.mark.parametrize("seconds,out", [(5.17, 81 / 16), (3.0, 49 / 16), (None, None)])
def test_a_shot_one_clip_can_hold_keeps_its_length(seconds, out):
    got = film.silent_seconds(SimpleNamespace(id="p1", seconds=seconds, shot="wide"))
    assert got == (out or film.clip_seconds(film.HOLD.get("wide", 3.75)))
