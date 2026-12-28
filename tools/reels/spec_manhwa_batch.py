"""10 original manhwa-style music-only Shorts (r43-r52) for tools/reels/run_manhwa_batch.py.

Pictures: Meta AI (Imagine) through PanelFlow's Universal Web AI Browser Bridge (/api/browser-bridge) — 5 stills per short.
Music: ACE-Step 1.5 SFT via engine/audio/providers/ace_step.py — a powerful, tense, story-tailored score per short.
Assembly: tools/reels/cine.py (stills only, beat-synced cuts, camera moves, transitions, grades, -14 LUFS; no narration, no captions, no SFX).
Every story, character and script is original; nothing is copied from an existing series.
"""
from __future__ import annotations

PROMPT_STYLE = (
    "dramatic Korean manhwa webtoon panel illustration, sharp clean ink linework, painterly cel shading, rich saturated colors, "
    "cinematic dramatic lighting, deep shadows, vertical 9:16 composition, no text, no letters, no numbers, no speech bubbles, "
    "no watermark, no logo"
)

PALETTE_COMMON = "deep shadows with glowing magical rim light"
STYLE = PROMPT_STYLE
CLIP_STYLE = "Keep the same manhwa illustration style, colors and composition; no text, no letters, no symbols."


KEYVIS_STYLE = (
    "dramatic anime key visual illustration, sharp clean ink linework, painterly cel shading, rich saturated colors, cinematic dramatic "
    "lighting, deep shadows, vertical 9:16 composition, single full-bleed painted frame, no text, no letters, no numbers, no speech "
    "bubbles, no white boxes, no panel borders, no manga page gutters, no watermark, no logo"
)


def _sc(prompt: str, dur: float, cam: list, tr: str, grade: str, style: str | None = None) -> dict:
    return dict(img=f"{prompt} {style or PROMPT_STYLE}", act="slow breathing motion and drifting embers", dur=dur, cam=cam, tr=tr, grade=grade)


def _spec(slug, title, hook, music, bpm, key, chars, scenes, thumb, copy, palette=PALETTE_COMMON) -> dict:
    return dict(
        slug=slug, cine=True, title=title, hook=hook, voice="marcus_deep", music=music, bpm=bpm, key=key, music_sec=36,
        palette=palette, style=STYLE, clip_style=CLIP_STYLE, chars=chars,
        tags="#shorts #manhwa #anime #darkfantasy #system #hunter #recap #story #music", scenes=scenes,
        thumb=thumb, copy=copy,
    )


C = 0.63  # second camera setup start (fraction of the shot)

# ---------------------------------------------------------------- 1. r43 - The Regressor
RYU = ("Ryu, a battle-worn swordsman with messy white hair, a vertical scar over his left eye, a long black coat with silver "
       "embroidery and a crimson scarf")
SPECS = []

SPECS.append(_spec(
    slug="r43_mh_regressor",
    title="He Regressed 1,000 Times... And The Demon King Remembered",
    hook="HE REGRESSED 1000 TIMES",
    music=("powerful tense cinematic orchestral trailer score, relentless ticking clock percussion, dark low cello ostinato, pounding "
           "taiko war drums, ominous wordless choir pad, sharp brass swells, rising tension into a huge explosive final impact, "
           "instrumental, no lyrics, no lead vocals"),
    bpm=132, key="D Minor",
    chars=RYU,
    scenes=[
        _sc(f"wide vertical shot of a ruined dawn battlefield: {RYU} kneels on one knee gripping a chipped longsword planted in the "
            f"mud, torn banners and fallen armored soldiers around him, a colossal horned demon king with burning crimson eyes standing "
            f"far away in black smoke, cold grey-blue sky",
            4.8, [("push", 0.0, (0.5, 0.45)), ("punch", 0.68, (0.5, 0.42))], "dip", "cold"),
        _sc(f"medium shot of {RYU} waking up inside a candle-lit stone chamber, one hand pressed to his chest, a glowing azure "
            f"clock-like magic ring of light floating behind him, warm candlelight and floating dust",
            4.8, [("drift", 0.0, (0.44, 0.46)), ("push", 0.5, (0.5, 0.44))], "zoom", "warm"),
        _sc(f"extreme close-up of the face of {RYU}, his eyes snapping open and glowing bright azure, a thin ghostly blue ring of "
            f"clock light reflected in his pupils, dark stone chamber behind him",
            4.8, [("push", 0.0, (0.5, 0.4)), ("shake", 0.66, (0.5, 0.4))], "glitch", "cold"),
        _sc(f"wide shot of a vast black-stone throne hall lit by crimson fire: {RYU} stands small with his back to the viewer facing a "
            f"gigantic horned demon king seated on an obsidian throne, the demon king leaning forward with a knowing sharp-toothed "
            f"smile and pointing a clawed finger at him, red banners hanging between pillars",
            5.2, [("drift", 0.0, (0.42, 0.5)), ("punch", 0.6, (0.5, 0.4))], "flash", "alarm"),
        _sc(f"close-up of the massive horned face of the demon king with glowing crimson eyes and a sharp-toothed smile, holding up a "
            f"glowing red hourglass in one clawed hand, {RYU} seen from behind in the lower foreground",
            5.2, [("push", 0.0, (0.5, 0.4)), ("punchout", 0.68, (0.5, 0.4))], "flash", "alarm"),
    ],
    thumb=dict(scene=5, lines=["HE REGRESSED", "1000 TIMES"], colors=["#FFFFFF", "#FFD400"], y=120),
    copy=dict(
        yt_title="He Regressed 1,000 Times... And The Demon King Remembered Too",
        yt_desc=("Ryu died on the battlefield and woke up in the past again. He has lived this same day a thousand times. But this time "
                 "the demon king smiles and points at him first - because the demon king remembers every loop too.\n\n"
                 "Original manhwa-style short with music only (story, character, art and score made from scratch). AI-generated visuals and music.\n\n"
                 "#shorts #manhwa #anime"),
        tags=["manhwa recap", "manhwa explained", "regression manhwa", "demon king", "system manhwa", "dark fantasy short", "manhwa style",
              "anime short", "power fantasy", "original animation", "music only"],
        ig="He regressed 1,000 times to save the world. Then the demon king smiled... he remembered too.",
        ig_hash="#manhwa #manhwarecap #anime #darkfantasy #regression #demonking #animation #reels",
        pin="If the demon king remembers every loop, can Ryu ever win?",
    ),
))

# ---------------------------------------------------------------- 2. r44 - Born With 0 Mana
SORA = ("Sora, a frail teenage boy with messy silver hair, pale skin, grey eyes, a worn white academy uniform with a cracked blue "
        "emblem and a faint cracked-glass glow around his right hand")
SPECS.append(_spec(
    slug="r44_mh_zero_mana",
    title="He Was Born With 0 Mana... So Magic Started Disappearing",
    hook="0 MANA",
    music=("powerful tense dark fantasy score, eerie delicate piano notes over a deep pulsing synth bass, rising string tremolo, "
           "glassy crystalline chimes, ominous wordless choir pad, sudden brass hit and huge final impact, instrumental, no lyrics"),
    bpm=128, key="F Minor",
    chars=SORA,
    scenes=[
        _sc(f"wide vertical shot of a grand magic academy arena: {SORA} stands alone in the center in his worn white uniform, a small "
            f"cracked crystal measuring orb on a stone pedestal in front of him glowing dark grey, rows of students in blue robes "
            f"laughing and pointing at him, cold blue banners",
            4.8, [("push", 0.0, (0.5, 0.46)), ("drift", 0.66, (0.54, 0.46))], "dip", "cold"),
        _sc(f"extreme close-up of the cracked crystal orb on the stone pedestal turning black and crumbling into black sand, {SORA} "
            f"behind it with wide grey eyes reflecting the dying blue light, blue sparks fading into dust",
            4.8, [("push", 0.0, (0.5, 0.44)), ("shake", 0.62, (0.5, 0.44))], "zoom", "cold"),
        _sc(f"medium shot of {SORA} raising his right hand: streams of blue and violet magical light are pulled out of the air and "
            f"flow into his glowing palm, floating sparks and torn pages swirling around him, surprised face, academy courtyard behind",
            5.2, [("pull", 0.0, (0.5, 0.48)), ("punch", 0.66, (0.5, 0.42))], "flash", "cold"),
        _sc(f"wide shot of a grand academy dais: several stern older academy masters in ornate blue-and-gold robes recoil in shock, "
            f"their floating glowing spell circles dissolving into smoke above them; {SORA} stands small below them in the foreground",
            5.2, [("drift", 0.0, (0.44, 0.52)), ("push", 0.52, (0.5, 0.42))], "whip", "cold"),
        _sc(f"close-up of {SORA} with a calm cold expression, one eye glowing bright azure, a single dying blue spark floating above his "
            f"open palm; behind him the colossal stone statue of the academy founder is crumbling to dust, blue mist",
            5.2, [("push", 0.0, (0.5, 0.42)), ("punchout", 0.66, (0.5, 0.4))], "flash", "alarm"),
    ],
    thumb=dict(scene=5, lines=["0 MANA"], colors=["#00E5FF"], y=170),
    copy=dict(
        yt_title="He Was Born With 0 Mana... So Magic Started Disappearing",
        yt_desc=("Every child in the magic academy is born with mana. Sora was born with zero. The crystal orb turned black - and then "
                 "every spell in the academy started dissolving into his hand.\n\n"
                 "Original manhwa-style short with music only (story, character, art and score made from scratch). AI-generated visuals and music.\n\n"
                 "#shorts #manhwa #anime"),
        tags=["manhwa recap", "manhwa explained", "zero mana", "magic academy", "system manhwa", "dark fantasy short", "manhwa style",
              "anime short", "power fantasy", "original animation", "music only"],
        ig="Born with 0 mana. Then the academy's magic started disappearing into his hand.",
        ig_hash="#manhwa #manhwarecap #anime #zeromana #magicacademy #darkfantasy #animation #reels",
        pin="If he absorbs all magic, what happens to the world?",
    ),
))

# ---------------------------------------------------------------- 3. r45 - The Dungeon Called Him Father
DAIN = ("Dain, a lone young dungeon diver with messy dark brown hair, goggles pushed up on his forehead, a worn olive-green explorer "
        "coat, a leather satchel and a small lantern glowing warm amber")
SPECS.append(_spec(
    slug="r45_mh_dungeon_father",
    title="The Deepest Dungeon Called Him Father",
    hook="THE DUNGEON SPOKE",
    music=("powerful tense dark cavern epic score, deep ancient horn calls, slow heartbeat-like war drums, low wordless choir drone, "
           "rising string tremolo, thunderous brass swells into a massive final impact, instrumental, no lyrics"),
    bpm=120, key="C Minor",
    chars=DAIN,
    scenes=[
        _sc(f"wide vertical shot of a colossal dark underground cavern: a gigantic beating crimson heart made of stone and roots hangs "
            f"from the ceiling, {DAIN} stands tiny on a narrow stone ledge holding his amber lantern and looking up, glowing blue "
            f"mushrooms and floating dust",
            4.8, [("push", 0.0, (0.5, 0.42)), ("drift", 0.66, (0.48, 0.44))], "dip", "cold"),
        _sc(f"medium shot of {DAIN} kneeling and pressing his open palm flat against a glowing root-covered cavern wall, his amber "
            f"lantern beside him, luminous blue veins of light spreading from his hand across the wall and floor",
            4.8, [("drift", 0.0, (0.46, 0.48)), ("push", 0.5, (0.5, 0.44))], "zoom", "warm"),
        _sc(f"extreme close-up of {DAIN}'s face lit by red and blue glow, goggles on his forehead, eyes wide in shock; behind him in the "
            f"darkness a huge ancient spectral dragon eye slowly opens",
            4.8, [("push", 0.0, (0.5, 0.42)), ("shake", 0.64, (0.5, 0.42))], "glitch", "cold"),
        _sc(f"wide shot of a vast red-lit cavern: ranks of dungeon monsters - armored kobolds, giant spiders and stone golems - bow low "
            f"toward tiny {DAIN}, a glowing golden dungeon core floating above his open palm, crimson light beams from above",
            5.2, [("drift", 0.0, (0.42, 0.5)), ("punch", 0.62, (0.5, 0.42))], "flash", "alarm"),
        _sc(f"low angle shot of a colossal ancient stone dragon head emerging from the cavern wall, its eyes glowing amber, mouth slowly "
            f"opening to reveal a golden glowing core chamber; {DAIN} stands on the stone path in front of it, tiny in the foreground",
            5.2, [("push", 0.0, (0.5, 0.44)), ("punchout", 0.68, (0.5, 0.42))], "flash", "alarm"),
    ],
    thumb=dict(scene=5, lines=["THE DUNGEON", "CALLED HIM DAD"], colors=["#FFFFFF", "#FFD400"], y=110),
    copy=dict(
        yt_title="The Deepest Dungeon Called Him Father",
        yt_desc=("Dain was only a dungeon diver until he touched the deepest wall - and it had a heartbeat. The ancient dragon sealed "
                 "inside opened its eyes and called him father, and every monster in the abyss bowed.\n\n"
                 "Original manhwa-style short with music only (story, character, art and score made from scratch). AI-generated visuals and music.\n\n"
                 "#shorts #manhwa #anime"),
        tags=["manhwa recap", "manhwa explained", "dungeon manhwa", "dragon", "system manhwa", "dark fantasy short", "manhwa style",
              "anime short", "power fantasy", "original animation", "music only"],
        ig="The deepest dungeon has a heartbeat. And it called him father.",
        ig_hash="#manhwa #manhwarecap #anime #dungeon #dragon #darkfantasy #animation #reels",
        pin="What did the dungeon mean by 'father'?",
    ),
))

# ---------------------------------------------------------------- 4. r46 - Forged From A Dead God
BRAM = ("Bram, a broad-shouldered middle-aged blacksmith with a thick braided grey beard, a soot-stained leather apron over huge "
        "scarred arms, one milky blind eye and a heavy forging hammer")
SPECS.append(_spec(
    slug="r46_mh_godforge",
    title="He Forged A Weapon From A Dead God",
    hook="A DEAD GOD'S SWORD",
    music=("powerful tense epic forge score, rhythmic hammer-on-anvil percussion, heavy low brass, pounding war drums, dark wordless "
           "male choir chant pad, heroic brass stabs rising into a thunderous final impact, instrumental, no lyrics"),
    bpm=138, key="G Minor",
    chars=BRAM,
    scenes=[
        _sc(f"wide vertical shot of a fiery volcanic forge cavern: {BRAM} hammers a colossal glowing golden blade on a massive anvil, "
            f"orange sparks exploding; the huge dead stone corpse of a four-armed god is half-buried in the cavern wall behind him",
            4.8, [("push", 0.0, (0.5, 0.46)), ("punch", 0.68, (0.5, 0.42))], "dip", "warm"),
        _sc(f"close-up of {BRAM}'s scarred face with his braided grey beard and milky blind eye lit by orange forge fire, hammer raised, "
            f"fierce determined expression, glowing embers flying past",
            4.8, [("push", 0.0, (0.5, 0.42)), ("drift", 0.64, (0.46, 0.42))], "zoom", "warm"),
        _sc(f"wide shot of a grand royal court: {BRAM} stands humbly in the center holding a massive wrapped golden blade; richly dressed "
            f"nobles in fur collars laugh and point at him, the king sits on a distant throne looking away, warm golden light",
            4.8, [("drift", 0.0, (0.44, 0.5)), ("push", 0.52, (0.5, 0.42))], "whip", "warm"),
        _sc(f"wide dramatic shot of a ruined temple courtyard under storm clouds: {BRAM} stands beside the giant golden god-forged blade "
            f"thrust into the ground, blinding golden lightning radiating from it; a colossal four-armed god of light descends from the "
            f"clouds and extends one open hand toward the blade",
            5.2, [("pull", 0.0, (0.5, 0.5)), ("punch", 0.62, (0.5, 0.4))], "flash", "cold"),
        _sc(f"close-up of {BRAM} gripping his hammer with a grim smile, his blind eye now glowing bright gold; behind him the giant golden "
            f"fingers of the god close around the glowing blade, storm clouds and gold lightning",
            5.2, [("push", 0.0, (0.5, 0.42)), ("punchout", 0.68, (0.5, 0.4))], "flash", "warm"),
    ],
    thumb=dict(scene=5, lines=["FORGED", "FROM A GOD"], colors=["#FFFFFF", "#FFD400"], y=120),
    copy=dict(
        yt_title="He Forged A Weapon From A Dead God",
        yt_desc=("The nobles laughed when Bram forged a sword from the corpse of a dead god. Then the god of light came down from the "
                 "storm and reached out his hand. He did not come to bless the blade.\n\n"
                 "Original manhwa-style short with music only (story, character, art and score made from scratch). AI-generated visuals and music.\n\n"
                 "#shorts #manhwa #anime"),
        tags=["manhwa recap", "manhwa explained", "blacksmith", "god of light", "system manhwa", "dark fantasy short", "manhwa style",
              "anime short", "power fantasy", "original animation", "music only"],
        ig="He forged a sword from a dead god. Then the god of light came down to claim it.",
        ig_hash="#manhwa #manhwarecap #anime #blacksmith #deadgod #darkfantasy #animation #reels",
        pin="Did the god come to take the sword... or to be killed by it?",
    ),
))

# ---------------------------------------------------------------- 5. r47 - His Summon Was A Little Girl
REN = ("Ren, a thin nervous young summoner with messy chestnut hair, round glasses, a patched navy academy robe with a silver star "
       "pin, holding an old leather-bound summoning book")
GIRL = ("a tiny pale little girl with long silver hair, big empty white eyes and a black lace dress")
SPECS.append(_spec(
    slug="r47_mh_summon_girl",
    title="His Summon Was A Little Girl... Then She Opened Her Eyes",
    hook="SHE OPENED HER EYES",
    music=("powerful tense dark fantasy score, haunting music box melody over deep pulsing synth bass, staccato strings, sinister "
           "wordless children's choir pad, ticking percussion, huge riser into a massive bass drop impact, instrumental, no lyrics"),
    bpm=126, key="E Minor",
    chars=REN + "; " + GIRL,
    scenes=[
        _sc(f"wide vertical shot of a candle-lit academy summoning hall: {REN} stands inside a glowing violet summoning circle on the "
            f"floor, rows of blue-robed students laughing in the background; {GIRL} stands tiny in the center of the circle with her "
            f"back to the viewer, black butterflies circling her",
            4.8, [("push", 0.0, (0.5, 0.46)), ("drift", 0.64, (0.48, 0.44))], "dip", "cold"),
        _sc(f"medium shot of {GIRL} standing calmly inside the glowing violet magic circle, small black butterflies swirling around her, "
            f"{REN} behind her with his summoning book and a shocked face, candles bending away",
            4.8, [("drift", 0.0, (0.44, 0.48)), ("push", 0.5, (0.5, 0.44))], "zoom", "cold"),
        _sc(f"extreme close-up of {GIRL}'s pale face: one eye suddenly glowing deep crimson with dark runes floating in it, violet and "
            f"red light on her silver hair, black butterflies frozen mid-air",
            4.8, [("push", 0.0, (0.5, 0.42)), ("shake", 0.64, (0.5, 0.42))], "glitch", "alarm"),
        _sc(f"wide shot of the grand summoning hall frozen in horror: blue-robed students falling to their knees, an old headmaster's "
            f"golden staff shattering into shards, black feathers filling the air, {REN} standing in the center behind {GIRL}",
            5.2, [("drift", 0.0, (0.44, 0.5)), ("punch", 0.62, (0.5, 0.42))], "whip", "alarm"),
        _sc(f"low angle shot of {GIRL} raising one small hand, a gigantic throne of black thorns and crimson eyes rising from the floor "
            f"behind her; {REN} stands beside her holding his book, violet storm light",
            5.2, [("push", 0.0, (0.5, 0.44)), ("punchout", 0.68, (0.5, 0.42))], "flash", "alarm"),
    ],
    thumb=dict(scene=5, lines=["SHE OPENED", "HER EYES"], colors=["#FFFFFF", "#FF3B3B"], y=120),
    copy=dict(
        yt_title="His Summon Was A Little Girl... Then She Opened Her Eyes",
        yt_desc=("Everyone at the academy summoned a beast. Ren summoned a tiny pale girl in a black lace dress. The whole hall laughed - "
                 "until she opened one eye.\n\n"
                 "Original manhwa-style short with music only (story, character, art and score made from scratch). AI-generated visuals and music.\n\n"
                 "#shorts #manhwa #anime"),
        tags=["manhwa recap", "manhwa explained", "summoner", "dark fantasy short", "system manhwa", "manhwa style", "anime short",
              "power fantasy", "original animation", "music only"],
        ig="Everyone summoned a beast. He summoned a little girl in black. Then she opened her eyes.",
        ig_hash="#manhwa #manhwarecap #anime #summoner #darkfantasy #animation #reels #music",
        pin="Who - or what - did Ren really summon?",
    ),
))

# ---------------------------------------------------------------- 6. r48 - The Plague Doctor Healed Monsters
VIKTOR = ("Viktor, a gaunt plague doctor in a worn brown leather coat, a cracked white beaked mask, round brass goggles glowing "
          "amber, a leather satchel of green vials and a gnarled wooden cane")
SPECS.append(_spec(
    slug="r48_mh_plague_doctor",
    title="He Healed Monsters... So The Undead King Came Back",
    hook="THE DEAD CAME BACK",
    music=("powerful tense gothic horror orchestral score, deep funeral organ chords, slow tolling low bell, marching war drums, raspy "
           "low string ostinato, ominous wordless choir swells, doom brass hit and huge final impact, instrumental, no lyrics"),
    bpm=116, key="D Minor",
    chars=VIKTOR,
    scenes=[
        _sc(f"wide vertical shot of a foggy cobblestone alley at night: {VIKTOR} kneels beside a huge wounded green wolf-like monster "
            f"wrapping healing bandages around its leg, soft green mist glowing from his open palm, torch-bearing townsfolk approaching in "
            f"the distant background, cold blue fog",
            4.8, [("push", 0.0, (0.5, 0.46)), ("drift", 0.64, (0.46, 0.46))], "dip", "cold"),
        _sc(f"close-up of {VIKTOR}'s cracked white beaked mask and glowing amber goggles as bright green healing mist streams from his "
            f"gloved palm into the chest of a small frightened goblin, green light on his coat",
            4.8, [("push", 0.0, (0.5, 0.42)), ("shake", 0.62, (0.5, 0.42))], "zoom", "cold"),
        _sc(f"wide shot of a town square at night: an angry mob of villagers in brown coats carrying torches and pitchforks surrounds a "
            f"burning wooden bonfire, exactly one plague doctor, {VIKTOR}, stands alone at the lower right edge in the shadows watching them, "
            f"seen from behind, orange firelight and black smoke, full-bleed edge-to-edge illustration, no white border, no frame, no margin",
            4.8, [("drift", 0.0, (0.44, 0.5)), ("push", 0.52, (0.5, 0.44))], "whip", "warm"),
        _sc(f"wide shot of a vast underground crypt: {VIKTOR} stands at the head of an enormous open stone sarcophagus as a tall crowned "
            f"undead king in black armor rises from it with green crown fire, rows of glowing green-eyed skeletons kneel in the dark",
            5.2, [("pull", 0.0, (0.5, 0.5)), ("punch", 0.62, (0.5, 0.42))], "flash", "cold"),
        _sc(f"vertical shot inside a vast dark crypt lit by green fire: exactly one plague doctor, {VIKTOR}, kneels in the lower-left "
            f"foreground bowing his head low and leaning on his gnarled wooden cane, his back half-turned to the viewer; in the upper right "
            f"looms the giant crowned skull face of the undead king with green fire burning in one eye socket, extending one gaunt hand toward "
            f"him, green rim light and drifting embers, full-bleed edge-to-edge illustration, no white border, no frame, no margin",
            5.2, [("push", 0.0, (0.5, 0.42)), ("punchout", 0.68, (0.5, 0.4))], "flash", "alarm"),
    ],
    thumb=dict(scene=5, lines=["HE HEALED", "MONSTERS"], colors=["#7CFF5A", "#FFFFFF"], y=120),
    copy=dict(
        yt_title="He Healed Monsters... So The Undead King Came Back",
        yt_desc=("The town burned him out because Viktor healed monsters. So he went down to the crypt and healed the one thing the town "
                 "should have feared - the crowned skeleton in the black armor.\n\n"
                 "Original manhwa-style short with music only (story, character, art and score made from scratch). AI-generated visuals and music.\n\n"
                 "#shorts #manhwa #anime"),
        tags=["manhwa recap", "manhwa explained", "plague doctor", "undead king", "necromancer", "dark fantasy short", "manhwa style",
              "anime short", "power fantasy", "original animation", "music only"],
        ig="They burned him for healing monsters. So he brought the Undead King back.",
        ig_hash="#manhwa #manhwarecap #anime #plaguedoctor #undeadking #darkfantasy #animation #reels",
        pin="Should Viktor have saved the town instead?",
    ),
))

# ---------------------------------------------------------------- 7. r49 - He Sold His Shadow
EVAN = ("Evan, a desperate young merchant's son with slicked-back black hair, a sharp pale face and a long dark green coat with a gold "
        "collar")
SHADOW_EVAN = "a perfectly flat pitch-black shadow copy of Evan with glowing white eyes"
SPECS.append(_spec(
    slug="r49_mh_sold_shadow",
    title="He Sold His Shadow... Then It Took His Life",
    hook="HE SOLD HIS SHADOW",
    music=("powerful tense dark mystery thriller score, whispering wordless choir pad, ticking pizzicato strings, deep sub bass pulses, "
           "eerie high violin tension, sharp brass stabs rising into a sudden huge final impact, instrumental, no lyrics"),
    bpm=130, key="E Minor",
    chars=EVAN + "; " + SHADOW_EVAN,
    scenes=[
        _sc(f"wide vertical shot of a rainy midnight canal market lit by violet lanterns: {EVAN} stands before a floating hooded shadow "
            f"broker above a black mirror, a glowing violet contract scroll between them, Evan's thin black shadow stretched "
            f"separately along the wet stone wall behind him",
            4.8, [("push", 0.0, (0.5, 0.46)), ("drift", 0.64, (0.46, 0.46))], "dip", "cold"),
        _sc(f"close-up of {EVAN}'s pale hand signing a glowing violet parchment with a quill made of black smoke, his face lit violet "
            f"from below, a tiny drop of blood on the parchment, rain streaks around",
            4.8, [("push", 0.0, (0.5, 0.44)), ("shake", 0.62, (0.5, 0.44))], "zoom", "cold"),
        _sc(f"medium shot of {EVAN} grinning as he steps through a warm candle-lit tavern doorway, but {SHADOW_EVAN} stands inside the "
            f"doorway blocking him, warm golden interior light against the dark rain outside",
            4.8, [("drift", 0.0, (0.44, 0.5)), ("push", 0.52, (0.5, 0.42))], "glitch", "warm"),
        _sc(f"wide shot inside a warm family house at night: a middle-aged father, a mother and a little sister sit at a dinner table looking "
            f"terrified at exactly one young man sitting in the son's chair - a flat pitch-black shadow silhouette with two glowing white eyes "
            f"wearing a dark green coat with a gold collar; on the left a rain-streaked window, and outside the glass the real Evan, a young man "
            f"with slicked-back black hair in a dark green coat with a gold collar, presses both hands against the window, unseen by them, "
            f"warm lamp light mixed with cold blue night light",
            5.2, [("drift", 0.0, (0.42, 0.5)), ("punch", 0.62, (0.5, 0.42))], "whip", "warm"),
        _sc(f"close-up of {EVAN}'s hand pressed against the rainy window, his arm and body turning into flat black shadow with two glowing "
            f"white eyes, his terrified face reflected in the wet glass",
            5.2, [("push", 0.0, (0.5, 0.42)), ("punchout", 0.68, (0.5, 0.4))], "flash", "alarm"),
    ],
    thumb=dict(scene=3, lines=["HE SOLD HIS", "SHADOW"], colors=["#FFFFFF", "#C77DFF"], y=24),
    copy=dict(
        yt_title="He Sold His Shadow... Then It Took His Life",
        yt_desc=("Evan signed a contract with the shadow broker for one wish. The next night he came home - and his own shadow was "
                 "already sitting at the family table.\n\n"
                 "Original manhwa-style short with music only (story, character, art and score made from scratch). AI-generated visuals and music.\n\n"
                 "#shorts #manhwa #anime"),
        tags=["manhwa recap", "manhwa explained", "shadow", "dark fantasy short", "system manhwa", "manhwa style", "anime short",
              "power fantasy", "thriller", "original animation", "music only"],
        ig="He sold his shadow for power. Then his shadow went home to his family.",
        ig_hash="#manhwa #manhwarecap #anime #shadow #darkfantasy #thriller #animation #reels",
        pin="If the shadow is living his life, where does Evan go?",
    ),
))

# ---------------------------------------------------------------- 8. r50 - The Chosen One Couldn't Draw His Sword
CEDRIC = ("Cedric, a chubby clumsy young squire with short sandy-brown hair, freckles, oversized dented silver armor, a red-and-gold "
          "royal tabard and a huge holy greatsword strapped to his back")
SPECS.append(_spec(
    slug="r50_mh_chosen_sword",
    title="The Chosen One Couldn't Draw His Sword",
    hook="HE COULDN'T DRAW IT",
    music=("powerful tense heroic orchestral score, relentless string ostinato, pounding war drums, dark low brass building pressure, "
           "soaring wordless choir, a heroic brass fanfare cutting through the tension into a huge climactic final hit, instrumental, "
           "no lyrics"),
    bpm=144, key="D Minor",
    chars=CEDRIC,
    scenes=[
        _sc(f"wide vertical shot of a bright royal tournament arena: {CEDRIC} in oversized dented silver armor strains to pull a huge "
            f"glowing holy greatsword from a stone pedestal, face red and sweat flying; rows of knights in white armor laugh from the "
            f"stands, golden daylight",
            4.8, [("push", 0.0, (0.5, 0.46)), ("drift", 0.64, (0.46, 0.46))], "dip", "warm"),
        _sc(f"close-up of {CEDRIC}'s freckled face red with effort, teeth clenched, gripping the greatsword hilt with both hands, the "
            f"blade refusing to glow, laughing knights blurred behind him",
            4.8, [("push", 0.0, (0.5, 0.42)), ("shake", 0.62, (0.5, 0.42))], "zoom", "warm"),
        _sc(f"wide dramatic shot of a city gate at dusk: a wall of huge black-furred ogres and a giant horned war troll smash through "
            f"the gate, armored knights fleeing; {CEDRIC} stands small alone in front of the charging monsters, the holy sword on his back",
            4.8, [("drift", 0.0, (0.44, 0.52)), ("push", 0.52, (0.5, 0.42))], "whip", "cold"),
        _sc(f"close-up of the holy greatsword blazing with white-gold fire in {CEDRIC}'s raised hand, his eyes glowing bright gold, "
            f"confident fierce smile, dark stormy sky behind him",
            5.2, [("push", 0.0, (0.5, 0.42)), ("punch", 0.62, (0.5, 0.42))], "flash", "warm"),
        _sc(f"low angle epic shot of {CEDRIC} in oversized armor mid-swing with the blazing holy greatsword, a colossal wave of golden "
            f"fire cutting through a dark army of black-furred ogres, the giant horned troll falling in the background",
            5.2, [("push", 0.0, (0.5, 0.44)), ("punchout", 0.68, (0.5, 0.42))], "flash", "warm"),
    ],
    thumb=dict(scene=4, lines=["HE COULDN'T", "DRAW IT"], colors=["#FFFFFF", "#FFD400"], y=120),
    copy=dict(
        yt_title="The Chosen One Couldn't Draw His Sword",
        yt_desc=("Everyone laughed at Cedric when the holy sword refused to come out of the stone for him. Then the ogre army broke "
                 "through the gate, and the sword spoke to him.\n\n"
                 "Original manhwa-style short with music only (story, character, art and score made from scratch). AI-generated visuals and music.\n\n"
                 "#shorts #manhwa #anime"),
        tags=["manhwa recap", "manhwa explained", "chosen one", "holy sword", "dark fantasy short", "system manhwa", "manhwa style",
              "anime short", "power fantasy", "original animation", "music only"],
        ig="The chosen one couldn't draw his sword. Then the ogres came.",
        ig_hash="#manhwa #manhwarecap #anime #chosenone #holysword #darkfantasy #animation #reels",
        pin="Why did the sword wait until the monsters arrived?",
    ),
))

# ---------------------------------------------------------------- 9. r51 - 1 Second To Live For 10 Years
TARO = ("Taro, a tired slim young man with messy charcoal hair, dark circles under his eyes and a plain grey hoodie, with a small "
        "floating glowing red hourglass-shaped rune hovering above his head")
SPECS.append(_spec(
    slug="r51_mh_one_second",
    title="He Had 1 Second To Live... For 10 Years",
    hook="1 SECOND TO LIVE",
    music=("powerful tense time-thriller score, relentless ticking clock percussion, pulsing dark synth bass, rising string ostinato, "
           "low brass swells, ticking clockwork rhythm building into a huge shattering final impact, instrumental, no lyrics"),
    bpm=136, key="A Minor",
    chars=TARO,
    scenes=[
        _sc(f"wide vertical shot of a busy city street at golden hour: {TARO} stands perfectly still in the center of the crowd "
            f"staring upward, a small glowing red hourglass-shaped rune hovering above his head; blurred pedestrians walk past him, "
            f"soft warm sunset light",
            4.8, [("push", 0.0, (0.5, 0.44)), ("drift", 0.64, (0.46, 0.44))], "dip", "cold"),
        _sc(f"close-up of {TARO}'s exhausted face with dark circles under his wide eyes, red rune light reflected on his skin, "
            f"the glowing red hourglass rune floating just above his messy hair, blurred city lights behind him at night",
            4.8, [("push", 0.0, (0.5, 0.42)), ("shake", 0.62, (0.5, 0.42))], "zoom", "cold", style=KEYVIS_STYLE),
        _sc(f"wide shot of a collapsing highway accident frozen in time: cars suspended in mid-air, shattered glass and debris hanging "
            f"motionless, {TARO} walks calmly through the middle of it with his hands in his hoodie pocket, red rune glowing above him",
            5.2, [("drift", 0.0, (0.44, 0.52)), ("push", 0.52, (0.5, 0.44))], "glitch", "cold"),
        _sc(f"medium dramatic shot on a rooftop at night: {TARO} stands facing a towering hooded grim reaper made of black smoke "
            f"holding a huge silver scythe, the small red rune cracking between them, storm clouds and lightning",
            5.2, [("push", 0.0, (0.5, 0.46)), ("punch", 0.62, (0.5, 0.42))], "flash", "alarm"),
        _sc(f"{TARO} stands in the lower left foreground with a tired relieved smile, the glowing red hourglass rune shattering into bright "
            f"red crystal shards above his head; behind him on the right the tall hooded grim reaper made of black smoke kneels on one knee "
            f"with his head bowed, red light filling the dark rooftop, storm clouds and lightning",
            5.2, [("push", 0.0, (0.5, 0.42)), ("punchout", 0.68, (0.5, 0.4))], "flash", "alarm", style=KEYVIS_STYLE),
    ],
    thumb=dict(scene=4, lines=["1 SECOND", "TO LIVE"], colors=["#FF3B3B", "#FFFFFF"], y=120),
    copy=dict(
        yt_title="He Had 1 Second To Live... For 10 Years",
        yt_desc=("Taro's death rune was stuck at one second for ten years. Everyone else with a rune died on time. When his finally "
                 "cracked, even death knelt.\n\n"
                 "Original manhwa-style short with music only (story, character, art and score made from scratch). AI-generated visuals and music.\n\n"
                 "#shorts #manhwa #anime"),
        tags=["manhwa recap", "manhwa explained", "countdown", "grim reaper", "system manhwa", "dark fantasy short", "manhwa style",
              "anime short", "power fantasy", "original animation", "music only"],
        ig="His timer said 1 second left. It stayed like that for 10 years.",
        ig_hash="#manhwa #manhwarecap #anime #countdown #grimreaper #darkfantasy #animation #reels",
        pin="What would you do with 10 extra years of one second?",
    ),
))

# ---------------------------------------------------------------- 10. r52 - The Last Dragon Egg Hatched A Human
ARIA = ("Aria, a young female knight with a short dark-blue bob, steel pauldrons over a white tunic with a blue dragon crest, a red "
        "cape, carrying a round shield and a short spear")
SPECS.append(_spec(
    slug="r52_mh_dragon_egg",
    title="The Last Dragon Egg Hatched A Human",
    hook="IT HATCHED A GIRL",
    music=("powerful tense epic icy orchestral score, thunderous war drums, low brass, soaring strings, dramatic wordless choir, icy "
           "chimes, cold wind atmosphere rising into a massive golden final impact, instrumental, no lyrics"),
    bpm=124, key="B Minor",
    chars=ARIA,
    scenes=[
        _sc(f"wide vertical shot of a snowy mountain dragon shrine: {ARIA} in steel pauldrons, white tunic with a blue dragon crest "
            f"and red cape kneels before a giant obsidian dragon-scale egg glowing with golden cracks on a stone altar, her spear "
            f"planted beside her, cold white-blue snowstorm light",
            4.8, [("push", 0.0, (0.5, 0.46)), ("drift", 0.64, (0.46, 0.46))], "dip", "cold"),
        _sc(f"close-up of the obsidian dragon egg cracked open: a small pale baby girl with silver hair and luminous golden dragon eyes "
            f"curled inside the shell, warm golden light pouring out, snowflakes falling around",
            4.8, [("push", 0.0, (0.5, 0.44)), ("shake", 0.62, (0.5, 0.44))], "zoom", "warm"),
        _sc(f"single full-bleed vertical illustration, no speech bubbles, no white shapes, no panel borders: medium shot of {ARIA} in "
            f"steel pauldrons, white tunic with a blue dragon crest and a red cape holding the small silver-haired baby girl wrapped in her "
            f"red cape, standing before stern armored dragon-priests in dark blue robes and scale armor pointing spears at her, snow swirling "
            f"around them, cold temple hall",
            4.8, [("drift", 0.0, (0.44, 0.5)), ("push", 0.52, (0.5, 0.42))], "whip", "cold"),
        _sc(f"wide epic shot of {ARIA} standing protectively in front of the little silver-haired girl, both facing a colossal silver "
            f"dragon rising from the snowstorm with wings spread and golden eyes, wind and snow swirling",
            5.2, [("pull", 0.0, (0.5, 0.5)), ("punch", 0.62, (0.5, 0.42))], "flash", "cold"),
        _sc(f"close-up of the little silver-haired girl with eyes blazing molten gold and tiny golden scales glowing on her cheeks, "
            f"small wings of golden light spreading from her back, {ARIA}'s shocked face beside her in the snow",
            5.2, [("push", 0.0, (0.5, 0.42)), ("punchout", 0.68, (0.5, 0.4))], "flash", "alarm"),
    ],
    thumb=dict(scene=5, lines=["IT HATCHED", "A GIRL"], colors=["#FFD400", "#FFFFFF"], y=120),
    copy=dict(
        yt_title="The Last Dragon Egg Hatched A Human",
        yt_desc=("Aria was sent to destroy the last dragon egg. When it cracked open, a silver-haired girl with golden dragon eyes "
                 "looked up at her - and the whole mountain shook.\n\n"
                 "Original manhwa-style short with music only (story, character, art and score made from scratch). AI-generated visuals and music.\n\n"
                 "#shorts #manhwa #anime"),
        tags=["manhwa recap", "manhwa explained", "dragon egg", "female knight", "dark fantasy short", "system manhwa", "manhwa style",
              "anime short", "power fantasy", "original animation", "music only"],
        ig="The last dragon egg hatched. Inside was a human girl with dragon eyes.",
        ig_hash="#manhwa #manhwarecap #anime #dragon #dragonborn #darkfantasy #animation #reels",
        pin="Is she the last dragon... or the first of something new?",
    ),
))

# quick sanity: every prompt must fit Meta AI Imagine's prompt limit (1000 chars) and every short must have 5 scenes
for _s in SPECS:
    assert len(_s["scenes"]) == 5, _s["slug"]
    for _i, _scn in enumerate(_s["scenes"], 1):
        assert len(_scn["img"]) <= 1000, (_s["slug"], _i, len(_scn["img"]))
        assert _scn["tr"] in ("dip", "flash", "whip", "zoom", "glitch"), (_s["slug"], _i)
        assert _scn["grade"] in ("night", "alarm", "day", "warm", "replay", "cold", "calm"), (_s["slug"], _i)
        assert all(c[0] in ("push", "pull", "punch", "punchout", "shake", "drift", "dutch") for c in _scn["cam"]), (_s["slug"], _i)
