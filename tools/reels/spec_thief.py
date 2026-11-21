"""r18 'The Dumbest Phone Thief' - a 45-50 s two-voice stickman comedy with the voices ANCHORED into H3 (mouths move to the words).

Made from the owner's brief (2026-11-21). Unlike the narration reels, each scene here is one spoken shot: the line is synthesized with
Kokoro (one fixed voice per character) and passed to `fastvideo_h3_film_voice`, the same anchored-voice graph the original-story film
step uses, so H3 generates the mouth movement to that exact audio. Clips are vertical (480x832) because the graph takes its resolution
from the frame picture.

Voices: the hoodie is `am_michael` (young, casual, fast), the waiter `bm_george` (calm, deadpan, slow) - two clearly different men,
no narrator anywhere.
"""
HOODIE = ("the hoodie stickman: a white circular head with huge expressive eyes, simple black eyebrows and a small black line mouth, "
          "black stick arms and legs, a bright red oversized hoodie")
WAITER = ("the waiter stickman: a white circular head with calm thin eyebrows and a small black line mouth, black stick arms and legs, "
          "a white shirt and a black apron")
SHOP = ("a colourful cartoon coffee shop: brown wooden counter, big chrome espresso machine, coffee cups, sugar jars, warm hanging lights, "
        "large windows, and a clearly visible grey CCTV camera high on the ceiling")

STYLE_2D = ("2D cartoon stickman animation, thick black outlines, flat bright saturated colours, simple white circular heads, minimal stick "
            "bodies, extremely expressive cartoon faces, clean uncluttered background, vertical 9:16 composition, no text, no letters, "
            "no numbers, no words, no speech bubbles")

END_CARD = "CRIME DOESN'T PAY... EVEN IN A COFFEE SHOP!"

THIEF = dict(
    style=STYLE_2D,
    slug="r18_phone_thief",
    title="The Dumbest Phone Thief",
    hook="THE DUMBEST PHONE THIEF",
    voice="am_michael",  # Kokoro: the hoodie
    music="playful sneaky cartoon comedy, pizzicato strings, tuba, xylophone and light percussion, bouncy suspense",
    bpm=120,
    min_scene=3.04,  # spoken-shot reel: 48 s target, so no 3.4 s floor and almost no held frame (dialogue_shot.py)
    hold=0.05,
    end_card_sec=2.43,
    palette=SHOP,
    chars=f"{HOODIE}; {WAITER}",
    tags="#shorts #stickman #animation #funny #coffeeshop #comedy #storytime",
    # scene: img = first frame, act = the one motion, line = spoken words, speaker = who says it, voice/rate = Kokoro
    scenes=[
        # 1 - wide establishing, he walks in
        dict(img="wide shot: the hoodie stickman walks in through the glass door of the coffee shop toward the brown wooden counter with one arm "
                 "raised to order; the waiter stickman stands behind the counter beside the big chrome espresso machine; coffee cups and sugar jars "
                 "on the counter, warm hanging lights, a CCTV camera high on the ceiling",
             act="he walks to the counter with fast exaggerated stickman steps and points at the counter",
             line="One coffee, please!",
             speaker="hoodie", voice="am_michael", rate=1.10),
        # 2 - the waiter is on his phone
        dict(img="medium shot: the waiter stickman holds up one finger while staring down at his phone in the other hand, the espresso machine "
                 "steaming behind him; the hoodie stickman waits at the counter with his arms crossed",
             act="he raises one finger without looking up from the phone, then turns away toward the espresso machine",
             line="Yeah, yeah. Coming!",
             speaker="waiter", voice="bm_george", rate=0.98),
        # 3 - the theft
        dict(img="medium shot: the waiter stickman's back is turned at the espresso machine; his phone lies alone on the brown counter; the hoodie "
                 "stickman leans over the counter with one arm stretched out impossibly long toward the phone, eyes darting left and right; "
                 "the CCTV camera watches from the ceiling",
             act="his rubber arm stretches across the counter and his hand snaps up the phone while his eyes dart left and right",
             line="Hehe... easy.",
             speaker="hoodie", voice="am_michael", rate=1.10),
        # 4 - the question
        dict(img="medium shot: the waiter stickman holds out a coffee cup with a calm deadpan face and one eyebrow raised; the hoodie stickman has "
                 "the phone stuffed into his hoodie pocket, frozen with a nervous smile",
             act="the waiter pushes the cup forward and speaks calmly while the hoodie freezes mid-reach",
             line="Hey, buddy. Do you know anything about security cameras?",
             speaker="waiter", voice="bm_george", rate=0.98),
        # 5 - the freeze and the pop
        dict(img="extreme close-up: the hoodie stickman's white round head fills the frame, his eyes bulging out on stalks, three cartoon sweat drops "
                 "flying off his head, mouth open in panic",
             act="his eyes pop out on stalks and three sweat drops fly off his head as he trembles",
             line="C... cameras? What cameras?",
             speaker="hoodie", voice="am_michael", rate=1.10),
        # 6 - the escape plan
        dict(img="medium shot: the hoodie stickman points dramatically off to the side toward a small sugar station, a huge fake smile; the waiter "
                 "stickman watches him with a flat stare",
             act="he jabs his finger toward the sugar station and grins far too wide",
             line="Oh! I need sugar!",
             speaker="hoodie", voice="am_michael", rate=1.10),
        # 7 - the return
        dict(img="medium shot: at the sugar station the hoodie stickman slides the phone onto the counter beside a sugar jar with one hand and grabs a "
                 "sugar packet with the other, a smug grin",
             act="he slides the phone onto the counter, grabs a sugar packet and gives a tiny proud nod",
             line="Hehe... I'm a genius!",
             speaker="hoodie", voice="am_michael", rate=1.10),
        # 8 - the sugar
        dict(img="medium shot: the waiter stickman holds out a small sugar packet with a deadpan face; the hoodie stickman takes it with a frozen smile "
                 "and sweat on his forehead",
             act="the waiter offers the sugar packet and speaks calmly",
             line="By the way, know a good CCTV repair guy?",
             speaker="waiter", voice="bm_george", rate=0.98),
        # 9 - the setup
        dict(img="medium shot: the waiter stickman gestures calmly up at the grey CCTV camera on the ceiling; the hoodie stickman looks up at it, worried",
             act="the waiter points up at the camera while the hoodie's eyes follow it",
             line="All my cameras stopped working at the same time.",
             speaker="waiter", voice="bm_george", rate=0.98),
        # 10 - the reveal
        dict(img="extreme close-up: the hoodie stickman's terrified face, eyes huge, jaw dropped to the counter, sweat pouring; the calm waiter slightly "
                 "behind him; the CCTV camera above them",
             act="his jaw drops open and his whole body vibrates while sweat flies off him",
             line="Especially the one that recorded you putting my phone back!",
             speaker="waiter", voice="bm_george", rate=0.98),
        # 11 - the exit line
        dict(img="medium shot: the hoodie stickman pushes his coffee cup away across the counter with one finger, a fake casual smile, sweat still on his forehead",
             act="he slides the coffee cup away with one finger and shrugs",
             line="Actually... I'm a tea person.",
             speaker="hoodie", voice="am_michael", rate=1.10),
        # 12 - the punchline
        dict(img="medium shot: the waiter stickman stands with his arms crossed and one eyebrow raised, deadpan; the CCTV camera looms above him",
             act="he crosses his arms and raises one eyebrow as the camera blinks",
             line="Good. The tea is also under surveillance.",
             speaker="waiter", voice="bm_george", rate=0.98),
        # 13 - the run
        dict(img="wide shot: the hoodie stickman sprints toward the glass door in a blur of speed lines with his arms windmilling and his coffee cup flying; "
                 "the waiter stickman watches calmly from behind the counter",
             act="he sprints to the door with his arms windmilling and his legs a blur",
             line="Aaaah!",
             speaker="hoodie", voice="am_michael", rate=1.12),
        # 14 - the freeze-frame end card: the last frame of the run, held, with the line on screen
        dict(img="",
             act="",
             line=END_CARD,
             speaker="",
             min_scene=2.43,
             endcard=True),
    ],
)
