"""Ten viral-style Shorts/Reels concepts (9:16, ~25-30 s). Data only; tools/reels/make_reel.py produces them.

Each reel: hook (on-screen first 2 s), voice (Qwen3-TTS reference), music prompt (ACE-Step), a character sheet that is repeated in every
scene prompt (consistency), and 5 scenes: img = the still (Qwen Image), act = the one thing that moves (MiniMax H3), line = narration + caption.
Formula used everywhere: relatable situation -> escalation x3 -> twist / emotional payoff -> comment bait.
"""

STYLE = (
    "funny hand-drawn cartoon doodle, simple stick-figure style characters with round heads, dot eyes and very expressive faces, "
    "thick black marker outlines, flat bright colors, clean uncluttered background, vertical 9:16 composition, "
    "no text, no letters, no numbers, no words, no speech bubbles"
)
NEGATIVE = (
    "photorealistic, 3d render, text, letters, numbers, watermark, logo, speech bubbles, subtitles, extra limbs, "
    "blurry, messy, realistic anatomy, dark gloomy lighting"
)

COMEDY = "playful quirky comedic instrumental, bouncy pizzicato strings, marimba and light percussion, upbeat cartoon score"
WARM = "soft warm emotional instrumental, gentle piano and acoustic guitar, tender, heartfelt, slow build"

REELS = [
    dict(
        slug="r01_one_percent", title="POV: Your Phone Hits 1%", hook="POV: PHONE AT 1%", voice="marcus_male", music=COMEDY, bpm=118,
        palette="pale yellow background", chars="a stick-figure guy in a red t-shirt with messy black hair",
        tags="#shorts #relatable #phoneaddiction #funny #comedy #pov #animation",
        scenes=[
            dict(img="the guy stares in horror at a smartphone with a tiny glowing red empty battery icon, his eyes huge, sweat drops flying, living room",
                 act="his eyes widen, he gasps and starts trembling in panic, sweat drops fly off his head",
                 line="POV: your phone just hit one percent."),
            dict(img="the guy crawling frantically on all fours across the living room floor, sofa cushions flying in the air, tangled cables everywhere, detective magnifying glass in hand",
                 act="he crawls fast across the floor, cushions fly up, he searches under the sofa",
                 line="Suddenly you're a detective. Where is the charger?!"),
            dict(img="the guy lying flat on the floor stretched like a rubber band reaching a wall socket behind a sofa with a very short charging cable, face strained",
                 act="he stretches desperately toward the wall socket, the short cable pulls tight, his face strains",
                 line="Found it! But the cable is only ten centimetres long."),
            dict(img="the guy sitting on the bare floor hugging the wall right next to the wall socket, plugged in, looking relieved and loyal like a dog, tiny green charging light",
                 act="he exhales with relief, pats the wall lovingly and wags like a happy dog",
                 line="So you sit on the floor next to the wall. Like a loyal dog."),
            dict(img="the guy tied to the wall socket by a short cable like a prisoner on a leash, two smiling friends stand at the door with jackets inviting him out, he shakes his head no",
                 act="the friends wave toward the door, the guy shakes his head and hugs the socket tightly",
                 line="Friends invite you out? You say no. You're in a relationship with a socket. Tag someone who does this."),
        ]),
    dict(
        slug="r02_ac_war", title="Marriage Is Just a War Over the AC", hook="EVERY MARRIAGE = THE AC WAR", voice="aria_female", music=COMEDY, bpm=110,
        palette="soft blue bedroom", chars="a stick-figure husband with a thick black mustache in blue shorts, and a stick-figure wife with a hair bun and a smooth face with no mustache in an orange nightgown",
        tags="#shorts #marriage #couplegoals #relatable #funny #husbandwife #comedy",
        scenes=[
            dict(img="husband and wife stand on opposite sides of a bed glaring at each other, both pointing a remote control at a wall air conditioner, lightning between their eyes",
                 act="they glare at each other, aim the remotes and click angrily, sparks fly between them",
                 line="Every marriage is just two people fighting over one AC remote."),
            dict(img="split bedroom: the husband sweating happily in front of an air conditioner blowing icicles, the wife shivering wrapped in a huge blanket with a frosty nose",
                 act="icicles grow, the wife shivers violently while the husband fans himself and grins",
                 line="He wants the room cold like a fridge. She wants it warm like a toaster."),
            dict(img="midnight dark bedroom, the wife tiptoeing with a flashlight toward the air conditioner remote on the table, the husband peeking from the blanket with one open eye",
                 act="she tiptoes slowly, grabs the remote, he silently reaches out and snatches it back",
                 line="Midnight. She quietly changes it. He quietly changes it back."),
            dict(img="the same bed from above: the wife wrapped in five blankets like a burrito, the husband sweating in a puddle in his shorts, a tiny pillow wall between them",
                 act="the burrito wiggles, the husband sweats and flops over and fans himself",
                 line="By morning: one burrito, one sweaty potato, same bed."),
            dict(img="husband and wife lying asleep side by side in bed under one shared blue blanket, both with closed eyes drawn as peaceful curved lines and gentle smiles, their hands holding each other on top of the blanket, dark night with moonlight, a small red heart floating above, the remote on the nightstand",
                 act="a small heart floats upward, their hands squeeze together gently as they sleep, soft moonlight",
                 line="And yet, neither one would sleep anywhere else. Tag your partner."),
        ]),
    dict(
        slug="r03_study_plan", title="Study Plan vs Reality", hook="STUDY PLAN VS REALITY", voice="marcus_male", music=COMEDY, bpm=124,
        palette="warm orange study room", chars="a stick-figure student with big round glasses, spiky hair and a green hoodie",
        tags="#shorts #student #studymotivation #exams #relatable #funny #studentlife",
        scenes=[
            dict(img="the student stands heroically on a chair with a towel as a cape, a gigantic stack of textbooks on the desk, determined sparkling eyes, a sunset window",
                 act="the cape flutters, he raises a fist and nods with huge determination",
                 line="Tonight I will study eight hours straight."),
            dict(img="the student carefully arranging a desk with rainbow colored highlighters, sticky notes and a tiny plant, the textbook still closed, proud smile",
                 act="he arranges pens in a perfect line and admires his work, textbook stays closed",
                 line="Hour one: I will organise my desk. Very important."),
            dict(img="the student laughing on the bed watching a glowing phone, snack wrappers everywhere, a clock on the wall, the window shows a dark night sky with stars, the room is dim",
                 act="he laughs harder and rolls on the bed, snack wrappers fall around him",
                 line="Hour two: just one tiny video. One."),
            dict(img="the student asleep face-down on an open textbook with a drool puddle, the phone showing a cat video, the window shows a dark night sky with a moon, the room is dim",
                 act="he snores, a drool bubble inflates and deflates, the moon glows",
                 line="Hour six: drooling gently on chapter four."),
            dict(img="sunrise in the window and a rooster, the student screaming in panic holding a thick textbook upside down with hair standing up, eyes bulging",
                 act="he screams, the book flips in his hands, his hair stands up, the rooster crows",
                 line="Morning. Exam in two hours. Chapter one, nice to finally meet you."),
        ]),
    dict(
        slug="r04_five_minutes", title="Just Five More Minutes (Scrolling)", hook="JUST 5 MORE MINUTES...", voice="marcus_male", music=COMEDY, bpm=100,
        palette="dark navy bedroom with glowing blue phone light", chars="a stick-figure guy in a white t-shirt lying in bed",
        tags="#shorts #phoneaddiction #scrolling #relatable #funny #nightowl #reels",
        scenes=[
            dict(img="night, the guy lying in bed smiling with his face lit by the blue glow of a phone, a crescent moon in the window, a calm sleepy room",
                 act="he smiles at the phone, thumb scrolling slowly, the blue glow pulses on his face",
                 line="Just five more minutes of scrolling."),
            dict(img="the guy with glowing wide eyes staring at the phone, the moon high in the window and tiny clock hands spinning, endless videos stacked above his head",
                 act="his eyes stay locked on the phone while the moon moves across the window and clock hands spin",
                 line="One more video. Okay, one more. Okay, the last one."),
            dict(img="very dark room, the guy bug-eyed with red tired eyes lit by the phone, a floating thought of a man cleaning a rusty knife, wearing a big blanket",
                 act="he slowly leans closer to the screen with wide eyes, blinking rarely",
                 line="Suddenly it's three AM and you're watching a man restore a rusty knife."),
            dict(img="a giant muscular cartoon thumb flexing its biceps next to the exhausted guy and his phone, comedic bodybuilder pose, sweat drops",
                 act="the giant thumb flexes its muscles and the tired guy looks at it, stunned",
                 line="Your thumb is a bodybuilder now. Your eyes are crying. But you cannot stop."),
            dict(img="bright sunrise through the window, the guy as a zombie with huge dark circles under his eyes lying in bed still holding the phone, an alarm clock ringing and bouncing",
                 act="the alarm clock rings and bounces, the zombie guy slowly turns his head, still clutching the phone",
                 line="Alarm rings. The sun is out. Five minutes, sure. Same plan tomorrow."),
        ]),
    dict(
        slug="r05_mom_radar", title="Moms Have a Superpower", hook="MOMS HAVE A SUPERPOWER", voice="aria_female", music=WARM, bpm=96,
        palette="warm cozy home interior", chars="a small stick-figure kid in a yellow t-shirt and a stick-figure mom with a hair bun in a green kurta",
        tags="#shorts #mom #momlove #relatable #emotional #family #funny",
        scenes=[
            dict(img="the mom standing proudly in the kitchen like a superhero with a glowing radar antenna on her head and scanning green rings, hands on hips",
                 act="the radar rings pulse outward and the antenna rotates, mom looks around with sharp eyes",
                 line="Moms have one superpower: radar."),
            dict(img="the kid in a dark room sneakily opening a chips packet very slowly, while far away through a long hallway the mom's head turns sharply with big glowing eyes",
                 act="the kid opens the packet carefully, the mom in the far kitchen snaps her head toward him",
                 line="You open a chips packet quietly. Three rooms away, she hears it."),
            dict(img="the kid under a blanket with a glowing phone, a huge scary mom shadow growing on the wall behind him, her silhouette in the doorway",
                 act="the shadow grows bigger on the wall, the kid freezes and hides the phone",
                 line="You hide the phone under the blanket. She says: sleep now."),
            dict(img="the mom looking at the tiny kid with glowing x-ray eyes and a scanning beam, the kid shrinking and sweating, a plate of untouched food on the table",
                 act="the scanning beam sweeps over the kid and he shrinks and gulps",
                 line="She knows when you're lying. She knows when you didn't eat."),
            dict(img="night, the kid sick in bed with a thermometer, the mom sitting beside him with a wet cloth on his forehead, moonlight and a warm lamp, a small heart floating",
                 act="the mom gently wipes his forehead, a small heart floats up, soft lamp light flickers",
                 line="But when you're sick, she stays awake all night. Love you, Mom."),
        ]),
    dict(
        slug="r06_exam_brain", title="My Brain in the Exam Hall", hook="MY BRAIN IN THE EXAM", voice="marcus_male", music=COMEDY, bpm=122,
        palette="school classroom with pale green walls", chars="a stick-figure student with a yellow t-shirt and a tiny cartoon pink brain character with legs",
        tags="#shorts #exam #student #relatable #funny #studentlife #comedy",
        scenes=[
            dict(img="the student hugging a pile of books, a glowing lightbulb above his head, big confident smile, bedroom at night",
                 act="the lightbulb flashes and he hugs the books proudly, smiling",
                 line="Last night, I knew everything."),
            dict(img="exam hall, the student staring blankly at the question paper, his tiny pink brain character walking out of his head carrying a suitcase and waving goodbye",
                 act="the little brain walks out of his head with a suitcase and waves goodbye while he stares blankly",
                 line="Exam hall. Question one. My brain: who are you?"),
            dict(img="in an exam hall with rows of desks, the student looking confused, colorful musical notes floating out of his empty head, the little brain gone, other students writing in the background",
                 act="musical notes float out of his head, he tilts his head confused, blinking",
                 line="My brain left the building. All that remains is a song from twenty twelve."),
            dict(img="in an exam hall with rows of desks, the student carefully drawing a huge fancy signature on the paper, sweat drops, while other students scribble extremely fast with smoking pens",
                 act="he writes slowly and proudly while the others scribble at blurring speed, smoke rises from pens",
                 line="Everyone else writes fast. I write my name beautifully. Three times."),
            dict(img="outside the exam hall in sunshine, the student slapping his own forehead, the little pink brain returning with ice cream and a happy face",
                 act="he slaps his forehead in shock, the brain skips up eating ice cream",
                 line="I walk out. Suddenly, every answer arrives. Thanks, brain. Real helpful."),
        ]),
    dict(
        slug="r07_snooze_mafia", title="The Snooze Button Mafia", hook="ALARM: WAKE UP! ME: LOL", voice="marcus_male", music=COMEDY, bpm=126,
        palette="blue morning bedroom turning orange", chars="a stick-figure guy in striped pajamas with messy hair",
        tags="#shorts #morning #alarm #relatable #funny #snooze #office",
        scenes=[
            dict(img="a ringing alarm clock jumping on a bedside table, the guy under a blanket with only one arm out pressing the snooze, a pillow over his head",
                 act="the alarm clock rattles and jumps, his arm slaps it, then he pulls the pillow back over his head",
                 line="Alarm one: wake up! Me: ha. Good joke."),
            dict(img="the guy sitting up in bed, two tiny versions of himself on his shoulders, one in pajamas pleading for sleep and one in an office suit pointing at the clock, arguing",
                 act="the two tiny versions argue and point at each other while the guy rubs his face, annoyed",
                 line="Alarm three: I negotiate with myself. Five more minutes."),
            dict(img="the guy with a glowing lightbulb above his head, floating math symbols around him, calculating on his fingers with a smug look, still in bed",
                 act="he counts on his fingers, lightbulb flashes, he nods smugly and lies back",
                 line="Alarm five: I do the maths. If I skip breakfast, I get ten more minutes."),
            dict(img="the guy sprinting out of the front door in pajamas with a toothbrush in his mouth, toast flying and one sock on, speed lines, comedic panic",
                 act="he sprints with a toothbrush in his mouth, toast flies, his sock falls off, speed lines",
                 line="Alarm six: suddenly I'm in a Formula One race."),
            dict(img="an empty office with a closed door, tumbleweed rolling by and the guy in pajamas with toast in his hand standing alone and heartbroken, bright empty sunny street",
                 act="a tumbleweed rolls across, he slowly drops the toast and looks at the camera, defeated",
                 line="I arrive at work, on time. It's Sunday."),
        ]),
    dict(
        slug="r08_wifi_down", title="When the Wi-Fi Goes Down", hook="WI-FI DOWN. FAMILY IN DANGER.", voice="aria_female", music=WARM, bpm=104,
        palette="cozy evening living room with warm lamps", chars="a stick-figure family: a dad with a mustache and glasses, a mom with a hair bun, a teenage girl with a ponytail and a small boy",
        tags="#shorts #family #wifi #phoneaddiction #relatable #wholesome #funny",
        scenes=[
            dict(img="the four family members sitting in a row on a sofa each staring at a glowing phone, their faces lit blue, a small router with blinking lights on the shelf going dark",
                 act="the router lights blink off, all four heads slowly lift in horror, phones go dark",
                 line="The Wi-Fi went down. The family is in danger."),
            dict(img="the dad kneeling in front of the router with tangled cables like a bomb disposal expert, wearing a helmet and holding wire cutters, the rest of the family watching nervously",
                 act="the dad carefully touches cables, wipes sweat, the family flinches together",
                 line="Dad tries to fix it like a bomb squad expert."),
            dict(img="the four family members sitting on the sofa staring awkwardly at each other without phones, the mom reaching out to shake the teenager's hand like strangers meeting for the first time",
                 act="the mom shakes the teenager's hand awkwardly, everyone blinks in confusion",
                 line="They look at each other. Who are you people?"),
            dict(img="the family sitting around a table playing cards and laughing together warmly, candle light, the dad laughing so hard his glasses are falling, everyone smiling",
                 act="they laugh together, the dad throws his cards in the air, the boy cheers, warm light flickers",
                 line="They talk. They laugh. They play cards. It's terrifying."),
            dict(img="the same sofa, the family each staring at their glowing phones again with heads bowed, leftover playing cards scattered on the floor, a lonely warm lamp, the router glowing green",
                 act="the router blinks green, all four heads sink into their phones, a card slowly falls to the floor",
                 line="Wi-Fi is back. Family is gone. Call someone you love tonight."),
        ]),
    dict(
        slug="r09_group_project", title="The Group Project Truth", hook="GROUP PROJECT: 4 PEOPLE, 1 WORKER", voice="marcus_male", music=COMEDY, bpm=112,
        palette="bright school library", chars="a tired stick-figure student with glasses and a purple shirt, and three relaxed stick-figure classmates",
        tags="#shorts #groupproject #college #student #relatable #funny #teamwork",
        scenes=[
            dict(img="four students at a library table, the one in the purple shirt buried under a tower of papers and laptops, the other three lounging with phones and a snack, one wearing sunglasses",
                 act="the purple-shirt student frantically types while the other three scroll their phones and sip drinks",
                 line="Group project. Four people. One worker. Guess who."),
            dict(img="a lazy classmate in sunglasses lying back in a chair with a big thumbs up, the tired student in purple staring at him with a twitching eye, a floating thought bubble of a palm tree",
                 act="the classmate gives a lazy thumbs up and sips a drink, the purple student's eye twitches",
                 line="Classmate two: I'll do the design. Vibes."),
            dict(img="the tired student in purple at three in the morning with five empty coffee cups, steam, dark circles, glowing laptop, his hair standing up, a clock on the wall",
                 act="he slams the keyboard, coffee steam swirls, he blinks slowly with exhausted eyes",
                 line="Night before: I finish everything at three AM."),
            dict(img="presentation day, the three lazy classmates standing proudly at the front of the class bowing to applause, a big smiling teacher clapping, the tired student sitting at the back with an empty gaze",
                 act="the three bow and wave while the teacher claps, the tired student at the back stares with a twitching eye",
                 line="Presentation day: the lazy ones talk about my slides."),
            dict(img="the teacher holding a golden star sticker toward the whole group, the three lazy classmates cheering, the tired student frozen with a fake smile and a single tear",
                 act="the teacher hands the stickers, they cheer, the tired student's fake smile twitches and a tear rolls",
                 line="Teacher: great teamwork! Me: yeah. Teamwork. Comment who your team's worker is."),
        ]),
    dict(
        slug="r10_dad_love", title="Dad Never Said I Love You", hook="MY DAD NEVER SAID \"I LOVE YOU\"", voice="marcus_male", music=WARM, bpm=84,
        palette="soft golden hour tones", chars="a stick-figure dad with a mustache and a flat cap, and a young stick-figure son in a blue jacket",
        tags="#shorts #dad #fathersday #emotional #family #wholesome #love",
        scenes=[
            dict(img="the dad standing with crossed arms and a stern face in a doorway, the son looking up at him, warm golden light",
                 act="the dad stands stern and quiet, the son looks up, soft golden light",
                 line="My dad has never once said I love you."),
            dict(img="early cold dawn, the dad outside scraping frost off a small car windshield and warming the engine, breath mist, the son's bedroom window glowing above",
                 act="the dad scrapes frost, his breath puffs out, the engine exhaust steams",
                 line="But he wakes up at five to warm the car, so I won't be cold."),
            dict(img="dinner table, the dad pushing the last piece of food toward his son with a calm smile while his own stomach visibly rumbles with little rumble lines, an empty plate for him",
                 act="the dad slides the plate toward the son and smiles while his stomach rumbles",
                 line="He says he's not hungry, so I can have the last piece."),
            dict(img="a bus stop in the evening, the son on the bus window waving, the dad on the street waving with one hand and wiping a tear secretly with the other, sunglasses in his pocket",
                 act="the bus drives away slowly, the dad waves, then turns and wipes his eye secretly",
                 line="He pretends he doesn't cry at the bus stop."),
            dict(img="the son sitting on a bed at night talking on a phone with a warm smile, a small heart floating, the dad shown in a small circle on the phone holding his own phone and smiling gently",
                 act="the son smiles at the phone, a small heart floats up, warm light glows",
                 line="He never says I love you. He says: did you eat? And that means everything."),
        ]),
]

from spec_mosquito import MOSQUITO  # noqa: E402  (cinematic 60 s reel, assembled by tools/reels/cine.py)

from spec_samosa import SAMOSA  # noqa: E402

from spec_ghost import GHOST  # noqa: E402  (3D-cartoon haunted-house comedy; pictures from hidream_art.py)

from spec_ghost2 import GHOST2  # noqa: E402  (r14: the jokes rewrite of r13)

from spec_ghost3 import GHOSTCAT  # noqa: E402  (r15: wordless anime comedy)

from spec_coffee import COFFEE  # noqa: E402  (r16: two-voice dialogue reel, coffee shop)

from spec_thief import THIEF  # noqa: E402  (r18: stickman dialogue reel, voices anchored into H3 - tools/reels/dialogue_shot.py)

from spec_mito import MITO  # noqa: E402  (r17: ~60 s educational mitochondria explainer, cinematic path)

REELS += [MOSQUITO, SAMOSA, GHOST, GHOST2, GHOSTCAT, COFFEE, THIEF, MITO]

# Scenes drawn WITHOUT the scene-1 reference picture, because the setting changes (the reference otherwise drags the old room along).
NO_REF = {"r06_exam_brain": {2, 3, 4, 5}, "r07_snooze_mafia": {4, 5}, "r09_group_project": {4, 5}, "r10_dad_love": {2, 3, 4, 5},
          "r12_last_samosa": {3, 8, 11},
          "r11_mosquito_war": {3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16},
          "r17_mito_powerhouse": {2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}}
