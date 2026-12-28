"""Stable Audio 3 takes, changed copies and hit finding, without ComfyUI."""
import numpy as np
import pytest
import soundfile as sf

from engine.audio.library import make
from engine.audio.library.hits import hit_time
from engine.audio.library.store import SR, SoundStore
from engine.audio.studio.plan import Provenance
from engine.audio.studio.sources import stable_audio as sa


class Slot:
    def __init__(self, free=True):
        self.free, self.log = free, []

    def acquire(self, job):
        return self.free

    def release(self, job):
        self.log.append(job)


class Comfy:
    def __init__(self, wav, status="success", names=("sa\\stable_audio_3_medium.safetensors", "sa\\t5gemma_b_b_ul2.safetensors")):
        self.wav, self.status, self.names, self.sent, self.asked = wav, status, names, None, 0

    def node_catalog(self):
        return {"CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [[self.names[0]]]}}}, "CLIPLoader": {"input": {"required": {"clip_name": [[self.names[1]]]}}}}

    def submit_prompt(self, wf):
        self.sent = wf
        return "p1"

    def history(self, pid):
        self.asked += 1
        if self.asked < 2:
            return {}
        return {pid: {"status": {"status_str": self.status, "messages": [["execution_error", {"exception_message": "out of memory"}]]},
                      "outputs": {"8": {"audio": [{"filename": "a.wav", "subfolder": "panelflow", "type": "output"}]}}}}

    def download_output(self, name, sub, kind):
        assert (sub, kind) == ("panelflow", "output")
        return self.wav.read_bytes()


@pytest.fixture
def wav(tmp_path):
    x = np.zeros((3 * SR, 2), np.float32)
    x[SR:int(1.5 * SR)] = 0.3
    sf.write(str(tmp_path / "a.wav"), x, SR, subtype="FLOAT")
    return tmp_path / "a.wav"


def test_the_takes_come_back_with_model_seed_and_licence(wav, tmp_path):
    c, s = Comfy(wav), Slot()
    files, prov = sa.generate("a step", 3.0, 2, tmp_path, 5, client=c, slot=s, poll_s=0)
    assert files[0].is_file() and (prov.seed, prov.licence) == (5, sa.LICENCE) and s.log
    assert c.sent["1"]["inputs"]["ckpt_name"].startswith("sa\\") and c.sent["5"]["inputs"] == {"seconds": 3.0, "batch_size": 2} and c.sent["6"]["inputs"]["steps"] == 8


@pytest.mark.parametrize("kw, slot, why", [({"status": "error"}, Slot(), "out of memory"), ({"names": ("x", "y")}, Slot(), "is missing"), ({}, Slot(False), "graphics card is busy")])
def test_a_failure_says_why_and_frees_the_slot(wav, tmp_path, kw, slot, why):
    with pytest.raises(RuntimeError, match=why):
        sa.generate("a step", 3.0, 1, tmp_path, client=Comfy(wav, **kw), slot=slot, poll_s=0)
    assert not sa._ONE_AT_A_TIME.locked()


@pytest.mark.parametrize("kind, seconds", [("effect", 0.54), ("music", 3.0)])
def test_effects_lose_their_silence_and_a_kept_take_has_the_right_kind(wav, tmp_path, kind, seconds):
    store = SoundStore(tmp_path / "lib")
    c = make.generate_sounds(store, "a step", kind, generate=lambda *a: ([wav], Provenance(source="stable-audio-3", licence=sa.LICENCE)))[0]
    assert c["duration_s"] == pytest.approx(seconds, abs=0.03) and not store.list()
    s = make.keep_candidate(store, c["id"])
    assert (s.kind, s.name, s.provenance.licence) == (kind, "a step", sa.LICENCE)
    with pytest.raises(ValueError, match="not speech"):
        make.generate_sounds(store, "hello", "voice")


def test_a_changed_copy_leaves_the_original(tmp_path):
    store = SoundStore(tmp_path)
    s = store.create((0.2 * np.sin(np.arange(SR) * 0.05)).astype(np.float32), "Bell", "music", Provenance(source="test", licence="CC0"))
    v = make.variant(store, s.id, 1, "speed", {"factor": 2.0})
    assert v.id != s.id and v.name == "Bell (speed)" and v.duration_s == pytest.approx(0.5, abs=0.05) and v.kind == "music"
    assert len(store.load(s.id).versions) == 1


def test_the_hit_is_the_strike_not_the_rustle_before_it():
    x = np.full((SR, 2), 0.02, np.float32)
    x[int(0.4 * SR):int(0.45 * SR)] = 0.6
    assert hit_time(x) == pytest.approx(0.4, abs=0.003) and hit_time(np.zeros((SR, 1))) == 0 and hit_time(np.zeros((0, 2))) == 0
