"""r41 'GTA 6 Fever' v3 - r40 (the r39 story in the owner's gamer_boy look) with the mouths fixed: lip-synced clips for the lines the boy speaks, closed lips while the boss speaks.

The owner saw r40: "lip sync and narration not matching". Cause and fix: tools/reels/lipsync.py (docs in its header). `lipsync=True` turns it on; the boy's own voice (`on_screen_voice`) is
the lip-synced one, the boss (aria_female) is only a phone voice so the boy listens with his lips shut. Nothing in a speaking shot may cover the mouth (the r40 thermometer did).

The character (description, look, clip rule, thumbnail look) comes from tools/reels/characters/gamer_boy/ and is repeated by the prompt composer in every
picture and clip; the scenes below only say WHERE he is and WHAT he does. The boss stays a voice on the phone (no second drawn character, so no second face).
No Rockstar artwork, logos, footage or audio: the TV shows a generic bright cartoon city. Registered at runtime by tools/reels/run_short.py.
Per-scene keys: `voice` (speaker), `min_scene` (room after the line, for the ring), `beat` (story beat for tools/reels/sfx_plan.py).
"""
import characters
from specs import COMEDY

BOY = characters.load("gamer_boy")
ROOM = "a cosy gamer bedroom with a big TV on a desk, a wall clock above the TV, a window, a gaming chair, a pizza box and plain blank snack bags on the desk"
FEVER_V3 = dict(
    slug="r41_gta6_fever_v3", title="POV: You Played GTA 6 All Night and Your Boss Calls",
    hook="IT'S ALREADY 9 AM?!", voice="marcus_male", music=COMEDY, bpm=118,
    palette="a bedroom at night softly lit by the cyan glow of the TV and a purple lamp, then bright clean morning sunlight",
    **characters.reel_fields("gamer_boy"),
    tags="#shorts #gta6 #gaming #gamer #relatable #funny #animation #comedy #boss #office",
    noref=(2,),
    lipsync=True, on_screen_voice="marcus_male", min_scene=2.8,   # phone-voice shots need no 3.4 s floor; shots the boy speaks are as long as their real voice
    scenes=[
        dict(img=f"the boy sits on a gaming chair close to a big glowing TV showing a bright colourful cartoon city street with a sports car, holding the game controller with both hands, a huge happy open-mouth grin with sparkling excited eyes fixed on the TV, "
                 f"a window with a crescent moon behind him, the wall clock above the TV showing midnight, his sneakers resting on the floor; {ROOM}",
             act="he mashes the controller buttons with both thumbs and leans toward the screen with a wide happy grin",
             line="Midnight. GTA 6 is loaded. One more mission and I sleep.", voice="marcus_male"),
        dict(img=f"the boy stands in the middle of the room in bright morning sunlight streaming through the window, the wall clock above the TV showing nine o'clock, "
                 f"huge round white shocked eyes with dark green-grey circles under them, his mouth stretched wide open in a scream showing teeth and tongue, the controller hanging from one hand, his smartphone lying on the desk beside the TV; {ROOM}",
             act="his eyes snap wide open as he looks up at the clock, the controller slips in his hand, and the smartphone on the desk lights up and vibrates",
             line="Nine o'clock?! The sun is out! I have office!", voice="marcus_male", min_scene=5.6),
        dict(img=f"the boy stands in the bright morning room holding his smartphone to his ear with one hand and the game controller in the other hand, "
                 f"sweat drops flying off his head, huge nervous round eyes, raised worried eyebrows and his lips pressed tightly together in a worried closed-mouth expression, the TV paused behind him showing the bright cartoon city; {ROOM}",
             act="he listens to the phone call with his lips pressed shut as sweat drops fly off his head, only his eyes and eyebrows move",
             line="Why are you not in the office?", voice="aria_female"),
        dict(img=f"the boy stands wrapped in a grey blanket over his hoodie, one hand holds the smartphone to his ear and the other hand holds a big clearly visible long thin glass thermometer up beside his face, "
                 f"a fake weak sick face with droopy half closed eyes and his mouth slightly open and clear, the TV behind him still glowing with the bright cartoon city; {ROOM}",
             act="he sways weakly while holding the thermometer up beside his face and speaks in a weak shaky voice",
             line="Sir, I have a very heavy fever. I can barely move.", voice="marcus_male"),
        dict(img=f"the boy stands holding the smartphone to his ear, his eyes sliding sideways toward the glowing TV with the bright cartoon city, the game controller hidden behind his back, "
                 f"a thermometer in his other hand, one sweat drop on his cheek, his lips pressed together in a guilty look; {ROOM}",
             act="his eyes slowly slide toward the glowing TV and back while a sweat drop slides down his cheek, his lips stay shut",
             line="A fever? What kind of fever?", voice="aria_female"),
        dict(img="close-up of the boy from the waist up, a straight deadpan expression looking right at the camera, one hand holds up a thermometer next to his face, "
                 "the other hand holds the game controller close to his chest, the glowing TV with the bright cartoon city behind him",
             act="he slowly raises the controller, gives a deadpan look at the camera and nods once",
             line="GTA 6 fever, sir. Highly contagious. Please do not visit.", voice="marcus_male", beat="punchline"),
    ],
)

THUMB_V3 = ("GTA 6 FEVER", "#FFE500",
            "close-up of the boy from the chest up, his face large and filling the middle of the frame, huge round shocked white eyes with dark circles under them and a wide open screaming mouth, "
            "one hand holds up a glass thermometer beside his face and the other hand grips the game controller, a grey blanket on his shoulders, the glowing TV with a bright cartoon city behind him, "
            "a wide empty band of plain background above his hair")
FINAL_THUMB_V3 = ("b", 250)   # variant b: thermometer visible, shocked face, title clear of the face
THUMB_LOOK_V3 = BOY["thumb_look"] + ", " + BOY["chars"]

COPY_V3 = dict(
    yt_title="POV: GTA 6 All Night, Then My Boss Called 😭",   # keeps the twist (the 'fever') for the last second; alternatives are in UPLOAD_COPY.md
    yt_desc=("It was midnight. Then the sun came up. Then my boss called. 📞\n\n"
             "Tell me the excuse you would have used. Did you ever skip work for a game launch? Comment below.\n\n"
             "Original cartoon comedy - no game footage used. Subscribe for more gaming animations."),
    yt_hash="#shorts #gta6 #gaming",
    tags=["gta 6 fever", "gta 6 funny", "gamer excuse for boss", "played all night", "skipping work meme", "gamer relatable", "boss calls meme"],
    ig="Midnight: 'one more mission'. 9 AM: boss calling. 😭 Tag the friend with the same fever.",
    ig_hash="#gta6 #gaming #gamer #relatable #funnyreels #animation #bossmemes",
    pin="What excuse would YOU give your boss after a GTA 6 all-nighter?",
    common_tags=["shorts", "youtube shorts", "funny shorts", "relatable", "animation", "2d animation", "cartoon", "comedy", "gaming animation"],
)

REGISTER = dict(spec=FEVER_V3, thumb=THUMB_V3, final_thumb=FINAL_THUMB_V3, copy=COPY_V3, thumb_look=THUMB_LOOK_V3)

REGISTER = dict(spec=FEVER_V3, thumb=THUMB_V3, final_thumb=FINAL_THUMB_V3, copy=COPY_V3, thumb_look=THUMB_LOOK_V3)
