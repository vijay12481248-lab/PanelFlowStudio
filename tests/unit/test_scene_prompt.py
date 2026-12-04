"""Task 4 of the scene-director plan: a ScenePlan becomes a Qwen prompt (through the existing compiler) and a checklist of what the picture must show."""
from engine.original.scene_plan import ActorPlan, CameraPlan, ContactPlan, LightPlan, ScenePlan
from engine.original.scene_prompt import compile_scene_prompt, plan_requirements, plan_to_shotspec

from scene_fixtures import HERO, VILLAIN, fight_plan


def test_actor_defaults_are_adult_neutral_human():
    a = ActorPlan(id="x", description="d", side="center", action_state="standing")
    assert (a.species, a.gender, a.age_group) == ("human", "neutral", "adult")


def test_prompt_names_each_actor_side_and_action():
    positive, negative, dims = compile_scene_prompt(fight_plan())
    assert "striking" in positive.lower() and "blocking" in positive.lower()
    assert positive.index("scarred cheek") < positive.index("black armour")  # left actor is described first
    assert "low camera angle" in positive
    assert len(dims) == 2 and all(isinstance(v, int) and v > 0 for v in dims)
    assert negative  # Qwen negative guidance is not empty


def test_names_never_reach_the_prompt():
    positive, _, _ = compile_scene_prompt(fight_plan())
    assert "hero" not in positive.lower() and "villain" not in positive.lower()


def test_emphasis_is_stated_first():
    positive, _, _ = compile_scene_prompt(fight_plan(), emphasis=["the sword touches the black armour"])
    assert positive.startswith("Most important: the sword touches the black armour.")


def test_lessons_are_stated_positively_because_qwen_ignores_the_negative_prompt():
    # measured: same seed, empty vs strong vs default negative prompt = pixel difference 0.0 on the Qwen Turbo workflow (BasicGuider, no CFG)
    positive, negative, _ = compile_scene_prompt(fight_plan(), lessons="Camera placed near the ground looking steeply upward.")
    assert "steeply upward" in positive and "steeply upward" not in negative


def test_no_actor_plan_compiles():
    plan = ScenePlan(scene_type="concept_art", brief="a floating city", actors=[], setting="a floating city above clouds",
                     camera=CameraPlan(angle="low", distance="wide"), light=LightPlan(direction="top"))
    positive, _, _ = compile_scene_prompt(plan)
    assert "no people" in positive.lower()


def test_creature_actor_gets_no_human_anatomy_sentence():
    plan = fight_plan(actors=[ActorPlan(id="dragon", description="red scales, huge wings", species="dragon", side="right", action_state="striking")],
                      contacts=[])
    positive, _, _ = compile_scene_prompt(plan)
    assert "dragon" in positive and "five distinct separated fingers" not in positive


def test_requirements_cover_count_sides_states_contacts_camera():
    reqs = plan_requirements(fight_plan())
    who_h = f"an adult man with {HERO}"
    who_v = f"an adult man with {VILLAIN}"
    got = [(c.text, c.critical, c.kind) for c in reqs]
    assert got[:9] == [
        ("exactly two figures are in the picture", True, "subject"),
        (f"{who_h} is on the left of the picture", True, "placement"),
        (f"{who_h} is striking", True, "pose"),
        (f"{who_v} is on the right of the picture", True, "placement"),
        (f"{who_v} is blocking", True, "pose"),
        (f"{who_h} reaches {who_v} with the sword, aimed down-right", True, "pose"),
        ("the two figures are turned toward each other across the frame, not squared to the viewer", True, "blocking"),
        ("the camera looks up at the scene from a low angle", True, "camera"),
        ("the framing is a medium shot", False, "framing"),
    ]
    rest = {(c.text, c.critical) for c in reqs[9:]}
    assert ("the main light comes from behind the subjects", False) in rest
    assert ("the foreground shows flying sparks", False) in rest


def test_mood_is_not_a_requirement():
    assert not any("tense" in c.text for c in plan_requirements(fight_plan()))


def test_no_actor_requirements_say_no_people():
    plan = ScenePlan(scene_type="concept_art", brief="a floating city", actors=[], camera=CameraPlan(angle="low", distance="wide"),
                     light=LightPlan(direction="top"))
    texts = [c.text for c in plan_requirements(plan)]
    assert texts[0] == "there are no people in the picture"


def test_shotspec_maps_camera_distance_and_sides():
    story, spec, loc = plan_to_shotspec(fight_plan())
    assert spec.shot == "medium" and spec.camera == "low"
    assert [(c.id, c.side) for c in spec.characters] == [("hero", "left"), ("villain", "right")]
    assert loc in {x.id for x in story.bible.locations}


def test_low_angle_gets_the_strong_camera_sentence_from_the_start():
    # measured: with this sentence at the end of the prompt Qwen reached a low angle in 3 of 8 fights on the first attempt; without it, 0 of 8
    positive, _, _ = compile_scene_prompt(fight_plan())
    assert "Remember: Camera placed near the ground looking steeply upward" in positive


def test_eye_level_gets_no_extra_camera_sentence():
    from engine.original.scene_prompt import CAMERA_FIX
    positive, _, _ = compile_scene_prompt(fight_plan(camera=CameraPlan(angle="eye_level", distance="medium")))
    assert CAMERA_FIX["eye_level"] not in positive


def test_two_figures_always_get_the_blocking_sentence():
    """The staging sentence is what stops a duel being drawn as two men facing the lens; it must not depend on a lesson."""
    from engine.original.scene_prompt import BLOCKING_RULE
    positive, _, _ = compile_scene_prompt(fight_plan())
    assert BLOCKING_RULE in positive


def test_a_single_figure_gets_no_blocking_sentence():
    from engine.original.scene_prompt import BLOCKING_RULE
    one = fight_plan().model_copy(update={"actors": fight_plan().actors[:1], "contacts": []})
    positive, _, _ = compile_scene_prompt(one)
    assert BLOCKING_RULE not in positive


def test_a_hit_reaction_says_which_edge_the_blow_comes_from():
    """Measured: the replay insert came back as the champion throwing his own punch at the lens."""
    from engine.original.scene_prompt import IMPACT_TEXT
    from engine.original.scene_plan import ActorPlan, CameraPlan, LightPlan, ScenePlan
    plan = ScenePlan(scene_type="fight", brief="a close-up of the villain taking a punch",
                     actors=[ActorPlan(id="villain", description="tall, black armour", side="center", action_state="struck", impact_from="left")],
                     camera=CameraPlan(angle="eye_level", distance="close"), light=LightPlan(direction="left"))
    positive, _, _ = compile_scene_prompt(plan)
    assert IMPACT_TEXT["left"] in positive
    claim = [c for c in plan_requirements(plan) if c.kind == "impact"]
    assert len(claim) == 1 and claim[0].critical and "left edge" in claim[0].text


def test_the_camera_sentence_is_not_repeated_when_a_lesson_already_says_it():
    from engine.original.scene_prompt import CAMERA_FIX
    positive, _, _ = compile_scene_prompt(fight_plan(), lessons=CAMERA_FIX["low"])
    assert positive.count("steeply upward") == 1
