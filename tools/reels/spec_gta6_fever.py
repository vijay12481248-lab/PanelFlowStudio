"""r39 'GTA 6 Fever' - a two-voice phone-call short (9:16, ~25 s). The boy plays all night, sees the clock, the boss calls, the excuse, the twist.

Original premise from the owner's outline; no Rockstar artwork, logos, footage or audio (the game on the TV is a generic bright cartoon city with no words).
Same look as the channel's GTA 6 reels r19-r28: STYLE / CLIP / MAN come from spec_gta6_pc.py. The boss is only a voice on the phone (no second drawn character),
so there is no second face to get wrong. Per-scene keys beyond the usual: `voice` (speaker), `min_scene` (room after the line, for the ring), `beat` (story beat for
the sound planner: tools/reels/sfx_plan.py gives a non-physical sound such as the rimshot only to a shot that names its beat).
Registered at runtime by tools/reels/run_fever.py; shared spec files stay untouched.
"""
from spec_gta6_pc import CLIP, MAN, STYLE
from specs import COMEDY

ROOM = "a gamer bedroom with a big TV on a desk, a wall clock above the TV, a window, a pizza box and plain blank snack bags on the desk"
FEVER = dict(
    slug="r39_gta6_fever", title="POV: You Played GTA 6 All Night and Your Boss Calls",
    hook="IT'S ALREADY 9 AM?!", voice="marcus_male", music=COMEDY, bpm=118,
    palette="dark gamer bedroom lit by cyan and purple neon at night, then bright morning sunlight",
    chars=MAN, style=STYLE, clip_style=CLIP,
    tags="#shorts #gta6 #gaming #gamer #relatable #funny #animation #comedy #boss #office",
    noref=(2,),
    scenes=[
        dict(img=f"the gamer sits close to a big glowing TV showing a bright colourful cartoon city street with a sports car, no words on the screen, holding a game controller "
                 f"with both hands, a dark window with a crescent moon behind him, the wall clock above the TV showing midnight; {ROOM}",
             act="he mashes the controller buttons with both thumbs and leans toward the screen with a wide happy grin",
             line="Midnight. GTA 6 is loaded. One more mission and I sleep.", voice="marcus_male"),
        dict(img=f"one single gamer alone in the room, the only person in the picture, now bright morning sunlight streams through the window, the wall clock above the TV showing nine o'clock, "
                 f"the gamer frozen with the controller in his hands staring up at the clock with huge shocked round eyes, his smartphone lying on the desk beside him; {ROOM}",
             act="his eyes snap wide open as he looks up at the clock, the controller slips in his hands, and the smartphone on the desk lights up and vibrates",
             line="Nine o'clock?! The sun is out! I have office!", voice="marcus_male", min_scene=5.6),
        dict(img=f"the same gamer in the bright morning room holding his smartphone to his ear with one hand and the game controller still in the other hand, "
                 f"sweat drops flying off his head, huge nervous round eyes and a frozen smile, the TV paused behind him showing the bright cartoon city; {ROOM}",
             act="he holds the phone to his ear with a frozen nervous smile as sweat drops fly off his head",
             line="Why are you not in the office?", voice="aria_female"),
        dict(img=f"one single gamer alone in the room, the only person in the picture, wrapped in a grey blanket, a big clearly visible long thin glass thermometer sticking out of his mouth, one hand pressed against his forehead, a fake weak sick face with droopy half closed eyes, "
                 f"the other hand holding the smartphone to his ear, the TV behind him still glowing with the bright cartoon city; {ROOM}",
             act="he sways weakly with one hand on his forehead while the thermometer wobbles in his mouth",
             line="Sir, I have a very heavy fever. I can barely move.", voice="marcus_male"),
        dict(img=f"the same gamer holding the smartphone to his ear, his eyes sliding sideways toward the glowing TV with the bright cartoon city, the game controller hidden behind his back, "
                 f"a thermometer in his other hand, one sweat drop on his cheek, a guilty half smile; {ROOM}",
             act="his eyes slowly slide toward the glowing TV and back while a sweat drop slides down his cheek",
             line="A fever? What kind of fever?", voice="aria_female"),
        dict(img="extreme close-up of the gamer's face and shoulders, a straight deadpan expression looking right at the camera, one hand holds up a thermometer next to his face, "
                 "the other hand holds a small game controller close to his chest, the glowing TV with the bright cartoon city behind him",
             act="he slowly raises the controller, gives a deadpan look at the camera and nods once",
             line="GTA 6 fever, sir. Highly contagious. Please do not visit.", voice="marcus_male", beat="punchline"),
    ],
)

THUMB = ("GTA 6 FEVER", "#FFE500",
         "extreme close-up of a stick-figure young adult man in a grey hoodie with messy black hair and a headset worn backwards, a blanket over his shoulders and a thermometer in his mouth, "
         "a deadpan look at the camera and a game controller raised in one hand, the glowing TV with a bright cartoon city behind him, cyan and purple neon glow, empty space at the top")
FINAL_THUMB = ("a", 280)

COPY = dict(
    yt_title="POV: Played GTA 6 All Night, Then My Boss Called 😭 (Fever?)",
    yt_desc=("It was midnight. Then the sun came up. Then my boss called. 📞\n\n"
             "Tell me the excuse you would have used. Did you ever skip work for a game launch? Comment below.\n\n"
             "Original cartoon comedy - no game footage used. Subscribe for more gaming animations."),
    yt_hash="#shorts #gta6 #gaming",
    tags=["gta 6 fever", "gta 6 funny", "gamer excuse for boss", "played all night", "skipping work meme", "gamer relatable", "boss calls meme"],
    ig="Midnight: 'one more mission'. 9 AM: boss calling. 😭 Tag the friend with the same fever.",
    ig_hash="#gta6 #gaming #gamer #relatable #funnyreels #animation #bossmemes",
    pin="What excuse would YOU give your boss after a GTA 6 all-nighter?",
)
