"""r18 'GTA 6 Finally Loaded' - a funny, audience-perspective reaction reel about the launch of Grand Theft Auto VI.
Original premise written from the release itself (19 Nov 2026, after 13 years); no Rockstar artwork, characters, logos,
footage or audio are used - only an original doodle gamer in his own bedroom. Hook -> 3 escalating beats -> download
twist -> comment bait. Registered by tools/reels/run_gta6.py so the shared specs.py is not touched.
"""
from specs import COMEDY

GAMER = "the gamer is a stick-figure young adult man in a grey hoodie with messy black hair and a headset worn backwards, huge round eyes"

STYLE_GAMER = (
    "funny hand-drawn cartoon doodle, a simple expressive stick-figure character with a round head, big dot eyes and a huge mouth, "
    "thick black marker outlines, flat bright colors, clean uncluttered gamer bedroom background, vertical 9:16 composition, "
    "no text, no letters, no numbers, no words, no speech bubbles"
)
CLIP_GAMER = (
    "Keep the same flat hand-drawn doodle look and thick black outlines; only the described body action moves. "
    "Camera is a fixed Static Shot. No new objects appear, no camera movement, no text."
)

GTA6 = dict(
    style=STYLE_GAMER,
    clip_style=CLIP_GAMER,
    slug="r18_gta6_reaction",
    title="POV: GTA 6 Finally Loaded (My Reaction)",
    hook="THIRTEEN YEARS. THEN THIS.",
    voice="marcus_male",
    music=COMEDY,
    bpm=118,
    palette="dark gamer bedroom lit by cyan and purple neon strips",
    chars=GAMER,
    tags="#shorts #gta6 #gaming #gamer #relatable #funny #animation #comedy #videogames",
    scenes=[
        dict(img="the gamer sits in a gaming chair in a dark bedroom lit by cyan and purple neon, staring at a glowing monitor showing a bright colourful game menu with no words, his eyes huge and round, a soda can in one hand, headset on backwards",
             act="he stares at the glowing monitor with huge round eyes, leans closer slowly and his mouth falls open in shock",
             line="Thirteen years of waiting. And then the menu actually loaded."),
        dict(img="the gamer in the same neon bedroom leans back in his gaming chair screaming with joy, both fists in the air, hair flying up, headset slipping off one ear, empty snack bags on the desk",
             act="he throws both fists in the air and screams with joy, the chair rolls backward, his hair flies up",
             line="I screamed so loud my neighbour texted asking if I was okay."),
        dict(img="extreme close-up of the gamer's face and shoulders, his head near the top edge of the frame filling most of the picture, giving a calm thumbs up and a serious slow nod, one hand on a game controller, his hair and headset cropped by the top of the frame, neon light glowing immediately behind his shoulders, only a thin strip of dark wall visible at the very top",
             act="he gives a calm thumbs up and a slow serious nod, then his eye starts to twitch",
             line="I told myself to stay calm. Then I knocked my whole desk over."),
        dict(img="the gamer lies on his back on the floor beside a tipped-over chair, legs kicking in the air, a game controller still gripped in his hand, the desk in chaos, cyan and purple neon light glowing, the space above his head is plain empty dark bedroom wall with only thin neon strips",
             act="he lies on his back with legs kicking in the air, still gripping the game controller and laughing",
             line="I fell out of my chair. Best day of my entire life."),
        dict(img="the gamer sits frozen at the desk staring at the monitor showing a plain empty loading bar with no words, his face dropping from joy to pure horror, a phone in his hand, the neon light dimmer",
             act="his smile collapses into a horror face, his shoulders slump slowly and the phone slips from his hand",
             line="Then the download said six hours. My soul left my body."),
        dict(img="the gamer slumps face-down on the desk beside the glowing monitor, one hand still holding a game controller, an empty soda can tipped over, dim purple neon light in the bedroom",
             act="he slowly face-plants onto the desk, the controller drops from his hand and the purple neon light flickers",
             line="Tag the friend still quoting that first trailer from twenty thirteen."),
    ],
)

# Thumbnail: "title" (drawn by PIL, not the image model), colour, and the picture prompt.
THUMB = ("13 YEARS LATER", "#FFE600",
         "extreme close-up of a stick-figure young adult man in a grey hoodie with messy black hair and a headset worn backwards, "
         "huge round eyes and mouth wide open in a joyful scream, both fists raised, cyan and purple neon glow behind him, "
         "a glowing monitor at the edge of frame, clean dark background with empty space at the top and bottom, no text, no letters, no numbers")

FINAL_THUMB = ("b", 1330)

COPY = dict(
    yt_title="POV: GTA 6 Finally Loaded 😭 (Wait For The Ending)",
    yt_desc=("Thirteen years of waiting. One glowing menu. And then the download said six hours.\n\n"
             "Tag the friend who is still quoting that first trailer from 2013. Tell me: did you scream, cry, or call in sick?\n\n"
             "Original cartoon comedy - no game footage used. Subscribe for more funny reaction animations."),
    yt_hash="#shorts #gta6 #gaming",
    tags=["gta 6 reaction", "gta 6 release", "gta vi", "gamer reaction", "gaming funny", "waiting for gta 6",
          "game download funny", "pov gaming", "funny animation"],
    ig="Thirteen years of waiting... then the download said six hours. 😭 Tag the GTA 6 friend.",
    ig_hash="#gta6 #gaming #gamer #relatable #funnyreels #stickman #animation #comedy #pov",
    pin="Be honest: did you call in sick for launch day?",
)
