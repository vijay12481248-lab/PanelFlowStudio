"""Ten 'GTA 6 is console-only' meme reels (r19-r28), written from meme mechanics, not copied assets.

Premise: the game launched on PlayStation and Xbox while PC players watched. Every line, picture and
joke here is original; no Rockstar artwork, characters, logos, footage, audio or another creator's
script is used. Registered at runtime by tools/reels/run_gta6_pc.py; shared spec files stay untouched.
"""
from specs import COMEDY, WARM

STYLE = (
    "funny hand-drawn cartoon doodle, simple expressive stick-figure characters with round heads, big dot eyes and huge mouths, "
    "thick black marker outlines, flat bright saturated colors, clean uncluttered gamer room background, vertical 9:16 composition, "
    "no text, no letters, no numbers, no words, no speech bubbles"
)
STYLE_WARM = (
    "funny hand-drawn cartoon doodle with soft warm colours, simple expressive stick-figure characters with round heads, big dot eyes "
    "and huge mouths, thick black marker outlines, flat colours, cosy bedroom background, vertical 9:16 composition, "
    "no text, no letters, no numbers, no words, no speech bubbles"
)
STYLE_DREAM = (
    "funny hand-drawn cartoon doodle, simple expressive stick-figure characters with round heads, big dot eyes and huge mouths, "
    "thick black marker outlines, flat colours, a pale translucent ghost version of one character, dreamy empty background, "
    "vertical 9:16 composition, no text, no letters, no numbers, no words, no speech bubbles"
)
CLIP = (
    "Keep the same flat hand-drawn doodle look and thick black outlines; only the described body action moves. "
    "The camera is a fixed Static Shot. No new objects appear, no camera movement, no text."
)
MAN = "a stick-figure young adult man in a grey hoodie with messy black hair and a headset worn backwards, huge round eyes, no mustache"
WOMAN = "a stick-figure young adult woman with a long dark ponytail, round glasses and a purple hoodie, huge round eyes, no mustache"
FRIEND = "a stick-figure young adult man with a short buzz cut and a bright blue t-shirt, huge round eyes, no mustache"


def reel(slug, title, hook, voice, music, bpm, palette, chars, tags, lines, style=STYLE, clip=CLIP, noref=()):
    return dict(slug=slug, title=title, hook=hook, voice=voice, music=music, bpm=bpm, palette=palette,
                chars=chars, tags=tags, style=style, clip_style=clip,
                scenes=[dict(img=img, act=act, line=line) for img, act, line in lines],
                **({"noref": noref} if noref else {}))


REELS = [
    reel(
        "r19_console_only", "POV: The Game Launched Without My PC", "PC CAN'T PLAY IT", "marcus_male", COMEDY, 118,
        "dark gamer bedroom lit by cyan and purple neon", MAN,
        "#shorts #gta6 #gaming #pc #console", [
            ("the gamer sits at his desk in a dark neon bedroom, staring at a glowing monitor with an empty flat screen, his mouth open in shock",
             "his jaw drops and his eyes widen as he stares at the empty screen",
             "The biggest game of the year launched, and my PC is not invited."),
            ("the gamer leans toward a huge glowing screen on the wall showing a bright sunny cartoon city with a car driving down a road, no words on the screen",
             "he leans closer and presses both hands against the desk in disbelief",
             "My console friends are already driving. I am watching from the hallway."),
            ("the gamer holds a thin black credit card near a glowing monitor, his huge eyes wet and his lips pressed together",
             "he slowly lowers the card and looks away from the monitor",
             "I opened my wallet, looked at my graphics card, and closed it again."),
            ("the gamer hugs the tall black tower of his computer in a dark neon bedroom, cheeks pressed against it, eyes half closed",
             "he tightens his arms around the computer tower and sniffles once",
             "I spent three thousand dollars on this thing just to be left on read."),
            ("the gamer sits beside a console friend on a sofa, both facing a glowing screen; the gamer smiles with tears in his eyes",
             "the gamer wipes one tear and gives a small brave thumbs up",
             "Tag the PC friend who is smiling through the pain tonight."),
        ], noref=(2, 5)),

    reel(
        "r20_she_said_fine", "She Watched Them Play and Smiled Anyway", "SHE SAID FINE", "aria_female", WARM, 104,
        "soft purple and pink bedroom light", WOMAN,
        "#shorts #gta6 #gaming #pc #relatable", [
            ("a stick-figure woman in a purple hoodie sits at a desk watching a glowing screen showing a bright cartoon city, a polite small smile on her face",
             "her smile holds for a moment, then her eyes drift downward",
             "She watched her friends play that game and smiled for exactly two seconds."),
            ("the same woman sits alone with her computer tower beside her, looking at its blank side, her huge eyes lower and her mouth flat",
             "she glances at the computer tower and folds her arms tightly",
             "Then she remembered her enormous PC had no version of that game."),
            ("the woman presses both hands to her cheeks in a cheerful smile while one visible tear rolls down her face",
             "her hands stay smiling while one tear slides further down her cheek",
             "I am happy for you, really, she said, while quietly crushing her mouse."),
            ("the woman hunches over a glowing monitor showing a plain empty page, her head in one hand and her eyes red rimmed",
             "she taps the same spot on the desk again and again",
             "She opened the store page again, like checking a wound that will not heal."),
            ("the woman sits up straight, wipes her eyes and gives a small determined nod, a warm pink glow behind her",
             "she wipes both eyes and nods once, sitting taller",
             "Would you pretend to be happy too, or just buy a console? Tell me."),
        ], style=STYLE_WARM, noref=(5,)),

    reel(
        "r21_group_chat", "The Group Chat at 3 AM Was Unfair", "3 AM GROUP CHAT", "marcus_male", COMEDY, 120,
        "dark bedroom lit only by a phone screen", MAN,
        "#shorts #gaming #gta6 #funny #friends", [
            ("the gamer lies in bed holding a glowing phone, his huge eyes wide awake in a dark room",
             "his thumb scrolls the phone and his eyes grow wider",
             "Three in the morning: my friends post screenshots from a city I cannot visit."),
            ("the gamer sits upright in bed squinting at the phone held close to his face, a bright city scene glowing on it",
             "he moves the phone closer and squints harder at the screen",
             "I opened every photo, zoomed in on the cars, and quietly hated my computer."),
            ("the gamer stares at the phone with his mouth open, one hand on his chest",
             "his mouth opens wider and he lowers the phone slightly",
             "One friend sent a video of himself driving. I watched it eight times."),
            ("the gamer flops backward onto the pillow, phone still raised above his face, eyes enormous",
             "he flops back and the phone wobbles above his face",
             "Then he asked if I was coming online tonight, like a monster."),
            ("the gamer sits up and points at the phone with an exaggerated offended face",
             "he points at the phone and shakes his head dramatically",
             "Tag the friend who posts game screenshots at three AM with zero mercy."),
        ], noref=(1, 5)),

    reel(
        "r22_waiting_since_2013", "Thirteen Years Later, Still No PC Date", "13 YEARS LATER", "marcus_male", WARM, 100,
        "dim blue bedroom with a single warm lamp", MAN,
        "#shorts #gta6 #waiting #gaming #pc", [
            ("the gamer sits at a desk looking at a glowing monitor with round hopeful eyes, a small smile",
             "his hopeful smile widens and he leans toward the screen",
             "Thirteen years ago, I promised myself I would play this on my PC."),
            ("the gamer sits in the same chair older and slightly stooped with a tiny pillow behind his back, rubbing his neck",
             "he rolls his shoulders and winces at his own neck",
             "I got a career, a bad back, and a very patient girlfriend."),
            ("the gamer stares at an empty flat monitor with a slack face, his headset hanging off one ear",
             "his head tips forward and the headset slips further off his ear",
             "The game arrived for consoles, and my PC got absolutely nothing again."),
            ("a tiny stick-figure child stands beside the gamer's chair looking up at him while he sits with a wet eye and a forced smile",
             "the child tugs his sleeve and the gamer forces a bigger smile",
             "My kid asked why I am crying at a computer. I said, long story."),
            ("the gamer gives a gentle thumbs up to the child beside him, warm lamp light on both faces",
             "he gives a small thumbs up and ruffles the child's hair",
             "Tag someone who has been waiting since the very first trailer."),
        ], style=STYLE_WARM, noref=(4, 5)),

    reel(
        "r23_just_buy_one", "Everyone Says Just Buy a Console", "JUST BUY ONE", "marcus_male", COMEDY, 122,
        "bright shop aisle with cyan and orange glow", MAN + " and " + FRIEND,
        "#shorts #gaming #pc #console #comedy", [
            ("the buzz-cut friend stands beside the gamer and shrugs with both hands out, the gamer glaring at him",
             "the friend shrugs again and the gamer's glare deepens",
             "Everyone says just buy a console, as if my PC has no feelings."),
            ("the gamer stands protectively in front of his tall black computer tower with both arms spread",
             "he spreads his arms wider and plants his feet",
             "I built this machine with my own hands. It has opinions now."),
            ("the gamer stands in a shop aisle facing a small dark game console on a glowing shelf, his eyes huge and soft",
             "he steps closer to the shelf and leans in with wonder",
             "Then I saw the console on a shelf, glowing like a tiny promised land."),
            ("the gamer places one hand on the small console and immediately pulls it back, looking guilty",
             "his hand touches the console then snatches back to his chest",
             "I touched it, whispered not today, and walked away weaker."),
            ("the gamer and his friend walk side by side down the shop aisle, the gamer still looking back over his shoulder",
             "the gamer walks on but turns his head back toward the shelf",
             "Would you abandon your PC for one launch day? Tell me honestly."),
        ], noref=(3, 4, 5)),

    reel(
        "r24_in_spirit", "I'll Be There in Spirit. Literally.", "IN SPIRIT, SURE", "marcus_male", COMEDY, 116,
        "cool blue room with a pale glowing ghost", MAN,
        "#shorts #funny #gaming #ghost #pc", [
            ("the gamer sits at his desk holding a phone to his ear with a confident grin",
             "he grins and nods at the phone",
             "They asked me to play tonight. I said I will be there in spirit."),
            ("the gamer's pale translucent ghost floats out of his seated body toward a glowing doorway, his body still at the desk",
             "the ghost drifts through the doorway while the body stays still",
             "My body stayed at the desk, but my spirit left the building immediately."),
            ("the pale ghost floats down a dark hallway toward a bright living room glow, one arm stretched forward",
             "the ghost glides forward with one arm outstretched",
             "It drifted through the wall toward the console like a very sad ghost."),
            ("the pale ghost sits on a sofa between two glowing friends, looking around with a hopeful empty face",
             "the ghost sits down and looks from one glowing friend to the other",
             "My spirit haunts the group chat, asking if they saved me a seat."),
            ("the gamer's body at the desk slumps forward with a resigned face, phone still in hand",
             "the body slumps onto the desk and the phone droops",
             "Tag the friend who is always there in spirit, never in the lobby."),
        ], style=STYLE_DREAM, noref=(2, 3, 4, 5)),

    reel(
        "r25_mods_coping", "PC Players Are Coping With One Word", "BUT MODS THO", "marcus_male", COMEDY, 124,
        "dark room with loud green and magenta neon", MAN,
        "#shorts #gaming #pc #mods #funny", [
            ("the gamer sits at his desk with both fists raised and a manic grin, monitor glowing behind him",
             "he raises both fists and shakes them with excitement",
             "PC players are coping with one word: mods. It is our whole personality."),
            ("the gamer points at a glowing monitor while a giant cartoon duck silhouette floats above his desk",
             "he points upward and the duck silhouette wobbles gently",
             "We will add better graphics, new cities, and a duck mode for everyone."),
            ("the gamer's grin drops into a flat worried face as he stares at a blank glowing monitor",
             "his grin fades and his shoulders sink",
             "Then we remember somebody has to build those mods, from scratch, eventually."),
            ("the gamer sits slumped with both hands over his face in front of the dark monitor",
             "he covers his face and rocks slightly",
             "I am still waiting for a graphics mod for a game I cannot play."),
            ("the gamer sits up with a hopeful raised finger, eyes huge again",
             "he raises one finger and opens his mouth hopefully",
             "Name the mod you would make first if our PC version ever showed up."),
        ], noref=(2, 5)),

    reel(
        "r26_five_stages", "The Five Stages of Console Envy", "5 STAGES, 1 PC", "marcus_male", COMEDY, 112,
        "flat white background with a single glowing monitor", MAN,
        "#shorts #gaming #pc #console #relatable", [
            ("the gamer sits with arms crossed and a stubborn face, staring away from a glowing monitor",
             "he crosses his arms tighter and turns his face away",
             "Stage one: denial. I do not care about that game. Liar."),
            ("the gamer stands up and shakes one fist at a flat glowing screen, eyebrows angry",
             "he shakes his fist at the screen and stamps one foot",
             "Stage two: anger. I shook my fist at a store page."),
            ("the gamer kneels with both hands pressed together, pleading toward a glowing monitor",
             "he presses his palms together and bows his head slightly",
             "Stage three: bargaining. Take my money and my liver, please."),
            ("the gamer lies face down on the desk in front of a glowing monitor, one arm hanging off the edge",
             "he lies still and one arm droops further",
             "Stage four: depression. I watched someone else's loading screen."),
            ("the gamer sits up calmly holding a phone and giving a small nod, a peaceful smile",
             "he sits up straight and nods once with a calm smile",
             "Stage five: acceptance. I tagged a friend and moved on."),
        ], noref=(2, 3, 4, 5)),

    reel(
        "r27_console_house", "I Visited the Console House and Stayed", "I VISITED THEM", "aria_female", COMEDY, 114,
        "warm living room glowing with a bright cartoon city", WOMAN + " and " + FRIEND,
        "#shorts #gaming #friends #pc #funny", [
            ("the woman stands in a friend's living room looking around with huge eyes, a big glowing screen lighting her face",
             "she turns her head slowly from side to side, taking in the room",
             "I visited my friend's house and the whole living room glowed with that game."),
            ("the woman stands beside a sofa with snack bowls, watching the buzz-cut friend cheer at the screen",
             "the friend throws both arms up and she blinks rapidly",
             "There were snacks, there were cheers, and no computer anywhere in sight."),
            ("the woman hugs a small laptop against her chest and forces a casual smile toward the glowing screen",
             "she hugs the laptop tighter and gives a stiff little wave",
             "I held my laptop like a shield and pretended I came for the snacks."),
            ("the woman sits on the sofa holding a game controller with both hands, her huge eyes glued to the screen",
             "she grips the controller and leans forward toward the screen",
             "Then they passed me a controller and I forgot I was supposedly angry."),
            ("the woman sits back on the sofa with a sheepish happy grin, one hand raised as if asking for one more round",
             "she raises one hand and grins sheepishly at the room",
             "Tag the PC friend who would absolutely stay for one more round."),
        ], noref=(1, 4, 5)),

    reel(
        "r28_refresh_ritual", "My Morning Store-Page Ritual Is Embarrassing", "STILL NOT THERE", "marcus_male", COMEDY, 118,
        "grey bedroom with a blue glowing monitor", MAN,
        "#shorts #gaming #pc #gta6 #relatable", [
            ("the gamer sits at a desk with a serious face, one finger hovering over a glowing monitor",
             "his finger taps the desk once and he leans in seriously",
             "Seven in the morning, I open the store page like it owes me money."),
            ("the gamer stares at the flat glowing monitor with a flat expression, one eyebrow raised",
             "his eyebrow rises and his mouth flattens further",
             "Every morning the page says nothing new, and I say something unrepeatable."),
            ("the gamer sits upright with a proud strange look at the glowing monitor, computer tower beside him",
             "he straightens up and gives a small proud nod at the screen",
             "My browser knows me as a person with extremely specific disappointment issues."),
            ("the gamer holds up a phone with one hand while staring at the monitor with the other hand still raised",
             "he lifts the phone and keeps staring at the monitor",
             "My console friends send screenshots. I send a picture of my refresh button."),
            ("the gamer points both index fingers at the camera with an accused, guilty face",
             "he points both fingers at the camera and raises his eyebrows",
             "How many times a day do you check? Ask me, it is definitely me."),
        ], noref=(5,)),
]

THUMBS = {
    "r19_console_only": ("NO TICKET", "#FFE500",
        "extreme close-up of a stick-figure young adult man in a grey hoodie with messy black hair and a headset worn backwards, "
        "huge round eyes and a heartbroken open mouth, a tall black computer tower behind him, cyan and purple neon glow, empty space at the top"),
    "r20_she_said_fine": ("SAID FINE", "#FF8FD8",
        "extreme close-up of a stick-figure young adult woman with a long dark ponytail, round glasses and a purple hoodie, "
        "a bright polite smile with one visible tear rolling down her cheek, soft pink and purple glow behind her, empty space at the top"),
    "r21_group_chat": ("SCROLL OF SHAME", "#FFE500",
        "extreme close-up of a stick-figure young adult man in bed in a grey hoodie, huge bloodshot eyes staring at a glowing phone, "
        "dark blue room with a cold phone glow on his face, empty space at the top"),
    "r22_waiting_since_2013": ("NO DATE, AGAIN", "#FFFFFF",
        "a stick-figure young adult man in a grey hoodie with messy black hair sitting at a computer with huge hopeful eyes and a tiny child beside him, "
        "one warm lamp in a dark blue room, empty space at the top"),
    "r23_just_buy_one": ("ON THE SHELF", "#FFE500",
        "a stick-figure young adult man in a grey hoodie hugging a tall black computer tower with a stubborn sad face, "
        "a small dark game console glowing on a shelf beside him, orange and cyan shop lights, empty space at the top"),
    "r24_in_spirit": ("NO BODY", "#9FE8FF",
        "a pale translucent stick-figure ghost with a hoodie floating out of a seated stick-figure body toward a glowing doorway, "
        "cool blue room, huge round eyes on both, empty space at the top"),
    "r25_mods_coping": ("DUCK MODE", "#9BFF5C",
        "extreme close-up of a stick-figure young adult man in a grey hoodie with a manic hopeful grin, both fists raised, "
        "a giant simple cartoon duck silhouette behind him, loud green and magenta neon, empty space at the top"),
    "r26_five_stages": ("DENIAL TO ACCEPTANCE", "#FFE500",
        "five small stick-figure versions of the same young man in a grey hoodie in a row, each with a different exaggerated emotion "
        "from denial to acceptance, flat white background with one glowing monitor, empty space at the top"),
    "r27_console_house": ("ONE MORE ROUND", "#FFE500",
        "a stick-figure young adult woman with a long dark ponytail and round glasses sitting on a sofa gripping a game controller with a sheepish happy grin, "
        "a glowing screen lighting a warm living room, empty space at the top"),
    "r28_refresh_ritual": ("AGAIN TODAY", "#9FE8FF",
        "extreme close-up of a stick-figure young adult man in a grey hoodie with a deadpan exhausted face staring at a flat glowing monitor, "
        "one finger raised near the screen, cold blue light, empty space at the top"),
}

FINAL = {slug: ("a", 280) for slug in THUMBS}
ONE_LINE = {"r22_waiting_since_2013", "r23_just_buy_one", "r26_five_stages", "r27_console_house"}


def _copy(slug, title, desc, hash_, tags, ig, ig_hash, pin):
    return dict(yt_title=title, yt_desc=desc, yt_hash=hash_, tags=tags, ig=ig, ig_hash=ig_hash, pin=pin)


COPY = {
    "r19_console_only": _copy(
        "r19_console_only", "POV: My PC Got 0 Invites to Launch Day 😭",
        "My console friends have been driving around that city all night. My PC got absolutely nothing. 💻\n\n"
        "Tag the PC friend smiling through the pain. Would you buy a console just for one launch day?\n\n"
        "Original cartoon comedy - no game footage used. Subscribe for more gaming animations.",
        "#shorts #gta6 #gaming",
        ["gta 6 pc", "console exclusive game", "pc gamer funny", "gta 6 release", "gamer reaction", "expensive pc meme"],
        "The game launched. My PC was not invited. 😭 Tag that friend who gets it.",
        "#gta6 #gaming #pc #console #relatable #funnyreels #animation",
        "Would you buy a console for one game? Be honest."),
    "r20_she_said_fine": _copy(
        "r20_she_said_fine", "She Smiled for 2 Seconds. Then This. 💔❤️",
        "She smiled for her friends, then went home to a computer with no version of the game. 💔\n\n"
        "Tag the friend who says 'I'm fine' while quietly falling apart over a console exclusive.\n\n"
        "Original cartoon comedy - no game footage used.",
        "#shorts #gaming #relatable",
        ["gta 6 pc", "pc gamer sad", "console exclusive meme", "gaming relatable", "gamer girl funny", "im fine meme"],
        "She said she was fine. Her PC said otherwise. 💔❤️ Tag a friend who gets it.",
        "#gta6 #gaming #pc #relatable #funnyreels #animation #emotional",
        "Would you pretend to be happy, or just buy the console? 💔"),
    "r21_group_chat": _copy(
        "r21_group_chat", "The Group Chat at 3 AM Was Unfair 😭",
        "Three in the morning. Screenshots from a city I cannot visit. Eight viewings of one driving video. 📱\n\n"
        "Tag the friend who posts game screenshots at three AM with absolutely zero mercy.\n\n"
        "Original cartoon comedy - no game footage used.",
        "#shorts #gaming #friends",
        ["3am group chat", "gaming friends funny", "gta 6 pc", "screenshots at night", "relatable gamer meme"],
        "3 AM group chat: screenshots from a city I cannot visit. 😭 Tag the culprit.",
        "#gta6 #gaming #friends #relatable #funnyreels #animation #shorts",
        "Do you mute the group chat at night, or suffer in silence?"),
    "r22_waiting_since_2013": _copy(
        "r22_waiting_since_2013", "13 Years Later, Still Waiting for PC 😭",
        "Thirteen years. A career, a bad back, a very patient girlfriend. The console launch happened. My PC got nothing. 🖥️\n\n"
        "Tag someone who has been waiting since the very first trailer.\n\n"
        "Original cartoon comedy - no game footage used.",
        "#shorts #gta6 #gaming",
        ["waiting for gta 6", "gta 6 pc release", "thirteen years meme", "gamer patience", "pc gamer funny"],
        "Thirteen years of waiting, and my PC still got nothing. 😭 Tag a fellow waiter.",
        "#gta6 #gaming #pc #relatable #funnyreels #animation #shorts",
        "When did you start waiting? Tell me the year. 😭"),
    "r23_just_buy_one": _copy(
        "r23_just_buy_one", "They Said Buy 1 Console. I Almost Did. 😅",
        "Just buy a console, they said, like my computer tower has no feelings. Then I saw one on a shelf. 👀\n\n"
        "Would you abandon your PC for one launch day? Tell me honestly.\n\n"
        "Original cartoon comedy - no game footage used.",
        "#shorts #gaming #pc",
        ["just buy a console", "pc loyalist meme", "gta 6 pc", "console vs pc funny", "gamer dilemma"],
        "Just buy a console, they said. My PC heard that. 😅 Tag a PC loyalist.",
        "#gta6 #gaming #pc #console #funnyreels #animation #shorts",
        "Could you actually resist the console on the shelf? 👀"),
    "r24_in_spirit": _copy(
        "r24_in_spirit", "1 Ghost Showed Up Instead of Me 👻",
        "I said I would be there in spirit. My spirit immediately left my body and went to find the console. 👻\n\n"
        "Tag the friend who is always there in spirit and never in the lobby.\n\n"
        "Original cartoon comedy - no game footage used.",
        "#shorts #funny #gaming",
        ["there in spirit meme", "gaming ghost funny", "gta 6 pc", "console exclusive joke", "ghost gamer"],
        "I'll be there in spirit. 👻 My spirit took that personally and left.",
        "#gta6 #gaming #ghost #funnyreels #animation #shorts #pc",
        "Who is your group chat's professional 'in spirit' attendee? 👻"),
    "r25_mods_coping": _copy(
        "r25_mods_coping", "PC Players Are Coping With 1 Word 🦆",
        "No PC version? Fine. We will make mods. Better graphics, new cities, and a duck mode. Then we remembered somebody has to build them. 🦆\n\n"
        "Name the first mod you would make if our version ever showed up.\n\n"
        "Original cartoon comedy - no game footage used.",
        "#shorts #gaming #pc",
        ["pc mods funny", "gta 6 mods", "pc gamer coping", "duck mod meme", "gaming comedy"],
        "No PC version? We'll just make mods. 🦆 Tag a fellow copium enjoyer.",
        "#gta6 #gaming #pc #mods #funnyreels #animation #shorts",
        "First mod you would make? I am starting with the duck. 🦆"),
    "r26_five_stages": _copy(
        "r26_five_stages", "5 Stages of Console Envy 😭",
        "Denial, anger, bargaining, depression, acceptance - all in one evening, over one store page. 😭\n\n"
        "Which stage are you stuck on? Tag the friend who skipped straight to anger.\n\n"
        "Original cartoon comedy - no game footage used.",
        "#shorts #gaming #relatable",
        ["five stages meme", "console envy", "gta 6 pc", "gamer funny", "relatable gaming"],
        "Denial, anger, bargaining, depression, acceptance. All before lunch. 😭",
        "#gta6 #gaming #pc #console #funnyreels #animation #shorts",
        "Which stage of console envy are you on right now? 😭"),
    "r27_console_house": _copy(
        "r27_console_house", "1 Visit to the Console House Changed Me 😅",
        "I came for the snacks. I stayed because somebody handed me a controller. My laptop never stood a chance. 🎮\n\n"
        "Tag the PC friend who would absolutely stay for one more round.\n\n"
        "Original cartoon comedy - no game footage used.",
        "#shorts #gaming #friends",
        ["console house meme", "gta 6 friends", "pc friend funny", "gaming visit", "one more round"],
        "I visited the console house 'for the snacks'. I stayed. 😅 Tag your friend.",
        "#gta6 #gaming #friends #pc #funnyreels #animation #shorts",
        "How fast would you forget you were angry? 🎮"),
    "r28_refresh_ritual": _copy(
        "r28_refresh_ritual", "7 AM Store-Page Ritual Is Embarrassing 😭",
        "Every morning I open the store page like it owes me money. Every morning it says nothing new. My browser is worried about me. 🔄\n\n"
        "How many times a day do you check? Ask me, it is definitely me.\n\n"
        "Original cartoon comedy - no game footage used.",
        "#shorts #gaming #pc",
        ["refresh button meme", "gta 6 pc waiting", "store page check", "pc gamer funny", "relatable gamer"],
        "Every morning I refresh the store page. It has never once worked. 😭",
        "#gta6 #gaming #pc #relatable #funnyreels #animation #shorts",
        "Be honest: how many refreshes per day? 🔄"),
}
