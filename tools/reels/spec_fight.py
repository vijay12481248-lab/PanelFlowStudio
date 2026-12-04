"""Original anime fight hype reel: the underdog vs the undefeated champion.

Trend fit (checked 2026-11-21): Overgeared is #1 on Crunchyroll's worldwide TV chart (FlixPatrol, 18 Nov 2026) and
Cyberpunk: Edgerunners 2 is the week's #1 trending anime - both are built on "weakest fighter vs the untouchable boss".
So the reel is written in that genre and lit in that neon look. NO real anime character, footage, logo or audio is used:
Ren and Volkov are original characters, the stills are drawn by Z-Image, the clips by H3, the score by ACE-Step.

One visual spine (10 shots: 6 animated + 4 impact stills) is rendered once and shared by three narration cuts:
  r19_fight_hype    a fight-night commentator (marcus_deep)
  r20_fight_mono    the kid's inner monologue (marcus_young)
  r21_fight_silent  no voice: music + burned captions only (cine.py `cap` key)

Scene keys read by tools/reels/cine.py: still/dur (picture-only insert), cam, tr, grade, sfx, beat, cap (caption with no voice).
"""
import copy

SLUGS = dict(v1="r19_fight_hype", v2="r20_fight_mono", v3="r21_fight_silent")

STYLE_FIGHT = (
    "bold anime key visual, cel-shaded 2D anime art, thick clean ink outlines, dramatic rim lighting, high contrast saturated colors, "
    "glowing dust and sparks floating in the air, dark underground fight arena lit by magenta and cyan lanterns, "
    "dynamic vertical 9:16 composition, no text, no letters, no numbers, no symbols, no speech bubbles, no logos, no watermark"
)
CLIP_FIGHT = (
    "Keep the same cel-shaded 2D anime look and thick ink outlines; only the described body action moves. "
    "The camera is a Static Shot on a tripod. No new objects appear, no camera movement, no text, no symbols."
)

CHARS = (
    "Ren, a lean teenage fighter with messy spiky black hair, a torn white gi with the left sleeve ripped off, a red headband, "
    "bandaged fists wrapped in white cloth with a faint blue-white glow; and Volkov, a huge muscular champion fighter with a shaved head, "
    "a scar through his left eyebrow, a dark crimson gi with gold trim and narrow cold eyes"
)
REN = ("Ren, a lean teenage fighter with messy spiky black hair, a torn white gi with the left sleeve ripped off, a red headband, "
       "bandaged fists wrapped in white cloth with a faint blue-white glow")
VOLKOV = ("Volkov, a huge muscular champion fighter with a shaved head, a scar through his left eyebrow, "
          "a dark crimson gi with gold trim and narrow cold eyes")

# ---------------------------------------------------------------- the shared visual spine
# One dict per shot. `dur` is used by the stills and by the caption-only cut; the voiced cuts take their length from the wav.
BASE = [
    dict(  # 1 - hook: the champion over the fallen kid
        chars=VOLKOV,
        img="wide shot of the fight pit: the huge champion Volkov stands with his arms crossed and a cold smirk, dust and sparks drifting, "
            "and a lean teenage fighter in a torn white gi with a red headband lies beaten face-down on the concrete at his feet, "
            "the blurred crowd roaring behind them, paper lanterns glowing",
        act="Volkov slowly uncrosses his arms and rolls one shoulder while the crowd roars",
        cam=[("push", 0.0, (0.5, 0.5)), ("punch", 0.72, (0.5, 0.42))],
        tr="dip", grade="cold", dur=3.2, sfx=[("crowd", 0.3)]),
    dict(  # 2 - the kid stands up
        two_shot=True,
        img="the fight pit seen from the side: Ren on the left of the frame, body turned in profile toward the right, pushing himself up off the concrete "
            "onto one knee, torn left sleeve, blood at the corner of his mouth, one bandaged fist on the floor; Volkov on the right of the frame, body turned "
            "in profile toward the left, looming over him with his fists ready; their eyes meet across the frame",
        act="Ren pushes up off the floor onto his feet, lifts his head and narrows his eyes at Volkov",
        cam=[("pull", 0.0, (0.5, 0.55)), ("push", 0.5, (0.5, 0.42))],
        tr="whip", grade="warm", dur=3.0, sfx=[("crowd", 0.4)]),
    dict(  # 3 - the champion's punch
        two_shot=True,
        img="the fight pit seen from the side: Volkov on the right of the frame drives a straight punch that travels across the frame toward the left, "
            "his arm fully extended; Ren on the left of the frame braces his raised forearm to block it; a shockwave ring ripples between them; "
            "both bodies in profile, facing each other, neither looking at the viewer",
        act="Volkov drives a huge punch across the frame, the shockwave ring bursts and Ren slides back on his heels",
        cam=[("punch", 0.0, (0.5, 0.45)), ("shake", 0.55, (0.5, 0.45))],
        tr="flash", grade="alarm", dur=3.0, beat="reveal", sfx=[("crowd", 0.1)]),
    dict(  # 4 - insert: the kid's eye, calm
        still=True, dur=0.9, chars=REN,
        img="extreme close-up of Ren's right eye, calm and focused, the champion's huge fist reflected and growing in the pupil, "
            "the red headband across the top of the frame, dust in the air",
        cam=[("punchout", 0.0, (0.5, 0.5))], tr="cut", grade="cold"),
    dict(  # 5 - he steps inside
        two_shot=True,
        img="the fight pit seen from the side: Ren on the left of the frame steps in low toward the right, body turned in profile, fist cocked back at his hip, "
            "a crackling blue-white aura around his bandaged fist, speed lines and spiraling dust; Volkov on the right of the frame is turned toward him, "
            "off balance from his own swing, his crimson gi filling the right edge",
        act="Ren steps in low past the punch and pulls his fist back, the blue-white aura flares",
        cam=[("dutch", 0.0, (0.5, 0.45)), ("push", 0.45, (0.5, 0.4))],
        tr="zoom", grade="cold", dur=2.8, beat="build", sfx=[("crowd", 0.2)]),
    dict(  # 6 - insert: the cocked fist
        still=True, dur=0.8, chars=REN,
        img="extreme close-up of Ren's bandaged fist cocked back beside his jaw, blue-white electric aura crackling between the knuckles, "
            "sparks and dust, dark arena lights blurred behind",
        cam=[("shake", 0.0, (0.5, 0.5))], tr="cut", grade="cold"),
    dict(  # 7 - the punch lands
        two_shot=True,
        img="the fight pit seen from the side: Ren on the left of the frame has just driven his fist into Volkov's jaw on the right, body in profile, "
            "arm extended across the frame; Volkov's head snaps back toward the right edge, sweat and spit flying; a huge white impact star between "
            "their faces; the crowd frozen behind, dust blasting outward",
        act="the fist lands on the jaw and Volkov's head snaps sideways, sweat flies off his face",
        cam=[("punch", 0.0, (0.5, 0.42)), ("punchout", 0.7, (0.5, 0.45))],
        tr="flash", grade="alarm", dur=2.8, beat="reveal"),
    dict(  # 8 - insert: slow-motion replay of the hit
        still=True, dur=0.8, chars=VOLKOV,
        img="Volkov lying on his back on the concrete, head on the ground, one hand pressed to his jaw, eyes half-open, "
            "beaten and still, the blurred arena lights and paper lanterns behind him, dust in the light",
        cam=[("punchout", 0.0, (0.5, 0.5))], tr="flash", grade="replay", beat="replay"),
    dict(  # 9 - the champion down
        chars=VOLKOV,
        img="Volkov down on one knee on the concrete, head hanging low, one hand pressed to his jaw, beaten, "
            "the blurred crowd on its feet behind him, paper lanterns swinging, dust in the light",
        act="Volkov presses a hand to his jaw and his head hangs lower while the crowd roars",
        cam=[("pull", 0.0, (0.5, 0.5)), ("drift", 0.5, (0.45, 0.4))],
        tr="whip", grade="warm", dur=3.0, sfx=[("crowd", 0.0)]),
    dict(  # 10 - insert: the raised fist
        still=True, dur=0.7, chars=REN,
        img="low angle close-up of Ren's raised bandaged fist against the glowing arena lights, dust and sparks, the blurred crowd behind",
        cam=[("push", 0.0, (0.5, 0.45))], tr="cut", grade="warm"),
]

# ---------------------------------------------------------------- three narration cuts
LINES = {
    "v1": [  # fight-night commentator
        "Twelve years undefeated. Nobody has hit him.",
        "Tonight they send a kid with a torn sleeve.",
        "First punch caves the air. He does not blink.",
        "",
        "Then he steps inside. The arena goes quiet.",
        "",
        "One punch breaks twelve years of silence.",
        "",
        "Rematch. Who do you take? Tell me below.",
        "",
    ],
    "v2": [  # the kid's inner monologue
        "Everyone says he has never been hit. Everyone.",
        "My sleeve is torn. My hands will not stop shaking.",
        "That punch took the air out of the arena.",
        "",
        "But he drops his shoulder every time he swings.",
        "",
        "So I stop thinking. I step in and swing.",
        "",
        "One punch was all I needed. Rematch?",
        "",
    ],
    "v3": [  # no voice: burned captions only
        "12 YEARS. NOBODY HAS HIT HIM.",
        "TONIGHT: A KID WITH A TORN SLEEVE.",
        "FIRST PUNCH. THE AIR LEAVES.",
        "",
        "HE STOPS RUNNING.",
        "",
        "ONE PUNCH.",
        "",
        "REMATCH? YOU DECIDE.",
        "",
    ],
}

VOICE = {"v1": "marcus_deep", "v2": "marcus_young", "v3": "marcus_male"}  # v3 is never spoken

MUSIC = {
    "v1": ("aggressive anime battle trailer score, taiko drums, distorted electric guitar riff, brass stabs, rising tension into "
           "a huge impact hit, dark heroic energy"),
    "v2": ("emotional cinematic anime score, lone piano over low strings, slowly building to full orchestra and taiko drums, "
           "determined and bittersweet"),
    "v3": ("hard electronic anime fight beat, heavy drums, distorted synth bass, orchestral stabs, dark neon energy, no vocals"),
}
BPM = {"v1": 132, "v2": 96, "v3": 144}

HOOK = {"v1": "NOBODY HAS EVER HIT HIM", "v2": "EVERYONE SAYS HE CAN'T BE HIT", "v3": "12 YEARS. ZERO HITS."}
TITLE = {"v1": "Nobody Has Ever Hit Him... Until Tonight",
         "v2": "Everyone Said He Couldn't Be Hit",
         "v3": "12 Years. One Punch."}
TAGS = ("#shorts #anime #animation #fightscene #shonen #underdog #hype #animeedit #originalanimation #neon")

PALETTE = "dark neon fight arena, magenta and cyan lantern glow, cold blue shadows, hot orange dust"


def build(v: str) -> dict:
    """One reel: the shared visuals + that cut's lines (or captions) and voice."""
    scenes = []
    for base, line in zip(BASE, LINES[v]):
        s = copy.deepcopy(base)
        if v == "v3":
            if line:
                s["cap"] = line
        elif line:
            s["line"] = line
        scenes.append(s)
    return dict(
        slug=SLUGS[v], cine=True, title=TITLE[v], hook=HOOK[v], voice=VOICE[v], music=MUSIC[v], bpm=BPM[v], music_sec=40,
        palette=PALETTE, chars=CHARS, style=STYLE_FIGHT, clip_style=CLIP_FIGHT, tags=TAGS, scenes=scenes,
    )


# ---------------------------------------------------------------- covers (PIL draws the words, never the model)
THUMB_LOOK = (
    "bold anime key visual, cel-shaded 2D anime art, thick clean ink outlines, dramatic rim lighting, ultra saturated colors, "
    "dark neon arena, main subject large and centred in the middle of the frame, plain background with a soft glow, "
    "empty space at the top and bottom, no text, no letters, no numbers, no symbols"
)
THUMBS = {
    "v1": ("ONE PUNCH", "#FFE600",
           "a lean teenage fighter with spiky black hair, a red headband and a torn white gi driving a glowing fist straight at the viewer, "
           "a huge muscular champion's shocked face behind him, blue-white impact star, magenta and cyan neon arena glow"),
    "v2": ("HE CAN BE HIT", "#FFFFFF",
           "extreme close-up of a lean teenage fighter's face with spiky black hair and a red headband, calm burning eyes, a cut on his lip, "
           "a glowing blue-white fist raised in front of his chin, dark neon arena behind him"),
    "v3": ("12 YEARS. ONE PUNCH.", "#FF3B2F",
           "a huge muscular champion with a shaved head and a scar through his eyebrow knocked sideways by one punch, sweat and spit flying, "
           "the lean kid's bandaged fist in the foreground, white impact star, neon arena"),
}
FINAL_THUMB = ("b", 300)

COPY = {
    "v1": dict(
        yt_title="Nobody Has Ever Hit Him... Until Tonight",
        yt_desc=("Twelve years undefeated. One kid with a torn sleeve. Watch the first clean hit in the history of the pit.\n\n"
                 "Who takes the rematch - the kid or the champion? Tell me in the comments.\n\n"
                 "Original anime-style animation (characters, art, voice and score made from scratch - no anime footage used).\n"
                 "Subscribe for more original fight animation."),
        yt_hash="#shorts #anime #animation",
        tags=["anime fight", "underdog", "anime animation", "shonen", "fight scene", "hype edit", "original animation",
              "boxing anime", "anime short"],
        ig="Twelve years. Nobody hit him. Until a kid with a torn sleeve stepped in. Who wins the rematch?",
        ig_hash="#anime #animeart #animation #shonen #underdog #fightscene #hype #originalanimation #reels",
        pin="Champion or the kid in the rematch? Pick one.",
    ),
    "v2": dict(
        yt_title="Everyone Said He Couldn't Be Hit",
        yt_desc=("Everyone said he had never been hit. So the kid stopped thinking and stepped in.\n\n"
                 "One punch. That was all he needed. Rematch - who takes it?\n\n"
                 "Original anime-style animation (characters, art, voice and score made from scratch - no anime footage used)."),
        yt_hash="#shorts #anime #animation",
        tags=["anime monologue", "underdog story", "anime animation", "shonen", "fight scene", "motivation",
              "original animation", "anime short"],
        ig="\"He drops his shoulder every single time he swings.\" One punch was all he needed.",
        ig_hash="#anime #animeart #animation #shonen #underdog #motivation #fightscene #originalanimation #reels",
        pin="Have you ever won something nobody thought you could?",
    ),
    "v3": dict(
        yt_title="12 Years. One Punch.",
        yt_desc=("No narration. Just the fight: twelve years undefeated, one kid with a torn sleeve, one punch.\n\n"
                 "Rematch - who do you take? Comment below.\n\n"
                 "Original anime-style animation (characters, art and score made from scratch - no anime footage used)."),
        yt_hash="#shorts #anime #animation",
        tags=["anime fight no talking", "anime edit", "amv style", "anime animation", "shonen", "fight scene",
              "hype", "original animation"],
        ig="12 years undefeated. One punch. Sound off still works.",
        ig_hash="#anime #animeedit #amv #animation #shonen #fightscene #hype #originalanimation #reels",
        pin="Sound off or sound on - which version hits harder?",
    ),
}

REGISTERS = {v: dict(spec=build(v), thumb=THUMBS[v], final_thumb=FINAL_THUMB, copy=COPY[v], thumb_look=THUMB_LOOK)
             for v in SLUGS}

