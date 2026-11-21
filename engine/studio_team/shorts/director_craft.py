"""The Director's craft: what a film director actually decides, written down as data and rules.

A director does not "write a script": they find the story and its theme, choose the structure and the
beats, cast and block the actors, choose the shot size, angle, composition, light and colour, direct the
performance, plan the sound and the silences, set the cut rhythm and the loop, keep continuity, and then
review the cut against the plan. This module owns those decisions for the Shorts crew; the 9B model only
fills the concrete pictures and lines inside the plan.

Everything here is deterministic (same brief -> same plan). The model is a noisy writer, so the plan is
the thing that does not move: the prompt is built from it, the answer is checked against it, and the
plan is stored in the spec under ``director`` for the owner and the other roles to read.

Medium limits this plan respects (measured in this repo, see docs/DIRECTOR.md):
  * a Short is five scenes and 20-32 s; one idea per reel;
  * a picture cannot hold readable text, and a film term in a picture prompt makes the picture model
    draw a real camera, so shot language is translated into what is SEEN;
  * the H3 clip is a static shot with one action, so the plan directs the still and the single movement,
    never a camera move it cannot deliver.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

DEFAULT_SCENES = 5
WORDS_PER_SECOND = 2.8  # Qwen3-TTS measured pace (docs/ORIGINAL_STORY_STUDIO.md)
MAX_LINE_WORDS = 14  # the skill's 8-14 word line rule: longer lines freeze the last shot
MIN_LINE_WORDS = 6

# Film terms that must never reach a picture prompt: the image model draws a literal camera.
_FILM_TERMS = re.compile(r"\b(camera|close[- ]?up|wide shot|low[- ]angle|high[- ]angle|eye[- ]level|zoom|dolly|pan|tilt|tracking shot|shot size)\b", re.I)
_TEXT_TERMS = re.compile(r"\b(text|letters?|numbers?|words?|signs? (?:saying|reading)|speech bubbles?|subtitles?|captions?|labels?)\b", re.I)
_CTA = re.compile(r"\b(tag|comment|share|follow|save|which|who|tell (?:me|us)|ever|would you|have you|do you|are you|did you|can you)\b", re.I)
_MOVEMENT = re.compile(r"\b(walk|walks|run|runs|jump|jumps|reach|reaches|grab|grabs|open|opens|close|closes|drop|drops|pick|picks|pull|pulls|push|pushes|turn|turns|look|looks|stare|stares|shake|shakes|nod|nods|crawl|crawls|slide|slides|throw|throws|catch|catches|hug|hugs|sit|sits|stand|stands|fall|falls|rise|rises|lift|lifts|point|points|wave|waves|hide|hides|peek|peeks|eat|eats|drink|drinks|sleep|sleeps|wake|wakes|cry|cries|laugh|laughs|smile|smiles|sigh|sighs|tremble|trembles|hold|holds|exhale|exhales|inhale|inhales|pat|pats|gasp|gasps|blink|blinks|shrug|shrugs|lean|leans|step|steps|spin|spins|kick|kicks|punch|punches|slap|slaps|tap|taps|knock|knocks|wipe|wipes|scratch|scratches|type|types|scroll|scrolls|swipe|swipes|press|presses|click|clicks|plug|plugs|unplug|unplugs|charge|charges|freeze|freezes|stop|stops|pause|pauses|hesitate|hesitates|wait|waits|settle|settles)\b", re.I)
_ADDRESS = re.compile(r"\b(you|your|yours|pov|when|every|everyone|nobody|why|how|what|imagine)\b", re.I)


# --------------------------------------------------------------------------------------------------
# formats: the kind of film the brief asks for
# --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Format:
    id: str
    label: str
    tone: str  # comedy | warm | clear
    dramatic_question: str
    structure: Tuple[str, ...]
    music: str  # comedy | warm | clear
    bpm: int
    key: str
    palettes: Tuple[str, ...]
    hook_style: str
    payoff_style: str
    cta: str
    keywords: Tuple[str, ...]


FORMATS: Dict[str, Format] = {f.id: f for f in (
    Format(
        "relatable_comedy", "relatable comedy", "comedy",
        "Will the character get away with it, or will the situation win?",
        ("hook", "setup", "escalation", "turn", "payoff"),
        "comedy", 118, "G Major",
        ("bright flat colours, pale yellow background, one bold red accent, warm indoor light",
         "bright flat colours, soft blue background, one bold orange accent, clean daylight",
         "bright flat colours, mint green background, one bold purple accent, warm lamp light"),
        "a universal claim, a POV or a question the viewer recognises from their own day",
        "a twist, a reversal or the absurd extreme; the last image is calm and simple",
        "tag someone who does this, or ask which one they are",
        ("funny", "comedy", "joke", "relatable", "every", "when you", "pov", "my", "me", "phone", "exam",
         "work", "office", "marriage", "couple", "sibling", "mom", "dad", "homework", "monday", "coffee",
         "sleep", "procrastinat", "group project", "wifi", "battery", "snooze", "chores"),
    ),
    Format(
        "emotional_warm", "warm emotional story", "warm",
        "Will the character say the thing that matters before the moment passes?",
        ("hook", "setup", "complication", "turn", "payoff"),
        "warm", 92, "C Major",
        ("soft warm colours, peach and amber, golden evening light, gentle shadows",
         "soft warm colours, dusty rose and cream, warm window light, soft shadows",
         "soft warm colours, muted teal and sand, late afternoon light, long gentle shadows"),
        "a quiet moment the viewer has lived: a small kindness, a goodbye, a parent watching",
        "a quiet image that lands the feeling; no gag, no explanation",
        "tag someone you would call tonight, or ask who this reminded them of",
        ("emotional", "heartfelt", "touching", "sad", "cry", "love", "miss", "lost", "goodbye", "grandma",
         "grandpa", "mom", "dad", "parent", "friend", "home", "memory", "thank", "sorry", "hug", "alone",
         "grow up", "old", "pet", "dog", "cat", "teacher", "letter"),
    ),
    Format(
        "pov", "POV sketch", "comedy",
        "What is it actually like to be this person in this moment?",
        ("hook", "setup", "escalation", "twist", "payoff"),
        "comedy", 112, "G Major",
        ("bright flat colours, cool blue background, one hot pink accent, phone-screen glow",
         "bright flat colours, deep purple background, one acid green accent, night interior light",
         "bright flat colours, warm grey background, one bright red accent, ordinary room light"),
        "the words 'POV:' and a situation the viewer is already inside",
        "the recognition twist: the thing everyone does but nobody says",
        "tag the person who is exactly like this",
        ("pov", "point of view", "you are", "you're the", "imagine you", "first person"),
    ),
    Format(
        "mini_story", "mini story", "warm",
        "Will the character change, and what does it cost?",
        ("hook", "inciting", "rising", "climax", "resolution"),
        "warm", 100, "C Major",
        ("warm storybook colours, ochre and deep green, soft directional light, long shadows",
         "warm storybook colours, burnt orange and teal, late sun, dusty air",
         "warm storybook colours, cream and indigo, moonlit blue, one warm lamp"),
        "a character in a place, with one thing about to change",
        "the new normal: the same frame as the opening, changed",
        "ask what they would have done, or tag someone who needs this story",
        ("story", "one day", "then", "suddenly", "journey", "adventure", "found", "discovered", "legend",
         "tale", "once", "stranger", "quest"),
    ),
    Format(
        "listicle", "listicle", "clear",
        "Which of these does the viewer recognise in themselves?",
        ("hook", "item", "item", "item", "payoff"),
        "clear", 104, "C Major",
        ("clean flat colours, off-white background, one strong primary accent, even light",
         "clean flat colours, light grey background, one strong blue accent, even light",
         "clean flat colours, warm cream background, one strong green accent, even light"),
        "a promise of a number of things, with the first one visible",
        "the one item that lands hardest, then the invitation to compare",
        "ask which one they are, or to tag a friend who is all of them",
        ("ways", "signs", "things", "types", "reasons", "rules", "habits", "mistakes", "tips", "steps",
         "kinds", "levels", "stages", "red flags", "green flags"),
    ),
    Format(
        "explainer", "explainer", "clear",
        "What is really going on here, and why does it matter to the viewer?",
        ("question", "setup", "mechanism", "consequence", "takeaway"),
        "clear", 100, "C Major",
        ("clean flat colours, cool white background, one strong blue accent, even light",
         "clean flat colours, soft sand background, one strong teal accent, clear daylight",
         "clean flat colours, light lavender background, one strong orange accent, even light"),
        "the question in the viewer's own words, with the visible thing that raises it",
        "one memorable sentence the viewer can repeat",
        "ask what surprised them, or to save it for later",
        ("how", "why", "science", "explain", "explained", "history", "works", "fact", "facts", "guide",
         "tutorial", "learn", "brain", "space", "ocean", "body", "weather", "money", "internet"),
    ),
    Format(
        "transformation", "before and after", "warm",
        "What does it take to become the person on the other side?",
        ("before", "trigger", "struggle", "after", "lesson"),
        "warm", 98, "C Major",
        ("warm documentary colours, muted brown and green, honest daylight, soft contrast",
         "warm documentary colours, dusty blue and rust, morning light, clean shadows",
         "warm documentary colours, cream and charcoal, late light, one warm accent"),
        "the old state, clearly imperfect but not a caricature",
        "the new state, visibly different in the same frame, then the transferable lesson",
        "ask who needs to hear this, or to tag their before-and-after person",
        ("before", "after", "become", "became", "journey", "glow up", "transformation", "change", "habit",
         "improve", "progress", "starting", "beginner", "years later", "from"),
    ),
)}

FORMAT_IDS = tuple(FORMATS)


def _score(fmt: Format, text: str) -> int:
    low = text.lower()
    return sum(3 if len(k) > 6 else 2 for k in fmt.keywords if k in low)


def classify_format(topic: str, brief: str = "") -> str:
    """The kind of film the brief asks for, from its own words. The explicit markers are checked in
    order of how specific they are; only then does the keyword score decide. Ties go to the channel's
    home format (relatable comedy) because that is what the Shorts crew is built to render."""
    text = f"{topic} {brief}".strip()
    if not text:
        return "relatable_comedy"
    low = text.lower()
    if re.search(r"\b(pov|point of view)\b", low):
        return "pov"
    if re.search(r"\b\d+\s+(?:ways|signs|things|reasons|tips|steps|rules|habits|types|kinds)\b", low) or re.search(
            r"\b(?:ways|signs|reasons|types|things|habits|red flags|green flags)\b", low):
        return "listicle"
    if re.search(r"\b(before and after|before|after|become|became|glow up|transformation|journey|progress)\b", low):
        return "transformation"
    if re.search(r"\b(funny|comedy|joke|absurd|silly|relatable)\b", low):
        return "relatable_comedy"
    if re.search(r"\b(emotional|heartfelt|touching|sad|bittersweet|goodbye|miss you|lost)\b", low):
        return "emotional_warm"
    if re.search(r"\b(mom|dad|mother|father|grandma|grandpa|parent|family)\b", low) and not re.search(
            r"\b(office|exam|phone|wifi|boss|homework)\b", low):
        return "emotional_warm"
    if re.search(r"\b(how|why|explain|explained|science|history|works|facts?|guide|tutorial|learn)\b", low):
        return "explainer"
    if re.search(r"\b(the day i|that day|one day|story|tale|once|legend|adventure)\b", low):
        return "mini_story"
    scored = sorted((( _score(f, text), -i, f.id) for i, f in enumerate(FORMATS.values())), reverse=True)
    return scored[0][2] if scored[0][0] > 0 else "relatable_comedy"


# --------------------------------------------------------------------------------------------------
# the five-beat spine and what each beat must do
# --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Direction:
    job: str
    shot: str
    picture: str
    composition: str
    angle: str
    lighting: str
    performance: str
    line: str
    sound: str
    transition: str


# The base direction of every beat, in the language of film. `picture` is the translation the image
# model needs: what is SEEN, with no film term that would make it draw a camera.
_BASE: Dict[str, Direction] = {
    "hook": Direction(
        "stop the swipe in the first second: the situation and its problem in one image",
        "medium close",
        "the character from the chest up, face large and readable, the problem already visible in the foreground",
        "subject centred; the problem overlaps the lower third; nothing else competes",
        "eye level, close enough that the face carries the feeling",
        "bright and high contrast on the face; the background falls away",
        "one strong expression, held; no movement yet, the movement starts in the next scene",
        "3-7 words, present tense, the viewer's own words ('you', 'every', 'when'); do not reveal the turn",
        "music starts on the first frame; one small sound of the problem, not a sting",
        "hard cut in, no fade",
    ),
    "setup": Direction(
        "show the normal world and the rule that is about to break",
        "wide",
        "the character full body in the room, the ordinary object in the middle of the frame",
        "calm and symmetrical; the object sits on a third, the character on the opposite third",
        "eye level",
        "flat, ordinary light; nothing dramatic yet",
        "a small everyday action, complete and readable",
        "one sentence that states the rule or the plan; 8-12 words",
        "room tone; music low and steady",
        "cut on the action",
    ),
    "escalation": Direction(
        "raise the cost or the absurdity by one clear step",
        "medium",
        "the character from the waist up, the object bigger and closer than before, the reaction already starting",
        "the character pushed to one side; the problem takes more of the frame than it did",
        "slight low angle, so the problem has more weight",
        "stronger key light, deeper shadow on the background",
        "a bigger, faster version of the setup action; one clear action, no extra business",
        "one step worse than the last line, shorter and more specific; 8-13 words",
        "music adds one layer; a physical sound for the action",
        "cut on the action, or match the same pose across the cut",
    ),
    "complication": Direction(
        "the plan meets resistance",
        "medium",
        "the character and the obstacle both in frame, the obstacle between them",
        "two-shot; the obstacle in the middle, the character reaching across it",
        "eye level",
        "cooler and softer than the setup; the light is not helping",
        "hesitation, then effort; one attempt only",
        "name the obstacle plainly; 8-12 words",
        "music drops out for one beat, then returns",
        "cut",
    ),
    "turn": Direction(
        "the reversal: the truth, the cost or the absurd extreme",
        "close",
        "the face fills the frame, the object at the edge of the frame",
        "off-centre; leave negative space on the side the character is looking",
        "slight low angle for power, slight high angle for defeat; pick one",
        "one hard key on the face, the background falls dark",
        "the smallest change with the biggest meaning: a blink, a step back, a hand let go; no big gesture",
        "the shortest line, the one that flips the meaning; 3-8 words",
        "silence, then one accent on the cut",
        "hard cut, no transition",
    ),
    "twist": Direction(
        "reveal the fact the audience did not have",
        "close",
        "the face fills the frame and the thing that changes the meaning is visible at the edge",
        "off-centre; the reveal sits on the empty side",
        "eye level, so the audience feels the floor move, not the camera",
        "the light changes with the reveal: one side warms or cools",
        "the reaction arrives a beat late; hold it",
        "the fact in the fewest words; 3-8 words",
        "music stops on the reveal; one accent after it",
        "hard cut",
    ),
    "payoff": Direction(
        "land the feeling: the laugh, the ache or the answer",
        "wide or close, the opposite of the turn",
        "the final image with the two things the ending needs, clear and simple",
        "centred and calm; room around the subject to breathe",
        "eye level",
        "the light of the ending: warm for a warm film, flat and bright for comedy",
        "hold the pose and let the audience read it; one small settle, no new action",
        "the punchline or the warm line, then the comment bait; 8-16 words",
        "the music resolves; the last sound is the button",
        "cut to black, or loop back to the first image",
    ),
    "inciting": Direction(
        "the event that starts the story",
        "medium",
        "the character and the thing that has just arrived, both readable",
        "the new thing enters from one side; the character turns toward it",
        "eye level",
        "a change in the light marks the change in the day",
        "one action that cannot be undone",
        "what just happened, in 8-12 words",
        "music changes key or rhythm",
        "cut on the action",
    ),
    "rising": Direction(
        "the attempt that makes it worse",
        "medium",
        "the character mid-attempt, the obstacle bigger than before",
        "the frame is fuller than the last scene; the character has less room",
        "slight low angle",
        "the key gets harder; shadows lengthen",
        "effort, then a setback; one clear action",
        "the cost of the attempt; 8-12 words",
        "music builds; a physical sound of the effort",
        "cut",
    ),
    "climax": Direction(
        "the biggest attempt, with everything on the line",
        "close",
        "the face and hands fill the frame around the thing that matters",
        "tight and slightly unbalanced; the object is the only stable shape",
        "low angle",
        "strongest contrast of the film; one hard source",
        "the whole body commits; one action, at full size",
        "the shortest, most direct line; 6-10 words",
        "music peaks, then drops for the last word",
        "hard cut to the resolution",
    ),
    "resolution": Direction(
        "the new normal: the same frame as the opening, changed",
        "wide",
        "the opening frame again, with one visible difference",
        "the same composition as the hook, so the change is legible",
        "eye level",
        "the light of the ending, softer than the climax",
        "a small, settled action; the character is not performing for us",
        "what is different now; 8-14 words, then the comment bait",
        "music resolves on a warm chord",
        "hold, then cut to black or loop",
    ),
    "item": Direction(
        "one concrete example, self-contained",
        "medium",
        "one clear example: the character and the object that proves the point",
        "the example is the brightest thing; the character reacts to it",
        "eye level",
        "even and legible; the example is the brightest thing",
        "one action that shows the example, then a reaction",
        "the example in one sentence; 8-13 words",
        "a small tick or pop on the cut; music keeps the list moving",
        "cut on the beat",
    ),
    "question": Direction(
        "ask the question the film answers",
        "medium close",
        "the character from the chest up, looking at the thing that raises the question",
        "the question is visible in the frame; the character is off-centre",
        "eye level",
        "bright, curious light; the object catches it",
        "a look, then a turn to the viewer",
        "the question in the viewer's words; 5-10 words",
        "music lifts on the question; one small sound from the object",
        "cut",
    ),
    "mechanism": Direction(
        "show cause and effect as one visible chain",
        "insert or wide",
        "only the thing that changes, large in the frame, with the cause visible beside it",
        "left-to-right chain: cause on the left, effect on the right",
        "eye level or slightly above, so the chain reads",
        "even and clear; both ends of the chain are lit",
        "one change, shown once; no hands waving",
        "the cause and its result in one sentence; 8-13 words",
        "a soft whoosh or click for the change; music steady",
        "match cut from cause to effect",
    ),
    "consequence": Direction(
        "show what it means for the viewer",
        "medium",
        "the character living the consequence, the changed world around them",
        "the character small in a changed frame; the change is visible behind them",
        "eye level",
        "the light of the consequence: brighter or dimmer than the setup",
        "a reaction that shows the meaning; one action",
        "why it matters to the viewer; 8-13 words",
        "music turns; one physical sound of the changed world",
        "cut",
    ),
    "takeaway": Direction(
        "one memorable sentence the viewer can repeat",
        "close",
        "the character still and clear, the thing the sentence is about beside them",
        "centred and simple; one idea only",
        "eye level",
        "clean, even light; nothing to distract from the sentence",
        "hold still; let the line land",
        "the takeaway in one sentence; 8-14 words, then the invitation",
        "music resolves; the last word is the button",
        "hold, then cut to black",
    ),
    "before": Direction(
        "the old state, clearly imperfect but not a caricature",
        "wide",
        "the character in the old life, full body, the thing they want out of reach",
        "the character on one third, the thing they want on the other",
        "eye level",
        "honest, slightly flat light; no glamour",
        "a small action that shows the old habit",
        "the old state in 8-12 words",
        "music low; room tone",
        "cut",
    ),
    "trigger": Direction(
        "the thing that starts the change",
        "medium",
        "the character and the trigger in the same frame, the trigger new",
        "the trigger enters the frame; the character stops",
        "eye level",
        "a new light source enters with the trigger",
        "the character notices; one small reaction",
        "what changed, in 6-10 words",
        "music changes; one accent on the trigger",
        "cut on the reaction",
    ),
    "struggle": Direction(
        "the cost of changing",
        "medium",
        "the character mid-effort, the old habit still visible behind them",
        "the old and the new both in frame; the character between them",
        "slight low angle",
        "the light is split: old side dim, new side warm",
        "effort, then a slip, then the choice to continue; one action",
        "the cost in 8-12 words",
        "music builds; a physical sound of the effort",
        "cut",
    ),
    "after": Direction(
        "the new state, visibly different in the same frame",
        "wide",
        "the same frame as the before, with the character changed and the thing now in reach",
        "the same composition as the before; the difference is the point",
        "eye level",
        "the light of the new state: warmer or cleaner",
        "a settled action; the character is at home in the new state",
        "what is different now; 8-13 words",
        "music resolves warmly",
        "hold, then cut",
    ),
    "lesson": Direction(
        "the transferable rule, said by the film not explained by it",
        "close",
        "the character still, the changed thing beside them",
        "centred; one idea",
        "eye level",
        "clean, warm light",
        "hold; no new action",
        "the lesson in one sentence; 8-14 words, then the invitation",
        "the last sound is the button",
        "cut to black or loop",
    ),
}

_TONE = {
    "comedy": {
        "lighting": "bright, flat and even; one bold colour accent; shadows are graphic, not gloomy",
        "performance": "bigger than real life: exaggeration on the face and hands, clear silhouettes, a held reaction",
        "picture": "the joke's object is drawn big and clear, with nothing else competing for attention",
    },
    "warm": {
        "lighting": "soft and warm from one side; gentle shadows; the light does the feeling",
        "performance": "small and true: a held look, a hand, a breath; no mugging, no extra gesture",
        "picture": "the feeling is in the space between the character and the thing they care about",
    },
    "clear": {
        "lighting": "even and legible; the important object is the brightest thing in the frame",
        "performance": "one clear action; no extra business, no decorative movement",
        "picture": "one idea per frame; the example is large enough to read at phone size",
    },
}


def direction(function: str, tone: str = "comedy") -> Direction:
    """The direction of one beat, with the tone's performance and light folded in."""
    base = _BASE.get(function, _BASE["escalation"])
    t = _TONE.get(tone, _TONE["comedy"])
    return Direction(
        job=base.job, shot=base.shot,
        picture=f"{base.picture}; {t['picture']}",
        composition=base.composition, angle=base.angle,
        lighting=f"{base.lighting}; {t['lighting']}",
        performance=f"{base.performance}; {t['performance']}",
        line=base.line, sound=base.sound, transition=base.transition,
    )


# --------------------------------------------------------------------------------------------------
# the plan
# --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Beat:
    n: int
    function: str
    job: str
    shot: str
    picture: str
    composition: str
    angle: str
    lighting: str
    performance: str
    line_intent: str
    sound: str
    transition: str
    seconds: float
    words: int
    intensity: int

    def as_dict(self) -> dict:
        return {
            "n": self.n, "function": self.function, "job": self.job, "shot": self.shot,
            "picture": self.picture, "composition": self.composition, "angle": self.angle,
            "lighting": self.lighting, "performance": self.performance, "line_intent": self.line_intent,
            "sound": self.sound, "transition": self.transition, "seconds": round(self.seconds, 1),
            "words": self.words, "intensity": self.intensity,
        }


@dataclass(frozen=True)
class DirectorPlan:
    topic: str
    brief: str
    format_id: str
    label: str
    tone: str
    dramatic_question: str
    structure_name: str
    beats: Tuple[Beat, ...]
    palette: str
    music: str
    bpm: int
    key: str
    continuity: Tuple[str, ...]
    checklist: Tuple[str, ...]
    total_seconds: float
    variant: int

    def as_dict(self) -> dict:
        return {
            "topic": self.topic, "format": self.format_id, "label": self.label, "tone": self.tone,
            "dramatic_question": self.dramatic_question, "structure": self.structure_name,
            "total_seconds": self.total_seconds, "palette": self.palette, "music": self.music,
            "bpm": self.bpm, "key": self.key, "beats": [b.as_dict() for b in self.beats],
            "continuity": list(self.continuity), "checklist": list(self.checklist), "variant": self.variant,
        }


_INTENSITY = {
    "hook": 2, "setup": 1, "escalation": 2, "complication": 2, "turn": 5, "twist": 5, "payoff": 4,
    "inciting": 3, "rising": 3, "climax": 5, "resolution": 3, "item": 2, "question": 2,
    "mechanism": 3, "consequence": 3, "takeaway": 3, "before": 1, "trigger": 2, "struggle": 4,
    "after": 3, "lesson": 3,
}


def structure_for(fmt: Format, scenes: int) -> List[str]:
    """The format's spine stretched or squeezed to exactly ``scenes`` beats, always keeping the hook
    first and the payoff last. Extra beats are escalations (the middle must keep rising), never a
    second setup or a second payoff."""
    if scenes < 1:
        raise ValueError("a film needs at least one scene")
    base = list(fmt.structure)
    if scenes == len(base):
        return base
    if scenes < len(base):
        idx = sorted({round(i * (len(base) - 1) / (scenes - 1)) for i in range(scenes)}) if scenes > 1 else [len(base) - 1]
        return [base[i] for i in idx]
    head, last = base[:-1], base[-1]
    extra = scenes - len(base)
    pos = head.index("turn") if "turn" in head else (head.index("climax") if "climax" in head else len(head))
    middle = "escalation" if "escalation" in base else ("rising" if "rising" in base else "item")
    return head[:pos] + [middle] * extra + head[pos:] + [last]


def split_seconds(total_seconds: float, scenes: int) -> List[float]:
    """Hook and payoff get a little more room than the middle beats: the first second has to stop the
    swipe and the last has to land. The sum is exactly ``total_seconds``."""
    if scenes < 1:
        raise ValueError("a film needs at least one scene")
    if scenes == 1:
        return [float(total_seconds)]
    weights = [1.0] * scenes
    weights[0], weights[-1] = 1.15, 1.2
    scale = float(total_seconds) / sum(weights)
    return [w * scale for w in weights]


def words_for(seconds: float, function: str = "escalation") -> int:
    """The spoken word budget of a beat. A hook is shorter (3-7), the payoff may take the CTA (8-16),
    the middle stays inside the skill's 8-14 word rule so the line fits the clip."""
    base = int(round(float(seconds) * WORDS_PER_SECOND * 0.85))
    if function in ("hook", "question", "twist", "turn"):
        return max(3, min(8, base))
    if function in ("payoff", "resolution", "takeaway", "lesson", "after"):
        return max(8, min(16, base))
    return max(MIN_LINE_WORDS, min(MAX_LINE_WORDS, base))


def _variant(topic: str, brief: str, n: int) -> int:
    data = f"{topic}\n{brief}".encode("utf-8", "replace")
    return hashlib.sha256(data).digest()[0] % max(1, n)


CONTINUITY = (
    "one character (two only when the story needs a second), the same look and clothes in every picture",
    "the object that carries the story is in every scene, growing, breaking or changing",
    "one place and one time of day unless a cut is the point; keep the light coming from the same side",
    "keep screen direction: the character faces the same way across cuts; a change of side is a reversal, use it once",
    "the last picture can return to the first: the loop is the rewatch",
    "no text, letters, numbers or speech bubbles in any picture: the words live in the captions",
)

CHECKLIST = (
    "Mute the film and watch only the first two seconds: would you swipe?",
    "Is the hook 3-7 words and visible in the first frame, without giving away the turn?",
    "Does every scene raise the stakes or turn the story? Cut any scene that repeats the one before.",
    "Is there exactly one clear action in each scene?",
    "Is it the same character in every picture, with the same clothes and hair?",
    "Is the object that carries the story readable in every scene, and does it change?",
    "Does the last line pay off the film and invite a comment?",
    "Does the last picture loop back to the first?",
    "Are the lines 8-14 words (the hook shorter) and speakable in one breath?",
    "Is there any text, letter, number or speech bubble in a picture?",
    "Does each line talk about what its own picture shows?",
    "Does the sound support the beat: silence at the turn, a button at the end, music under the voice?",
)


def build_plan(topic: str, brief: str = "", length_s: int = 25, scenes: int = DEFAULT_SCENES) -> DirectorPlan:
    """The whole directing plan from the brief, before a single word of script is written."""
    topic = " ".join(str(topic or "").split()) or "an untitled short"
    brief = str(brief or "").strip()
    length_s = max(8.0, min(90.0, float(length_s or 25)))
    fmt = FORMATS[classify_format(topic, brief)]
    functions = structure_for(fmt, int(scenes))
    seconds = split_seconds(length_s, len(functions))
    variant = _variant(topic, brief, len(fmt.palettes))
    palette = fmt.palettes[variant]
    beats: List[Beat] = []
    escalation_seen = 0
    for i, (fn, sec) in enumerate(zip(functions, seconds), 1):
        d = direction(fn, fmt.tone)
        intensity = _INTENSITY.get(fn, 2)
        if fn in ("escalation", "rising", "struggle"):
            escalation_seen += 1
            intensity = min(5, intensity + escalation_seen - 1)
        beats.append(Beat(
            n=i, function=fn, job=d.job, shot=d.shot, picture=d.picture, composition=d.composition,
            angle=d.angle, lighting=d.lighting, performance=d.performance, line_intent=d.line,
            sound=d.sound, transition=d.transition, seconds=sec, words=words_for(sec, fn), intensity=intensity,
        ))
    return DirectorPlan(
        topic=topic, brief=brief, format_id=fmt.id, label=fmt.label, tone=fmt.tone,
        dramatic_question=fmt.dramatic_question, structure_name=" > ".join(functions),
        beats=tuple(beats), palette=palette, music=fmt.music, bpm=fmt.bpm, key=fmt.key,
        continuity=CONTINUITY, checklist=CHECKLIST, total_seconds=length_s, variant=variant,
    )


# --------------------------------------------------------------------------------------------------
# plan -> prompt, and plan -> stored summary
# --------------------------------------------------------------------------------------------------

def plan_prompt(plan: DirectorPlan) -> str:
    """The plan as the writer sees it: beat order, what each picture shows, how the body behaves, what
    the line must do, the sound, and the cut. No film terms are shown, because the writer must not put
    them in a picture prompt."""
    lines = [
        "DIRECTING PLAN (the Director's decisions; follow the beat order, the picture, the performance and the sound):",
        f"Film: {plan.label}; tone: {plan.tone}; dramatic question: {plan.dramatic_question}",
        f"Length: about {plan.total_seconds:.0f} seconds in {len(plan.beats)} scenes. Music: {plan.music}, about {plan.bpm} BPM, {plan.key}.",
        f"Colour: {plan.palette}",
        "Continuity: " + " | ".join(plan.continuity),
    ]
    for b in plan.beats:
        lines.append(
            f"{b.n}. {b.function.upper()} ({b.seconds:.1f} s, about {b.words} spoken words) - {b.job}. "
            f"Picture: {b.picture}. Composition: {b.composition}. Angle: {b.angle}. Light: {b.lighting}. "
            f"Performance: {b.performance}. Line: {b.line_intent}. Sound: {b.sound}. Cut: {b.transition}."
        )
    lines.append("Write the five scenes in this order. Each line must talk about what its own picture shows. "
                 "The shot size and angle are for you: express them as what is SEEN (the face fills the frame), never as a camera, "
                 "shot size or angle, because the picture tool would draw a real camera.")
    return "\n".join(lines)


def plan_summary(plan: DirectorPlan) -> dict:
    """What is stored in the spec under ``director``: the decisions, not the whole essay."""
    return {
        "format": plan.format_id, "label": plan.label, "tone": plan.tone,
        "dramatic_question": plan.dramatic_question, "structure": plan.structure_name,
        "total_seconds": round(plan.total_seconds, 1), "palette": plan.palette,
        "music": plan.music, "bpm": plan.bpm, "key": plan.key,
        "beats": [{"n": b.n, "function": b.function, "job": b.job, "shot": b.shot,
                   "line_intent": b.line_intent, "sound": b.sound, "seconds": round(b.seconds, 1),
                   "words": b.words} for b in plan.beats],
        "continuity": list(plan.continuity), "checklist": list(plan.checklist),
    }


def beat_marker(function: str, tone: str = "comedy") -> str:
    """The story-beat name the sound planner understands (reveal | twist | punchline | win | build |
    replay). Only the beats that genuinely need a non-diegetic sound get one; the rest stay physical."""
    if function in ("turn", "twist"):
        return "twist"
    if function == "payoff":
        return "punchline" if tone == "comedy" else "win"
    if function in ("resolution", "takeaway", "lesson", "after"):
        return "win"
    if function == "climax":
        return "build"
    return ""


# --------------------------------------------------------------------------------------------------
# checking a written spec against the plan (warnings, never a hard gate)
# --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class CraftProblem:
    code: str
    text: str
    scene: Optional[int] = None

    def as_text(self) -> str:
        where = f"scene {self.scene}: " if self.scene else ""
        return f"{where}{self.text}"


_STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "on", "at", "with", "his", "her", "their", "he", "she",
         "they", "it", "is", "are", "be", "for", "by", "as", "that", "this", "then", "while", "there", "into",
         "from", "up", "down", "out", "over", "under", "again", "just", "very", "so", "but", "not", "no", "you",
         "your", "me", "my", "we", "our", "them", "us", "i"}


def _stems(text: str) -> set:
    out = set()
    for w in re.findall(r"[a-z]+", str(text).lower()):
        if w in _STOP or len(w) <= 2:
            continue
        for suffix in ("ing", "ed", "es", "s"):
            if w.endswith(suffix) and len(w) - len(suffix) >= 3:
                w = w[:-len(suffix)]
                break
        out.add(w[:5])
    return out


def _words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", str(text or "")))


def check_reel(reel: dict, plan: DirectorPlan) -> List[CraftProblem]:
    """Directing notes on a written spec: what a director would send back, not what the pipeline would
    crash on. The caller stores them (``director.notes``) and may put them in a retry prompt; they never
    stop a spec that the pipeline itself accepts."""
    out: List[CraftProblem] = []
    scenes = reel.get("scenes") or []
    if len(scenes) != len(plan.beats):
        out.append(CraftProblem("scene_count", f"the plan has {len(plan.beats)} beats but the spec has {len(scenes)} scenes"))
        return out
    hook = str(reel.get("hook", ""))
    if not 2 <= _words(hook) <= 6:
        out.append(CraftProblem("hook_length", f"the on-screen hook is {_words(hook)} words; keep it to 2-6"))
    brief_stems = _stems(plan.brief)
    if brief_stems and _stems(hook) and _stems(hook) <= brief_stems:
        out.append(CraftProblem("hook_echo", "the hook repeats the owner's brief; name the situation in the viewer's words"))
    lines = [str(s.get("line") or s.get("cap") or "") for s in scenes]
    for i, (line, beat) in enumerate(zip(lines, plan.beats), 1):
        words = _words(line)
        if words and not 4 <= words <= 18:
            out.append(CraftProblem("line_length", f"the line is {words} words; keep it 6-14 so it fits the clip", i))
        if i == 1 and not _ADDRESS.search(line):
            out.append(CraftProblem("hook_address", "the first line should sound like the viewer's own thought ('you', 'every', 'when', 'why')", i))
        if i == len(lines) and plan.tone in ("comedy", "warm") and not _CTA.search(line):
            out.append(CraftProblem("comment_bait", "the last line has no invitation to comment (tag, which, comment, share)", i))
        if i < len(lines) and _CTA.search(line):
            out.append(CraftProblem("early_cta", "the comment bait belongs in the last line, not here", i))
        if beat.function in ("hook",) and _words(line) > 10:
            out.append(CraftProblem("hook_long", "the hook is doing too much; give one image, not the whole premise", i))
    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            a, b = _stems(lines[i]), _stems(lines[j])
            if a and b and len(a & b) / len(a | b) > 0.75:
                out.append(CraftProblem("repeat_line", "this line repeats an earlier one; say the next step instead", j + 1))
                break
    for i, (s, beat) in enumerate(zip(scenes, plan.beats), 1):
        img, act = str(s.get("img", "")), str(s.get("act", ""))
        if _FILM_TERMS.search(img):
            out.append(CraftProblem("film_term", "a film term in the picture description makes the picture model draw a camera", i))
        if _TEXT_TERMS.search(img):
            out.append(CraftProblem("text_in_picture", "the picture cannot hold readable text; show the idea as a picture", i))
        if not _MOVEMENT.search(act):
            out.append(CraftProblem("no_movement", "the act names no clear physical movement", i))
        if len(re.findall(r"[.!?]", act.strip())) > 1:
            out.append(CraftProblem("two_actions", "the act has more than one sentence; keep it to one movement", i))
        if _stems(lines[i - 1]) and not (_stems(lines[i - 1]) & _stems(img + " " + act)):
            out.append(CraftProblem("picture_first", "the line does not mention anything the picture shows", i))
    chars = str(reel.get("chars", ""))
    if _words(chars) < 6:
        out.append(CraftProblem("chars_thin", "the character sheet is too thin to keep the look consistent; name clothes, hair and one 'no' feature"))
    return out


def picture_wording(shot: str) -> str:
    """A shot size translated into what is seen, for any caller that wants to put it in a picture prompt."""
    low = str(shot or "").lower()
    if "close" in low:
        return "the face fills the frame"
    if "medium close" in low or "chest" in low:
        return "from the chest up"
    if "medium" in low:
        return "from the waist up"
    if "insert" in low:
        return "only the object, large in the frame"
    if "wide" in low:
        return "full body, small in a big space"
    return "from the waist up"


def format_ids() -> Sequence[str]:
    return FORMAT_IDS
