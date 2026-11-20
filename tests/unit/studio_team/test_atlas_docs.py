"""Atlas doc chunker and guide loader."""
from __future__ import annotations

from pathlib import Path

import pytest

from engine.studio_team.atlas import generate as gen
from engine.studio_team.atlas.models import AtlasBuildError
from engine.studio_team.atlas.sources import Sources
from engine.studio_team.defaults import ROLE_IDS

ROOT = Path(__file__).resolve().parents[3]


def test_chunks_keep_verbatim_numbers_and_line():
    text = "# Title\n\nintro line that is long enough to keep as a chunk of its own, yes it is quite long indeed.\n\n## Measured\n\nHiDream 49 s (one run 126 s) and Z-Image 88-90 s were measured on the RTX 5060 Ti, as written.\n"
    chunks = gen.chunk_markdown(text)
    by_path = {p: (n, b) for n, p, b in chunks}
    n, body = by_path["Title > Measured"]
    assert "HiDream 49 s (one run 126 s) and Z-Image 88-90 s" in body
    assert n == 5  # the heading's own line number, 1-based


def test_headings_inside_code_fences_do_not_split():
    text = "# A\n\n```\n## not a heading, just a shell comment\n```\n" + "filler words " * 12 + "\n"
    assert [p for _, p, _ in gen.chunk_markdown(text)] == ["A"]


def test_long_section_is_split_into_small_parts():
    text = "## Big\n\n" + "\n".join(f"line {i} with some padding text to take space in the chunk" for i in range(200)) + "\n"
    parts = gen.chunk_markdown(text)
    assert len(parts) > 3 and all(len(b) < 2200 for _, _, b in parts)


def _guide(tmp_path, body, front="id: g1\ntitle: T\nroles: editor\nverified: 2026-01-01\n"):
    (tmp_path / "src.md").write_text("The measured result is 12 dB of ducking.\n", encoding="utf-8")
    (tmp_path / "g.md").write_text(f"---\n{front}---\n{body}\n", encoding="utf-8")
    return gen.parse_guide(tmp_path, "g.md")


def test_guide_with_missing_needle_fails_build(tmp_path):
    with pytest.raises(AtlasBuildError, match="needle not found"):
        _guide(tmp_path, "- ducking was 40 dB. [src: src.md | 40 dB of ducking]")


def test_guide_bullet_without_source_fails_unless_marked_not_measured(tmp_path):
    with pytest.raises(AtlasBuildError, match="no \\[src"):
        _guide(tmp_path, "- ducking is great")
    e = _guide(tmp_path, "- Not measured: ducking on pauses\n- ok [src: src.md | 12 dB of ducking]")
    assert e.refs == ["src.md"] and "[src: src.md]" in e.text and "12 dB" not in e.text.split("[src")[0].split("ok")[0]


def test_guide_unknown_role_fails(tmp_path):
    with pytest.raises(AtlasBuildError, match="unknown roles"):
        _guide(tmp_path, "Decision: x", front="id: g1\ntitle: T\nroles: wizard\nverified: 2026-01-01\n")


def test_missing_doc_source_is_an_error(tmp_path):
    with pytest.raises(AtlasBuildError, match="missing"):
        gen.doc_entries(tmp_path, Sources(docs={"docs/nope.md": (("editor",), "x")}))


def test_real_guides_all_needles_resolve():
    guides = gen.guide_entries(ROOT, Sources())
    assert {g.id for g in guides} >= {
        "guide-image-model", "guide-video-route", "guide-inpaint-vs-redraw",
        "guide-music-ducking", "guide-watermark-removal", "guide-youtube-upload",
    }
    for g in guides:
        assert g.roles[0] in ROLE_IDS and g.refs and g.verified


def test_guide_mcp_calls_name_real_tools():
    names = {r["name"] for r in gen.tool_rows()}
    for g in gen.guide_entries(ROOT, Sources()):
        for call in g.calls:
            if call.startswith("MCP "):
                assert call[4:] in names, (g.id, call)


def test_image_guide_never_calls_licences_cleared():
    g = {x.id: x for x in gen.guide_entries(ROOT, Sources())}["guide-image-model"]
    assert "NOT checked" in g.text and "cleared" in g.text.lower() and "do not call either cleared" in g.text


def test_real_doc_chunks_are_generated_for_every_source():
    entries = gen.doc_entries(ROOT, Sources())
    sources = {e.source.split(":")[0] for e in entries}
    assert "docs/H3_LONG_VIDEO.md" in sources and "docs/AUDIO_STUDIO.md" in sources
    assert any(s.endswith("references/prompting.md") for s in sources)
    assert all(e.roles and e.roles[0] in ROLE_IDS for e in entries)


def test_guide_cannot_smuggle_unsourced_claims(tmp_path):
    with pytest.raises(AtlasBuildError, match="does not start with 'Not measured'"):
        _guide(tmp_path, "- Z-Image is great. Not measured: x")
    with pytest.raises(AtlasBuildError, match="continuation"):
        _guide(tmp_path, "- ok [src: src.md | 12 dB of ducking]\n  and Z-Image is great")
    with pytest.raises(AtlasBuildError, match="cleared"):
        _guide(tmp_path, "Decision: Z-Image is cleared for monetised use.")
    with pytest.raises(AtlasBuildError, match="too short"):
        _guide(tmp_path, "- x [src: src.md | dB]")
    _guide(tmp_path, "Decision: Z-Image is NOT cleared.\n- Not measured: y")


def test_no_entry_calls_a_licence_cleared():
    import re

    for e in gen.workflow_entries(ROOT, Sources()) + gen.guide_entries(ROOT, Sources()):
        for line in e.text.splitlines():
            if re.search(r"\bcleared\b", line, re.IGNORECASE):
                assert re.search(r"\bnot\b", line, re.IGNORECASE), (e.id, line)
    for wid in ("workflow:zimage_turbo", "workflow:hidream_i1_fast"):
        assert "NOT checked" in {x.id: x for x in gen.workflow_entries(ROOT, Sources())}[wid].text
    assert "NOT checked" in {g.id: g for g in gen.guide_entries(ROOT, Sources())}["guide-youtube-upload"].text
