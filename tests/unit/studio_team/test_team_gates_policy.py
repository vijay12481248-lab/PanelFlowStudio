from __future__ import annotations

import json

import pytest

from engine.studio_team.gates.policy import CHECKLIST, MAX_SNIPPET_WORDS, fetch_policy, run_policy_gate

NOW = 1_800_000_000.0  # a fixed clock


def page_for(item_id: str) -> str:
    return {
        "inauthentic_content": "Intro words. Inauthentic content includes content that is repetitive or mass-produced and more words after it.",
        "synthetic_disclosure": "Creators must disclose AI-generated or altered content that seems realistic when they upload.",
        "music_rights": "You can use a Creative Commons license track if you follow its terms and give credit to the creator.",
        "made_for_kids": "Regardless of location, you are legally required to comply with the Children's Online Privacy Protection Act and other laws.",
    }[item_id]


def good_fetcher(url: str) -> str:
    for item in CHECKLIST:
        if item.url == url:
            return page_for(item.id)
    raise AssertionError(url)


DECL = {"original_content_added": True, "realistic_synthetic_media": False, "synthetic_disclosure_set": None,
        "audio_sources_recorded": True, "made_for_kids_declared": False}


def test_checklist_is_small_and_has_urls():
    assert 3 <= len(CHECKLIST) <= 6 and all(i.url.startswith("https://support.google.com/youtube/") for i in CHECKLIST)


def test_fetch_cites_url_date_and_short_snippet(tmp_path):
    got = fetch_policy(CHECKLIST, fetcher=good_fetcher, cache_path=tmp_path / "c.json", now=NOW)
    for item in CHECKLIST:
        e = got[item.id]
        assert e["status"] == "cited" and e["url"] == item.url and e["fetched_at"].startswith("2027-")
        assert 1 <= len(e["snippet"].split()) <= MAX_SNIPPET_WORDS < 15
        assert e["snippet"] in " ".join(page_for(item.id).split())  # verbatim from the page


def test_fetch_failure_is_not_verified(tmp_path):
    def boom(url):
        raise OSError("offline")

    got = fetch_policy(CHECKLIST, fetcher=boom, cache_path=tmp_path / "c.json", now=NOW)
    assert all(e["status"] == "not_verified" for e in got.values())
    r = run_policy_gate(DECL, fetcher=boom, cache_path=tmp_path / "c.json", now=NOW)
    assert r.status == "not_verified" and len(r.not_verified) == len(CHECKLIST)


def test_needle_missing_is_not_verified(tmp_path):
    got = fetch_policy(CHECKLIST, fetcher=lambda u: "This page was rewritten and talks about something else.", cache_path=tmp_path / "c.json", now=NOW)
    assert all(e["status"] == "not_verified" and "no longer found" in e["reason"] for e in got.values())


def test_cache_hit_inside_ttl_and_refetch_after(tmp_path):
    calls = []

    def counting(url):
        calls.append(url)
        return good_fetcher(url)

    cache = tmp_path / "c.json"
    fetch_policy(CHECKLIST, fetcher=counting, cache_path=cache, now=NOW)
    n = len(calls)
    again = fetch_policy(CHECKLIST, fetcher=counting, cache_path=cache, now=NOW + 3600)
    assert len(calls) == n and all(e["from_cache"] for e in again.values())
    fetch_policy(CHECKLIST, fetcher=counting, cache_path=cache, now=NOW + 3 * 86400)
    assert len(calls) == 2 * n
    assert len(json.dumps(json.loads(cache.read_text()))) < 5000  # small: snippets only, never whole pages


def test_corrupt_cache_is_ignored(tmp_path):
    cache = tmp_path / "c.json"
    cache.write_text("{not json", encoding="utf-8")
    got = fetch_policy(CHECKLIST, fetcher=good_fetcher, cache_path=cache, now=NOW)
    assert all(e["status"] == "cited" for e in got.values())


def test_all_declarations_present_passes(tmp_path):
    r = run_policy_gate(DECL, fetcher=good_fetcher, cache_path=tmp_path / "c.json", now=NOW)
    assert r.status == "pass", r.to_dict()
    assert r.evidence["items"]["made_for_kids"]["declared"] is False  # the owner's value is recorded, never defaulted


def test_missing_declaration_is_not_verified(tmp_path):
    d = dict(DECL, made_for_kids_declared=None)
    r = run_policy_gate(d, fetcher=good_fetcher, cache_path=tmp_path / "c.json", now=NOW)
    assert r.status == "not_verified" and any("made for kids" in x.lower() for x in r.not_verified)


def test_realistic_synthetic_without_disclosure_fails(tmp_path):
    d = dict(DECL, realistic_synthetic_media=True, synthetic_disclosure_set=False)
    r = run_policy_gate(d, fetcher=good_fetcher, cache_path=tmp_path / "c.json", now=NOW)
    assert r.status == "fail" and any(x.role == "compliance_publisher" for x in r.redo)
    ok = run_policy_gate(dict(DECL, realistic_synthetic_media=True, synthetic_disclosure_set=True), fetcher=good_fetcher,
                         cache_path=tmp_path / "c2.json", now=NOW)
    assert ok.status == "pass"


def test_unrecorded_audio_sources_fail_even_if_fetch_failed(tmp_path):
    def boom(url):
        raise OSError("offline")

    r = run_policy_gate(dict(DECL, audio_sources_recorded=False), fetcher=boom, cache_path=tmp_path / "c.json", now=NOW)
    assert r.status == "fail"
