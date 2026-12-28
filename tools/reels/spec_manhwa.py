"""r42 'He Died 99 Times' - an original dark-fantasy manhwa-recap short (9:16, ~27 s).

Format only was taken from the reference Short (a 25 s vertical 'manhwa explained' clip: title/duration metadata was
read with yt-dlp; NO video, audio, script, panels or characters were downloaded or copied). Story, character, script,
stills (Z-Image Turbo), clips (Wan 2.2), voice (Qwen3-TTS) and score (ACE-Step 1.5 SFT) are original and made with the
local PanelFlow tools/reels pipeline (cine.py assembly, tools/reels/run_manhwa.py runner).

Beat sheet: hook (weakest hunter dies again) -> the rule (each death steals a skill) -> power (99 deaths, 99 skills)
-> payoff (guilds kneel) -> twist (final quest: die once more) -> cliffhanger (he is taking the system with him).
"""

STYLE = (
    "dramatic Korean manhwa / webtoon panel illustration, sharp clean ink linework, painterly cel shading, rich saturated colors, "
    "cinematic chiaroscuro lighting with glowing azure and crimson magical rim light, deep shadows, detailed dark-fantasy setting, "
    "dynamic vertical 9:16 composition, no text, no letters, no numbers, no words, no speech bubbles, no watermark, no logo"
)
CLIP_STYLE = (
    "Keep exactly the same sharp manhwa illustration style, colors and composition; only the described action moves. "
    "No new characters or objects appear, no camera movement, no text, no letters, no symbols."
)

KAEL = ("Kael, a lean young hunter with messy jet-black hair, sharp dark eyes, a small scar on his left cheek, a torn ash-grey hooded "
        "cloak over dark leather armor, and a glowing azure mark on the back of his right hand")
KAEL_DAGGER = (KAEL + " holding a cracked iron dagger")

PLACE = "inside a ruined dark stone dungeon with broken pillars and drifting dust"

MANHWA = dict(
    slug="r42_manhwa_system", cine=True,
    title="He Died 99 Times... Then the System Got Scared",
    hook="HE DIED 99 TIMES",
    voice="marcus_deep",
    music=("dark epic cinematic orchestral score, low cello ostinato, pounding taiko drums, ominous choir pad, sharp brass hits, "
           "rising tension into a huge final impact, heroic and menacing, trailer music, instrumental, no vocals"),
    bpm=140, key="D Minor", music_sec=36,
    palette="deep indigo and cold azure magic light, crimson warning glow at the end, dark stone shadows",
    style=STYLE, clip_style=CLIP_STYLE, chars=KAEL,
    tags="#shorts #manhwa #anime #system #hunter #darkfantasy #recap #story #animation #levelup",
    scenes=[
        # 1 - hook: the weakest hunter dies again
        dict(img=f"wide vertical shot {PLACE}: Kael has collapsed on one knee on the cracked floor, blood at the corner of his mouth, "
                 "torn ash-grey cloak spread around him, a huge black shadow panther with glowing violet eyes stalking out of the darkness "
                 "behind him, and a floating glowing azure holographic panel of pure light with no writing hovering in front of his face, "
                 "cold blue light on his shocked face",
             act="Kael slowly lifts his head toward the glowing azure panel as its cold blue light washes over his face while the "
                 "shadow panther behind him lowers its head",
             line="The weakest hunter alive just died for the ninety-ninth time.",
             cam=[("push", 0.0, (0.5, 0.45)), ("punch", 0.68, (0.5, 0.4))], tr="dip", grade="cold", sfx=[("boom", 0.15)]),
        # 2 - the rule: each death gives the killer's skill
        dict(chars=KAEL + "; and the dying black panther crumbling to ash and glowing blue orbs in front of him",
             img="medium shot inside a ruined dark stone dungeon: Kael kneels on one knee on the cracked floor, one hand pressed flat against "
                 "his own chest, his eyes glowing bright azure, his wounds glowing blue and sealing shut; in front of him the black panther's "
                 "body is dissolving away into black ash while a river of glowing azure skill orbs and wisps of shadow smoke streams from the "
                 "crumbling panther into Kael's chest; the panther is half gone, its body breaking apart into embers and smoke, its front paw "
                 "already dissolved; Kael's arms stay against his own chest and he is not touching the panther; arcane blue sparks swirl around him, "
                 "broken pillars behind",
             act="the last of the black panther crumbles into black ash while glowing blue skill orbs and wisps of shadow smoke stream into "
                 "Kael's chest and his wounds glow shut",
             line="Every death gave him the skill of the monster that killed him.",
             cam=[("push", 0.0, (0.5, 0.45)), ("drift", 0.5, (0.46, 0.44))], tr="zoom", grade="cold", sfx=[("sparkle", 0.25), ("zap", 0.9)]),
        # 3 - power: 99 deaths, 99 skills
        dict(chars=KAEL_DAGGER,
             img=f"low angle hero shot of {KAEL_DAGGER} standing tall {PLACE}, a blazing azure aura swirling around him, a spectral black "
                 "panther and a huge ghostly horned beast rising behind his shoulders like phantom guardians, his eyes glowing bright blue, "
                 "shattered chains at his feet, blue fire and embers drifting upward, broken stone pillars",
             act="Kael raises his glowing dagger, the azure aura flares brighter and the spectral shadow beasts behind him rise up",
             line="Ninety-nine deaths later, he stood up with ninety-nine monster skills.",
             cam=[("pull", 0.0, (0.5, 0.52)), ("punch", 0.66, (0.5, 0.42))], tr="flash", grade="cold", beat="reveal",
             sfx=[("zap", 0.3), ("boom", 1.1)]),
        # 4 - payoff: the guilds kneel
        dict(chars=KAEL + "; and the guild masters are older grey-bearded men in their sixties with weathered faces, wearing ornate "
                          "gold-trimmed plate armor and jeweled crowns, clearly older and different from Kael",
             img="grand marble guild hall with towering pillars and tall narrow windows casting cold shafts of light: Kael stands alone in the "
                 "center of the hall in his torn ash-grey cloak, arms relaxed at his sides and hands empty, cold calm smirk, glowing azure "
                 "aura around him, a huge glowing blue monster core floating in the air beside his shoulder with nothing holding it; several "
                 "steps away on both sides older grey-bearded guild masters in ornate gold-trimmed plate armor and jeweled crowns kneel on "
                 "one knee facing him, heads bowed low with right fists pressed over their hearts, clearly older men in their sixties; red "
                 "banners hang between the pillars, dust motes in the light",
             act="Kael stands still with a cold smirk while the glowing monster core floats beside his shoulder and the grey-bearded guild "
                 "masters on both sides bow their heads lower",
             line="The guilds that once laughed at him now kneel at his feet.",
             cam=[("drift", 0.0, (0.42, 0.5)), ("push", 0.45, (0.5, 0.44))], tr="whip", grade="warm", beat="build", sfx=[("thud", 0.6)]),
        # 5 - twist: the system turns red
        dict(img="extreme close-up of Kael's face glowing blood red, his eyes wide with shock, a floating crimson-red holographic panel "
                 "of pure light bursting into red embers in front of him, thin red cracks spreading through the air, dark ruined stone "
                 "dungeon behind him",
             act="the crimson panel flares brighter and red embers drift upward as Kael's eyes widen and the red light pulses on his face",
             line="Then the system gave one final quest: die one more time.",
             cam=[("push", 0.0, (0.5, 0.42)), ("shake", 0.62, (0.5, 0.42))], tr="glitch", grade="alarm", beat="twist",
             sfx=[("stinger", 0.05), ("heart", 1.8)]),
        # 6 - cliffhanger: he is taking the system with him
        dict(img="low angle dramatic shot of Kael looking down at the viewer with a dangerous smirk, his eyes glowing crimson and azure, "
                 "a towering crimson holographic panel of pure light cracking like shattered glass behind him, a gigantic shadowy horned "
                 "silhouette rising from the cracks, swirling dark embers and storm clouds, his torn ash-grey cloak billowing",
             act="Kael smirks as the towering crimson panel behind him cracks wider and dark embers swirl upward",
             line="This time, the system is coming down with him.",
             cam=[("push", 0.0, (0.5, 0.46)), ("punchout", 0.7, (0.5, 0.42))], tr="flash", grade="alarm", sfx=[("boom", 0.1), ("riser", 0.0)]),
    ])

# ---------------------------------------------------------------- cover (PIL draws the words, never the model)
THUMB_LOOK = (
    "dramatic Korean manhwa / webtoon cover illustration, sharp clean ink linework, painterly cel shading, rich saturated colors, "
    "cinematic rim lighting, glowing azure and crimson magical light, deep shadows, vertical 9:16 composition, main subject large and "
    "centred in the middle of the frame, plain background with a soft glow, empty space at the top and bottom, no text, no letters, "
    "no numbers, no symbols, no speech bubbles"
)
THUMB = ("HE DIED 99 TIMES", "#00E5FF",
         "extreme close-up of Kael, a lean young hunter with messy jet-black hair and a small scar on his cheek, dangerous glowing azure "
         "eyes and a confident smirk, a floating cracked crimson-and-azure holographic panel of pure light behind him, dark indigo "
         "background with crimson embers swirling")
FINAL_THUMB = ("a", 300)

COPY = dict(
    yt_title="He Died 99 Times... Then the System Got Scared",
    yt_desc=("The weakest hunter alive just died for the ninety-ninth time. Every death gave him the skill of the monster that killed "
             "him. Then the system gave one final quest: die one more time.\n\n"
             "What do you think his final skill is? Tell me in the comments.\n\n"
             "Original manhwa-style short with music only (story, character, art and score made from scratch - no source video, "
             "existing series or narration used). AI-generated visuals and music."),
    yt_hash="#shorts #manhwa #anime",
    tags=["manhwa recap", "manhwa explained", "system manhwa", "hunter manhwa", "dark fantasy short", "manhwa style",
          "anime short", "power fantasy", "level up", "original animation", "music only"],
    common_tags=[],
    ig="He died 99 times. Every death gave him a new monster skill. Then the system gave one final quest...",
    ig_hash="#manhwa #manhwarecap #anime #darkfantasy #system #hunter #animation #reels",
    pin="Final quest: die one more time. What skill does he get on death number 100?",
)

REGISTER = dict(spec=MANHWA, thumb=THUMB, final_thumb=FINAL_THUMB, copy=COPY, thumb_look=THUMB_LOOK)


def music_only_spec() -> dict:
    """The same 6 manhwa stills cut as a music-only short: no narration, no sound effects, burned word-by-word
    captions carry the lines, the ACE-Step 1.5 score is the whole soundtrack (cine.py `cap` scenes, stills only)."""
    import copy
    s = copy.deepcopy(MANHWA)
    durs = (4.3, 4.1, 4.9, 4.5, 4.5, 3.7)
    for sc, dur in zip(s["scenes"], durs):
        sc["cap"] = sc.pop("line")
        sc["dur"] = dur
        sc.pop("sfx", None)
        sc.pop("beat", None)
    s["variant"] = "music_only"
    return s
