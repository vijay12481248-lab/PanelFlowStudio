"""The Z-Image edit path: image-to-image from a description of the finished picture.

The edit runs through the same submit -> poll -> download step as the art workflow
(`ArtEngine.run`), so there is no second submit/poll loop, and it is registered as
`image_edit`, not `text_to_image`.
"""
import io

import pytest
from PIL import Image

from engine.comfyui import ComfyWorkflowRegistry
from engine.comfyui.art import EDIT_WORKFLOW_ID, ArtEngine, ComfyImageGenerationError
from engine.comfyui.edit_prompt import compose_edit_prompt

def png(w, h):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "teal").save(buf, format="PNG")
    return buf.getvalue()


class FakeClient:
    def __init__(self, image=None):
        self.image = image if image is not None else png(2048, 2048)
        self.submitted = []
        self.uploaded = []

    def submit_prompt(self, workflow, client_id=None):
        self.submitted.append((workflow, client_id))
        return "pid-1"

    def history(self, prompt_id):
        return {prompt_id: {"outputs": {"10": {"images": [{"filename": "o.png", "subfolder": "", "type": "output"}]}}}}

    def download_output(self, *args, **kwargs):
        return self.image

    def upload_image_bytes(self, data, filename=None):
        name = filename or "uploaded.png"
        self.uploaded.append(name)
        return name

    def upload_image(self, path):
        name = getattr(path, "name", str(path))
        self.uploaded.append(name)
        return name


class FakeRegistry:
    """The real registered graph; only readiness is faked."""

    def __init__(self, ready=True):
        self.ready = ready
        self.asked = []
        self.real = ComfyWorkflowRegistry()

    def load(self, workflow_id):
        self.asked.append(workflow_id)
        return self.real.load(workflow_id)

    def metadata(self, workflow_id):
        return self.real.metadata(workflow_id)

    def preflight(self, workflow_id):
        return {"ready": self.ready, "missing_nodes": [], "missing_models": [] if self.ready else ["z.safetensors"]}


def _engine(ready=True, image=None):
    client = FakeClient(image)
    return ArtEngine(client, FakeRegistry(ready)), client


def test_editing_needs_exactly_one_picture():
    engine, client = _engine()
    for references in ([], [b"first", b"second"]):
        with pytest.raises(ComfyImageGenerationError, match="exactly one picture"):
            engine.edit("make the sky stormy", references)
    assert client.submitted == []


def test_the_edit_loads_the_picture_and_sends_the_prompt_and_size():
    engine, client = _engine()
    engine.edit("a stormy sky", [b"raw"], width=2048, height=2048, seed=7)
    graph = client.submitted[0][0]
    assert graph["13"]["inputs"]["image"] == "uploaded.png"
    assert graph["5"]["inputs"]["text"] == "a stormy sky"
    assert (graph["16"]["inputs"]["width"], graph["16"]["inputs"]["height"]) == (2048, 2048)
    assert graph["8"]["inputs"]["seed"] == 7


def test_the_edit_checks_the_size_before_spending_gpu_time():
    engine, client = _engine()
    with pytest.raises(ComfyImageGenerationError, match="dimensions"):
        engine.edit("a stormy sky", [b"raw"], width=100, height=100)
    assert client.submitted == []  # nothing was submitted


def test_the_edit_reports_the_workflow_it_used():
    engine, _ = _engine()
    art = engine.edit("a stormy sky", [b"raw"])
    assert engine.registry.asked[0] == EDIT_WORKFLOW_ID
    assert art.workflow_id == EDIT_WORKFLOW_ID
    assert art.seed is not None
    assert (art.width, art.height) == (2048, 2048)


# The description the edit runs on.

def test_the_caption_falls_back_to_the_instruction_when_the_local_model_is_away(monkeypatch):
    """The local model is a convenience, never a gate: the edit runs without it."""
    import httpx

    class BrokenClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            raise httpx.ConnectError("the local model is not running")

    monkeypatch.setattr(httpx, "Client", BrokenClient)
    assert compose_edit_prompt("make the sky stormy", png(64, 64)) == "make the sky stormy"


def test_the_caption_uses_the_local_model_when_it_answers(monkeypatch):
    import httpx

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"response": "The street of <Picture 1> is lit by a low orange sunset."}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json=None, **kwargs):
            assert url.endswith("/api/generate")
            assert json["images"], "the picture has to be sent, the caption is about it"
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    caption = compose_edit_prompt("make the sky stormy", png(64, 64))
    assert caption == "The street of <Picture 1> is lit by a low orange sunset."
