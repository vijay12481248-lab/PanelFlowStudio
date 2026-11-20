"""r16 'The Phone He Shouldn't Have Taken' - a two-voice coffee-shop short (9:16, ~25 s).

Original premise written from the owner's outline (hoodie customer, barista glued to her phone, the phone he takes and puts back,
the cameras that were dead all along). Dialogue reel: every scene names its own speaker, so the hoodie guy speaks with
`marcus_male` and the barista with `aria_female` (make_reel.py stage_tts reads s['voice']).

Beat sheet: hook -> order ignored -> the steal -> "where are the cameras?" -> he puts it back -> the cameras were dead.
"""
from specs import COMEDY

HOODIE = ("the hoodie guy is a stick-figure young man in a grey hoodie with the hood up, messy black hair and tired eyes; "
          "the barista is a stick-figure woman with a dark hair bun in a green apron")
COFFEE = dict(
    slug="r16_coffee_phone", title="He Stole Her Phone. Then She Asked About the Cameras.",
    hook="HE STOLE HER PHONE. BIG MISTAKE.", voice="marcus_male", music=COMEDY, bpm=112,
    palette="warm cream and brown coffee shop interior",
    chars=HOODIE,
    tags="#shorts #coffeeshop #storytime #funny #animation #karma #comedy",
    scenes=[
        # 1 - the order nobody takes
        dict(img="the hoodie guy stands at the coffee counter with one hand on the counter and a polite smile; the barista stands behind the counter "
                 "staring down at her smartphone with both thumbs on the screen, completely ignoring him; a chrome coffee machine steams behind her; "
                 "coffee cups and a sugar jar on the counter",
             act="the hoodie guy taps the counter politely while the barista keeps staring at her phone and scrolling with her thumbs, steam rising behind her",
             line="One coffee, please. And I'm kind of in a hurry.",
             voice="marcus_male"),
        # 2 - she is busy
        dict(img="the barista scrolls her phone with both thumbs and laughs at the screen, a milk jug overflowing onto the counter beside her; "
                 "the hoodie guy waits with crossed arms and an annoyed face",
             act="milk overflows the jug and spreads across the counter while the barista laughs at her phone and the hoodie guy sighs and taps his foot",
             line="Yeah, yeah, one second. I'm almost done with this video.",
             voice="aria_female"),
        # 3 - the steal
        dict(img="the barista has her back turned to the counter working the espresso machine, steam rising; her smartphone lies alone on the counter; "
                 "the hoodie guy leans over the counter and reaches one hand slowly toward the phone, eyes wide, a small sneaky smile",
             act="the barista's back stays turned as steam rises; the hoodie guy's hand creeps slowly across the counter and his fingers close on the phone",
             line="She turned around. Her phone is just sitting there. Too easy.",
             voice="marcus_male"),
        # 4 - the question
        dict(img="the barista cheerfully holds out a takeaway coffee cup to the hoodie guy; he holds his own cup with one hand while the stolen phone is "
                 "hidden in his hoodie pocket, a frozen nervous smile, huge eyes and sweat drops flying around his head",
             act="the barista pushes the coffee cup toward him and talks cheerfully while he takes it with a frozen smile and sweat drops fly off his head",
             line="Here's your coffee! Quick question - do you know where the cameras are?",
             voice="aria_female"),
        # 5 - the return
        dict(img="at a small sugar table the hoodie guy slides the phone onto the table beside a sugar shaker, wiping his forehead with relief, a proud grin, "
                 "his coffee cup in the other hand",
             act="he sets the phone down on the table, wipes his forehead and gives a small proud thumbs up while the coffee cup wobbles",
             line="Phone's back on the table. Nobody saw anything. I'm a genius.",
             voice="marcus_male"),
        # 6 - the twist
        dict(img="the barista hands a small sugar packet to the hoodie guy with a sweet smile; his face is frozen in horror, mouth open, sweat pouring, "
                 "his coffee cup shaking; behind her a security camera hangs from the ceiling with a loose unplugged cable",
             act="she offers the sugar packet and chats happily, his mouth falls open and his coffee cup shakes, the loose camera cable swings",
             line="Oh, and you know any repair guy? All our cameras went dead this morning.",
             voice="aria_female"),
    ],
)

# The reference picture for the video (tools/reels/coffee_reference.py): both characters, the phone, the dead camera, no text.
REFERENCE = (
    "vertical 9:16 poster key visual. The hoodie guy and the barista face each other across a coffee counter: the barista holds out a "
    "takeaway coffee cup with a sweet smile, the hoodie guy hides a smartphone behind his back with a huge frozen nervous grin, sweat drops "
    "flying off his head; a security camera on the ceiling behind them with a loose unplugged cable; warm cream and brown coffee shop, "
    "clean uncluttered background with empty space at the top and bottom, both characters large and centred"
)
