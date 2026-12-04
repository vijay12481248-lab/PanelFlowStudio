"""ScenePlan: the staging of one picture written down - who stands where, what each body is doing, what touches what, camera, light, depth.

A vague brief becomes a ScenePlan (scene_planner.py); the plan becomes a prompt and a checklist (scene_prompt.py); the picture is checked against it (scene_check.py).
Playbooks (playbooks/<scene_type>.json) hold what differs per scene type: allowed action states, the questions worth asking, defaults, staging rules.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

MAX_ACTORS = 2  # the prompt compiler draws at most two characters; more would be demanded by the check but never drawn
PLAYBOOK_DIR = Path(__file__).with_name("playbooks")
Side = Literal["left", "center", "right"]
Depth = Literal["foreground", "midground", "background"]
# Which way an actor's BODY is turned. "other_actor" is the one that stages a confrontation: the body is across the frame at the
# other person, in profile to the camera. Without this the image model squares everyone to the lens (measured on the fight reels:
# every two-figure still came back facing the viewer, so the fight read as two men posing, not fighting).
FACINGS = ("other_actor", "camera", "away_from_camera", "screen_left", "screen_right")
EYELINES = ("other_actor", "camera", "down", "up", "away")
Facing = Literal["other_actor", "camera", "away_from_camera", "screen_left", "screen_right"]
EyeLine = Literal["other_actor", "camera", "down", "up", "away"]


class ActorPlan(BaseModel):
    id: str  # one short lowercase word; matches a Character.id when the actor is a known character
    description: str  # comma-separated visual tags (hair, clothes, build): becomes the character's `look`
    species: str = "human"  # "human" or what it is ("dragon"): a human tag is never put on a creature
    gender: Literal["male", "female", "neutral"] = "neutral"
    age_group: Literal["child", "teen", "adult", "elder"] = "adult"
    side: Side
    depth: Depth = "midground"
    action_state: str  # one of the playbook's action_states
    expression: str = ""
    facing: Facing = "other_actor"  # where the body points: at the other actor (across the frame), at the camera, away, or sideways
    eyeline: EyeLine = "other_actor"  # where the eyes go: the other actor, the camera, down, up, away
    # A blow that lands from someone OUT of the picture. Without it a "hit" still is drawn as the subject throwing his own punch at the
    # viewer (measured: the replay insert of the fight reels came back as the champion punching the lens, not his head snapping).
    impact_from: Side | None = None


class ContactPlan(BaseModel):
    source: str
    target: str
    body_part: str = ""
    direction: str = ""  # screen-relative: left | right | up | down | up-left | down-right ...


class CameraPlan(BaseModel):
    angle: Literal["eye_level", "low", "high", "dutch"]
    distance: Literal["close", "medium", "wide"]
    note: str = ""


class LightPlan(BaseModel):
    direction: Literal["front", "back", "left", "right", "top", "below"]
    quality: str = ""
    color: str = ""


class ScenePlan(BaseModel):
    scene_type: str
    brief: str
    actors: list[ActorPlan] = Field(default_factory=list)
    contacts: list[ContactPlan] = Field(default_factory=list)
    camera: CameraPlan
    light: LightPlan
    depth: dict[str, str] = Field(default_factory=dict)  # foreground | midground | background -> what is there
    mood: str = ""
    setting: str = ""
    assumed: list[str] = Field(default_factory=list)  # dotted field paths the planner defaulted, e.g. "camera.angle"


class Playbook(BaseModel):
    scene_type: str
    keywords: list[str]
    action_states: list[str]
    high_impact: list[str]  # dotted field paths worth asking about ("actors.*.action_state" = every actor)
    defaults: dict
    questions: dict[str, str]  # one per high_impact path
    staging_rules: list[str]
    state_groups: list[list[str]] = Field(default_factory=list)  # states a 9B vision model cannot tell apart; the check treats a group as one state


def scene_types() -> list[str]:
    return sorted(p.stem for p in PLAYBOOK_DIR.glob("*.json"))


def load_playbook(scene_type: str) -> Playbook:
    path = PLAYBOOK_DIR / f"{scene_type}.json"
    if scene_type not in scene_types():
        raise ValueError(f"unknown scene type {scene_type!r}; known: {scene_types()}")
    return Playbook(**json.loads(path.read_text(encoding="utf-8")))


def _points_toward(direction: str, source_side: str, target_side: str) -> bool | None:
    """Does a screen-relative direction go from source toward target? None when it cannot be decided (centre, vertical-only, empty)."""
    words = [w for w in direction.lower().replace("-", " ").split() if w in ("left", "right")]
    if not words or "center" in (source_side, target_side) or source_side == target_side:
        return None
    return words[-1] == target_side  # "left to right" heads right: the last horizontal word is where it goes


def validate_plan(plan: ScenePlan, playbook: Playbook) -> list[str]:
    """Plain-language problems; an empty list means the plan is valid. A plan with one actor or none is never penalised for missing opponents."""
    problems: list[str] = []
    ids = [a.id for a in plan.actors]
    problems += [f"duplicate actor id {i!r}: every person needs a different id" for i in dict.fromkeys(ids) if ids.count(i) > 1]
    actors = {a.id: a for a in plan.actors}
    if len(plan.actors) > MAX_ACTORS:
        problems.append(f"{len(plan.actors)} actors: at most two can be drawn for now")
    if plan.scene_type == "fight":
        for side in ("left", "center", "right"):
            same = [a.id for a in plan.actors if a.side == side]
            if len(same) > 1:
                problems.append(f"{' and '.join(same)} are both on the {side}; fighters must stand on opposite sides")
    for a in plan.actors:
        if a.action_state not in playbook.action_states:
            problems.append(f"{a.id}: action_state {a.action_state!r} is not one of {playbook.action_states}")
    if len(plan.actors) > 1:
        # the picture is drawn by a model that defaults to portraits: with two people in frame, "nobody told me to turn" means both face the viewer
        if all(a.facing == "camera" for a in plan.actors):
            problems.append("every figure faces the viewer; at least one body must be turned toward the other person")
        elif plan.scene_type == "fight" and not any(a.facing == "other_actor" for a in plan.actors):
            problems.append("no fighter is turned toward the other; a fight is staged with the bodies facing each other across the frame")
    for c in plan.contacts:
        if c.source not in actors or c.target not in actors:
            missing = [x for x in (c.source, c.target) if x not in actors]
            problems.append(f"contact {c.source} -> {c.target}: unknown actor(s) {missing}")
            continue
        if c.source == c.target:
            problems.append(f"contact: {c.source} cannot act on itself")
            continue
        if plan.scene_type != "fight":
            continue
        s, t = actors[c.source], actors[c.target]
        if _points_toward(c.direction, s.side, t.side) is False:
            problems.append(f"contact {s.id} -> {t.id}: direction {c.direction!r} points away from {t.id} (on the {t.side})")
        if s.facing.startswith("screen_") and _points_toward(s.facing[len("screen_"):], s.side, t.side) is False:
            problems.append(f"{s.id}: the body faces {s.facing[len('screen_'):]} but strikes {t.id}, who is on the {t.side}")
    for a in plan.actors:
        if a.impact_from is None:
            continue
        if any(c.target == a.id for c in plan.contacts):
            hit_by = next(c.source for c in plan.contacts if c.target == a.id)
            problems.append(f"{a.id}: takes a blow from {hit_by} in the picture, so impact_from (a blow from off-frame) contradicts it")
        if a.impact_from == "center":
            problems.append(f"{a.id}: impact_from must be left or right (a blow from the middle of the frame would come from the camera)")
    return problems
