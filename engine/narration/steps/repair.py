"""Step 5 REPAIR: rewrite blocked lines (writer), re-judge only what changed, then fall back to plain facts."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from engine.narration.artifacts import (
    NARRATOR_ID, BeatSheet, CritiqueReport, LineCritique, LineCheck, PanelFacts, ScriptIR, SeriesBible,
)
from engine.narration.cache import ArtifactCache
from engine.narration.lexicon import DEFAULT_BANNED, is_ornament_line
from engine.narration.runtime.client import ModelClient
from engine.narration.runtime.prompts import load_prompt
from engine.narration.runtime.scheduler import ModelScheduler
from engine.narration.steps._cached import cached_call
from engine.narration.steps.critique.judges import JUDGES, critique
from engine.narration.steps.critique.rules import MAX_WORDS
from engine.narration.steps.factview import (
    FACT_REF, beat_context, char_names, cues_of, display_name, normalize_facts, panel_line,
)

REPAIR_PROMPT_VERSION = "v3"  # v3: $pov from the bible, keep figures when fixing checks
REPAIR_STEP = "repair_line"
MAX_ROUNDS = 2
FALLBACK_LIMIT = 0.10
# The share of lines a style judge may reject before the chapter stops for the owner. The audited
# 2026-11-24 chapter shipped with 34 of 41 lines rejected as description, which is the defect this
# guards against; set PANELFLOW_NARRATION_STYLE_ALARM=0 to turn the alarm off.
STYLE_ALARM = float(os.environ.get("PANELFLOW_NARRATION_STYLE_ALARM", "0.5") or 0)
STYLE_ALARM_MIN_LINES = 5
STYLE_REPAIR_MAX = int(os.environ.get("PANELFLOW_NARRATION_STYLE_REPAIR_LINES", "12") or 0)
_UNKNOWN = re.compile(r"unknown_\d+")


class RepairDraft(BaseModel):
    text: str
    facts_used: list[str] = Field(default_factory=list)


@dataclass
class RepairResult:
    script: ScriptIR
    report: CritiqueReport
    gate: Literal["pass", "review"]
    reasons: list[str]
    revisions: list[ScriptIR]  # the input script first, then every revision written


_DANGLING = {"with", "and", "in", "of", "on", "at", "a", "an", "the", "or", "to", "for", "by", "from", "into",
             "toward", "towards", "as", "his", "her", "their", "its", "while", "that", "who"}


def style_alarm(report: CritiqueReport, threshold: float | None = None,
                min_lines: int = STYLE_ALARM_MIN_LINES) -> str:
    """A chapter-level alarm when most lines read as a description of the picture.

    Per-line style verdicts are too noisy to block on, but a *share* of them is not: they are a
    chapter-level signal, and this is the one that separates a recap from a caption track.
    """
    limit = STYLE_ALARM if threshold is None else threshold
    total = len(report.lines)
    if limit <= 0 or total < min_lines:
        return ""
    described = sum(1 for lc in report.lines
                    if any(c.rule == "voice" and not c.passed for c in lc.checks))
    return (f"{described} of {total} lines read as a description of the picture, not storytelling"
            if described / total >= limit else "")


def _clauses_without_picture_language(text: str) -> str:
    """The part of a caption that can be said as story: clauses that do not talk about the picture.

    A fallback line is a transcription of the panel facts, and those facts are sometimes written
    as captions ("turns to the viewer and states ..."). Dropping the clauses that name the viewer or
    the medium is the only honest repair; if nothing usable is left, the line goes to review.
    """
    banned = (*DEFAULT_BANNED,)
    kept = [c for c in re.split(r"(?<=[.;])\s+|,\s+", text)
            if c.strip() and not any(re.search(rf"\b{re.escape(p)}\b", c, re.I) for p in banned)]
    return ", ".join(c.strip().rstrip(",;") for c in kept)


def fallback_text(f: PanelFacts, names: dict[str, str]) -> str:
    ids = sorted({*f.characters_visible, *_UNKNOWN.findall(f.action)}, key=len, reverse=True)
    scrubbed = _clauses_without_picture_language(f.action)
    text = scrubbed
    if ids:
        text = re.sub(r"\b(?:" + "|".join(map(re.escape, ids)) + r")\b", lambda m: display_name(m.group(), names), text)
    words = " ".join(text.split()[:MAX_WORDS]).rstrip(".!?,;: ").split()
    while words and words[-1].lower().strip(",;:") in _DANGLING:  # never end on "...looks smugly at."
        words.pop()
    text = " ".join(words).rstrip(".!?,;: ")
    if not text:
        raise ValueError("panel has no action to fall back to")
    if scrubbed.strip() != f.action.strip() and len(words) < 4:
        # the caption was cut down to a fragment: a person has to write this line, not the code
        raise ValueError("panel has no action left to fall back to (only picture language)")
    return text[0].upper() + text[1:] + "."


def style_repair_ids(report: CritiqueReport, limit: int = STYLE_REPAIR_MAX) -> list[str]:
    """The lines a style pass should rewrite: those the style judge rejected, in chapter order."""
    out = [lc.line_id for lc in report.lines
           if any(c.rule == "voice" and not c.passed for c in lc.checks)]
    return out[:limit]


def with_successors(script: ScriptIR, ids: list[str]) -> list[str]:
    """Changed lines plus the line after each: its clear and flow judges read the line before it."""
    want = set(ids)
    return [ln.line_id for i, ln in enumerate(script.lines)
            if ln.line_id in want or (i and script.lines[i - 1].line_id in want)]


def drop_lines(script: ScriptIR, ids: list[str]) -> ScriptIR:
    """Remove lines that say nothing about the story; their panels are held silently."""
    keep = [ln for ln in script.lines if ln.line_id not in set(ids)]
    if len(keep) == len(script.lines):
        return script
    return ScriptIR(project_id=script.project_id, revision=script.revision + 1, parent_revision=script.revision,
                    changed_line_ids=list(ids), lines=keep)


def revise(script: ScriptIR, new: dict[str, dict]) -> ScriptIR:
    lines = [ln.model_copy(update=new[ln.line_id]) if ln.line_id in new else ln for ln in script.lines]
    return ScriptIR(project_id=script.project_id, revision=script.revision + 1, parent_revision=script.revision,
                    changed_line_ids=list(new), lines=lines)


async def repair_loop(
    script: ScriptIR, report: CritiqueReport, facts: dict[str, PanelFacts], story_ids: list[str], sheet: BeatSheet,
    bible: SeriesBible, client: ModelClient, scheduler: ModelScheduler, cache: ArtifactCache,
) -> RepairResult:
    names = char_names(bible, sheet, cues_of(facts.values()))
    voice = bible.narrator_voice
    prompt = load_prompt(REPAIR_STEP, REPAIR_PROMPT_VERSION)
    common = dict(banned=", ".join((*DEFAULT_BANNED, *voice.banned_phrases)) or "(none)",
                  style="; ".join(voice.style_notes) or "plain, vivid recap voice",
                  pov=voice.pov_phrase)
    revisions, cur, rep = [script], script, report

    async def one(text: str) -> RepairDraft:
        return await cached_call(client, cache, "writer", REPAIR_STEP, prompt.sha256, text, RepairDraft)

    def _render(lid: str, failures: str) -> str:
        i = next(k for k, ln in enumerate(cur.lines) if ln.line_id == lid)
        return prompt.render(
            failures=failures, line=cur.lines[i].text, panel=panel_line(1, facts[cur.lines[i].panel_id], names),
            story=beat_context(sheet, cur.lines[i].panel_id),
            previous=cur.lines[i - 1].text if i else "(none)",
            next=cur.lines[i + 1].text if i + 1 < len(cur.lines) else "(none)", **common)

    # The style alarm is also a repair instruction, and it runs FIRST: a rewrite can introduce a
    # grounding fault, and the blocking rounds below then catch and fix it. Running it after them
    # left those new faults sitting blocked, which is worse than not rewriting at all.
    if STYLE_REPAIR_MAX > 0 and style_alarm(rep):
        targets = style_repair_ids(rep)
        if targets:
            texts = [_render(lid, "- voice: this reads as a description of the picture. Say what happens, why it "
                                  "matters and what the character wants or feels. Never mention looks, framing "
                                  "or the viewer.") for lid in targets]
            drafts = await scheduler.map("writer", texts, one)
            new = {}
            for lid, d in zip(targets, drafts):
                i = next(k for k, ln in enumerate(cur.lines) if ln.line_id == lid)
                used = [x for x in normalize_facts(d.facts_used) if FACT_REF.match(x)] or cur.lines[i].facts_used
                new[lid] = dict(text=" ".join(d.text.split()), facts_used=used, status="repaired")
            cur = revise(cur, new)
            revisions.append(cur)
            rep = await critique(cur, facts, story_ids, sheet, bible, client, scheduler, cache,
                                 line_ids=with_successors(cur, list(new)), previous=rep)

    for _ in range(MAX_ROUNDS):
        blocked = {lc.line_id: lc for lc in rep.lines if lc.blocked}
        if not blocked:
            break
        at = {ln.line_id: i for i, ln in enumerate(cur.lines)}
        texts = []
        for lid, lc in blocked.items():
            i = at[lid]
            failures = "\n".join(f"- {c.rule}: {c.reason}" for c in lc.checks if not c.passed and c.severity == "block")
            texts.append(prompt.render(
                failures=failures, line=cur.lines[i].text, panel=panel_line(1, facts[cur.lines[i].panel_id], names),
                story=beat_context(sheet, cur.lines[i].panel_id),
                previous=cur.lines[i - 1].text if i else "(none)",
                next=cur.lines[i + 1].text if i + 1 < len(cur.lines) else "(none)", **common))
        drafts = await scheduler.map("writer", texts, one)
        new = {}
        for lid, d in zip(blocked, drafts):
            used = [x for x in normalize_facts(d.facts_used) if FACT_REF.match(x)] or cur.lines[at[lid]].facts_used
            new[lid] = dict(text=" ".join(d.text.split()), facts_used=used, status="repaired")
        cur = revise(cur, new)
        revisions.append(cur)
        rep = await critique(cur, facts, story_ids, sheet, bible, client, scheduler, cache,
                             line_ids=with_successors(cur, list(new)), previous=rep)

    fallen = [lc.line_id for lc in rep.lines if lc.blocked]
    if fallen:
        by_panel = {ln.line_id: ln.panel_id for ln in cur.lines}
        new, stuck = {}, set()  # stuck: no action to fall back to; the line keeps its failing text and goes to review
        for lid in fallen:
            try:
                new[lid] = dict(text=fallback_text(facts[by_panel[lid]], names), facts_used=["action", "characters"],
                                status="fallback", speaker_id=NARRATOR_ID)
            except ValueError:
                # no readable story left in the panel facts (often a caption): a person decides
                new[lid] = dict(status="needs_review", speaker_id=NARRATOR_ID)
                stuck.add(lid)
        cur = revise(cur, new)
        revisions.append(cur)
        rep = await critique(cur, facts, story_ids, sheet, bible, client, scheduler, cache, line_ids=[], previous=rep)
        # fact-only text is not judged and may be short, but every other rule still applies to it
        rep = rep.model_copy(update={"lines": [
            LineCritique(line_id=lc.line_id, checks=[c for c in lc.checks if c.rule not in (*JUDGES, "word_budget")])
            if lc.line_id in fallen and lc.line_id not in stuck else lc for lc in rep.lines]})
        broken = sum(lc.blocked or lc.line_id in stuck for lc in rep.lines if lc.line_id in fallen)
    else:
        broken = 0

    # A decoration or sound-effect line is cut here, after repair had its chance to find a story in
    # it. The timeline holds those panels silently, so the image still reads as a beat.
    cut = [ln.line_id for ln in cur.lines if is_ornament_line(ln.text)]
    if cut:
        cur = drop_lines(cur, cut)
        revisions.append(cur)
        rep = rep.model_copy(update={"lines": [lc for lc in rep.lines if lc.line_id not in set(cut)]})
    final = cur.model_copy(update={"lines": [
        ln if ln.status != "draft" else ln.model_copy(update={"status": "passed"}) for ln in cur.lines]})
    revisions[-1] = final
    reasons = [f"{len(fallen)} of {len(final.lines)} lines fell back to facts"] if len(fallen) / len(final.lines) > FALLBACK_LIMIT else []
    if broken:
        reasons.append(f"{broken} lines still break rules and need a person")
    alarm = style_alarm(rep)
    if alarm:
        reasons.append(alarm)
    review = bool(reasons)
    rep = rep.model_copy(update={"gate": "review" if review else "pass", "gate_reasons": reasons})
    return RepairResult(final, rep, "review" if review else "pass", reasons, revisions)
