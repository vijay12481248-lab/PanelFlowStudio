"""The Sound page's export: the sounds exactly as set, no auto-levelling, no loudness target."""
import subprocess

import numpy as np
import pytest

from engine.audio.library import timeline_mix as tm
from engine.audio.library.store import SR, SoundStore, decode
from engine.audio.studio.plan import Provenance

PROV = Provenance(source="import", licence="owner")


@pytest.fixture
def store(tmp_path):
    return SoundStore(tmp_path / "lib")


def _flat(store, seconds, level=0.5, kind="effect"):
    return store.create(np.full(int(seconds * SR), level, np.float32), "flat", kind, PROV).id


def _items(store, *raw):
    return tm.check_items([{"exact": True, **r} for r in raw], store)


def test_placed_to_the_sample_with_volume_and_fades(store):
    sid = _flat(store, 1.0)
    y = tm.render_exact(_items(store, {"sound": sid, "track": "effect", "start": 0.51234, "gain_db": -6.0206, "fade_in": 0.2, "fade_out": 0.4}), store, 2.0)
    at = round(0.51234 * SR)
    assert y.shape == (2 * SR, 2) and not y[:at].any() and not y[at + SR:].any()
    assert y[at + int(0.1 * SR), 0] == pytest.approx(0.125, abs=1e-3)   # half way up the fade in
    assert y[at + int(0.5 * SR), 1] == pytest.approx(0.25, abs=1e-3)
    assert y[at + int(0.8 * SR), 0] == pytest.approx(0.125, abs=1e-3)   # half way down the fade out


def test_quiet_mix_stays_quiet_and_loud_peaks_are_held(store):
    quiet, loud = _flat(store, 1.0, 0.01), _flat(store, 0.5, 0.8)
    y = tm.render_exact(_items(store, {"sound": quiet, "track": "effect", "start": 0}, {"sound": loud, "track": "effect", "start": 1.2},
                               {"sound": loud, "track": "effect", "start": 1.3}), store, 2.0)
    assert y[SR // 2, 0] == pytest.approx(0.01, abs=1e-5)
    assert np.abs(y).max() <= tm.CEILING + 1e-4
    assert y[int(1.22 * SR), 0] == pytest.approx(0.8, abs=1e-3)        # only the overlap is turned down


def test_music_goes_under_voice_like_the_page(store):
    v, m = _flat(store, 1.0, 0.0001, "voice"), _flat(store, 5.0, 0.5, "music")
    y = tm.render_exact(_items(store, {"sound": v, "track": "voice", "start": 2}, {"sound": m, "track": "music", "start": 0}), store, 5.0)
    assert y[SR, 0] == pytest.approx(0.5, abs=1e-3)
    assert y[int(1.875 * SR), 0] == pytest.approx(0.5 * 0.699, abs=2e-3)
    assert y[int(2.5 * SR), 0] == pytest.approx(0.5 * 0.398, abs=2e-3)
    assert y[int(4.5 * SR), 0] == pytest.approx(0.5, abs=1e-3)


def test_volume_curve_runs_in_the_time_of_the_file(store):
    sid = _flat(store, 4.0)
    y = tm.render_exact(_items(store, {"sound": sid, "track": "effect", "start": 0, "in": 1, "out": 4, "curve": [[3, -20], [2, 0]]}), store, 3.0)
    assert [round(float(y[int(t * SR), 0]), 3) for t in (0.5, 1.5, 2.5)] == [0.5, round(0.5 * 10 ** (-10 / 20), 3), 0.05]


def test_left_right_turns_the_far_side_down(store):
    sid = _flat(store, 1.0)
    y = tm.render_exact(_items(store, {"sound": sid, "track": "effect", "start": 0, "pan": 0.5}), store, 1.0)
    assert y[SR // 2, 1] == pytest.approx(0.5, abs=1e-4) and y[SR // 2, 0] == pytest.approx(0.5 * np.cos(np.pi / 4), abs=1e-4)
    y = tm.render_exact(_items(store, {"sound": sid, "track": "effect", "start": 0, "pan": -1}), store, 1.0)
    assert y[SR // 2, 1] == pytest.approx(0, abs=1e-6) and y[SR // 2, 0] == pytest.approx(0.5, abs=1e-4)


@pytest.mark.parametrize("tone, hz, want", [({"low": 6}, 40, 6), ({"low": 6}, 5000, 0), ({"high": -9}, 15000, -9), ({"high": -9}, 200, 0),
                                            ({"muffle": 1}, 300, -3), ({"muffle": 1}, 3000, -40), ({"muffle": 0.01}, 1000, 0)])
def test_tone_changes_the_right_part_of_the_sound(store, tone, hz, want):
    sid = store.create((0.1 * np.sin(2 * np.pi * hz * np.arange(SR) / SR)).astype(np.float32), "sine", "effect", PROV).id
    y = tm.render_exact(_items(store, {"sound": sid, "track": "effect", "start": 0, "tone": tone}), store, 1.0)[SR // 2:, 0]
    assert 20 * np.log10(np.sqrt((y ** 2).mean()) / (0.1 / 2 ** 0.5)) == pytest.approx(want, abs=0.6)


@pytest.mark.parametrize("with_sound", [False, True])
def test_on_a_video_keeps_length_and_clip_sound(store, tmp_path, with_sound):
    vid = tmp_path / "v.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:s=160x90:d=2:r=24"]
    if with_sound:
        cmd += ["-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:a", "aac"]
    subprocess.run([*cmd, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(vid)], check=True)
    sid = _flat(store, 9.0, 0.02)   # longer than the picture
    loud = tm.mix_onto_video(vid, [{"sound": sid, "track": "effect", "start": 1.0, "exact": True}], store)
    y = decode(vid)
    assert len(y) / SR == pytest.approx(2.0, abs=0.06) and "integrated_lufs" in loud
    assert (np.abs(y[:SR // 2]).max() > 0.02) == with_sound
