"""Atlas generators on the real registry, MCP tool list and routers."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from engine.studio_team.atlas import generate as gen
from engine.studio_team.atlas.models import AtlasBuildError
from engine.studio_team.atlas.sources import Sources
from engine.studio_team.defaults import ROLE_IDS

ROOT = Path(__file__).resolve().parents[3]


def test_workflow_entries_cover_every_registry_row():
    src = Sources()
    rows = json.loads((ROOT / src.registry).read_text(encoding="utf-8"))
    entries = gen.workflow_entries(ROOT, src)
    assert {e.id for e in entries} == {f"workflow:{r['id']}" for r in rows}
    for e in entries:
        assert e.source == src.registry
        assert e.roles and e.roles[0] in ROLE_IDS
        assert e.cost and "MB" in e.cost
        assert "Measured:" in e.text and "Licence:" in e.text


def test_retired_workflow_is_marked_retired():
    by_id = {e.id: e for e in gen.workflow_entries(ROOT, Sources())}
    for wid in ("flux2_klein_4b", "flux2_klein_4b_ref"):
        e = by_id[f"workflow:{wid}"]
        assert "retired" in e.tags and "Do not choose it" in e.text
    assert "workflow:hidream_i1_fast" not in by_id  # removed 2026-12-04: no registry row, so no entry
    zimage = by_id["workflow:zimage_turbo"]
    assert "NOT checked" in zimage.text and "9-14 s" in zimage.text
    assert "cleared" not in zimage.text.lower()
    assert "draws no stray lettering" in zimage.text


def test_unnoted_workflow_says_not_measured():
    e = {x.id: x for x in gen.workflow_entries(ROOT, Sources())}["workflow:wan21_14b_i2v"]
    assert "not measured" in e.text.lower()
    assert "unchecked" in e.text.lower()


def test_tool_entries_cover_every_mcp_tool_with_api_path():
    rows = gen.tool_rows()
    entries = gen.tool_entries(ROOT)
    assert len(entries) == len(rows) > 100
    health = next(e for e in entries if e.id == "tool:panelflow_system_health")
    assert "API GET /api/system/health" in health.calls
    assert health.source.startswith("engine/mcp/tools/system_tools.py:")
    assert all(e.roles[0] in ROLE_IDS for e in entries)
    yt = next(e for e in entries if e.id == "tool:panelflow_upload_youtube")
    assert yt.owner == "compliance_publisher"


def test_route_entries_have_source_line():
    entries = gen.route_entries(ROOT, Sources())
    ids = {e.id for e in entries}
    assert "route:POST /api/video/watermark/remove" in ids
    remove = next(e for e in entries if e.id == "route:POST /api/video/watermark/remove")
    path, line = remove.source.rsplit(":", 1)
    assert path == "engine/api/routers/video_watermark.py" and int(line) > 0
    assert remove.owner == "editor"
    assert not any("/api/team" in e.id for e in entries)  # the settings router (keys) is never indexed


def test_workflow_note_needles_exist():
    src = Sources()
    for wid, notes in src.workflow_notes.items():
        for label, text, path, needle in notes:
            assert gen.needle_in(ROOT, path, needle), (wid, path, needle)


def test_stale_note_fails_the_build(tmp_path):
    (tmp_path / "reg.json").write_text(json.dumps([{"id": "w1", "purpose": "text_to_image", "gpu_vram_mb": 1}]), encoding="utf-8")
    (tmp_path / "a.md").write_text("the sentence is here", encoding="utf-8")
    src = Sources(registry="reg.json", workflow_notes={"w1": [("when", "x", "a.md", "a sentence that was edited away")]})
    with pytest.raises(AtlasBuildError, match="cannot be traced"):
        gen.workflow_entries(tmp_path, src)


def test_paths_cannot_escape_the_repository(tmp_path):
    with pytest.raises(AtlasBuildError, match="escapes"):
        gen.read_text(tmp_path, "../outside.txt")


def test_removed_workflows_have_no_entry():
    ids = {x.id for x in gen.workflow_entries(ROOT, Sources())}
    assert not [i for i in ids if "minimax" in i or "qwen_image" in i or "_h3" in i or "anime_sdxl" in i]
