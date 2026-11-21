"""Nine GTA 6 launch-week meme Shorts for three channel styles (r29-r37), written from meme MECHANICS, not copied assets.

Channel A "Desk Doodles"  - bright gamer-room comedy, male voices        (r29-r31)
Channel B "Soft Sketch"   - warm home / relationship humour, female voices (r32-r34)
Channel C "Deadpan Cinema" - mock documentary / mock news / epic parody   (r35-r37)

Every line, drawing and joke is original: no game footage, artwork, logos, characters, console or controller shapes,
real people or another creator's script. The game is named only in spoken lines (captions) and in titles/tags as commentary.
Extra keys per scene (read by cine.py): cam, tr, grade, sfx. See spec_mosquito.py for their meaning.
"""
from specs import COMEDY, WARM

ANAT = "clean simple anatomy: every stick figure has exactly one round head, two arms and two legs"
NOTEXT = "no text, no letters, no numbers, no words, no signs, no speech bubbles, vertical 9:16 composition"

STYLE_A = (
    "funny hand-drawn cartoon doodle, simple expressive stick-figure characters with round heads, big dot eyes and huge mouths, "
    f"thick black marker outlines, flat bright saturated colors, clean uncluttered background, {ANAT}, {NOTEXT}"
)
STYLE_B = (
    "warm hand-drawn picture-book doodle, soft pastel flat colours, simple expressive stick-figure characters with round heads, big dot eyes "
    f"and gentle smiles, thick brown pencil outlines, cosy uncluttered background, {ANAT}, {NOTEXT}"
)
STYLE_C = (
    "moody cinematic flat illustration, simple stick-figure characters with round heads and big dot eyes, thick dark outlines, "
    f"dramatic teal and orange lighting with deep soft shadows, uncluttered background, {ANAT}, {NOTEXT}"
)
CLIP = (
    "Keep the same flat hand-drawn look and thick outlines; only the described body action moves. "
    "Static Shot with completely fixed framing. No new objects, props or characters appear, no text."
)

MAN = "a stick-figure young adult man in a grey hoodie with messy black hair and a headset worn backwards, huge round eyes, no mustache"
FRIEND = "a stick-figure young adult man with a short buzz cut and a bright blue t-shirt, huge round eyes, no mustache"
WOMAN = "a stick-figure young adult woman with a long dark ponytail, round glasses and a purple hoodie, huge round eyes, no mustache"
HUSBAND = "a stick-figure husband with short brown hair and a green sweater, huge round eyes, no mustache"
DAD = "a stick-figure dad with short black hair, a round belly and a blue shirt, huge round eyes"
MOM = "a stick-figure mom with a short bob haircut and an orange cardigan, huge round eyes, no mustache"
OLD = "a very old stick-figure man with white hair, round glasses and a tiny red bow tie, huge round eyes, no mustache"
WORKER = "a stick-figure office worker with a short buzz cut and a green shirt, huge round eyes, no mustache"
ANCHOR = "a stick-figure woman news anchor with a neat bob haircut and a red blazer, huge round eyes, no mustache"
MONK = "a bald stick-figure monk in a plain orange robe with a calm face and a small neat beard, big dot eyes"
REPORTER = "a stick-figure reporter in a beige trench coat holding a black microphone, round head, big dot eyes"
SOLO = "a lone stick-figure gamer in a grey hoodie with a headset worn backwards, big dot eyes, no mustache"


def reel(slug, title, hook, voice, music, bpm, palette, chars, tags, scenes, style, key="C Major", music_sec=32.0, noref=()):
    return dict(slug=slug, title=title, hook=hook, voice=voice, music=music, bpm=bpm, palette=palette, chars=chars, tags=tags,
                style=style, clip_style=CLIP, cine=True, key=key, music_sec=music_sec,
                scenes=[dict(img=i, act=a, line=l, **kw) for i, a, l, kw in scenes],
                **({"noref": noref} if noref else {}))


def S(img, act, line, cam, tr, grade, sfx=()):
    return (img, act, line, dict(cam=cam, tr=tr, grade=grade, sfx=list(sfx)))


REELS = [
    # ---------------------------------------------------------------- CHANNEL A: Desk Doodles
    reel("r29_meme_retires", "The 'Before GTA 6' Meme Just Retired", "THE MEME RETIRES", "marcus_male",
         "playful quirky retirement party instrumental, bouncy tuba, clarinet and glockenspiel, jaunty waltz, cartoon comedy score",
         110, "bright office break room with colourful balloons and party streamers", f"{OLD}; {WORKER}",
         "#shorts #gta6 #meme #beforegta6 #funny", [
             S("the old man stands behind a plain wooden podium in an office break room with colourful balloons, a big sheet cake with lit candles on a table beside him, a proud tearful smile, clear empty air above his head with nothing floating there",
               "he lifts his chin proudly and dabs one eye with a tissue",
               "Thirteen years of service. The before GTA 6 joke retires today.",
               [("push", 0.0, (0.5, 0.5))], "dip", "day", [("tada", 0.1)]),
             S("exactly two characters: the green-shirt worker sobbing with huge tears squirting from his eyes while holding a tissue box, the old man patting his shoulder, break room with balloons",
               "the worker sobs with shaking shoulders and tears squirt out while the old man pats his shoulder",
               "His coworkers cried. Everyone said we got this before GTA 6, one last time.",
               [("push", 0.0, (0.4, 0.5)), ("punch", 0.6, (0.4, 0.45))], "cut", "day", [("wail", 0.2)]),
             S("the old man wearing a party hat holds up a shiny gold wristwatch from a small open box with an astonished happy face, balloons behind him",
               "the worker keeps the gold watch held up in his raised hand the whole time while both men smile with delight, nothing else appears",
               "They gave him a gold watch and a speech about his greatest hits.",
               [("pull", 0.0, (0.5, 0.45))], "whip", "warm", [("sparkle", 0.2), ("ding", 0.9)]),
             S("exactly two characters: a tiny stick-figure child holding a balloon stands in a doorway looking up, the old man stares down at the child with huge shocked eyes and his mouth open",
               "the child points up at the old man and the old man's eyes grow even wider",
               "Then a kid whispered: before GTA 7. The old man froze.",
               [("punch", 0.0, (0.55, 0.45)), ("push", 0.4, (0.6, 0.45))], "cut", "alarm", [("scratch", 0.0), ("stinger", 0.1)]),
             S("the old man rips off his party hat and bow tie with both fists raised and a fierce comeback expression, dramatic bright backlight, the worker cheering beside him with arms up",
               "he throws the party hat into the air and raises both fists",
               "He un-retired instantly. Comment your best before GTA 7 joke.",
               [("push", 0.0, (0.5, 0.5)), ("punch", 0.55, (0.5, 0.45))], "zoom", "warm", [("riser", 0.0), ("tada", 1.2)]),
         ], STYLE_A, noref=(4, 5)),

    reel("r30_spoiler_blackout", "PC Gamers Avoiding GTA 6 Spoilers Be Like", "NO SPOILERS PLEASE", "marcus_young",
         "tense comedic sneaky spy instrumental, pizzicato strings, light snare ticks and playful woodwinds, tiptoeing rhythm",
         118, "cosy gamer bedroom with cyan and purple lamp light", MAN,   # the friend is described inside scenes 3 and 5 only: in the shared line he leaked into solo shots
         "#shorts #gta6 #pcgaming #spoilers #funny", [
             S("exactly one character, the gamer alone and fully solid: he sits at a desk wearing huge over-ear headphones with both hands pressed tightly over them, eyes squeezed shut, a glowing monitor in front of him, nobody else in the room",
               "he presses his hands tighter on the headphones and shakes his head, the room and its cyan colours stay exactly the same",
               "PC gamers must wait, so we are avoiding every single spoiler.",
               [("push", 0.0, (0.5, 0.5))], "dip", "night", [("click", 0.2)]),
             S("exactly one character, the gamer alone: he holds a phone at arm's length with his head turned away and his eyes shut tight, his face scrunched, a tiny bin beside him, nobody else in the room",
               "he keeps the small phone in his outstretched hand, turns his head away and scrunches his face, nothing else appears in the room",
               "I muted ten words, three friends, and one entire family group chat.",
               [("drift", 0.0, (0.4, 0.5))], "cut", "night", [("notify", 0.3), ("powerdown", 1.8)]),
             S("exactly two characters: on the left the gamer in the grey hoodie screaming with a wide open pink oval mouth and both hands clamped over his ears, on the right the friend, a stick-figure young adult man with a short buzz cut and a bright blue t-shirt, leaning toward him talking excitedly, smooth faces with no mustache, motion lines around the gamer",
               "the friend leans in talking and the gamer screams with his hands over his ears",
               "My friend said, hey, did you see the ending? I screamed and left.",
               [("shake", 0.0, (0.5, 0.5)), ("punch", 0.5, (0.65, 0.45))], "whip", "alarm", [("scream", 0.9), ("whoosh", 2.4)]),
             S("the gamer gives a stiff exaggerated thumbs up with bulging eyes and his lips pressed into a tight line, standing in a doorway",
               "his thumbs up trembles and his eyes bulge",
               "Now I communicate only with thumbs up and suspicious noises.",
               [("push", 0.0, (0.5, 0.45))], "cut", "day", [("boing", 1.2)]),
             S("exactly two characters facing each other: the friend gently shrugging, the gamer reaching forward in horror with his mouth open very wide and both hands up",
               "the friend shrugs gently and the gamer's mouth opens wide as his hands fly up",
               "He only said it's good. I yelled spoiler! Comment if you've done this.",
               [("pull", 0.0, (0.5, 0.5)), ("punch", 0.6, (0.5, 0.45))], "zoom", "alarm", [("stinger", 1.0), ("rimshot", 3.6)]),
         ], STYLE_A, noref=(2, 3, 4, 5)),

    reel("r31_one_more_mission", "One More GTA 6 Mission Before Bed", "ONE MORE MISSION", "marcus_boy",
         "chill lofi beat that turns into upbeat playful chiptune comedy instrumental, soft synth, bouncy bass, cartoon",
         104, "gamer bedroom lit by a glowing wall TV", MAN,
         "#shorts #gta6 #gaming #gtaflu #funny", [
             S("the gamer sits cross-legged on a bed facing a bright glowing wall TV showing a plain sunny cartoon landscape, a round wall clock on the wall, snacks on the bed",
               "he leans toward the TV with his hands wiggling in front of him",
               "Ten PM. I said one more mission, then straight to bed.",
               [("push", 0.0, (0.5, 0.5))], "dip", "night", [("click", 0.3)]),
             S("exactly one character, a single gamer alone, sitting cross-legged on the bed in front of the glowing TV, three stacked plain silver energy drink cans with blank unmarked sides and two plain pizza boxes beside him, dark circles under his eyes, the wall clock beside the TV, the TV shows a plain sunny landscape with no faces",
               "his heavy eyelids droop then snap open and he leans forward again",
               "Three AM. The one more mission became my entire personality.",
               [("push", 0.0, (0.5, 0.45)), ("punch", 0.7, (0.5, 0.45))], "cut", "night", [("gulp", 1.0), ("notify", 3.0)]),
             S("exactly one character, the gamer alone, slumped and exhausted with a drooping flat mouth and dark bags under half closed tired eyes, standing beside a bright orange sunrise window, three small cartoon birds on the window ledge singing with open beaks, a plain dark TV behind him",
               "he turns slowly toward the window squinting while the birds hop on the ledge",
               "Sunrise. Birds are singing. Why are the birds so loud?",
               [("drift", 0.0, (0.6, 0.5))], "whip", "day", [("birds", 0.0)]),
             S("the gamer wrapped in a blanket holds a phone to his ear in a messy bedroom, a fake sad sniffly face, eyes bloodshot",
               "he coughs weakly into his fist and pats his chest",
               "My boss called. I said, sorry, I caught a very serious flu.",
               [("push", 0.0, (0.5, 0.45))], "cut", "warm", [("notify", 0.0)]),
             S("the gamer lies propped up in bed with a thermometer in his mouth, one hand giving a sneaky thumbs up, the glowing TV behind him",
               "his thumbs up wiggles and he winks",
               "The flu is called GTA, and it's spreading. Who called in sick?",
               [("pull", 0.0, (0.5, 0.5)), ("punch", 0.6, (0.5, 0.45))], "zoom", "warm", [("rimshot", 3.4)]),
         ], STYLE_A, noref=(3, 4, 5)),

    # ---------------------------------------------------------------- CHANNEL B: Soft Sketch
    reel("r32_hotel_room", "He Rented a Hotel Room for GTA 6", "HE RENTED A HOTEL ROOM", "aria_female",
         "warm quirky acoustic comedy instrumental, ukulele, soft hand claps and light bass, gentle and playful",
         98, "warm cosy home interior in soft pastel light", "simple stick-figure characters with round heads, huge round eyes and no mustaches",  # people are described inside the scenes: in the shared line they leaked into solo shots
         "#shorts #gta6 #relationship #funny #gaming", [
             S("the woman sits at a kitchen table holding a paper receipt close to her face with a suspicious raised eyebrow, a packed duffel bag gone from the empty chair beside her",
               "she squints at the receipt and raises one eyebrow",
               "My husband took one bag and said he'd be gone a week.",
               [("push", 0.0, (0.5, 0.5))], "dip", "warm", [("click", 0.3)]),
             S(f"exactly one character ({WOMAN}): close view of her face with narrowed suspicious eyes holding up a small plastic hotel key card, nobody else in the picture",
               "she narrows her eyes and tilts her head slowly",
               "I found a hotel receipt. Room service, a giant television, no explanation.",
               [("push", 0.0, (0.5, 0.45)), ("punch", 0.7, (0.5, 0.45))], "cut", "calm", [("stinger", 0.1)]),
             S(f"exactly one character ({WOMAN}) alone in an empty hotel corridor, a determined stomping pose with clenched fists, pushing a door open, bright dramatic light spilling from the doorway, nobody else anywhere",
               "she pushes the door open firmly with both hands",
               "I marched in, ready for the biggest drama of my life.",
               [("push", 0.0, (0.5, 0.55))], "whip", "warm", [("creak", 0.2), ("riser", 0.8)]),
             S("the husband lies on a hotel bed surrounded by empty snack bags, a glowing TV beside him, messy hair, a guilty half smile with one finger raised to his lips",
               "he lifts one finger to his lips and smiles sheepishly",
               "He just whispered, shh, I'm almost at the good part.",
               [("pull", 0.0, (0.5, 0.5))], "cut", "day", [("ding", 0.6)]),
             S("exactly two characters sitting side by side on a hotel bed sharing an open pizza box, the woman smiling in relief and the husband smiling happily, warm glow from a TV",
               "she sits down and picks up a pizza slice while he smiles at her",
               "So I ordered room service and joined him. Would you?",
               [("pull", 0.0, (0.5, 0.5)), ("push", 0.5, (0.5, 0.5))], "zoom", "warm", [("sparkle", 0.3), ("tada", 2.8)]),
         ], STYLE_B, noref=(3, 4, 5)),

    reel("r33_real_side_quest", "Dad's Real GTA 6 Launch Day Mission", "THE REAL SIDE QUEST", "aria_bright",
         "cheerful sunny family comedy instrumental, ukulele, whistling and glockenspiel, light percussion, bouncy",
         108, "sunny family living room and colourful supermarket aisles in soft pastel light", "simple stick-figure characters with round heads, huge round eyes and no mustaches",
         "#shorts #gta6 #dad #family #funny", [
             S("the dad holds a plain black game box high in front of his chest with a glowing proud grin in a sunny living room",
               "he lifts the black box a little higher and beams",
               "Dad waited thirteen years for launch day, and today it finally came.",
               [("push", 0.0, (0.5, 0.5))], "dip", "day", [("sparkle", 0.3)]),
             S("exactly two characters: the mom hands the dad a very long paper shopping list that unrolls all the way to the floor, she smiles sweetly, the dad's grin falls",
               "the paper list unrolls down to the floor and the dad's smile fades",
               "Mom said, wonderful. First, complete the real side quest: groceries.",
               [("push", 0.0, (0.5, 0.5)), ("punch", 0.65, (0.5, 0.45))], "cut", "warm", [("slidewhistle", 2.8)]),
             S(f"exactly one character ({DAD}) alone: he tiptoes down a colourful supermarket aisle pushing a shopping cart, peeking around the shelf corner with an exaggerated sneaky face like a spy, nobody else in the shop",
               "he tiptoes forward and peeks around the shelf",
               "Dad walked through the supermarket like it was a stealth mission.",
               [("drift", 0.0, (0.4, 0.5))], "whip", "day", [("click", 0.8)]),
             S(f"exactly one character ({DAD}) alone, crouching behind a stack of plain solid-coloured cardboard boxes with no printing and no pictures, holding up one ordinary real mango fruit with plain smooth yellow-orange skin triumphantly with a big grin, supermarket background",
               "he pops up holding the mango high and grins",
               "He dodged the cart, hid behind cereal, and stole the last mango.",
               [("push", 0.0, (0.5, 0.5)), ("punch", 0.75, (0.5, 0.4))], "cut", "day", [("boing", 3.2)]),
             S("exactly two characters at a kitchen doorway: the dad carrying grocery bags on both arms looking proud, the mom hugging him with a thumbs up, the black game box glowing on the table behind",
               "the dad lifts both bags proudly and the mom nods with a smile",
               "Quest complete. Now tell me your dad's weirdest launch day mission.",
               [("pull", 0.0, (0.5, 0.5))], "zoom", "warm", [("tada", 0.1)]),
         ], STYLE_B, noref=(2, 3, 4, 5)),

    reel("r34_buying_twice", "Buying GTA 6 Twice: Console Now, PC Later", "SAME GAME, TWO RECEIPTS", "aria_low",
         "gentle wry deadpan comedic instrumental, muted piano, soft upright bass and brushed drums, dry and playful",
         92, "tidy living room with a warm wooden shelf in soft pastel light", f"{FRIEND}; a small brown cartoon wallet with two big dot eyes and a worried mouth",
         "#shorts #gta6 #pcgaming #console #funny", [
             S("the young man stands proudly beside a glowing TV holding up a plain black game box in one hand and a long paper receipt in the other",
               "he raises the box and the receipt and grins",
               "He bought the game on console so he could play it today.",
               [("push", 0.0, (0.5, 0.5))], "dip", "day", [("click", 0.3)]),
             S("close view of the small brown cartoon wallet sitting on a table with two wide worried eyes and tiny sweat drops flying off",
               "the wallet shakes and the tiny sweat drops fly off",
               "Next year he'll buy it again on PC. Same game, second receipt.",
               [("push", 0.0, (0.5, 0.5)), ("punch", 0.7, (0.5, 0.5))], "cut", "calm", [("gulp", 2.6)]),
             S("the small brown cartoon wallet staring flatly straight forward with half closed eyes and a deadpan mouth, a single coin sliding off the table edge",
               "the wallet blinks slowly while the coin slides off",
               "His wallet looked into the camera like it was starring in a documentary.",
               [("push", 0.0, (0.5, 0.5))], "whip", "cold", [("cricket", 0.5)]),
             S("the young man stands on the floor next to a waist-high wooden shelf, proudly showing two identical plain black game boxes side by side on the shelf with a big proud grin, normal human scale",
               "he sweeps his hand across the two boxes proudly and nods",
               "He calls it collecting editions. The bank calls it a concern.",
               [("pull", 0.0, (0.5, 0.5))], "cut", "warm", [("ding", 0.4), ("sadtrombone", 3.3)]),
             S("exactly two characters: the young man leans on a table holding the small crying wallet in both hands with an apologetic smile, the wallet has big tears",
               "he strokes the wallet gently while it trembles",
               "Would you buy it twice, or wait for PC? Comment honestly.",
               [("push", 0.0, (0.5, 0.5))], "zoom", "calm", [("wail", 0.2)]),
         ], STYLE_B, noref=(2, 3, 4, 5)),

    # ---------------------------------------------------------------- CHANNEL C: Deadpan Cinema
    reel("r35_pc_gamer_wild", "PC Gamers in the Wild: GTA 6 Launch Week", "IN THE WILD", "marcus_deep",
         "slow cinematic nature documentary score, soft strings, low piano, hushed and gentle, sense of wonder",
         72, "dim hallway at night with warm orange light spilling from a window", SOLO,
         "#shorts #gta6 #pcgaming #documentary #funny", [
             S("wide shot of a dim hallway at night, a lone stick-figure gamer in a grey hoodie stands at a large window, warm orange light spills onto him, through the window a bright living room with two small happy silhouettes",
               "he leans toward the window and breathes a patch of mist on the glass",
               "Here, in the quiet hallway, we observe the rare PC gamer.",
               [("push", 0.0, (0.5, 0.5))], "dip", "cold", [("riser", 0.0)]),
             S("close view of the gamer's face gently pressed to the window glass with huge wistful eyes and orange glow reflected on his cheek",
               "his eyes follow something slowly and he blinks",
               "While the others feast on launch day, he watches from the cold.",
               [("push", 0.0, (0.5, 0.45))], "cut", "cold", [("cricket", 0.6)]),
             S("the gamer in the dim hallway with his eyes closed and his chin raised high, sniffing the air, tiny dust sparkles floating around him",
               "he lifts his chin and sniffs the air slowly",
               "He sniffs the air for a PC release date. Nothing.",
               [("drift", 0.0, (0.5, 0.4))], "whip", "cold", [("whoosh", 0.1)]),
             S("the gamer slumped in a chair in a dark room before a bright blank monitor with a glowing computer tower beside him, his reflection on the screen",
               "his finger taps the desk again and again",
               "He returns to his tower and refreshes the page. Again.",
               [("push", 0.0, (0.5, 0.5)), ("punch", 0.7, (0.55, 0.45))], "cut", "night", [("click", 1.2), ("click", 1.9), ("click", 2.6)]),
             S("wide silhouette of the gamer sitting calm and still at his desk beside a moonlit window with the computer tower glowing softly, serene",
               "he closes his eyes and nods slowly",
               "Scientists say he will wait. Patience is his only upgrade.",
               [("pull", 0.0, (0.5, 0.5))], "dip", "calm", [("heart", 0.5)]),
         ], STYLE_C, key="D minor", noref=(2, 3, 4, 5)),

    reel("r36_internet_empty", "BREAKING: The Internet Is Empty (GTA 6)", "THE INTERNET IS EMPTY", "seraphina_main",
         "serious television news broadcast theme parody, tense low brass pulse, snare rolls and dramatic stings, funny and urgent",
         110, "tidy television news studio with plain blue backdrop", "simple stick-figure characters with round heads and big dot eyes",
         "#shorts #gta6 #news #funny #gaming", [
             S("the news anchor sits at a studio desk looking seriously into the camera, a plain blue backdrop with a plain globe, papers in her hands",
               "she shuffles her papers and turns to the camera",
               "Breaking news. The internet is completely empty today.",
               [("push", 0.0, (0.5, 0.5))], "dip", "cold", [("stinger", 0.1)]),
             S(f"exactly one character ({REPORTER}) stands in the middle of a huge empty dark room, a small dry tumbleweed rolling past his feet",
               "the tumbleweed rolls past and the reporter shrugs",
               "Our reporter is live in the group chat. Nobody replied since Thursday.",
               [("drift", 0.0, (0.4, 0.5))], "cut", "night", [("cricket", 0.5)]),
             S("the news anchor presses one finger to her earpiece with her eyebrows rising high and her eyes widening, studio desk",
               "she presses her earpiece and her eyebrows rise",
               "Officials confirm everyone is outside, in a city that does not exist.",
               [("push", 0.0, (0.5, 0.45)), ("punch", 0.7, (0.5, 0.45))], "whip", "cold", [("notify", 0.2)]),
             S(f"exactly one character ({SOLO}) sits in a dim room at a tiny old computer with a small glow, giving a proud thumbs up, nobody else around",
               "he gives a proud thumbs up and bobs his head",
               "One man remains online. He is playing a very old game.",
               [("pull", 0.0, (0.5, 0.5))], "cut", "night", [("click", 0.4), ("ding", 2.4)]),
             S("the news anchor sits calmly with folded hands and a gentle smile, a night sky visible through a window behind her",
               "she folds her hands and smiles gently at the camera",
               "We now return to regular silence. Stay strong, everybody.",
               [("push", 0.0, (0.5, 0.5))], "dip", "calm", [("powerdown", 2.0)]),
         ], STYLE_C, key="E minor", noref=(2, 4)),

    reel("r37_waiting_monk", "The PC Monk Who Waits for GTA 6", "THE WAITING MONK", "seraphina_low",
         "epic meditative cinematic instrumental, deep gong, slow taiko drums building, soft choir pad, majestic and funny",
         76, "misty mountain peak above the clouds at dawn", MONK,
         "#shorts #gta6 #pcgaming #monk #funny", [
             S("the monk sits cross-legged and serene on a mountain peak above a sea of clouds at dawn, a small cartoon sun on the horizon",
               "he sits perfectly still and his robe flutters in the wind",
               "On a mountain, a PC monk has waited thirteen years.",
               [("pull", 0.0, (0.5, 0.5))], "dip", "calm", [("ding", 0.2)]),
             S("the monk sits unmoving with his eyes closed in the foreground, far below on a winding road tiny toy-like cars race past, misty valley",
               "the monk stays perfectly still while his robe ripples",
               "Below, console players race by, laughing. He does not move.",
               [("drift", 0.0, (0.5, 0.45))], "cut", "cold", [("whoosh", 0.3), ("whoosh", 2.0)]),
             S("close view of the monk's face, one eye open with a slight knowing smirk and one raised eyebrow, golden dawn light",
               "one of his eyes opens slowly",
               "Then, in his mind, their footage stutters. One eye opens.",
               [("push", 0.0, (0.5, 0.45)), ("punch", 0.75, (0.5, 0.45))], "whip", "warm", [("click", 2.2)]),
             S("the monk smiling gently with closed eyes and golden light glowing behind his head",
               "his smile widens slowly and he nods",
               "Thirty frames. He smiles. Waiting is a spiritual practice.",
               [("push", 0.0, (0.5, 0.5))], "cut", "warm", [("sparkle", 1.2)]),
             S("the monk stands with both arms raised toward a huge glowing golden sunrise above the clouds, majestic low angle",
               "he raises his arms slowly toward the sun",
               "Sixty frames of peace await. Patience, young one. Patience.",
               [("pull", 0.0, (0.5, 0.55)), ("punch", 0.6, (0.5, 0.45))], "zoom", "warm", [("riser", 0.0), ("tada", 2.8)]),
         ], STYLE_C, key="D minor", noref=(2, 5)),

    # ---------------------------------------------------------------- CHANNEL B: the tenth concept (storage meme)
    reel("r38_delete_the_photos", "Mom Said Delete What You Don't Need", "DELETE WHAT YOU DON'T NEED", "aria_female",
         "warm quirky acoustic comedy instrumental, soft piano, gentle hand claps and a playful upright bass, dry and tender",
         100, "soft pastel home interior with a glowing desktop computer and a warm lamp", f"{WOMAN}; {MOM}",
         "#shorts #gta6 #mom #gaming #funny", [
             S("the woman sits at a desk facing a glowing monitor showing a plain almost-full storage bar with no words, her mom standing behind her with both hands on her hips and a practical expression, a small stack of printed photographs on the desk",
               "she stares at the glowing monitor with huge shocked eyes while her mom folds her arms",
               "The game needed two hundred gigabytes. Mom said, delete what you don't need.",
               [("push", 0.0, (0.5, 0.5))], "dip", "day", [("click", 0.2)]),
             S("the woman at the desk clicking a glowing monitor with a confident grin, her mom pointing one finger at a small plain folder shape on the screen, three stacked plain game boxes with blank sides beside the desk",
               "she clicks the monitor confidently while her mom points firmly at the screen",
               "I deleted old games first. Easy. Then she pointed at my photo folder.",
               [("push", 0.0, (0.5, 0.5)), ("punch", 0.7, (0.5, 0.45))], "cut", "warm", [("click", 0.3)]),
             S("close view of the woman holding a phone showing a simple drawing of a tiny child, her mom beside her with a matter-of-fact raised eyebrow, nobody else in the room",
               "she holds the phone steady while her mom raises one eyebrow",
               "Those are baby photos, I said. She said, you never look at them.",
               [("push", 0.0, (0.5, 0.45))], "cut", "calm", [("gulp", 0.6)]),
             S("the woman stares at an empty glowing photo folder with a blank face, her mom holding an empty photo album with a hopeful smile, an open empty cardboard box on the floor",
               "she stares blankly at the screen while her mom opens the empty album hopefully",
               "I archived twelve years in ten seconds. Then she asked to see one.",
               [("drift", 0.0, (0.5, 0.5))], "whip", "cold", [("sadtrombone", 2.2)]),
             S("the mom hands the woman a thick printed photo album with a proud gentle smile, the woman hugging it with huge relieved eyes, a glowing monitor behind them showing a nearly full storage bar",
               "the mom hands over the album and the woman hugs it with visible relief",
               "Mom kept the good ones. Tag someone whose parents saved everything.",
               [("pull", 0.0, (0.5, 0.5)), ("punch", 0.6, (0.5, 0.45))], "zoom", "warm", [("sparkle", 0.3), ("tada", 2.6)]),
         ], STYLE_B, key="F major", noref=(3, 4, 5)),
]

CHANNELS = {
    "A": dict(name="Desk Doodles", look="bright gamer-room doodle, fast jokes, male voices", reels=["r29_meme_retires", "r30_spoiler_blackout", "r31_one_more_mission"]),
    "B": dict(name="Soft Sketch", look="warm pastel home and relationship humour, female voices", reels=["r32_hotel_room", "r33_real_side_quest", "r34_buying_twice", "r38_delete_the_photos"]),
    "C": dict(name="Deadpan Cinema", look="mock documentary / news / epic parody, dramatic teal-orange, deadpan narration", reels=["r35_pc_gamer_wild", "r36_internet_empty", "r37_waiting_monk"]),
}


def _copy(title, desc, hash_, tags, pin):
    return dict(yt_title=title, yt_desc=desc, yt_hash=hash_, tags=tags, ig=desc.split("\n")[0], ig_hash=hash_ + " #funnyreels #animation", pin=pin)


COPY = {
    "r29_meme_retires": _copy(
        "The 'Before GTA 6' Meme Just Retired 😭",
        "After thirteen years of service, the 'before GTA 6' joke finally retires... until a kid says 'before GTA 7'. 🎂\n\n"
        "Comment your best 'before GTA 7' joke so he goes out right.\n\nOriginal cartoon comedy - no game footage used.",
        "#shorts #gta6 #meme", ["gta 6 memes", "before gta 6", "before gta 7", "gta 6 launch", "gaming memes", "funny gaming shorts"],
        "Best 'before GTA 7' joke wins the gold watch."),
    "r30_spoiler_blackout": _copy(
        "PC Gamers Avoiding GTA 6 Spoilers Be Like 😂",
        "PC players have to wait, so every spoiler is the enemy. Ten muted words, three muted friends, one muted family chat. 🎧\n\n"
        "Tag the friend who 'only said it's good'.\n\nOriginal cartoon comedy - no game footage used.",
        "#shorts #gta6 #pcgaming", ["gta 6 pc", "gta 6 spoilers", "pc gamer meme", "gta 6 memes", "waiting for gta 6 pc", "gaming humor"],
        "How long could YOU avoid spoilers? Be honest."),
    "r31_one_more_mission": _copy(
        "One More GTA 6 Mission Before Bed 💀",
        "Ten PM: one more mission. Three AM: it's my personality. Sunrise: the birds are too loud. The flu is called GTA. 🤒\n\n"
        "Who else called in sick? Comment your excuse.\n\nOriginal cartoon comedy - no game footage used.",
        "#shorts #gta6 #gaming", ["one more mission", "gta flu", "gta 6 memes", "gamer sick day", "gta 6 launch", "gaming relatable"],
        "Best excuse to call in sick for launch day wins."),
    "r32_hotel_room": _copy(
        "He Rented a Hotel Room for GTA 6 😂",
        "She found the hotel receipt, marched in ready for drama... and he was just 'almost at the good part'. 🏨\n\n"
        "Would you have joined him? Tell me below.\n\nOriginal cartoon comedy - no game footage used.",
        "#shorts #gta6 #relationship", ["gta 6 hotel room", "gta 6 memes", "gamer husband funny", "relationship humor", "gta 6 launch", "funny couples"],
        "Would you join him or lock the door?"),
    "r33_real_side_quest": _copy(
        "Dad's Real GTA 6 Launch Day Mission 🛒",
        "Dad waited thirteen years for launch day. Mom handed him the real side quest: groceries. 🥭\n\n"
        "Tell me your dad's weirdest launch day mission.\n\nOriginal cartoon comedy - no game footage used.",
        "#shorts #gta6 #dad", ["gta 6 dad", "gta 6 memes", "dad gamer funny", "family humor", "gta 6 launch day", "side quest"],
        "What was your dad's real side quest?"),
    "r34_buying_twice": _copy(
        "Buying GTA 6 Twice: Console Now, PC Later 💸",
        "Same game, second receipt. He calls it collecting editions. His wallet is looking at the camera. 😳\n\n"
        "Would you buy it twice or wait for PC? Comment honestly. (This is a joke, not financial advice.)\n\nOriginal cartoon comedy - no game footage used.",
        "#shorts #gta6 #pcgaming", ["gta 6 pc release", "buy twice", "gta 6 console vs pc", "gta 6 memes", "gamer wallet", "gaming humor"],
        "Console now or PC later? One word only."),
    "r35_pc_gamer_wild": _copy(
        "PC Gamers in the Wild: GTA 6 Launch Week 🌿",
        "A nature documentary about the rare PC gamer, watching launch week through the window. 🪟\n\n"
        "Scientists say he will wait. Do you?\n\nOriginal cartoon comedy - no game footage used.",
        "#shorts #gta6 #pcgaming", ["gta 6 pc", "pc gamer memes", "gta 6 launch", "documentary parody", "gta 6 memes", "gaming humor"],
        "Spotted a PC gamer in the wild? Describe it."),
    "r36_internet_empty": _copy(
        "BREAKING: The Internet Is Empty (GTA 6) 🚨",
        "Our reporter is live in the group chat. Nobody has replied since Thursday. Officials confirm everyone is outside, in a city that does not exist. 📺\n\n"
        "Stay strong out there.\n\nOriginal cartoon comedy - no game footage used.",
        "#shorts #gta6 #news", ["gta 6 launch", "internet is empty", "gta 6 memes", "news parody", "group chat silent", "gaming humor"],
        "Reply if you are the one man still online."),
    "r37_waiting_monk": _copy(
        "The PC Monk Who Waits for GTA 6 🧘",
        "On a mountain, a PC monk has waited thirteen years. Waiting is a spiritual practice. (The frame-rate talk is a meme joke, not a benchmark.) 🏔️\n\n"
        "Patience, young one.\n\nOriginal cartoon comedy - no game footage used.",
        "#shorts #gta6 #pcgaming", ["gta 6 pc", "pc monk", "gta 6 memes", "waiting for pc", "gta 6 frame rate meme", "gaming humor"],
        "How many years has your inner monk waited?"),
    "r38_delete_the_photos": _copy(
        "Mom Said Delete What You Don't Need 😭",
        "The game needed two hundred gigabytes. Mom meant old games. She also meant your baby photos. 📸\n\n"
        "Tag someone whose parents saved every photo. They are the real heroes.\n\nOriginal cartoon comedy - no game footage used.",
        "#shorts #gta6 #mom #gaming", ["gta 6 storage", "delete what you dont need", "gta 6 memes", "mom gamer funny", "gaming storage meme", "funny family shorts"],
        "Would you survive one hour with your photos folder?"),
}

THUMBS = {
    "r29_meme_retires": ("MEME RETIRES", "#FFE500", "a very old stick-figure man with white hair, round glasses and a red bow tie holding a shiny gold watch with a tearful proud smile, party balloons, empty space at the top"),
    "r30_spoiler_blackout": ("NO SPOILERS", "#FFE500", "a stick-figure young man in a grey hoodie with huge headphones pressed over his ears and eyes squeezed shut, bright cyan and purple background, empty space at the top"),
    "r31_one_more_mission": ("ONE MORE MISSION", "#9BFF5C", "a stick-figure young man in a grey hoodie with dark circles under huge eyes sitting among energy drink cans in front of a glowing TV, sunrise through a window, empty space at the top"),
    "r32_hotel_room": ("HOTEL ROOM", "#FFFFFF", "a stick-figure husband in a green sweater lying on a hotel bed surrounded by snack bags with a finger on his lips, a glowing TV, soft warm pastel colours, empty space at the top"),
    "r33_real_side_quest": ("REAL SIDE QUEST", "#FFFFFF", "a stick-figure dad in a blue shirt holding a bright mango and two grocery bags with a proud grin in a colourful supermarket, soft pastel colours, empty space at the top"),
    "r34_buying_twice": ("TWO RECEIPTS", "#FFFFFF", "a small brown cartoon wallet with two big worried dot eyes and sweat drops beside two identical black boxes, soft warm colours, empty space at the top"),
    "r35_pc_gamer_wild": ("IN THE WILD", "#FFB347", "a lone stick-figure gamer in a grey hoodie pressing his face to a large window with warm orange light spilling out in a dark hallway, teal and orange, empty space at the top"),
    "r36_internet_empty": ("INTERNET EMPTY", "#FF4D4D", "a stick-figure woman news anchor in a red blazer with a shocked face at a studio desk, an empty dark room behind her, teal and orange, empty space at the top"),
    "r37_waiting_monk": ("THE WAITING MONK", "#FFE500", "a bald stick-figure monk in an orange robe sitting cross-legged on a mountain peak above the clouds at golden dawn, empty space at the top"),
    "r38_delete_the_photos": ("DELETE WHAT?", "#FFFFFF", "a stick-figure mom with a short bob haircut and an orange cardigan pointing firmly at a glowing computer screen while a stick-figure woman with a ponytail and purple hoodie stares in shock, soft pastel colours, empty space at the top"),
}
FINAL = {slug: ("a", 280) for slug in THUMBS}
ONE_LINE = {"r29_meme_retires", "r30_spoiler_blackout", "r32_hotel_room", "r35_pc_gamer_wild", "r36_internet_empty"}
