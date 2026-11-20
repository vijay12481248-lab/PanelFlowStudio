"""Atlas build / ask / drift on a small synthetic repo and on the real one."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from engine.studio_team.atlas import drift, service
from engine.studio_team.atlas.models import AtlasNotBuilt
from engine.studio_team.atlas.sources import Sources

REAL_ROOT = Path(__file__).resolve().parents[3]

REG = [
    {"id": "w_image", "purpose": "text_to_image", "gpu_vram_mb": 9000, "model_files": ["a.safetensors"], "patch_slots": {"prompt": {}}},
    {"id": "w_video", "purpose": "image_to_video", "gpu_vram_mb": 14000, "model_files": ["b.safetensors"], "patch_slots": {"prompt": {}}},
]
GUIDE = "---\nid: g-music\ntitle: Music ducking guide\nroles: voice_audio\ntags: music\nverified: 2026-01-01\n---\nDecision: duck music.\n- Ducked by 5 dB. [src: docs/audio.md | ducked by 5 dB]\n"
DOC = "# Audio\n\n## Ducking\n\nThe music is ducked by 5 dB under the narration, measured on one reel, as the doc says.\n"


def _repo(tmp_path) -> tuple[Path, Sources]:
    root = tmp_path / "repo"
    (root / "docs").mkdir(parents=True)
    (root / "guides").mkdir()
    (root / "reg.json").write_text(json.dumps(REG), encoding="utf-8")
    (root / "docs/audio.md").write_text(DOC, encoding="utf-8")
    (root / "guides/g.md").write_text(GUIDE, encoding="utf-8")
    src = Sources(registry="reg.json", docs={"docs/audio.md": (("voice_audio",), "audio")}, routers={}, workflow_notes={}, guides_dir="guides", tools=False)
    return root, src


def test_build_then_ask_roundtrip(tmp_path):
    root, src = _repo(tmp_path)
    out = tmp_path / "out"
    summary = service.build(root, out, src)
    assert summary["entries"] == 4 and summary["by_kind"] == {"workflow": 2, "doc": 1, "guide": 1}
    assert (out / "atlas.json").is_file()
    answer = service.ask("how to duck the music under narration", "voice_audio", out_dir=out)
    assert "g-music" in [r["id"] for r in answer["results"]] and answer["chars"] < 2500
    assert service.ask("video clip", "animator", out_dir=out)["results"][0]["id"] == "workflow:w_video"
    with pytest.raises(ValueError):
        service.ask("music", "wizard", out_dir=out)


def test_ask_before_build_says_so(tmp_path):
    with pytest.raises(AtlasNotBuilt):
        service.ask("music", out_dir=tmp_path / "nothing")


def test_status_without_build(tmp_path):
    st = service.status(tmp_path / "nothing")
    assert st["built"] is False and "build" in st["detail"]


def test_check_clean_after_build(tmp_path):
    root, src = _repo(tmp_path)
    service.build(root, tmp_path / "out", src)
    st = service.status(tmp_path / "out", root, src)
    assert st["built"] and st["drift"]["drift"] is False and st["drift"]["items"] == []


def test_check_detects_registry_drift_on_a_copy(tmp_path):
    root, src = _repo(tmp_path)
    service.build(root, tmp_path / "out", src)
    saved = service.load(tmp_path / "out").manifest
    edited = tmp_path / "registry_copy.json"
    edited.write_text(json.dumps(REG[:1] + [{"id": "w_new", "purpose": "matting", "gpu_vram_mb": 1}]), encoding="utf-8")
    report = drift.check(root, src, saved, registry_file=edited)
    assert report["drift"] is True
    assert "workflow removed from the registry: w_video" in report["items"]
    assert "workflow added to the registry: w_new" in report["items"]
    # the real registry copy in the repo was not touched
    assert json.loads((root / "reg.json").read_text(encoding="utf-8")) == REG


def test_check_detects_same_ids_different_content(tmp_path):
    root, src = _repo(tmp_path)
    service.build(root, tmp_path / "out", src)
    saved = service.load(tmp_path / "out").manifest
    edited = tmp_path / "copy.json"
    edited.write_text(json.dumps([dict(REG[0], gpu_vram_mb=1), REG[1]]), encoding="utf-8")
    assert "workflow registry content changed (same workflow ids)" in drift.check(root, src, saved, registry_file=edited)["items"]


def test_check_detects_edited_doc_and_ignores_crlf(tmp_path):
    root, src = _repo(tmp_path)
    service.build(root, tmp_path / "out", src)
    saved = service.load(tmp_path / "out").manifest
    doc = root / "docs/audio.md"
    doc.write_bytes(DOC.replace("\n", "\r\n").encode("utf-8"))
    assert drift.check(root, src, saved)["drift"] is False  # line endings are not drift
    doc.write_text(DOC.replace("5 dB", "9 dB"), encoding="utf-8")
    assert "source file changed since the build: docs/audio.md" in drift.check(root, src, saved)["items"]


def test_check_reports_missing_source_and_new_guide(tmp_path):
    root, src = _repo(tmp_path)
    service.build(root, tmp_path / "out", src)
    saved = service.load(tmp_path / "out").manifest
    (root / "guides/g2.md").write_text(GUIDE.replace("g-music", "g2"), encoding="utf-8")
    assert "new source not in the Atlas: guides/g2.md" in drift.check(root, src, saved)["items"]
    (root / "docs/audio.md").unlink()
    items = drift.check(root, src, saved)["items"]
    assert any("cannot read the sources" in i for i in items)


def test_head_moved_alone_is_not_drift(tmp_path):
    root, src = _repo(tmp_path)
    service.build(root, tmp_path / "out", src)
    saved = dict(service.load(tmp_path / "out").manifest, git_head="a" * 40)
    now = drift.current_manifest(root, src)
    now["git_head"] = "b" * 40
    rep = drift.compare(saved, now)
    assert rep["head_moved"] is True and rep["drift"] is False


def test_build_is_atomic_and_leaves_no_temp_files(tmp_path):
    root, src = _repo(tmp_path)
    out = tmp_path / "out"
    service.build(root, out, src)
    service.build(root, out, src)
    assert sorted(p.name for p in out.iterdir()) == ["atlas.json"]


def test_real_build_has_every_kind_and_role(tmp_path):
    summary = service.build(REAL_ROOT, tmp_path / "out")
    assert set(summary["by_kind"]) == {"workflow", "tool", "route", "doc", "guide"}
    from engine.studio_team.defaults import ROLE_IDS

    for role in ROLE_IDS:
        assert summary["by_owner_role"].get(role, 0) > 0, role
    assert service.status(tmp_path / "out")["drift"]["drift"] is False


@pytest.mark.parametrize(
    "question,role,guide",
    [
        ("which image model for a stickman scene", "image_artist", "guide-image-model"),
        ("how do I animate a still picture", "animator", "guide-video-route"),
        ("how do I remove a watermark", "editor", "guide-watermark-removal"),
        ("how do I add background music with ducking", "voice_audio", "guide-music-ducking"),
        ("which tool uploads to YouTube", "compliance_publisher", "guide-youtube-upload"),
        ("should I inpaint or redraw a picture with extra hands", "quality_reviewer", "guide-inpaint-vs-redraw"),
    ],
)
def test_real_questions_lead_with_their_guide(tmp_path_factory, question, role, guide):
    out = tmp_path_factory.getbasetemp() / "atlas_real"
    if not (out / "atlas.json").is_file():
        service.build(REAL_ROOT, out)
    for r in (role, None):
        answer = service.ask(question, r, out_dir=out)
        assert answer["results"][0]["id"] == guide, (question, r, [x["id"] for x in answer["results"]])
        assert answer["chars"] < 4000


def test_check_detects_change_in_a_file_cited_only_by_a_guide(tmp_path):
    root, src = _repo(tmp_path)
    (root / "extra.md").write_text("only the guide cites this: the default is private\n", encoding="utf-8")
    (root / "guides/g.md").write_text(GUIDE + "- Default is private. [src: extra.md | the default is private]\n", encoding="utf-8")
    service.build(root, tmp_path / "out", src)
    saved = service.load(tmp_path / "out").manifest
    assert drift.check(root, src, saved)["drift"] is False
    (root / "extra.md").write_text("only the guide cites this: the default is public\n", encoding="utf-8")
    assert "source file changed since the build: extra.md" in drift.check(root, src, saved)["items"]


def test_damaged_manifest_is_rejected_not_a_keyerror(tmp_path):
    from engine.studio_team.atlas.models import AtlasBuildError

    root, src = _repo(tmp_path)
    out = tmp_path / "out"
    service.build(root, out, src)
    data = json.loads((out / "atlas.json").read_text(encoding="utf-8"))
    del data["manifest"]["registry"]
    (out / "atlas.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(AtlasBuildError, match="damaged"):
        service.load(out)


def test_guide_snippet_keeps_licence_and_not_measured_caveats(tmp_path_factory):
    out = tmp_path_factory.getbasetemp() / "atlas_real"
    if not (out / "atlas.json").is_file():
        service.build(REAL_ROOT, out)
    for q, role in [("which image model for a stickman scene", "image_artist"), ("which tool uploads to YouTube", "compliance_publisher")]:
        top = service.ask(q, role, out_dir=out)["results"][0]
        assert "NOT checked" in top["snippet"] or "not checked" in top["snippet"].lower(), q
        assert top["snippet"].startswith("Decision:")


def test_exact_workflow_id_query_still_finds_the_workflow(tmp_path_factory):
    out = tmp_path_factory.getbasetemp() / "atlas_real"
    if not (out / "atlas.json").is_file():
        service.build(REAL_ROOT, out)
    ids = [r["id"] for r in service.ask("hidream_i1_fast vram", "image_artist", out_dir=out)["results"]]
    assert "workflow:hidream_i1_fast" in ids
