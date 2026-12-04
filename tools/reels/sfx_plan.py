"""Sound-effect planner for reels: every effect is derived from what its own shot shows and says, then checked and reported.

Why this exists (measured on r11 and r12, 2026-11-21): the old cinematic path took effect times typed by hand into the spec *before* the
voice existed ("whistle at 2.2 s into the scene"), so after text-to-speech and the beat grid they landed on whatever word happened to be
spoken (a slap three seconds before "slap your own face", a referee whistle in a shot with no whistle), and it added a boom / thud on
every flash cut and camera punch whether or not anything happened in the picture, stacking three hits on one frame. Nothing was written
down, so nobody could see which sound played under which picture.

The rules here:
  1. Every effect has a *source*: a rule fires only when the shot's own text (`img` + `act`) names the object and the action that make
     that sound (a phone ring needs a phone that rings). Hand-written requests go through the same check and are rejected otherwise.
  2. The moment comes from the shot's real timing, in this order: the spoken word that names the action (Whisper times), the strongest
     sudden movement in the shot's own video (`motion`), the first speech-free gap, else the shot start (reported as a guess).
  3. Sounds with no physical source (sting, rimshot, riser...) are allowed only on a shot whose spec says what story beat it is (`beat`).
  4. Hits closer than 80 ms collapse into one, nothing may land outside the video, and effects duck under speech by a per-rule amount.
  5. A cue report (json + md: time, effect, shot, evidence, how the time was found, the words playing) is written next to the video.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

SR = 48000
IDIOMS = re.compile(r"\b(jaws? (drop\w*|fall\w*)|mouths? (drop\w*|falls?( wide)? open)|rise and fall|rises and falls|"
                    r"faint(ly)? (golden |warm |white )?(glow\w*|light|smile)|a faint|sneaky|eyes? (drop\w*|fall\w*)|tears? (fall\w*|drop\w*))\b")
MAX_PER_SHOT = 3


# ------------------------------------------------------------------ data
@dataclass
class Shot:
    i: int
    start: float
    end: float
    img: str = ""
    act: str = ""
    line: str = ""
    words: list = field(default_factory=list)   # (t0, t1, token), absolute seconds
    beat: str = ""                              # reveal | twist | punchline | win | build | replay | "" (no story beat named)
    tr: str = ""                                # transition INTO this shot (cine): cut, whip, zoom, flash, glitch, dip
    cam: tuple = ()                             # camera moves of this shot (cine): ("push", "punch", ...)
    motion_t: float | None = None               # absolute time of the strongest sudden movement in this shot's video
    sfx: tuple = ()                             # hand-written requests (effect, seconds into the shot): validated, never trusted

    @property
    def visual(self) -> str:
        """What the picture shows, with figures of speech removed (a 'sweat drop' or 'jaws dropped' is not an object falling)."""
        return IDIOMS.sub(" ", f"{self.img} {self.act}".lower())

    @property
    def line_start(self) -> float | None:
        return self.words[0][0] if self.words else None

    @property
    def line_end(self) -> float | None:
        return self.words[-1][1] if self.words else None


@dataclass(frozen=True)
class Rule:
    name: str
    effect: str
    action: str                      # regex over the shot's visual text: what happens
    source: str | None = None        # regex over the shot's visual text: the object that makes the sound (None = the action is enough)
    word: str | None = None          # regex over the spoken words: the exact moment, when the line names the action
    fallback: str = "motion"         # motion | gap | line_start | line_end | shot_start
    level_db: float = -12.0          # peak level of the effect relative to full scale
    duck_db: float = 6.0             # reduction while someone speaks
    group: str = ""                  # only the first rule of a group fires in one shot


RULES = [
    Rule("phone_ring", "ring", r"\b(rings?|ringing|rang|buzz\w*|vibrat\w*|incoming)\b", r"\b(phone|smartphone|mobile|handset|cell)\b",
         r"\b(rings?|ringing|rang)\b", "gap", -15, 9, "phone"),
    Rule("phone_notify", "notify", r"\b(notification|pings?|pops? up|new message|beeps?)\b", r"\b(phone|smartphone|mobile|screen|chat)\b",
         None, "motion", -17, 6, "phone"),
    Rule("alarm", "alarm", r"\b(alarm|rings?|ringing|rang|buzz\w*|goes off|beeping)\b", r"\b(alarm|clock)\b", None, "gap", -16, 9, "clock"),
    Rule("clock", "tick", r"\b(shows?|showing|reads?|reading|ticks?|ticking|stares? at|staring at|looks? at|looking at|checks?|points? to|hands)\b",
         r"\b(clock|watch|timer)\b", None, "shot_start", -18, 8, "clock"),
    Rule("doorbell", "bell", r"\b(rings?|ringing|rang|dings?)\b", r"\b(doorbell|door bell)\b", r"\b(rings?|rang|doorbell)\b", "gap", -14, 8),
    Rule("knock", "knock", r"\b(knock\w*|bangs? on)\b", r"\bdoor\b", r"\bknock\w*", "motion", -12, 4),
    Rule("thermometer", "beep", r"\b(beeps?|reads?|shows?|checks?|holds?|under|tongue|in (his|her) mouth|measur\w*)\b", r"\bthermometer\b",
         r"\b(fever|temperature|burning)\b", "motion", -16, 8),
    Rule("controller", "mash", r"\b(plays?|playing|gaming|presses|pressing|mash\w*|taps?|tapping|clicks?|hands? on)\b",
         r"\b(controller|gamepad|joystick|console)\b", None, "shot_start", -21, 10, "input"),
    Rule("typing", "keys", r"\b(typ\w+|taps?|tapping|clicks?|hands? on)\b", r"\b(keyboard|laptop|mouse)\b", None, "shot_start", -21, 10, "input"),
    Rule("light_switch", "click", r"\b(flips?|switch\w*|turns? (on|off)|clicks?)\b", r"\b(light|lamp|switch)\b", r"\b(light|lamp|switch)\b", "motion", -13, 4),
    Rule("whistle", "whistle", r"\b(blow\w*|blew|whistl\w*)\b", r"\bwhistle\b", None, "motion", -14, 6),
    Rule("crowd", "crowd", r"\b(cheer\w*|roar\w*|clap\w*|applaud\w*|shout\w*|yell\w*|scream\w*)\b",
         r"\b(crowd|audience|stadium|fans|spectators)\b", None, "shot_start", -20, 8),
    Rule("buzz", "buzz", r"\b(flies|flying|hovers?|buzz\w*|circl\w*)\b", r"\b(mosquitoes|mosquito|bees?|insects?|bugs?|flies)\b", None, "shot_start", -18, 9),
    Rule("blackout", "powerdown", r"\b(power (cut|cuts|goes out|outage)|lights? (go|goes|went) out|blackout|goes dark|pitch dark|completely black)\b",
         None, None, "shot_start", -13, 6),
    Rule("heartbeat", "heart", r"\bheart (pounding|racing|beating|pounds)\b", None, None, "shot_start", -17, 8),
    Rule("snore", "snore", r"\b(asleep|sleeping|sleeps|snor\w*)\b", None, None, "shot_start", -19, 8),
    Rule("gulp", "gulp", r"\b(gulp\w*|swallow\w*)\b", None, r"\b(gulp\w*|swallow\w*)\b", "motion", -15, 4),
    Rule("crash", "crash", r"\b(crash\w*|smash\w*|shatter\w*|explod\w*)\b", None,r"\b(crash\w*|smash\w*|shatter\w*|explod\w*|destroyed|broke)\b",
         "motion", -11, 3, "impact"),
    Rule("hit", "slap", r"\b(slap\w*|smack\w*|whack\w*|slam\w*|bang\w*|bonk\w*|punch\w*|hits?|strikes?|struck)\b", None,
         r"\b(slap\w*|smack\w*|whack\w*|slam\w*|bang\w*|punch\w*|hits?|strikes?|struck)\b", "motion", -11, 3, "impact"),
    Rule("fall", "thud", r"\b(falls?|fell|(?<!sweat )drops?|dropped|collaps\w*|faints?|tumbl\w*|trips?|slump\w*|flops?)\b", None,
         r"\b(falls?|fell|drops?|dropped|collapsed|faints?|trips?)\b", "motion", -12, 3, "impact"),
    Rule("jump", "boing", r"\b(jumps?|jumped|bounc\w*|leaps?|springs?|hops?)\b", None, r"\b(jumps?|jumped|bounc\w*|leaps?|springs?)\b", "motion", -15, 4),
    Rule("run", "run", r"\b(runs?|running|sprint\w*|dash\w*|races)\b", None, r"\b(runs?|running|sprint\w*|dash\w*)\b", "shot_start", -15, 6, "feet"),
    Rule("steps", "steps", r"\b(tiptoe\w*|sneaks|sneaking|walks|walking|stepping|stomp\w*|marches|marching)\b", None, None, "shot_start", -19, 8, "feet"),
    Rule("sweat", "drop", r"\b(drops?|falls?|slides?|flies|fly|drips?|pours?|pouring|sliding|fl(ies|ying))\b", r"\bsweat\b", None, "line_start", -19, 6),
]

# Sounds that have no object in the picture. Allowed only when the spec says which story beat the shot is.
BEAT_FX = {"reveal": ("stinger", "line_start"), "twist": ("stinger", "line_start"), "punchline": ("rimshot", "line_end"),
           "win": ("tada", "line_end"), "build": ("riser", "shot_start"), "replay": ("scratch", "shot_start")}
NONDIEGETIC = {fx: {b for b, (f, _) in BEAT_FX.items() if f == fx} for fx, _ in BEAT_FX.values()}
NONDIEGETIC.update({"bass": {"reveal", "twist"}, "boom": {"reveal", "twist"}, "sadtrombone": {"punchline"}, "drumroll": {"build"}})

# Extra source words for effects a hand-written request may name (the rules above supply the rest).
EXTRA_SOURCE = {"ding": r"\b(bell|ding|chime|notification|timer|microwave|oven|elevator)\b", "birds": r"\b(bird|birds|tree|garden|park|morning|sunrise)\b",
                "buzz": r"\b(mosquito|bee|fly|insect|bug)\b", "swarm": r"\b(mosquitoes|bees|swarm|flies)\b", "heart": r"\bheart\b",
                "creak": r"\b(door|floor|stairs|chair|bed)\b", "pop": r"\b(pop\w*|bubble|balloon|cork)\b", "slap": r"\b(slap\w*|smack\w*|whack\w*|spoon|hand|palm)\b",
                "thud": r"\b(fall\w*|drop\w*|slump\w*|collaps\w*|faint\w*|trip\w*|flop\w*|slam\w*|thump\w*)\b", "whoosh": r"\b(whip|swing\w*|swish\w*|fly\w*|run\w*|rush\w*)\b",
                "swoosh": r"\b(whip|swing\w*|swish\w*|fly\w*|run\w*|rush\w*)\b", "click": r"\b(click\w*|switch|button|mouse|lock|light)\b",
                "scream": r"\b(scream\w*|shout\w*|yell\w*)\b", "wail": r"\b(cry\w*|wail\w*|ghost|siren)\b", "meow": r"\bcat\b", "hiss": r"\b(cat|snake|steam)\b",
                "purr": r"\bcat\b", "sparkle": r"\b(sparkl\w*|magic|shin\w*|glow\w*)\b", "poof": r"\b(poof|smoke|vanish\w*|disappear\w*)\b",
                "zap": r"\b(electric\w*|shock\w*|lightning|spark\w*)\b", "powerdown": r"\b(power|lights?|dark|black)\b"}

EFFECT_DUR = {"ring": 1.5, "alarm": 1.6, "tick": 0.7, "bell": 1.1, "knock": 0.6, "beep": 0.5, "mash": 1.0, "keys": 1.4, "steps": 1.1, "drop": 0.3,
              "click": 0.1, "whistle": 0.9, "crowd": 2.2, "buzz": 2.4, "powerdown": 1.0, "heart": 0.6, "snore": 1.8, "gulp": 0.45, "crash": 0.9,
              "slap": 0.35, "thud": 0.3, "boing": 0.7, "run": 1.1, "stinger": 0.9, "rimshot": 1.0, "tada": 1.2, "riser": 2.2, "scratch": 0.6,
              "notify": 0.5, "boom": 1.3, "whoosh": 0.5, "swoosh": 0.25, "zap": 0.35}
PERCUSSIVE = {"thud", "slap", "boom", "crash", "stinger", "knock", "click", "bass", "rimshot"}


@dataclass
class Cue:
    t: float
    effect: str
    shot: int
    rule: str
    evidence: str            # the words of the shot that prove the source and the action
    timing: str              # word | motion | gap | line_start | line_end | shot_start (guess) | beat | request
    level_db: float = -12.0
    duck_db: float = 6.0
    note: str = ""
    spoken: str = ""         # the words playing at this moment (filled by describe)


@dataclass
class Plan:
    cues: list = field(default_factory=list)
    rejected: list = field(default_factory=list)   # dicts: shot, effect, reason
    total: float = 0.0


# ------------------------------------------------------------------ planning
def _words_hit(shot: Shot, rx: str | None):
    if not rx:
        return None
    r = re.compile(rx, re.I)
    for t0, _t1, tok in shot.words:
        if r.search(re.sub(r"[^\w']", "", tok)):
            return t0
    return None


def _gap(shot: Shot, need: float) -> float | None:
    """Start of the first speech-free window of the shot that fits most of the effect."""
    wins = []
    if shot.words:
        wins = [(shot.start + 0.05, shot.line_start - 0.05), (shot.line_end + 0.08, shot.end)]
    else:
        wins = [(shot.start + 0.05, shot.end)]
    for a, b in wins:
        if b - a >= 0.7 * need:
            return a
    return None


def _anchor(shot: Shot, how: str, effect: str) -> tuple[float, str, str]:
    """-> (time, timing label, note)"""
    need = EFFECT_DUR.get(effect, 0.5)
    if how == "motion" and shot.motion_t is not None:
        return shot.motion_t, "motion", "strongest sudden movement in the shot's video"
    if how in ("gap",):
        g = _gap(shot, need)
        if g is not None:
            return g, "gap", "first speech-free window of the shot"
        how = "shot_start"
    if how == "line_end" and shot.line_end is not None:
        return shot.line_end + 0.05, "line_end", "right after the last spoken word"
    if how in ("line_start", "motion") and shot.line_start is not None:
        return shot.line_start, "line_start", "when the line begins (no movement data for this shot)" if how == "motion" else "when the line begins"
    return shot.start + 0.05, "shot_start", "guess: nothing in the shot fixes the moment, so the shot start"


def _near(vis: str, action: str, source: str | None, span: int = 45):
    """(action match, source match) with the source named within `span` characters of the action, else None: 'a clock on the wall' and 'the TV showing a city' are not 'the clock shows'."""
    acts = list(re.finditer(action, vis, re.I))
    if not source:
        return (acts[0], acts[0]) if acts else None
    for a in acts:
        for m in re.finditer(source, vis, re.I):
            if abs(m.start() - a.start()) <= span:
                return a, m
    return None


def plan_shot(shot: Shot) -> tuple[list, list]:
    vis, cues, rej, used = shot.visual, [], [], set()
    for r in RULES:
        if r.group and r.group in used:
            continue
        found = _near(vis, r.action, r.source)
        if not found:
            continue
        ma, ms = found
        if r.group:
            used.add(r.group)
        w = _words_hit(shot, r.word)
        if w is not None:
            t, timing, note = w, "word", f"the spoken word that names it"
        else:
            t, timing, note = _anchor(shot, r.fallback, r.effect)
        ev = ms.group(0) if r.source is None else f"{ms.group(0)} + {ma.group(0)}"
        cues.append(Cue(round(t, 3), r.effect, shot.i, r.name, ev, timing, r.level_db, r.duck_db, note))
    if shot.beat:
        fx, how = BEAT_FX.get(shot.beat, (None, None))
        if fx:
            t, _, note = _anchor(shot, how, fx)
            cues.append(Cue(round(t, 3), fx, shot.i, "beat:" + shot.beat, f"beat={shot.beat}", "beat", -12.0 if fx != "riser" else -17.0, 3.0, note))
    derived = {c.effect for c in cues}
    for name, off in shot.sfx:                                           # hand-written requests: same check, and a derived time wins
        ok, why = validate(shot, name)
        if not ok:
            rej.append({"shot": shot.i, "effect": name, "reason": why})
        elif name in derived:
            rej.append({"shot": shot.i, "effect": name, "reason": f"hand-written time {shot.start + float(off):.2f}s replaced by the time derived from the shot"})
        else:
            cues.append(Cue(round(shot.start + float(off), 3), name, shot.i, "request", why, "request", -12.0, 6.0, "hand-written time, source checked"))
    # a shot carries at most MAX_PER_SHOT sounds: the ones fixed by a word, a movement or a story beat come first
    order = {"word": 0, "motion": 0, "beat": 0, "gap": 1, "request": 2, "line_start": 2, "line_end": 2, "shot_start": 3}
    ranked = sorted(cues, key=lambda c: order.get(c.timing, 3))
    for c in ranked[MAX_PER_SHOT:]:
        rej.append({"shot": shot.i, "effect": c.effect, "reason": f"the shot already has {MAX_PER_SHOT} sounds, this one is the least tied to the picture"})
    return sorted(ranked[:MAX_PER_SHOT], key=lambda c: c.t), rej


def validate(shot: Shot, effect: str) -> tuple[bool, str]:
    """Does the shot contain what would make this sound?  -> (ok, evidence or reason)"""
    vis = shot.visual
    if effect in NONDIEGETIC:
        if shot.beat in NONDIEGETIC[effect]:
            return True, f"beat={shot.beat}"
        return False, f"'{effect}' has no source in a picture; it needs a story beat ({'/'.join(sorted(NONDIEGETIC[effect]))}) named on the shot"
    pats = list(dict.fromkeys([r.source or r.action for r in RULES if r.effect == effect] + ([EXTRA_SOURCE[effect]] if effect in EXTRA_SOURCE else [])))
    if not pats:
        return False, f"unknown effect '{effect}'"
    for p in pats:
        m = re.search(p, vis, re.I)
        if m:
            return True, m.group(0)
    for p in pats:                                   # a source the narration names but the picture does not draw (heard off-screen)
        m = re.search(p, shot.line.lower(), re.I)
        if m:
            return True, f"'{m.group(0)}' named in the line, off-screen"
    return False, f"source of '{effect}' ({' | '.join(p.replace(chr(92) + 'b', '') for p in pats)}) is not in this shot"


def transition_cues(shot: Shot, prev_end: float | None = None) -> list:
    """Cine reels: the cut itself makes a sound only when the picture shows it (a whip pan has motion; a flash needs an impact)."""
    out = []
    if shot.i > 1 and shot.tr == "whip":
        out.append(Cue(round(shot.start - 0.25, 3), "whoosh", shot.i, "transition", "whip pan", "shot_start", -13, 4, "the visible whip pan into this shot"))
    elif shot.i > 1 and shot.tr == "zoom":
        out.append(Cue(round(shot.start - 0.1, 3), "swoosh", shot.i, "transition", "zoom cut", "shot_start", -14, 4, "the visible zoom into this shot"))
    return out


def plan_shots(shots: list, total: float, merge_ms: int = 80, cine: bool = False) -> Plan:
    plan = Plan(total=total)
    for s in shots:
        c, r = plan_shot(s)
        if cine:
            c = transition_cues(s) + c
        plan.cues += c
        plan.rejected += r
    plan.cues.sort(key=lambda c: c.t)
    keep = []
    for c in plan.cues:                                                      # hits closer than 80 ms collapse into one
        near = [k for k in keep if abs(k.t - c.t) * 1000 < merge_ms and k.effect in PERCUSSIVE and c.effect in PERCUSSIVE]
        if near:
            plan.rejected.append({"shot": c.shot, "effect": c.effect, "reason": f"merged into '{near[0].effect}' at {near[0].t:.2f}s (two hits within {merge_ms} ms)"})
            continue
        keep.append(c)
    final = []
    for c in keep:
        dur = EFFECT_DUR.get(c.effect, 0.5)
        if c.t < 0 or c.t >= total - 0.05:
            plan.rejected.append({"shot": c.shot, "effect": c.effect, "reason": f"lands at {c.t:.2f}s, outside the video (0 - {total:.2f}s)"})
        else:
            if c.t + dur > total + 0.3:
                c.note = (c.note + "; " if c.note else "") + "tail cut by the end of the video"
            final.append(c)
    plan.cues = final
    for c in plan.cues:
        c.spoken = spoken_at(shots, c.t)
    return plan


def spoken_at(shots: list, t: float) -> str:
    for s in shots:
        for k, (a, b, tok) in enumerate(s.words):
            nxt = s.words[k + 1][0] if k + 1 < len(s.words) else 1e9
            if a - 0.03 <= t <= b + 0.03 and t < nxt - 0.03:
                ctx = " ".join(w[2] for w in s.words[max(0, k - 2):k]) + (" " if k else "") + f"[{tok}]" + " " + " ".join(w[2] for w in s.words[k + 1:k + 3])
                return ctx.strip()
    for s in shots:
        if s.start <= t < s.end:
            if s.words and t < s.words[0][0]:
                return "(before the line)"
            if s.words and t > s.words[-1][1]:
                return "(after the line)"
            return "(no speech in this shot)" if not s.words else "(between words)"
    return "-"


# ------------------------------------------------------------------ shots from a finished reel's files
def motion_peaks(video: Path, fps_hint: int = 30) -> tuple[np.ndarray, np.ndarray]:
    """(times, onset): per-frame motion energy and its positive change, from the picture itself (small grey frames)."""
    import cv2
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or fps_hint
    prev, e = None, []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        g = cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (72, 128)).astype(np.float32)
        e.append(0.0 if prev is None else float(np.mean(np.abs(g - prev))))
        prev = g
    cap.release()
    e = np.convolve(np.array(e), np.ones(3) / 3, mode="same") if e else np.zeros(1)
    onset = np.maximum(0, np.diff(e, prepend=e[0]))
    return np.arange(len(e)) / fps, onset


def motion_in(times: np.ndarray, onset: np.ndarray, a: float, b: float) -> float | None:
    """Time of the strongest movement onset inside [a + 0.3, b - 0.3], or None when the shot is still."""
    m = (times >= a + 0.3) & (times <= b - 0.3)
    if not m.any() or onset[m].max() < 0.35:
        return None
    return float(times[m][int(np.argmax(onset[m]))])


def word_times(wav: Path, line: str, cache: Path) -> list:
    """Per-word (start, end) in the wav, Whisper times when the word count matches the script, else spread by length."""
    if cache.exists():
        return json.loads(cache.read_text())
    from engine.narration.runtime.audio import WhisperStt
    toks = line.split()
    _, w = WhisperStt().words(wav)
    if len(w) == len(toks):
        out = [(x.start, x.end) for x in w]
    else:
        a, b = (w[0].start, w[-1].end) if w else (0.0, 1.0)
        ln = np.array([len(x) for x in toks], dtype=float)
        edges = np.concatenate([[0], np.cumsum(ln)]) / ln.sum()
        out = [(a + (b - a) * edges[i], a + (b - a) * edges[i + 1]) for i in range(len(toks))]
    cache.write_text(json.dumps(out))
    return out


def shots_from_reel(reel: dict, d: Path, voice_off: float = 0.12, video: Path | None = None) -> tuple[list, float]:
    """Shots of a make_reel narration/dialogue reel exactly as do_assembly laid them out (timing.json + the narration files)."""
    timing = json.loads((d / "timing.json").read_text(encoding="utf-8"))
    starts, total = timing["starts"], float(timing["total"])
    mt, onset = motion_peaks(video) if video and video.exists() else (None, None)
    shots = []
    for i, sc in enumerate(reel["scenes"], 1):
        end = starts[i] if i < len(starts) else total
        line = sc.get("line", "")
        words = []
        wav = d / "audio" / f"s{i}.wav"
        if line and wav.exists():
            wt = word_times(wav, line, d / "audio" / f"s{i}.wtimes.json")
            off = 0.0 if (d / "audio" / f"s{i}.sync.json").exists() else voice_off   # a voice-synced shot's wav carries its own lead silence
            words = [(starts[i - 1] + off + a, starts[i - 1] + off + b, tok) for (a, b), tok in zip(wt, line.split())]
        mo = motion_in(mt, onset, starts[i - 1], end) if mt is not None else None
        shots.append(Shot(i, starts[i - 1], end, sc.get("img", ""), sc.get("act", ""), line, words, sc.get("beat", ""), "", (), mo,
                          tuple(sc.get("sfx", ()))))
    return shots, total


def shots_from_cine(reel: dict, d: Path, lead: float = 0.15) -> tuple[list, float]:
    """Shots of a cinematic reel from its timeline.json and the cached Whisper word times (relative to the trimmed voice, which starts `lead` after the shot)."""
    tl = json.loads((d / "timeline.json").read_text(encoding="utf-8"))
    shots = []
    for sc, t in zip(reel["scenes"], tl):
        i, line, words = t["i"], sc.get("line", ""), []
        wp = d / "audio" / f"s{i}.words.json"
        if line and wp.exists():
            words = [(t["start"] + lead + a, t["start"] + lead + b, tok) for (a, b), tok in zip(json.loads(wp.read_text()), line.split())]
        shots.append(Shot(i, t["start"], t["start"] + t["d"], sc.get("img", ""), sc.get("act", ""), line, words, sc.get("beat", ""),
                          t.get("tr", ""), tuple(t.get("cam", ())), None, tuple(sc.get("sfx", ()))))
    return shots, shots[-1].end


# ------------------------------------------------------------------ the sounds (mono, peak-normalised, code-made: nothing to license)
def _t(n, sr):
    return np.arange(n, dtype=np.float32) / sr


def _decay(n, sr, curve=5.0, attack=0.002):
    t = _t(n, sr)
    return (np.clip(t / attack, 0, 1) * np.exp(-curve * t * sr / n)).astype(np.float32)


def _place(out, sig, at, sr, gain=1.0):
    i = int(at * sr)
    if 0 <= i < out.size:
        out[i:i + sig.size] += sig[: out.size - i] * gain


def _click(sr, f=2600.0, dur=0.035, seed=1):
    n = int(dur * sr)
    rng = np.random.default_rng(seed)
    return (0.6 * rng.standard_normal(n) * _decay(n, sr, 9.0, 0.0008) + 0.5 * np.sin(2 * np.pi * f * _t(n, sr)) * _decay(n, sr, 7.0, 0.0008)).astype(np.float32)


def synth_ring(sr):
    """An office phone: two bursts of a 440/480 Hz pair, warbled at 20 Hz."""
    out = np.zeros(int(1.5 * sr), dtype=np.float32)
    for off in (0.0, 0.7):
        n = int(0.4 * sr)
        t = _t(n, sr)
        tone = (np.sin(2 * np.pi * 440 * t) + np.sin(2 * np.pi * 480 * t)) * (0.6 + 0.4 * np.sign(np.sin(2 * np.pi * 20 * t)))
        _place(out, tone * np.clip(np.minimum(t, 0.4 - t) / 0.01, 0, 1), off, sr)
    return out


def synth_alarm(sr):
    """A digital bedside alarm: four 2.4 kHz beeps, twice."""
    out = np.zeros(int(1.6 * sr), dtype=np.float32)
    for g in (0.0, 0.8):
        for k in range(4):
            n = int(0.09 * sr)
            t = _t(n, sr)
            _place(out, np.sin(2 * np.pi * 2400 * t) * np.clip(np.minimum(t, 0.09 - t) / 0.004, 0, 1), g + k * 0.15, sr)
    return out


def synth_tick(sr):
    """Tick ... tock."""
    out = np.zeros(int(0.7 * sr), dtype=np.float32)
    _place(out, _click(sr, 3200.0, 0.03, 3), 0.0, sr)
    _place(out, _click(sr, 2300.0, 0.03, 4), 0.5, sr, 0.8)
    return out


def synth_mash(sr):
    """Game-controller buttons hammered: ten short plastic clicks at uneven gaps."""
    out = np.zeros(int(1.0 * sr), dtype=np.float32)
    for k, at in enumerate(np.cumsum([0.0, .07, .11, .06, .13, .08, .06, .12, .07, .1])):
        _place(out, _click(sr, 1800.0 + 250 * (k % 3), 0.03, 10 + k), at, sr, 0.7 + 0.3 * (k % 2))
    return out


def synth_keys(sr):
    out = np.zeros(int(1.4 * sr), dtype=np.float32)
    rng = np.random.default_rng(5)
    at = 0.0
    for k in range(12):
        _place(out, _click(sr, 1500.0 + 400 * rng.random(), 0.04, 20 + k), at, sr, 0.6 + 0.4 * rng.random())
        at += 0.06 + 0.1 * rng.random()
    return out


def synth_knock(sr):
    """Three knuckle knocks on wood."""
    out = np.zeros(int(0.6 * sr), dtype=np.float32)
    for at in (0.0, 0.2, 0.4):
        n = int(0.09 * sr)
        t = _t(n, sr)
        _place(out, np.sin(2 * np.pi * 170 * t * (1 + 0.5 * np.exp(-30 * t))) * _decay(n, sr, 7.0, 0.001) + 0.3 * _click(sr, 900.0, 0.09, 7)[:n], at, sr)
    return out


def synth_steps(sr):
    out = np.zeros(int(1.1 * sr), dtype=np.float32)
    for k in range(4):
        n = int(0.11 * sr)
        t = _t(n, sr)
        _place(out, np.sin(2 * np.pi * 95 * t) * _decay(n, sr, 6.0, 0.002) + 0.25 * np.random.default_rng(k).standard_normal(n) * _decay(n, sr, 12.0, 0.001), k * 0.28, sr)
    return out


def synth_beep(sr):
    """A thermometer: three short 2.9 kHz beeps."""
    out = np.zeros(int(0.5 * sr), dtype=np.float32)
    for k in range(3):
        n = int(0.1 * sr)
        t = _t(n, sr)
        _place(out, np.sin(2 * np.pi * 2900 * t) * np.clip(np.minimum(t, 0.1 - t) / 0.005, 0, 1), k * 0.15, sr)
    return out


def synth_drop(sr):
    out = np.zeros(int(0.3 * sr), dtype=np.float32)
    for k, off in enumerate((0.0, 0.1)):
        n = int(0.07 * sr)
        t = _t(n, sr)
        f = 1500.0 * (1 - 0.5 * k) * (1 - 1.2 * t)
        _place(out, np.sin(2 * np.pi * np.cumsum(f) / sr) * _decay(n, sr, 6.0, 0.002), off, sr)
    return out


def synth_click(sr):
    return _click(sr, 2600.0, 0.05, 11)


OWN = {"ring": synth_ring, "alarm": synth_alarm, "tick": synth_tick, "mash": synth_mash, "keys": synth_keys, "knock": synth_knock,
       "steps": synth_steps, "beep": synth_beep, "drop": synth_drop, "click": synth_click}


def get_fx(name: str, sr: int = SR) -> np.ndarray:
    """Mono effect, peak 1.0. Own sounds first, then the cinematic library in cine.py (lazy: it needs cv2)."""
    if name in OWN:
        x = OWN[name](sr)
    else:
        import cine
        x = cine.sfx(name)
        x = x.mean(axis=1) if x.ndim == 2 else x
    x = np.asarray(x, dtype=np.float32)
    return x / (np.abs(x).max() + 1e-9)


# ------------------------------------------------------------------ mixing
def speech_activity(voice: np.ndarray, sr: int) -> np.ndarray:
    """0..1 curve: 1 while someone speaks (smoothed 150 ms), so effects can duck without pumping."""
    k = int(0.15 * sr)
    env = np.convolve(np.abs(voice), np.ones(k) / k, mode="same")
    return np.clip(env / (0.1 * (np.percentile(np.abs(voice), 99) + 1e-9)), 0, 1)


def render(plan: Plan, voice: np.ndarray, sr: int = SR) -> np.ndarray:
    """The effects bus: each cue at its time and level, ducked under speech by its own amount."""
    n = voice.size
    act = speech_activity(voice, sr)
    bus = np.zeros(n, dtype=np.float32)
    for c in plan.cues:
        x = get_fx(c.effect, sr) * 10 ** (c.level_db / 20)
        i = int(round(c.t * sr))
        j = min(n, i + x.size)
        if i < 0 or i >= n:
            continue
        seg = x[: j - i]
        duck = 1.0 - (1.0 - 10 ** (-c.duck_db / 20)) * act[i:j]
        bus[i:j] += seg * duck
    return bus


def mix_numbers(voice: np.ndarray, bus: np.ndarray, sr: int = SR) -> dict:
    """Plain numbers for the report: how loud the effects are against the voice, and how much they sit on top of speech."""
    act = speech_activity(voice, sr) > 0.5
    rms = lambda x: float(20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12))
    live = np.abs(bus) > 1e-4
    return {"voice_rms_db_when_speaking": round(rms(voice[act]), 1) if act.any() else None,
            "effects_rms_db_when_playing": round(rms(bus[live]), 1) if live.any() else None,
            "effects_peak_db": round(float(20 * np.log10(np.abs(bus).max() + 1e-12)), 1),
            "effects_seconds_playing": round(float(live.sum() / sr), 2),
            "effects_seconds_over_speech": round(float((live & act).sum() / sr), 2),
            "share_of_effect_time_over_speech": round(float((live & act).sum() / max(1, live.sum())), 2)}


# ------------------------------------------------------------------ the report next to the video
def write_report(plan: Plan, shots: list, out_dir: Path, slug: str, numbers: dict | None = None) -> Path:
    rows = [asdict(c) for c in plan.cues]
    (out_dir / "cue_report.json").write_text(json.dumps({"slug": slug, "total": plan.total, "cues": rows, "rejected": plan.rejected,
                                                         "mix": numbers or {}}, indent=1), encoding="utf-8")
    lines = [f"# Sound effects under each picture: {slug}", "",
             "Every effect below is there because its shot shows or says the thing that makes the sound. `how` says how the time was found: "
             "`word` = the spoken word that names it, `motion` = the strongest movement in that shot's video, `gap` = first speech-free window, "
             "`beat` = a story beat the spec names, `shot_start` = a GUESS (nothing in the shot fixes the moment).", "",
             "| time | effect | shot | what the shot shows (evidence) | how | words playing | duck |", "|---|---|---|---|---|---|---|"]
    for c in plan.cues:
        s = next((x for x in shots if x.i == c.shot), None)
        shown = (s.act or s.img)[:70] if s else ""
        lines.append(f"| {c.t:6.2f}s | {c.effect} | {c.shot} | {c.evidence} ({shown}...) | {c.timing} | {c.spoken} | {c.duck_db:g} dB |")
    if plan.rejected:
        lines += ["", "## Effects refused", "", "| shot | effect | why |", "|---|---|---|"]
        lines += [f"| {r['shot']} | {r['effect']} | {r['reason']} |" for r in plan.rejected]
    shotless = [s.i for s in shots if not any(c.shot == s.i for c in plan.cues)]
    lines += ["", f"Shots with no effect (nothing in them makes a sound, on purpose): {', '.join(map(str, shotless)) or 'none'}."]
    if numbers:
        lines += ["", "## Mix numbers", "", "```", json.dumps(numbers, indent=1), "```"]
    p = out_dir / "cue_report.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p
