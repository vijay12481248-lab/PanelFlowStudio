"""Ten positive fan-comedy dialogue Shorts (r39-r48) from this week's anime / gaming / movie trends (2026-11-21).

Format: two characters, one clear visual gag per scene, alternating voices (scene "voice" overrides the reel voice), a punchline in scene 5.
No real people, no politics, nothing criticised. Original anime-style characters only: show and game names appear only in titles and tags.
Run: REEL_SPEC=spec_trend10 REEL_OUT_DIR=reels_trend10 REEL_SILENT_CLIPS=1 .venv\\Scripts\\python.exe -u tools/reels/run_gta6_launch.py <stage>
"""
from specs import COMEDY

ANAT = "correct anatomy: every character has exactly one head, two arms with two simple clean hands, and two legs"
NOTEXT = "no text, no letters, no numbers, no words, no signs, no speech bubbles, no thought bubbles, vertical 9:16 composition"
EXPR = "big sparkling expressive anime eyes and very exaggerated funny facial expressions"
STYLE_A = (f"colourful 2D anime illustration of original characters, clean cel shading, crisp line art, vibrant saturated colours, detailed hair, {EXPR}, "
           f"soft gradient background, {ANAT}, {NOTEXT}")
STYLE_B = (f"warm 2D anime illustration of original characters, soft cel shading, gentle pastel and golden light, cosy detailed home background, {EXPR}, "
           f"crisp line art, {ANAT}, {NOTEXT}")
STYLE_C = (f"cinematic 2D anime illustration of original characters, dramatic lighting with warm orange and cool blue colours, clean cel shading, crisp line art, "
           f"{EXPR}, {ANAT}, {NOTEXT}")
CLIP = "Keep the same 2D anime illustration look and line art; only the described body action moves. Static Shot with completely fixed framing. No new objects, props or characters appear, no text."
GEN = "original anime-style characters with big expressive eyes, clean simple hands and no mustaches"

MUSIC_A = "playful upbeat anime-comedy instrumental, bouncy synth, light drums and pizzicato, energetic and cheerful"
MUSIC_B = "warm cheerful family-comedy instrumental, ukulele, whistling, glockenspiel and light percussion, sunny and playful"
MUSIC_C = "fun big-band cartoon comedy instrumental, bouncy brass, upright bass and snare, lively and mischievous"

FAN = "an anime-style teenage fan with messy black hair, big sparkling brown eyes and a red hoodie"
FRIEND = "an anime-style girl with a short blond bob haircut, big blue eyes and a yellow sweater"
BOY = "an anime-style boy with spiky brown hair, a white headband, big green eyes and a green t-shirt"
MOM = "an anime-style mom with a short dark bob haircut, kind brown eyes and an orange cardigan"
DAD = "a handsome tall anime-style man with spiky silver-grey hair, a sharp jawline, thin elegant eyebrows, calm dark eyes and a blue shirt"
GIRL = "an anime-style young woman with round glasses, a long dark ponytail, big purple eyes and a purple hoodie"
GUY = "an anime-style young man with a big backpack, short brown hair, friendly brown eyes and a grey t-shirt"
KID = "an anime-style small kid with spiky hair, big green eyes and a green t-shirt"
TEEN = "an anime-style teenage boy with spiky orange hair, big green eyes and a green t-shirt"
BUDDY = "an anime-style young man with short blond hair, blue eyes and a yellow sweater"
CAT = "a fluffy orange cartoon cat with big round eyes"
PIG = "a pink cartoon piggy bank with big dot eyes"


def reel(slug, title, hook, voice, music, bpm, style, tags, scenes):
    return dict(slug=slug, title=title, hook=hook, voice=voice, music=music, bpm=bpm, palette="bright cheerful colours", chars=GEN, tags=tags,
                style=style, clip_style=CLIP, cine=True, key="C Major", music_sec=28.0, noref=(2, 3, 4, 5), scenes=scenes)


def S(voice, img, act, line, cam, tr, grade, sfx=()):
    cam = list(cam)
    if cam[0][1] > 0:   # cine.py needs a camera shot that starts at 0.0 (a scene whose only move is a late punch crashed it)
        cam.insert(0, ("push", 0.0, cam[0][2]))
    return dict(voice=voice, img=img, act=act, line=line, cam=cam, tr=tr, grade=grade, sfx=list(sfx))


PUSH, PULL, PUNCH = ("push", 0.0, (0.5, 0.5)), ("pull", 0.0, (0.5, 0.5)), ("punch", 0.6, (0.5, 0.45))

REELS = [
    reel("r39_cliffhanger", "To Be Continued?! Anime Cliffhanger Pain", "TO BE CONTINUED?!", "marcus_young", MUSIC_A, 120, STYLE_A,
         "#shorts #anime #animememes #relatable #funny", [
        S("marcus_young", f"{FAN} jumps up from a couch with both fists raised and a huge excited grin, {FRIEND} sits beside him eating popcorn, a bright TV glows",
          "the fan bounces up and down with excitement while the friend munches popcorn",
          "This is the best episode ever! He's finally going to win!", [PUSH], "dip", "day", [("sparkle", 0.3)]),
        S("aria_bright", f"{FRIEND} calmly points at a plain black TV screen with a gentle smile, {FAN} is frozen in mid-air with huge round eyes and an open mouth",
          "the friend points at the TV and the fan freezes stiff in mid-air",
          "And now the screen says: to be continued.", [PUSH, PUNCH], "cut", "day", [("scratch", 0.0), ("stinger", 0.1)]),
        S("marcus_young", f"{FAN} with his white see-through ghost soul floating out of his wide open mouth, his body stiff and pale, eyes blank white",
          "the pale ghost soul floats up and out of the fan's open mouth",
          "To be CONTINUED? He was right there!", [PUSH, PUNCH], "cut", "alarm", [("wail", 0.2)]),
        S("aria_bright", f"{FRIEND} kindly patting the stiff pale shoulder of {FAN}, a warm sympathetic smile, living room",
          "the friend pats the fan's shoulder gently",
          "Don't worry. Next episode is in seven days.", [PULL], "cut", "day", [("ding", 0.2)]),
        S("marcus_young", f"exactly one person: {FAN} sitting alone on a couch covered in cobwebs, dust and a huge pile of plain blank unprinted snack wrappers, a tiny spider hanging beside him, thumbs up with a calm happy grin",
          "the fan sits perfectly still and gives a thumbs up while a tiny spider lowers on its thread",
          "Fine. I'll wait right here. Bring snacks.", [PUSH, PUNCH], "zoom", "warm", [("rimshot", 2.6)]),
    ]),
    reel("r40_training_arc", "My Anime Training Arc Starts Today", "TRAINING ARC!", "marcus_boy", MUSIC_A, 124, STYLE_A,
         "#shorts #anime #maincharacter #relatable #funny", [
        S("marcus_boy", f"{BOY} stands in a sunny backyard with clenched fists, burning determined eyes and dramatic wind blowing his hair",
          "his hair blows in the wind and he clenches his fists with fierce determination",
          "Today my training arc begins!", [PUSH], "dip", "day", [("riser", 0.0)]),
        S("marcus_boy", f"{BOY} doing one wobbly push-up on the grass, tongue sticking out, sweat drops flying, shaking arms",
          "his arms wobble as he pushes up once and sweat flies off him",
          "Day one. Push-ups: three. I'm exhausted.", [PUNCH], "cut", "day", [("thud", 1.0)]),
        S("marcus_boy", f"{BOY} lying flat on the grass like a starfish, looking up at the sky with huge pleading eyes",
          "he lies flat and stretches both arms to the sky with pleading eyes",
          "Where is my sudden power-up?!", [PULL], "cut", "day", [("sadtrombone", 0.8)]),
        S("aria_low", f"{MOM} leans out of a window smiling and holding a big bowl of steaming rice",
          "the mom leans out of the window and lifts the rice bowl with a warm smile",
          "Maybe try breakfast first, hero.", [PUSH], "whip", "warm", [("ding", 0.3)]),
        S("marcus_boy", f"{BOY} flexing both arms with a giant empty rice bowl at his feet and a golden glowing aura around him, huge triumphant grin",
          "he flexes his arms and the golden glow pulses around him",
          "Power-up unlocked! Thanks, Mom!", [PUSH, PUNCH], "zoom", "warm", [("tada", 0.2), ("sparkle", 1.0)]),
    ]),
    reel("r41_watchlist", "My Anime Watchlist Is Out of Control", "MY WATCHLIST", "aria_female", MUSIC_A, 118, STYLE_A,
         "#shorts #anime #watchlist #relatable #funny", [
        S("aria_female", f"{GIRL} at a cafe table smiling with curiosity, leaning toward {GUY} who sits across from her with a huge backpack",
          "she leans in with a curious smile",
          "So, what are you watching this season?", [PUSH], "dip", "day", [("click", 0.3)]),
        S("marcus_male", f"{GUY} proudly holding up both hands with all ten fingers spread, a huge confident grin, cafe table",
          "he wiggles all his spread fingers proudly",
          "Everything! Fourteen shows!", [PUNCH], "cut", "day", [("boing", 0.5)]),
        S("aria_female", f"{GIRL} with her jaw dropped to the table and huge shocked eyes, cafe",
          "her jaw drops and her eyes grow huge",
          "Fourteen?! When do you sleep?", [PUSH, PUNCH], "cut", "alarm", [("scream", 0.2)]),
        S("marcus_male", f"{GUY} unrolling an extremely long blank paper scroll covered in tiny coloured squares that unrolls across the cafe floor, proud grin",
          "the long scroll unrolls across the floor and he beams",
          "My plan: finish them all by twenty thirty-one.", [PULL], "whip", "day", [("slidewhistle", 0.3)]),
        S("aria_female", f"{GIRL} and {GUY} laughing together at the cafe table, she gives a thumbs up",
          "they laugh and she gives a thumbs up",
          "Honestly? Same. Backlog is a lifestyle.", [PUSH], "zoom", "warm", [("rimshot", 1.8)]),
    ]),
    reel("r42_opening_dance", "Never Skip the Anime Opening!", "NEVER SKIP THE OPENING", "seraphina_main", MUSIC_A, 126, STYLE_A,
         "#shorts #anime #animeopening #relatable #funny", [
        S("seraphina_main", f"{FRIEND} on a couch pointing a remote control at a glowing TV with a bored casual face, {FAN} sitting next to her",
          "the friend points the remote at the TV casually",
          "Skip the intro so we can start!", [PUSH], "dip", "day", [("click", 0.3)]),
        S("marcus_boy", f"{FAN} clutching his chest in total horror with a gasping open mouth and huge shocked eyes, the friend beside him",
          "he gasps and clutches his chest in horror",
          "Skip the opening?! Never! It's art!", [PUNCH], "cut", "alarm", [("scratch", 0.0), ("stinger", 0.2)]),
        S("marcus_boy", f"{FAN} standing on the couch in a dramatic pose, one arm pointing at the sky, wind in his hair, sparkles and shiny stars behind him",
          "he points to the sky while his hair blows and stars twinkle",
          "Ninety seconds of pure music and drama!", [PULL, PUNCH], "zoom", "warm", [("riser", 0.0), ("sparkle", 1.2)]),
        S("seraphina_main", f"{FRIEND} with a sweat drop and a bewildered smile watching {FAN} who strikes a pose on the couch",
          "she watches with a sweat drop and a confused smile",
          "Okay... you're dancing in the living room.", [PUSH], "cut", "day", [("cricket", 0.3)]),
        S("seraphina_main", f"{FRIEND} and {FAN} dancing happily together side by side with arms in the air, sparkles all around",
          "they dance side by side with their arms in the air",
          "Fine. Pass the remote. Play it again!", [PUNCH], "zoom", "warm", [("tada", 0.2)]),
    ]),
    reel("r43_dad_pots", "Dad Plays the Old Zelda Again", "DAD KNOWS EVERY SECRET", "marcus_deep", MUSIC_B, 112, STYLE_B,
         "#shorts #zelda #gaming #dad #funny", [
        S("marcus_boy", f"{KID} holds up a plain game box with a huge excited smile toward {DAD} who sits on a sofa, warm living room",
          "the kid bounces and holds up the game box",
          "Dad, your favourite old adventure is back!", [PUSH], "dip", "warm", [("sparkle", 0.3)]),
        S("marcus_deep", f"{DAD} stands up heroically holding a wooden spoon like a sword, chest out, a very proud face, living room",
          "he rises and points the wooden spoon forward like a sword",
          "Stand back, son. I know every secret.", [PUSH, PUNCH], "cut", "warm", [("riser", 0.0)]),
        S("marcus_deep", f"{DAD} swinging the wooden spoon and smashing kitchen clay pots that burst into pieces, big happy grin, kitchen",
          "he swings the spoon and the clay pots burst into pieces",
          "First rule: break every single pot!", [PUNCH], "whip", "day", [("crash", 0.5), ("crash", 1.4)]),
        S("marcus_boy", f"{KID} pointing with a horrified open mouth at the broken pieces of a flower vase on the floor",
          "the kid points at the broken vase with his mouth open",
          "Dad... that was Mom's vase.", [PUSH], "cut", "alarm", [("stinger", 0.1)]),
        S("marcus_deep", f"{DAD} hiding halfway behind a sofa with a nervous guilty smile while {MOM} stands in the doorway with folded arms",
          "he peeks over the sofa with a nervous smile while the mom taps her foot",
          "Honey! I found... a hidden treasure!", [PULL], "zoom", "warm", [("sadtrombone", 1.6)]),
    ]),
    reel("r44_mom_tank", "Mom Joins the Raid", "MOM JOINS THE RAID", "aria_low", MUSIC_B, 116, STYLE_B,
         "#shorts #gaming #wow #mom #funny", [
        S("aria_low", f"{MOM} stands in a doorway holding a ladle with a warm smile, a kitchen behind her",
          "she lifts the ladle with a warm smile",
          "Dinner is ready! Come eat now!", [PUSH], "dip", "warm", [("ding", 0.2)]),
        S("marcus_young", f"{TEEN} wearing a headset sits at a computer with intense focused eyes and a sweat drop, a glowing screen",
          "he leans toward the screen with intense eyes",
          "Mom, I'm in a dungeon. Five minutes!", [PUSH, PUNCH], "cut", "day", [("click", 0.3)]),
        S("aria_low", f"{MOM} tilting her head with a curious eyebrow raised, leaning in toward the computer",
          "she tilts her head and leans in curiously",
          "A dungeon? What's inside, exactly?", [PUSH], "cut", "warm", []),
        S("marcus_young", f"{TEEN} pointing at the glowing screen with a wide open mouth, a giant red glow on his face",
          "he points at the screen with wide eyes",
          "A giant boss! We need a tank!", [PUNCH], "whip", "alarm", [("boom", 0.2)]),
        S("aria_low", f"{MOM} wearing a frying pan as a shield and holding the ladle like a sword, a heroic pose with a fierce determined smile",
          "she raises the pan and ladle in a heroic pose",
          "I've been tanking dinner for twenty years. Move over!", [PUSH, PUNCH], "zoom", "warm", [("tada", 0.2), ("riser", 0.0)]),
    ]),
    reel("r45_cat_hat", "After the Cat Movie, Our Cat Changed", "THE CAT BECAME THE STAR", "seraphina_low", MUSIC_B, 108, STYLE_B,
         "#shorts #catinthehat #movies #cats #funny", [
        S("marcus_male", f"{DAD} and {MOM} laughing on a sofa with a big bowl of popcorn in front of a glowing TV",
          "they laugh and the popcorn bounces in the bowl",
          "Great movie! That cat was hilarious!", [PUSH], "dip", "warm", [("sparkle", 0.3)]),
        S("seraphina_low", f"{CAT} standing proudly on a shelf with a tall red and white striped paper hat on its own head, bare-headed {MOM} pointing at the cat with a surprised face",
          "she points at the cat who stands proudly on the shelf in the hat",
          "Why is our cat wearing a hat?", [PUSH, PUNCH], "cut", "warm", [("scratch", 0.0)]),
        S("marcus_male", f"{CAT} in the striped hat pushing a glass off the shelf with one paw while {DAD} dives to catch it",
          "the cat taps the glass with one paw while the dad dives",
          "He thinks he's the main character!", [PUNCH], "whip", "day", [("boing", 0.5), ("crash", 1.6)]),
        S("seraphina_low", f"{CAT} in the hat sliding across a table past a toppling plain terracotta flowerpot with no face, {MOM} with wide worried eyes",
          "the cat slides along the table and the flowerpot tips over",
          "Everything is falling! Everything!", [PULL], "cut", "alarm", [("slidewhistle", 0.3), ("crash", 1.5)]),
        S("marcus_male", f"{DAD} sitting on a sofa with exactly one head, frozen with a tight smile and wide eyes, while {CAT} wearing the striped paper hat sleeps curled up on his lap",
          "the cat sleeps on his lap while he stays frozen with a tight smile",
          "Okay. Best. Movie. Ever.", [PUSH], "zoom", "warm", [("purr", 0.2), ("rimshot", 2.2)]),
    ]),
    reel("r46_monster_movie", "Watching the Monster Movie Like a Pro", "IT'S JUST A MOVIE", "marcus_male", MUSIC_C, 114, STYLE_C,
         "#shorts #godzilla #movies #cinema #funny", [
        S("marcus_male", f"{BUDDY} leaning back relaxed in a cinema seat with a big plain brown paper bag of popcorn, a tense wide-eyed {GIRL} sits next to him",
          "he leans back and munches popcorn calmly",
          "It's only a movie. Relax.", [PUSH], "dip", "night", [("click", 0.3)]),
        S("aria_female", f"{GIRL} in a plain purple hoodie with no print and no logo whispering with huge terrified eyes pointing at the big cinema screen glowing orange, cinema seats",
          "she points at the screen with huge eyes",
          "The monster just stepped on the whole city!", [PUSH, PUNCH], "cut", "alarm", [("boom", 0.2)]),
        S("marcus_male", f"{BUDDY} sliding down in his seat with a big plain brown paper bag on his head like a helmet, only his wide eyes visible",
          "he slides down in the seat with the paper bag on his head",
          "I'm not scared. I'm protecting the popcorn.", [PUNCH], "cut", "night", [("scream", 0.3)]),
        S("aria_female", f"{GIRL} laughing with her hand over her mouth, pointing at {BUDDY} who wears a plain brown paper bag on his head",
          "she laughs and points at the paper bag",
          "You're wearing the paper bag!", [PULL], "whip", "night", [("rimshot", 0.8)]),
        S("marcus_male", f"{BUDDY} with a completely blank smooth plain brown paper bag (no marks, no drawings, no letters) still on his head giving a thumbs up, popcorn scattered on the floor",
          "he gives a thumbs up from inside the paper bag",
          "It's... a very strong bag.", [PUSH], "zoom", "night", [("boing", 0.5), ("rimshot", 1.5)]),
    ]),
    reel("r47_big_showcase", "My Wallet During the Gaming Showcase", "TAKE ALL MY MONEY", "marcus_young", MUSIC_C, 120, STYLE_C,
         "#shorts #nintendo #gaming #relatable #funny", [
        S("marcus_young", f"{FAN} bouncing with excitement in front of a bright TV, {GIRL} sits calmly beside him sipping tea, {PIG} on a table",
          "the fan bounces excitedly while the girl sips tea",
          "Big game showcase tonight! Are you ready?", [PUSH], "dip", "day", [("sparkle", 0.3)]),
        S("aria_female", f"{GIRL} smiling very calmly with tea, {PIG} sitting beside her sweating with huge worried eyes",
          "she smiles calmly while the piggy bank sweats",
          "I'm calm. My wallet is calm.", [PUNCH], "cut", "day", [("gulp", 0.8)]),
        S("marcus_young", f"{FAN} pointing at the glowing TV with starbursts and sparkles of colour all around, mouth wide open in joy",
          "he points at the TV while sparkles burst around him",
          "New adventure! New hero! New everything!", [PUSH, PUNCH], "zoom", "warm", [("riser", 0.0), ("tada", 1.6)]),
        S("aria_female", f"{GIRL} clutching {PIG} to her chest with sparkling heart-shaped eyes and a dreamy smile",
          "she hugs the piggy bank with sparkling hearts in her eyes",
          "Take... all my money.", [PUSH], "cut", "warm", [("ding", 0.3)]),
        S("aria_female", f"{GIRL} holding the shaking {PIG} which has big tears and a trembling mouth, she smiles kindly",
          "the piggy bank shakes and trembles in her hands",
          "Sorry, buddy. It's for a good cause.", [PULL], "zoom", "day", [("wail", 0.2), ("rimshot", 2.0)]),
    ]),
    reel("r48_cardboard_armor", "Cardboard Costume Movie Premiere", "PREMIERE NIGHT", "marcus_boy", MUSIC_C, 118, STYLE_C,
         "#shorts #mandalorian #movies #cosplay #funny", [
        S("marcus_boy", f"{FAN} wearing homemade cardboard armor and a silver bucket helmet standing proudly in a living room with hands on hips",
          "he puts his hands on his hips in a proud pose",
          "I built my premiere costume myself!", [PUSH], "dip", "day", [("tada", 0.3)]),
        S("seraphina_main", f"exactly two people: {FAN} the red-hooded fan wears cardboard armor and a silver bucket helmet, {FRIEND} in a plain yellow sweater with no armor and no hat taps his cardboard chest plate with one finger, amused smile, living room",
          "she taps the cardboard armor with an amused smile",
          "It's cardboard, right?", [PUSH], "cut", "day", [("click", 0.3)]),
        S("marcus_boy", f"{FAN} with his face fully visible wearing cardboard armor on his body and a silver bucket helmet on his head, striking a heroic pose with a fist on his chest, rays of light behind him",
          "he strikes a heroic pose with his fist on his chest",
          "It's the strongest cardboard in the galaxy!", [PULL, PUNCH], "zoom", "warm", [("riser", 0.0), ("sparkle", 1.4)]),
        S("seraphina_main", f"exactly two people in a cinema: {FRIEND} sits comfortably in a red cinema seat, {FAN} wearing cardboard armor and a silver bucket helmet stands stiff beside the seat with his arms out, his armor too wide for the seat",
          "the fan tries to bend but stays stuck standing straight",
          "You can't sit down, can you?", [PUSH], "cut", "night", [("creak", 0.5)]),
        S("marcus_boy", f"exactly two people in a cinema: {FRIEND} sitting in a seat holds a popcorn piece up to the mouth of {FAN} who stands beside her at normal human size wearing cardboard armor and a silver bucket helmet, happy grin",
          "she feeds him popcorn and he chews happily",
          "Teamwork. Feed me popcorn, sidekick.", [PUSH], "zoom", "night", [("rimshot", 1.8)]),
    ]),
]

CHANNELS = {
    "A": dict(name="Anime Fans", look="bright doodle, anime fan jokes", reels=["r39_cliffhanger", "r40_training_arc", "r41_watchlist", "r42_opening_dance"]),
    "B": dict(name="Family Fun", look="warm pastel, family and gaming/movie nights", reels=["r43_dad_pots", "r44_mom_tank", "r45_cat_hat"]),
    "C": dict(name="Movie and Game Night", look="bold poster colours, cinema and gaming showcase", reels=["r46_monster_movie", "r47_big_showcase", "r48_cardboard_armor"]),
}


def _c(title, desc, tags):
    return dict(yt_title=title, yt_desc=desc + "\n\nOriginal cartoon comedy, no footage or characters from any show, game or film.", yt_hash="#shorts #funny #relatable",
                tags=tags, ig=desc.split("\n")[0], ig_hash="#funnyreels #animation #relatable", pin="Tell me yours in the comments!")


COPY = {
    "r39_cliffhanger": _c("To Be Continued?! Every Anime Fan Knows This Pain", "The best episode ever... and then the screen says 'to be continued'. Who else waits seven days?", ["anime cliffhanger", "anime memes", "to be continued", "anime fans relatable", "anime funny shorts"]),
    "r40_training_arc": _c("My Anime Training Arc Starts Today", "Day one of the training arc. The power-up arrives in the form of breakfast.", ["training arc", "anime memes", "main character", "anime funny", "anime relatable"]),
    "r41_watchlist": _c("My Anime Watchlist Is Out of Control", "Fourteen shows this season. The plan: finish them by 2031.", ["anime watchlist", "anime memes", "backlog", "anime fans", "relatable anime"]),
    "r42_opening_dance": _c("Never Skip the Anime Opening!", "Ninety seconds of pure music and drama. Skipping is not allowed.", ["anime opening", "anime memes", "never skip intro", "anime fans", "anime funny"]),
    "r43_dad_pots": _c("Dad Plays the Old Zelda Again", "Dad knows every secret: break every pot! Mom's vase did not survive.", ["zelda", "ocarina of time", "gaming dad", "gaming memes", "family funny"]),
    "r44_mom_tank": _c("Mom Joins the Raid (She's the Tank)", "Dinner is ready! The boss fight is more important... until Mom joins.", ["world of warcraft", "gaming mom", "tank healer", "gaming memes", "family funny"]),
    "r45_cat_hat": _c("After the Cat Movie, Our Cat Changed", "Why is our cat wearing a hat? He thinks he's the main character.", ["cat in the hat", "cat movie", "funny cats", "movie night", "family funny"]),
    "r46_monster_movie": _c("Watching the Monster Movie Like a Pro", "It's only a movie. Relax. (Protect the popcorn.)", ["godzilla minus zero", "monster movie", "cinema funny", "movie memes", "popcorn"]),
    "r47_big_showcase": _c("My Wallet During the Gaming Showcase", "I'm calm. My wallet is calm. Take all my money.", ["nintendo direct", "gaming showcase", "gaming memes", "relatable gamer", "funny shorts"]),
    "r48_cardboard_armor": _c("Cardboard Costume Movie Premiere", "The strongest cardboard in the galaxy. Teamwork feeds popcorn.", ["mandalorian and grogu", "movie premiere", "cosplay funny", "movie memes", "cardboard costume"]),
}
