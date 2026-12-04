"""24 Trending Gaming Meme Shorts (r50-r73) across four core viral categories:
1. GTA 6 Next-Gen Launch & Vice City Hype (r50-r55)
2. Call of Duty: Black Ops 6 & Warzone Chaos (r56-r61)
3. World War Warfare & Tactical Mil-Sims (Hell Let Loose / Squad) (r62-r67)
4. Competitive & Hero Shooters (Marvel Rivals, Valorant, CS2) (r68-r73)

All concepts are original comedic scenarios, dialogue, and doodles based on universal gaming community experiences.
Zero copied gameplay, footage, or protected assets.
Run with: REEL_SPEC=spec_gaming_memes REEL_OUT_DIR=reels_gaming_memes .venv\\Scripts\\python.exe -u tools/reels/run_gaming_memes.py <stage>
"""

from specs import COMEDY, WARM

ANAT = "correct simple anatomy: every stick figure has exactly one round head, two arms with two simple hands, and two legs"
NOTEXT = "clean uncluttered composition, plain background, vertical 9:16 aspect ratio"

STYLE_DOODLE = (
    "hilarious hand-drawn cartoon doodle, expressive stick-figure characters with round heads, large expressive dot eyes and wide funny mouths, "
    f"bold black marker outlines, vibrant saturated colours, minimal background, {ANAT}, {NOTEXT}"
)

STYLE_COSY = (
    "warm hand-drawn cartoon illustration, soft pastel flat colours, expressive stick figures with round heads, gentle comedic expressions, "
    f"neat brown outlines, cosy gaming room background, {ANAT}, {NOTEXT}"
)

STYLE_CINEMATIC = (
    "cinematic cartoon parody illustration, dramatic lighting with vivid neon cyan and warm orange contrasts, bold black outlines, "
    f"expressive stick figures, theatrical atmosphere, {ANAT}, {NOTEXT}"
)

CLIP_STYLE = (
    "Keep the same flat hand-drawn doodle style and bold outlines; only the described character movement moves. "
    "Static Shot with completely fixed framing. A silent pantomime with no new objects or characters appearing."
)

# Character Archetypes
GAMER = "a stick-figure gamer in a grey hoodie with messy black hair and green headphones"
FRIEND = "a stick-figure gamer in a bright blue t-shirt with a short buzz cut and wide curious eyes"
SWEAT = "an ultra-sweaty competitive gamer wearing gaming glasses, black jersey and dual wristbands with sweat drops flying"
SQUAD_LEAD = "a stick-figure military squad leader wearing an oversized camouflage helmet with a tiny walkie-talkie"
MEDIC = "a panicked stick-figure combat medic in a green helmet with a white cross and an empty medical bag"
NOOB = "a wide-eyed innocent stick-figure beginner in a yellow hoodie holding a wooden stick like a rifle"
HEALER = "a tired stick-figure support hero with glowing magical fairy wings and a clipboard"
DUELIST = "a flashy stick-figure ninja duelist with spiky red hair and a plastic katana"
DAD = "a stick-figure dad with short black hair, round glasses and a comfortable blue shirt"
MOM = "a stick-figure mom with an orange cardigan and a firm knowing smile"


def reel(slug, title, hook, voice, music, bpm, palette, chars, tags, scenes, style=STYLE_DOODLE, key="C Major", music_sec=28.0, noref=()):
    return dict(
        slug=slug, title=title, hook=hook, voice=voice, music=music, bpm=bpm,
        palette=palette, chars=chars, tags=tags, style=style, clip_style=CLIP_STYLE,
        cine=True, key=key, music_sec=music_sec,
        scenes=[dict(img=i, act=a, line=l, **kw) for i, a, l, kw in scenes],
        **({"noref": noref} if noref else {})
    )


def S(img, act, line, cam, tr, grade, sfx=()):
    cam = list(cam)
    if cam[0][1] > 0:
        cam.insert(0, ("push", 0.0, cam[0][2]))
    return (img, act, line, dict(cam=cam, tr=tr, grade=grade, sfx=list(sfx)))


PUSH = ("push", 0.0, (0.5, 0.5))
PULL = ("pull", 0.0, (0.5, 0.5))
PUNCH = ("punch", 0.6, (0.5, 0.45))
SHAKE = ("shake", 0.0, (0.5, 0.5))
DRIFT = ("drift", 0.0, (0.4, 0.5))

MUSIC_BOUNCY = "playful quirky cartoon comedy instrumental, bouncy pizzicato strings, tuba, xylophone, light drums, jaunty and energetic"
MUSIC_SPY = "sneaky tactical comedy instrumental, tiptoeing marimba, soft snare brushes, humorous bassoon, playful suspense"
MUSIC_SWEAT = "intense hyperactive electronic gaming comedy beat, fast synth arpeggio, punchy 808 drums, comedic chaotic energy"
MUSIC_MILITARY = "ridiculous comedic military march, clumsy marching snare, squeaky trumpet, bouncy tuba, humorous anthem"
MUSIC_HERO = "theatrical superhero cartoon instrumental, brass fanfare, energetic orchestral rhythm, comedic triumph"

REELS = [
    # =========================================================================
    # CATEGORY 1: GTA 6 NEXT-GEN & LAUNCH MEMES (r50 - r55)
    # =========================================================================
    reel("r50_ps5pro_beg", "Begging for a PS5 Pro Just for GTA 6", "HONEY, HEAR ME OUT", "marcus_young",
         MUSIC_BOUNCY, 115, "living room with soft couch and glowing TV", f"{GAMER}; {MOM}",
         "#shorts #gta6 #ps5pro #gamingmemes #relatable #funny", [
             S(f"{GAMER} on his knees with hands clasped together in desperate prayer before {MOM} who stands holding a mop",
               "the gamer rocks forward on his knees while the mom raises one eyebrow",
               "Mom, please! It has dynamic ray-traced Florida grass reflections!",
               [PUSH], "dip", "warm", [("click", 0.2)]),
             S(f"{MOM} calmly tapping her chin with a wooden spoon, looking completely unimpressed at a blank price tag",
               "she taps her chin slowly and gives a skeptical side glance",
               "Seven hundred dollars so you can look at virtual weeds?",
               [PUNCH], "cut", "day", [("ding", 0.3)]),
             S(f"{GAMER} pointing frantically at a crudely drawn cartoon palm tree on a cardboard sheet with big sparkling eyes",
               "he waves both arms toward the cardboard tree enthusiastically",
               "Not weeds! Palm trees! With realistic sixty frames per second sway!",
               [PUSH, PUNCH], "cut", "alarm", [("boing", 0.4)]),
             S(f"{MOM} handing {GAMER} a pair of sunglasses and the mop with a cheerful smile",
               "she extends the mop forward and nods with a bright grin",
               "Here is realistic sixty frames sunlight. Go sweep the real patio.",
               [PULL], "whip", "warm", [("slidewhistle", 0.5)]),
             S(f"{GAMER} aggressively sweeping the backyard patio while wearing green headphones and sunglasses, sobbing dramatically",
               "he furiously sweeps the patio stones while tears fly outward",
               "Graphic settings: Ultra Reality. Frame rate: unpaid labor.",
               [PUSH, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.2)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r51_florida_alligator", "Every NPC in GTA 6 Florida Be Like", "FLORIDA MAN NPC", "marcus_male",
         MUSIC_BOUNCY, 118, "bright sunny convenience store with colourful drink cooler", GAMER,
         "#shorts #gta6 #floridaman #vicecity #gaminghumor", [
             S(f"{GAMER} stepping cautiously into a colourful convenience store, holding a shopping basket with a cheerful smile",
               "he walks forward with a light bouncy step into the store",
               "Just entered my first Vice City gas station for a snack.",
               [PUSH], "dip", "day", [("click", 0.2)]),
             S("a giant smiling green cartoon alligator wearing neon pink sunglasses sitting behind the cash counter calmly reading a magazine",
               "the alligator casually flips a magazine page with its claw",
               "The store cashier was a seven-foot alligator wearing sunglasses.",
               [PUNCH], "cut", "day", [("boing", 0.2), ("ding", 0.8)]),
             S(f"{GAMER} frozen in place with eyes as wide as dinner plates and jaw hanging to the floor",
               "his jaw drops down and tiny sweat droplets spray sideways",
               "I didn't know if this was a robbery or normal Florida hospitality.",
               [SHAKE, PUNCH], "cut", "alarm", [("scream", 0.1)]),
             S("the alligator slides a bright pink soda can across the counter and gives a cheerful thumbs up",
               "the alligator pushes the can forward and winks smoothly",
               "He just tapped the soda and said: that will be four dollars, boss.",
               [PUSH], "whip", "warm", [("ding", 0.4)]),
             S(f"{GAMER} frantically tossing a handful of shiny coins at the alligator and running backwards out the door",
               "he showers coins in the air and sprints backwards with swinging legs",
               "Take the money! Keep the change! Five stars customer service!",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.3), ("rimshot", 2.4)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r52_map_travel", "Traveling Across the Massive GTA 6 Map", "MAP IS TOO BIG", "marcus_young",
         MUSIC_SPY, 112, "open coastal highway with sunny blue ocean and palm trees", GAMER,
         "#shorts #gta6 #openworld #mapsize #gamermemes", [
             S(f"{GAMER} happily sitting in a bright red convertible cartoon car with wind blowing his hair beside a sparkling ocean",
               "he bobbles happily behind the wheel as palm trees pass by",
               "Let's drive to the opposite side of the map for one haircut.",
               [PUSH], "dip", "day", [("whoosh", 0.3)]),
             S(f"{GAMER} staring ahead with tired half-closed eyes at an endless straight highway stretching into infinity",
               "his eyelids droop and he slowly blinks at the horizon",
               "Twenty minutes later, I am still on Highway Ninety-Five.",
               [DRIFT], "cut", "day", [("notify", 0.5)]),
             S(f"{GAMER} looking in horror at the car dashboard fuel gauge pointing straight to empty with a red blinker",
               "he clutches the steering wheel as the gauge needle drops with a click",
               "Since when do open-world cars need actual premium gasoline?!",
               [PUNCH, SHAKE], "cut", "alarm", [("stinger", 0.1), ("wail", 0.3)]),
             S(f"{GAMER} pushing the heavy red car uphill on foot with tongue hanging out and sweating profusely",
               "he strains his whole body pushing the rear bumper inch by inch",
               "I have walked three miles. The barber shop closes in five minutes.",
               [PUSH], "whip", "day", [("thud", 0.2)]),
             S(f"{GAMER} collapsing on the pavement outside a small barber shop with spinning candy-stripe pole, raising one weary thumb",
               "he flops face-first onto the sidewalk and raises one wobbly thumb",
               "Haircut secured. Now I just have to drive forty miles home.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.3), ("rimshot", 2.3)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r53_car_custom", "Spending 4 Hours Customizing a Car in GTA", "FOUR HOURS OF WORK", "marcus_male",
         MUSIC_BOUNCY, 120, "bright neon garage filled with shiny tools and custom rims", GAMER,
         "#shorts #gta6 #customization #gamingfails #relatable", [
             S(f"{GAMER} in a mechanic jumpsuit holding a spray paint gun, lovingly polishing a gleaming gold sports car with neon rims",
               "he buffs the car hood with a cloth and beams with immense pride",
               "Four hours of tuning. Custom paint, purple neon, titanium exhaust.",
               [PUSH], "dip", "warm", [("sparkle", 0.4)]),
             S(f"{GAMER} stepping back with clasped hands and sparkling starry eyes admiring his automotive masterpiece",
               "he sways side to side admiring the shiny vehicle with awe",
               "It is not just a sports car. It is pure mechanical poetry.",
               [PULL], "cut", "warm", [("ding", 0.3)]),
             S(f"{GAMER} roaring out of the garage doorway at breakneck speed with fiery tire smoke billowing behind",
               "the car bolts forward instantly in a blur of motion and tire smoke",
               "Time to show Vice City what true luxury looks like!",
               [PUNCH], "whip", "day", [("whoosh", 0.2), ("riser", 0.5)]),
             S("the gold sports car flying upside down off a wooden pier directly into a deep blue ocean with huge splashing waves",
               "the car flips upside down in mid-air and plunges into the water with a massive splash",
               "Ten seconds in, I clipped a fire hydrant and launched into the ocean.",
               [SHAKE, PUNCH], "cut", "alarm", [("boom", 0.2), ("slap", 0.6)]),
             S(f"{GAMER} standing soaked on the dock looking down into the water with bubbles rising, shrugging with a deadpan grin",
               "water drips from his hair as he shrugs and checks his empty pockets",
               "Insurance deductible: ninety thousand dollars. Back to the bicycle.",
               [PUSH, PUNCH], "zoom", "day", [("tada", 0.2), ("rimshot", 2.5)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r54_pc_coping", "PC Gamers Watching Console Friends Play GTA 6", "WE WILL WAIT", "marcus_young",
         MUSIC_SPY, 110, "dark gamer room with glowing RGB computer tower and dual monitors", GAMER,
         "#shorts #gta6 #pcgaming #masterrace #pcmr #funny", [
             S(f"{GAMER} sitting beside a colossal PC tower glowing with bright rainbow RGB lights and liquid cooling tubes",
               "he lovingly pats the glowing computer case while smiling proudly",
               "My rig has sixty-four gigs of RAM and twenty-four fans.",
               [PUSH], "dip", "night", [("click", 0.2)]),
             S(f"{GAMER} looking through a window with binoculars at his neighbor enjoying a couch and a regular gaming console",
               "he presses the binoculars tight to his eyes and grits his teeth",
               "Meanwhile, Dave is already in Vice City on a five-hundred dollar box.",
               [PUNCH], "cut", "night", [("notify", 0.4)]),
             S(f"{GAMER} biting down hard on a plain cardboard box with tears of jealousy streaming down his cheeks",
               "he chomps into the cardboard corner with trembling clenched fists",
               "It is fine. When our port drops, we will have eighty-K textures!",
               [SHAKE, PUNCH], "cut", "alarm", [("wail", 0.2)]),
             S(f"{GAMER} frantically reading online forums with hundreds of glowing browser tabs about release rumors",
               "he rapidly scrolls his mouse wheel with frantic bugged-out eyes",
               "Rumor says the PC version is coming out in twenty-twenty-eight!",
               [PUSH], "whip", "night", [("stinger", 0.1), ("boing", 0.6)]),
             S(f"{GAMER} calmly wrapping his glowing PC in a warm winter blanket and putting on a party hat with a calm zen smile",
               "he tucks the blanket around the PC case and gives a calm peace sign",
               "We wait with honor. Only four hundred more sleepless nights.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.4)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r55_heist_crew", "Assembling the Launch Day GTA 6 Heist Crew", "THE HEIST CREW", "marcus_male",
         MUSIC_HERO, 122, "dimly lit secret basement with a big chalkboard heist plan", f"{GAMER}; {FRIEND}",
         "#shorts #gta6 #heist #gamingsquad #multiplayer #funny", [
             S(f"{GAMER} standing like a mastermind pointing at a blackboard showing a complex drawing of a bank vault and arrows",
               "he taps the blackboard with a wooden pointer with fierce authority",
               "The heist plan is set. Perfect stealth, flawless synchronization, zero alarms.",
               [PUSH], "dip", "night", [("click", 0.3)]),
             S(f"{FRIEND} standing at attention wearing an oversized saucepan as a tactical helmet and holding two bananas",
               "he salutes clumsily while the saucepan wobbles on his head",
               "Understood, captain! I forgot my controller so I am playing on keyboard!",
               [PUNCH], "cut", "day", [("boing", 0.3), ("ding", 0.8)]),
             S(f"{GAMER} facepalming with immense force, slumping his head against the tactical chalkboard",
               "his palm smacks his forehead and chalk dust puffs out",
               "Keyboards? We are infiltrating a high-security offshore container vessel!",
               [SHAKE, PUNCH], "cut", "alarm", [("slap", 0.1), ("wail", 0.4)]),
             S(f"{FRIEND} accidentally knocking over the entire blackboard with his elbow, revealing a pizza delivery box",
               "he bumps the chalkboard which clatters to the ground in a cloud of dust",
               "Also, I accidentally ordered three large pepperoni pizzas with your credit card.",
               [PUSH], "whip", "day", [("thud", 0.1), ("slidewhistle", 0.6)]),
             S(f"{GAMER} and {FRIEND} sitting on the floor eating pizza slices happily with the ruined blackboard behind them",
               "both munch on pizza slices side by side and give cheerful thumbs up",
               "Heist postponed. Pepperoni secured. Who wants a slice?",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.3)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    # =========================================================================
    # CATEGORY 2: CALL OF DUTY: BLACK OPS 6 & WARZONE (r56 - r61)
    # =========================================================================
    reel("r56_omnimovement_irl", "Trying Omnimovement in Real Life", "OMNIMOVEMENT IRL", "marcus_young",
         MUSIC_SWEAT, 126, "bright supermarket grocery aisle stocked with cereal boxes", GAMER,
         "#shorts #callofduty #blackops6 #omnimovement #gaminghumor", [
             S(f"{GAMER} standing in a grocery aisle looking intensely at a top-shelf cereal box with narrowed tactical eyes",
               "he crouches down and wiggles his fingers like an esports pro",
               "Call of Duty taught me Omnimovement. Full three-sixty tactical agility.",
               [PUSH], "dip", "day", [("click", 0.2)]),
             S(f"{GAMER} performing a wild sideways dolphin dive across the tiled floor, arms flailing in mid-air",
               "he leaps horizontally sideways through the air with exaggerated drama",
               "Slide-canceling past the canned soup, diving backwards toward breakfast!",
               [PUNCH, SHAKE], "cut", "day", [("whoosh", 0.1), ("riser", 0.4)]),
             S(f"{GAMER} crashing head-first into a giant pyramid of cereal boxes which explodes in every direction",
               "he slams into the cardboard boxes which scatter violently across the floor",
               "My backward jump had zero hit-registration and maximum structural collapse.",
               [SHAKE, PUNCH], "cut", "alarm", [("boom", 0.1), ("thud", 0.4)]),
             S(f"an elderly store clerk leaning over {GAMER} with a clipboard and squinting down through glasses",
               "the store clerk slowly clicks a ballpoint pen with a deadpan stare",
               "The clerk looked at me and asked: was that a tactical roll, son?",
               [PUSH], "whip", "day", [("click", 0.3), ("ding", 0.7)]),
             S(f"{GAMER} sitting on the floor covered in cornflakes giving two trembling thumbs up and a guilty grin",
               "cornflakes rain down on his head as he smiles sheepishly with both thumbs up",
               "Movement demon in-game. Floor decoration in real life. Nerf the cereal aisle.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.4)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r57_300gb_update", "The 300GB Call of Duty Update", "THREE HUNDRED GIGABYTES", "marcus_boy",
         MUSIC_BOUNCY, 116, "gamer bedroom with glowing TV showing a download progress bar", GAMER,
         "#shorts #callofduty #warzone #storage #gamingmemes #funny", [
             S(f"{GAMER} excitedly holding a game controller sitting before a TV showing a bright launcher icon",
               "he bounces on the edge of the couch with an eager smile",
               "Time for a quick twenty-minute game with the boys before dinner!",
               [PUSH], "dip", "day", [("click", 0.2)]),
             S(f"the TV screen displaying a colossal progress bar reading zero point one percent of three hundred gigabytes",
               "the progress bar sits frozen while a tiny loading circle spins lazily",
               "Update required: three hundred and twelve gigabytes. Estimated time: next Tuesday.",
               [PUNCH], "cut", "day", [("stinger", 0.1), ("powerdown", 1.0)]),
             S(f"{GAMER} frantically scrolling through storage settings, sweating profusely as he hovers over old games",
               "he clutches his head with both hands while staring wide-eyed at the screen",
               "I had to delete three RPGs, four indie games, and my college homework.",
               [SHAKE, PUNCH], "cut", "alarm", [("wail", 0.2)]),
             S(f"{GAMER} holding a tiny black USB flash drive up to the ceiling with pleading desperate eyes",
               "he lifts the tiny flash drive up like a sacred relic",
               "Even my external drive is begging for mercy. Where does it end?",
               [PUSH], "whip", "warm", [("ding", 0.4)]),
             S(f"{GAMER} looking in disbelief at the update patch notes showing only one tiny cosmetic clown nose weapon charm",
               "he points at the screen in pure astonishment with jaw wide open",
               "The three hundred gigabytes was for a glowing rubber duck gun charm.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.5)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r58_sbmm_nightmare", "When You Win One Casual Match in Call of Duty", "THE SBMM TRAP", "marcus_male",
         MUSIC_SWEAT, 128, "gamer room shifting from relaxed green lighting to intense flashing red alert lights", GAMER,
         "#shorts #callofduty #sbmm #sweats #gamingrelatable", [
             S(f"{GAMER} leaning back comfortably on a beanbag with a satisfied smile, drinking from a juice box",
               "he sips his juice box and wiggles his toes happily",
               "Just won my first match with a humble positive kill-to-death ratio.",
               [PUSH], "dip", "day", [("sparkle", 0.4)]),
             S(f"the room turns completely blood red with flashing emergency siren lights and warning sirens",
               "red emergency strobe lights sweep across the room casting harsh shadows",
               "The matchmaking algorithm immediately took that personally.",
               [PUNCH, SHAKE], "cut", "alarm", [("stinger", 0.1), ("scream", 0.5)]),
             S(f"{SWEAT} flying across the screen upside down through a doorway, dual-wielding SMGs with laser sights",
               "the sweaty player dolphin-dives backward in mid-air firing bursts in 360 degrees",
               "Lobby two: sixteen esports professionals slide-canceling off the ceiling.",
               [SHAKE, PUNCH], "cut", "alarm", [("boom", 0.1), ("whoosh", 0.5)]),
             S(f"{GAMER} clutching his controller with trembling hands, pupils shrunk to pinpricks in pure terror",
               "his hands vibrate furiously on the controller while sweat drenches his face",
               "I spawned, blinked once, and was sniped through four concrete walls.",
               [PUSH], "whip", "alarm", [("slap", 0.2), ("wail", 0.6)]),
             S(f"{GAMER} politely unplugging his console power cable from the wall with a tranquil, peaceful smile",
               "he smoothly pulls the black plug from the wall socket and sighs happily",
               "Back to farming simulator. The tomatoes do not slide-cancel.",
               [PULL, PUNCH], "zoom", "calm", [("tada", 0.2), ("rimshot", 2.3)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r59_claymore_camper", "The Corner Camper with Two Claymores", "THE TACTICAL CORNER", "marcus_young",
         MUSIC_SPY, 114, "small concrete hallway corner with two bright red laser tripwires on the floor", GAMER,
         "#shorts #callofduty #camper #claymore #gaminghumor", [
             S(f"{GAMER} crouching snugly in the darkest corner of a concrete hallway with a giant riot shield planted in front",
               "he peeks over the metal riot shield with a sneaky squint",
               "I am not camping. I am providing static tactical perimeter defense.",
               [PUSH], "dip", "night", [("click", 0.2)]),
             S("close up of two large cartoon claymore mines on the floor with bright red laser beams crisscrossing the door",
               "the red laser beams hum softly as tiny sparks flicker on the explosive box",
               "Two friendly surprises right by the door for any over-eager sprinters.",
               [PUNCH], "cut", "alarm", [("ding", 0.3)]),
             S(f"an enemy player sprinting through the doorway at lightspeed with weapon raised high",
               "the enemy boots hit the laser wire triggering an instantaneous bright flash",
               "Here comes a movement demon flying through the frame!",
               [SHAKE, PUNCH], "cut", "alarm", [("whoosh", 0.1), ("riser", 0.4)]),
             S("a massive cartoon explosion filling the hallway with thick black smoke and flying cartoon shoes",
               "a gigantic fireball erupts tossing smoke clouds and cartoon debris everywhere",
               "Kaboom! Tactical patience wins another gold medal.",
               [SHAKE, PUNCH], "whip", "alarm", [("boom", 0.1), ("thud", 0.5)]),
             S(f"{GAMER} sitting comfortably in the smoky corner eating a small sandwich behind his intact shield with a wink",
               "he takes a bite of his sandwich and flashes a cheeky wink at the camera",
               "Stay mad in death comms. The corner has air conditioning.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.4)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r60_anime_camo", "Realistic Military Shooter vs Anime Weapon Skins", "TACTICAL ANIME GUN", "marcus_male",
         MUSIC_BOUNCY, 118, "gritty war-torn concrete bunker illuminated by bright pink neon sparkles", GAMER,
         "#shorts #callofduty #skins #warzone #gamingcomedy", [
             S(f"{GAMER} dressed in full ultra-serious camouflage military gear with tactical vest and night vision goggles",
               "he adjusts his tactical vest with grim, hardened warrior expression",
               "A gritty, authentic modern warfare combat simulation.",
               [PUSH], "dip", "night", [("click", 0.2)]),
             S(f"{GAMER} pulling out an assault rifle that is fluorescent hot-pink with cat ears and sparkling heart stickers",
               "pink sparkles and tiny glowing cartoon stars burst out from the pink gun",
               "Except my rifle shoots neon sparkles and plays a cheerful anime jingle.",
               [PUNCH], "cut", "warm", [("sparkle", 0.2), ("ding", 0.6)]),
             S(f"{GAMER} firing the pink weapon: bright pastel rainbow lasers blast out with cute popping bubble sounds",
               "rainbow laser beams stream across the dark battlefield with popping sounds",
               "Take tactical cover behind the sparkling cotton-candy smoke grenade!",
               [SHAKE, PUNCH], "cut", "alarm", [("whoosh", 0.2), ("boing", 0.5)]),
             S("an enemy soldier staring in utter bewilderment at a giant holographic cartoon teddy bear hovering over his helmet",
               "the enemy soldier slowly looks up at the spinning glowing pink bear above him",
               "The enemy was eliminated by the power of friendship and sparkles.",
               [PUSH], "whip", "day", [("ding", 0.3), ("slidewhistle", 0.7)]),
             S(f"{GAMER} posing with two fingers in a peace sign beside the hot-pink rifle, glowing with pride",
               "he winks and strikes a cute pop-idol pose while wearing the full combat vest",
               "Tactical lethality never looked so adorable. Ten out of ten purchase.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.4)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r61_gulag_betrayal", "The Warzone Gulag Rock-Throwing Experience", "GULAG ROCK WARS", "marcus_young",
         MUSIC_BOUNCY, 120, "grim stone prison balcony overlooking a fighting pit with catwalks", f"{GAMER}; {FRIEND}",
         "#shorts #warzone #gulag #gamingfails #relatable", [
             S(f"{GAMER} standing on a metal catwalk looking down into the 1v1 arena with a pocket full of stones",
               "he peers over the iron railing with a mischievous grin holding a small stone",
               "Watching my teammate fight for his life in the Gulag.",
               [PUSH], "dip", "night", [("click", 0.2)]),
             S(f"{FRIEND} down in the arena crouching behind plywood with 1 HP, heart pounding furiously",
               "the teammate peeks nervously around the wooden board with shaking knees",
               "He is one shot! He is sweating! He needs my tactical support!",
               [PUNCH], "cut", "alarm", [("stinger", 0.1), ("wail", 0.3)]),
             S(f"{GAMER} winding up his arm like a baseball pitcher and chucking a stone with maximum velocity",
               "he hurls the small pebble over the balcony with a theatrical windup",
               "I threw a pebble to distract the enemy combatant.",
               [PUNCH], "cut", "day", [("whoosh", 0.2)]),
             S("the pebble bounces squarely off the back of {FRIEND}'s helmet with a loud comical bong sound",
               "the pebble ricochets off the teammate's helmet spinning him around in confusion",
               "The rock ricocheted and hit my teammate right in the forehead.",
               [SHAKE, PUNCH], "whip", "alarm", [("slap", 0.1), ("boing", 0.4)]),
             S(f"{GAMER} frantically waving goodbye as {FRIEND} is sent to the lobby spectator screen",
               "the teammate vanishes in red smoke while the gamer waves apologetically",
               "Great hustle bro! I'll buy you back at the next buy station!",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.5)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    # =========================================================================
    # CATEGORY 3: WORLD WAR WARFARE & TACTICAL MIL-SIMS (r62 - r67)
    # =========================================================================
    reel("r62_milsim_walking_sim", "The 40-Minute Mil-Sim Walking Simulator", "THE WALKING SIMULATOR", "marcus_male",
         MUSIC_MILITARY, 108, "endless green forest with dense pine trees and mud paths", SQUAD_LEAD,
         "#shorts #hellletloose #squad #milsim #tacticalshooter #funny", [
             S(f"{SQUAD_LEAD} jogging down a muddy dirt path through endless rows of identical green pine trees",
               "he jogs forward with a heavy wooden rifle, boots splashing in the mud",
               "Deploying to the frontline! Only three kilometers of scenic hiking left.",
               [PUSH], "dip", "day", [("thud", 0.2)]),
             S(f"{SQUAD_LEAD} checking a giant paper map that completely covers his face while still jogging",
               "he flaps the giant paper map open and squints at tiny grid coordinates",
               "Twenty minutes of jogging. We have discovered six bushes and one rock.",
               [DRIFT], "cut", "day", [("click", 0.4)]),
             S(f"{SQUAD_LEAD} jogging past a scenic wooden barn with birds chirping peacefully in the sky",
               "he pauses to wipe his forehead while a small butterfly flutters past",
               "Squad leader says the battle is just over that distant mountain.",
               [PUSH], "cut", "day", [("birds", 0.2)]),
             S("a tiny silent bullet ping sound as {SQUAD_LEAD}'s helmet flies high into the air and he drops",
               "the helmet pops straight up into the clouds and the figure collapses instantly",
               "Reached the front. Instant headshot from three hundred meters away.",
               [SHAKE, PUNCH], "whip", "alarm", [("ding", 0.1), ("thud", 0.4)]),
             S("a giant black respawn timer screen counting down forty-five seconds while a single cricket chirps",
               "the countdown clock ticks down on a plain screen while a tiny cartoon cricket rubs its legs",
               "Respawn timer: sixty seconds. Running shoes re-equipped. We hike again.",
               [PULL, PUNCH], "zoom", "calm", [("tada", 0.2), ("rimshot", 2.4)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r63_milsim_artillery_danger", "Commander Says Danger Close Artillery", "DANGER CLOSE", "marcus_deep",
         MUSIC_MILITARY, 112, "muddy trench filled with sandbags under grey stormy skies", f"{SQUAD_LEAD}; {NOOB}",
         "#shorts #hellletloose #artillery #milsim #gamerfails", [
             S(f"{SQUAD_LEAD} holding a radio receiver to his ear in a muddy trench with an authoritative proud stance",
               "he presses the walkie-talkie to his ear and raises one gloved finger",
               "Calling in heavy artillery on the enemy trench. Stand by for glory.",
               [PUSH], "dip", "day", [("click", 0.2)]),
             S(f"{NOOB} looking up nervously at the sky as distant whistled screaming shells get louder",
               "he tilts his head back watching shadows grow on the trench floor",
               "Commander said: ordnance inbound. Danger close. Exactly how close?",
               [PUNCH], "cut", "alarm", [("riser", 0.1), ("stinger", 0.6)]),
             S("five gigantic explosive fireballs erupting directly inside the friendly trench tossing mud everywhere",
               "massive fireballs blast through the friendly trench tossing sandbags into the air",
               "Friendly artillery landed directly on our own heads.",
               [SHAKE, PUNCH], "cut", "alarm", [("boom", 0.1), ("boom", 0.4)]),
             S(f"{SQUAD_LEAD} covered head to toe in black soot holding the smoking radio with wide blinking eyes",
               "he blinks twice through soot-covered goggles while smoke curls from his helmet",
               "The radio crackled: sorry team, misread the grid coordinates by two digits.",
               [PUSH], "whip", "alarm", [("notify", 0.3), ("cough", 0.8)]),
             S(f"{SQUAD_LEAD} giving a thumbs up through the smoke while a single white surrender flag pops out of his backpack",
               "he raises a trembling thumbs up as a small white flag unfurls behind his head",
               "Good news: the enemy was terrified. Bad news: so were we.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.3)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r64_milsim_dollar_mic", "The Squad Leader with a Two Dollar Microphone", "TWO DOLLAR MIC", "marcus_male",
         MUSIC_MILITARY, 110, "bunker command table with military map and radio antenna", SQUAD_LEAD,
         "#shorts #squad #milsim #voicechat #gamingcommunity #funny", [
             S(f"{SQUAD_LEAD} wearing an enormous radio headset leaning intensely into a tiny battered plastic microphone",
               "he grips the table with both hands and leans his mouth millimeters from the mic",
               "Our squad leader takes chain of command very seriously.",
               [PUSH], "dip", "day", [("click", 0.2)]),
             S("the soundwave vibrating with immense jagged spikes as {SQUAD_LEAD} screams commands with heavy static distortion",
               "vibrating sound waves shatter across the frame as his mouth opens huge with cartoon static",
               "ALPHA SQUAD! MOVE TO SECTOR FOXTROT SEVEN! WATCH THE FLANK!",
               [SHAKE, PUNCH], "cut", "alarm", [("buzz", 0.1), ("scream", 0.5)]),
             S(f"{NOOB} holding both hands clamped over his ears with tears running down from deafening ear destruction",
               "he wiggles his fingers in his ears as his eyes spin in dazed circles",
               "His microphone was manufactured inside a working microwave oven in nineteen-ninety.",
               [PUNCH], "cut", "alarm", [("stinger", 0.1), ("wail", 0.4)]),
             S(f"{SQUAD_LEAD} nodding thoughtfully into the crackling mic with a calm gentle whisper",
               "he taps the tiny microphone with one finger and leans back satisfied",
               "He finished his speech and asked: copy that, team? Loud and clear?",
               [PUSH], "whip", "day", [("click", 0.3)]),
             S(f"{NOOB} giving two dazed thumbs up with cartoon birds circling his head in utter deafness",
               "little yellow birds orbit his helmet as he gives two trembling thumbs up",
               "Sir yes sir! My eardrums have been promoted to civilian life!",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.4)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r65_milsim_building_bunker", "Building a Sandbag Fortress in the Wrong Sector", "FORTRESS IN NOWHERE", "marcus_young",
         MUSIC_BOUNCY, 116, "wide open peaceful grass meadow with wildflowers under blue skies", f"{SQUAD_LEAD}; {NOOB}",
         "#shorts #squad #engineer #milsim #gamingfails", [
             S(f"{NOOB} enthusiastically shoveling dirt into sandbags in an empty peaceful flower meadow",
               "he shovels dirt vigorously with a big satisfied smile",
               "Thirty minutes of hard labor. Building the ultimate defensive fortress.",
               [PUSH], "dip", "day", [("thud", 0.3)]),
             S(f"{NOOB} and {SQUAD_LEAD} standing proudly beside a colossal castle made entirely of stacked sandbags and barbed wire",
               "both place hands on hips admiring the majestic three-story sandbag fortress",
               "Reinforced bunkers, barbed wire, machine gun nests. An impenetrable stronghold.",
               [PUNCH], "cut", "warm", [("sparkle", 0.3), ("tada", 0.8)]),
             S(f"{SQUAD_LEAD} looking at his handheld compass, turning it upside down and tapping the glass",
               "he taps the compass dial with a puzzled frown and looks left and right",
               "Then the squad leader checked the objective map marker.",
               [DRIFT], "cut", "day", [("click", 0.3)]),
             S(f"a wide shot showing the magnificent sandbag fort isolated in an empty valley while tiny explosions occur three miles away on a distant hill",
               "tiny puffs of smoke pop on the far mountain horizon while the fort sits in total silence",
               "The active objective moved to sector Bravo three miles ago.",
               [PULL, PUNCH], "whip", "alarm", [("stinger", 0.1), ("slidewhistle", 0.6)]),
             S(f"{NOOB} sitting on top of the empty sandbag castle drinking tea peacefully with a flower in his helmet",
               "he sips tea with pinky out while a butterfly lands on his rifle barrel",
               "We may be in the wrong country, but our property value is skyrocketing.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.3)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r66_milsim_medic_panic", "The Panic Combat Medic in Tactical Shooters", "PANIC MEDIC", "marcus_boy",
         MUSIC_SWEAT, 122, "muddy bomb crater under dark smoky skies with broken wood", f"{MEDIC}; {NOOB}",
         "#shorts #hellletloose #medic #milsim #gamerproblems #funny", [
             S(f"{NOOB} lying in a muddy ditch waving a tiny bandage in the air, pleading for medical assistance",
               "he waves one arm weakly while groaning theatrically in the mud",
               "Medic! I'm hit! Don't let the light fade, brother!",
               [PUSH], "dip", "alarm", [("wail", 0.2)]),
             S(f"{MEDIC} running in wild zig-zags across open ground with medical syringe held high like a spear",
               "he sprints back and forth dodging invisible bees with frantic flailing legs",
               "Here comes the combat medic with ninety hours of medical school!",
               [PUNCH, SHAKE], "cut", "day", [("whoosh", 0.2), ("riser", 0.5)]),
             S(f"{MEDIC} sliding into the ditch on his knees and furiously jamming a morphine syringe into {NOOB}'s boot",
               "he rapidly jabs the needle into the rubber sole of the combat boot",
               "He jabbed my boot three times and dropped his entire medical kit.",
               [PUNCH], "cut", "alarm", [("thud", 0.2), ("boing", 0.5)]),
             S(f"{MEDIC} spotting a shiny enemy rifle on the ground, dropping {NOOB} instantly and sprinting away",
               "he drops the bandage, grabs the enemy sniper rifle and dashes off into the trees",
               "Then he spotted an enemy rifle with a scope and completely forgot I existed.",
               [PULL], "whip", "day", [("slidewhistle", 0.2), ("ding", 0.8)]),
             S(f"{NOOB} successfully bandaging himself with a tiny cartoon band-aid on his nose, giving a dry thumbs up",
               "he sticks a band-aid on his nose with a deadpan stare at the camera",
               "Heal yourself, hero. The medic has a sniper rifle now.",
               [PUSH, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.4)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r67_milsim_tank_stuck", "Multi-Million Dollar Tank Stuck on a Wooden Fence", "TANK VS FENCE", "marcus_male",
         MUSIC_BOUNCY, 114, "picturesque French village dirt road beside a tiny white picket fence", SQUAD_LEAD,
         "#shorts #hellletloose #squad #tank #gamingglitch #funny", [
             S("a gigantic sixty-ton heavy steel tank rumbling forward down a cobblestone road with thick armored treads",
               "the massive steel tank chugs forward with spinning metal wheels and rumbling motor",
               "Sixty tons of hardened German Krupp steel. Unstoppable armored juggernaut.",
               [PUSH], "dip", "day", [("thud", 0.3)]),
             S("the heavy tank tread gently contacting a flimsy one-foot tall white wooden garden picket fence",
               "the tank tread nudges the tiny wooden fence which does not budge even a millimeter",
               "Approaching the enemy perimeter. One tiny wooden garden fence ahead.",
               [PUNCH], "cut", "day", [("click", 0.3)]),
             S("the tank engine roaring with massive black exhaust smoke as the treads spin fruitlessly in mid-air",
               "thick cartoon smoke puffs from the exhaust pipes as the tank teeters at a 45-degree angle",
               "Full throttle! The fence has absorbed forty thousand horsepower and refused to yield!",
               [SHAKE, PUNCH], "cut", "alarm", [("boom", 0.2), ("wail", 0.6)]),
             S(f"{SQUAD_LEAD} poking his head out of the tank hatch with a bewildered open-mouthed stare",
               "he peeks out of the round metal hatch and scratches his helmet in confusion",
               "Driver, why are we levitating? Sir, the fence is made of vibranium.",
               [PUSH], "whip", "day", [("ding", 0.4), ("slidewhistle", 0.7)]),
             S("a tiny cartoon snail slowly slithering past the stuck sixty-ton tank with a mocking smile",
               "the little snail inches past the tank leaving a shiny slime trail with a smug grin",
               "Defeated by residential landscaping. Someone call a tow truck.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.5)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    # =========================================================================
    # CATEGORY 4: COMPETITIVE & HERO SHOOTERS (r68 - r73)
    # =========================================================================
    reel("r68_marvel_5_dps_curse", "The Marvel Rivals Five DPS Curse", "FIVE DPS ONE HEALER", "aria_female",
         MUSIC_HERO, 120, "futuristic superhero hero-select lobby with glowing neon character pedestals", HEALER,
         "#shorts #marvelrivals #heroshooter #overwatch #gamingmemes #supportmain", [
             S(f"{HEALER} hovering peacefully with glowing fairy wings in a futuristic hero selection lobby",
               "she flutters her small wings and holds her clipboard with a hopeful smile",
               "New ranked match! Let's build a balanced, synergistic superhero composition.",
               [PUSH], "dip", "day", [("sparkle", 0.3)]),
             S("four character pedestals instantly lighting up in zero point one seconds with aggressive ninja and gunner heroes",
               "four glowing pedestals slam down simultaneously with fiery combat poses",
               "Zero point two seconds later: four duelists locked in without hesitation.",
               [PUNCH, SHAKE], "cut", "alarm", [("whoosh", 0.1), ("boom", 0.4)]),
             S(f"the fifth player hovering over a tank hero for a brief moment, then instantly locking another duelist",
               "the cursor skips over the giant shield icon and slams onto a dual-pistol assassin",
               "The last player hovered on Vanguard for one second, then picked Spider-Man.",
               [PUNCH], "cut", "alarm", [("stinger", 0.1), ("ding", 0.5)]),
             S(f"{HEALER} staring at the team list of five squishy glass-cannon duelists, single giant tear rolling down her cheek",
               "she slowly lowers her clipboard as a comically huge tear trickles down her face",
               "Five DPS. Zero tanks. And one solo support with existential dread.",
               [PUSH], "whip", "alarm", [("wail", 0.3)]),
             S(f"{HEALER} putting on boxing gloves and an angry face, preparing to lead the frontline charge herself",
               "she tightens two red boxing gloves with clenched teeth and fiery determined eyes",
               "Fine. The healer is the tank now. Get behind me, children.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.4)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r69_marvel_where_are_heals", "The Flanking DPS Screaming Where Are Heals", "WHERE ARE THE HEALS", "marcus_young",
         MUSIC_SWEAT, 124, "futuristic city rooftop overlooking a glowing capture point", f"{DUELIST}; {HEALER}",
         "#shorts #marvelrivals #supportmain #gaminghumor #relatable", [
             S(f"{DUELIST} swinging on a grapple hook three miles ahead into the enemy base, isolated and alone",
               "he swings through the clouds with sword drawn, flying deep into enemy territory",
               "Watch me solo wipe the entire enemy team behind their spawn!",
               [PUSH], "dip", "day", [("whoosh", 0.2)]),
             S(f"{DUELIST} surrounded by six glowing enemy heroes, getting hit by lasers, rockets and energy hammers simultaneously",
               "lasers and explosive impacts pelt the duelist from all directions as he spins in circles",
               "He engaged a one versus six with half a health bar.",
               [SHAKE, PUNCH], "cut", "alarm", [("boom", 0.1), ("stinger", 0.5)]),
             S(f"{DUELIST} eliminated, his ghost floating up into the sky screaming furiously into team voice chat",
               "a translucent cartoon ghost floats upward clutching a flaming microphone in rage",
               "WHERE ARE THE HEALS?! SUPPORT DIFF! WORST TEAM IN HISTORY!",
               [SHAKE, PUNCH], "cut", "alarm", [("scream", 0.2), ("wail", 0.6)]),
             S(f"{HEALER} miles away safely pushing the objective cart peacefully with two friendly ducklings",
               "she casually leans against the moving payload wagon, sipping an iced boba tea",
               "Meanwhile, the support was three kilometers behind pushing the actual objective.",
               [PUSH], "whip", "day", [("ding", 0.3)]),
             S(f"{HEALER} typing calmly on a miniature glowing keyboard while smiling into the camera",
               "she taps two keys with a pleasant polite smile and waves gently",
               "Reported for allergic reaction to the payload. Next match please.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.3)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r70_val_instalock_reyna", "The Instalock Duelist Who Goes 2 and 18", "TWO AND EIGHTEEN", "marcus_young",
         MUSIC_BOUNCY, 118, "sleek sci-fi competitive tournament stage with glowing holographic barriers", GAMER,
         "#shorts #valorant #instalock #reyna #competitivegaming #funny", [
             S(f"{GAMER} aggressively slamming his mouse button on the duelist hero portrait in zero milliseconds",
               "his hand smashes the glowing computer mouse down with supersonic speed",
               "Instalocked Reyna before the selection screen even rendered on my monitor.",
               [PUSH], "dip", "day", [("click", 0.2), ("sparkle", 0.6)]),
             S(f"{GAMER} leaning into his microphone with smug cocky posture and a deep radio voice",
               "he winks smoothly and twirls his headset cable around one finger",
               "Don't worry team. Just drop me the weapon and let me carry you to Radiant.",
               [PUNCH], "cut", "warm", [("ding", 0.3)]),
             S(f"the scoreboard screen showing round fifteen: {GAMER} with two kills and eighteen deaths",
               "the holographic scoreboard glows with a giant red two kills and eighteen skulls",
               "Halftime score: two kills, eighteen deaths, and four angry teammates.",
               [PUNCH, SHAKE], "cut", "alarm", [("stinger", 0.1), ("wail", 0.4)]),
             S(f"{GAMER} frantically inspecting his mousepad and adjusting his chair height with panicked excuses",
               "he blows dust off his mouse sensor and shakes his hands out with frantic blinking",
               "Bro, my mousepad friction is off by two percent! The air humidity is ruinous!",
               [PUSH], "whip", "day", [("slidewhistle", 0.3)]),
             S(f"{GAMER} giving a cheesy apologetic peace sign while buying a cheap pistol on the final round",
               "he holds up two sheepish fingers with a nervous sweat-drop grinning weakly",
               "I am providing emotional moral support. The comeback starts right now.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.4)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r71_val_lineup_larry", "Lineups Larry Studying Trigonometry for a Smoke", "LINEUPS LARRY", "marcus_male",
         MUSIC_SPY, 112, "empty competitive bomb site with glowing spike planted on the ground", GAMER,
         "#shorts #valorant #viperlineups #gamermemes #lineup #funny", [
             S(f"{GAMER} standing in a faraway corner staring straight up at an empty blue sky with a green vial in hand",
               "he holds a glass chemistry flask pointing straight up at an angle into the sky",
               "I spent forty hours in custom lobbies mastering the post-plant lineup.",
               [PUSH], "dip", "day", [("click", 0.2)]),
             S("a massive holographic chalk diagram appearing over the clouds with complex calculus formulas and protractor angles",
               "mathematical geometry lines and Greek letters glow in the clouds above his head",
               "Align crosshair with the second cloud, jump-throw at thirty-four degrees.",
               [PUNCH], "cut", "warm", [("sparkle", 0.3), ("ding", 0.8)]),
             S(f"the bomb alert beeping faster and faster in the distance as enemy footsteps scramble on site",
               "the red warning light on the distant bomb pulses rapidly with urgent beep sounds",
               "The spike is ticking! Enemy is defusing right now!",
               [SHAKE, PUNCH], "cut", "alarm", [("stinger", 0.1), ("riser", 0.5)]),
             S(f"{GAMER} finally throwing the green smoke vial: it bounces off a stray lamppost and lands in his own lap",
               "the glass vial hits a wooden post with a loud clink and bounces back onto his head",
               "The flask hit a telephone wire and covered me in my own toxic gas.",
               [SHAKE, PUNCH], "whip", "alarm", [("slap", 0.1), ("boom", 0.4)]),
             S("the screen showing: DEFEAT in giant red letters while {GAMER} sits covered in green slime holding a protractor",
               "he blinks through green goo while holding up a clear plastic geometry ruler",
               "Calculations were correct. The telephone pole had ping advantage.",
               [PULL, PUNCH], "zoom", "calm", [("tada", 0.2), ("rimshot", 2.5)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r72_cs2_flashbang_team", "When Your Teammate Says Flashing Site in CS2", "FLASHING SITE", "marcus_young",
         MUSIC_SWEAT, 122, "clean industrial warehouse with metal crates and polished concrete floors", f"{GAMER}; {FRIEND}",
         "#shorts #cs2 #counterstrike #flashbang #gamingfails #relatable", [
             S(f"{GAMER} and {FRIEND} stacked outside a metal doorway with rifles ready to breach",
               "they crouch together beside the door with weapons aimed in tactical coordination",
               "Ready to breach the bomb site. Coordinated tactical entry.",
               [PUSH], "dip", "day", [("click", 0.2)]),
             S(f"{FRIEND} pulling the pin on a flash grenade with a wide confident grin",
               "he pulls the metal ring with his teeth and winds up his arm to throw",
               "My teammate yells: flashing site! Look away from the door!",
               [PUNCH], "cut", "day", [("whoosh", 0.2)]),
             S("the small metal grenade bounces directly off the door frame and lands squarely between all four teammates' feet",
               "the grenade ricochets with a sharp metallic clink right into the middle of the group",
               "It bounced off the door frame and landed directly between our boots.",
               [SHAKE, PUNCH], "cut", "alarm", [("ding", 0.1), ("stinger", 0.4)]),
             S("the entire screen turning blinding pure white with a deafening high-pitched ringing sound",
               "the frame flashes blinding solid white as an intense ringing tone sounds",
               "Full blindness! My retinas have been permanently vaporized!",
               [SHAKE, PUNCH], "whip", "alarm", [("boom", 0.1), ("scream", 0.4)]),
             S(f"all four teammates staring blankly with swirling spirals for eyes as a single enemy strolls past waving",
               "four stick figures stand dazed with spinning spiral eyes while an enemy walks by waving",
               "Enemy didn't even shoot. He just laughed and took the bomb. Great flash bro.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.4)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),

    reel("r73_cs2_knife_inspect", "Inspecting Knife Skins Every Half Second in CS2", "KNIFE INSPECT OBSESSION", "marcus_male",
         MUSIC_BOUNCY, 116, "bright industrial corridor with yellow hazard stripes and metal walls", GAMER,
         "#shorts #cs2 #butterflyknife #skins #counterstrike #gaminghumor", [
             S(f"{GAMER} sprinting down an industrial hallway furiously flipping a shiny butterfly knife in endless complex spins",
               "his hand flips the butterfly knife in a dizzying blur of shiny metallic spins",
               "I bought a four-hundred dollar virtual knife. I will inspect it continuously.",
               [PUSH], "dip", "day", [("sparkle", 0.3), ("click", 0.7)]),
             S("close up of the finger repeatedly mashing the keyboard F and R keys at lightspeed",
               "the index finger rapidly taps F-R-F-R-F-R on glowing mechanical keys",
               "Inspect, reload, inspect, reload. My fingers possess demonic muscle memory.",
               [PUNCH], "cut", "day", [("click", 0.1), ("click", 0.3), ("click", 0.5)]),
             S(f"an enemy combatant suddenly rounding the corner two feet away with a shotgun aimed directly at {GAMER}",
               "the enemy soldier appears point-blank in the hallway with shotgun leveled",
               "An enemy appeared around the corner with a loaded weapon.",
               [SHAKE, PUNCH], "cut", "alarm", [("stinger", 0.1), ("riser", 0.4)]),
             S(f"{GAMER} desperately trying to switch to his rifle while his hands are still trapped in the knife-spinning animation",
               "his hands flail frantically in the air unable to cancel the fancy knife twirl",
               "I tried to shoot, but my character was still in the middle of a triple backflip flourish!",
               [SHAKE, PUNCH], "cut", "alarm", [("wail", 0.2), ("slap", 0.6)]),
             S(f"{GAMER}'s ghost floating over his fallen equipment with the knife still spinning proudly in mid-air",
               "the shiny knife spins happily in the air while a cartoon ghost hovers beside it giving a thumbs up",
               "Eliminated instantly. But the inspection animation looked spectacular.",
               [PULL, PUNCH], "zoom", "warm", [("tada", 0.2), ("rimshot", 2.5)]),
         ], STYLE_DOODLE, noref=(2, 3, 4, 5)),
]


# =============================================================================
# CHANNELS & PUBLISHING METADATA
# =============================================================================
CHANNELS = {
    "A": {
        "name": "Vice City Launch",
        "look": "GTA 6 Next-Gen, Florida Man & Open World Hype",
        "reels": ["r50_ps5pro_beg", "r51_florida_alligator", "r52_map_travel", "r53_car_custom", "r54_pc_coping", "r55_heist_crew"]
    },
    "B": {
        "name": "Tactical Sweats",
        "look": "Call of Duty: Black Ops 6, Omnimovement & Warzone Memes",
        "reels": ["r56_omnimovement_irl", "r57_300gb_update", "r58_sbmm_nightmare", "r59_claymore_camper", "r60_anime_camo", "r61_gulag_betrayal"]
    },
    "C": {
        "name": "Mil-Sim Frontlines",
        "look": "World War Warfare, Squad, Hell Let Loose & Tactical Fails",
        "reels": ["r62_milsim_walking_sim", "r63_milsim_artillery_danger", "r64_milsim_dollar_mic", "r65_milsim_building_bunker", "r66_milsim_medic_panic", "r67_milsim_tank_stuck"]
    },
    "D": {
        "name": "Competitive Arena",
        "look": "Marvel Rivals, Valorant & CS2 Competitive Ranked Pain",
        "reels": ["r68_marvel_5_dps_curse", "r69_marvel_where_are_heals", "r70_val_instalock_reyna", "r71_val_lineup_larry", "r72_cs2_flashbang_team", "r73_cs2_knife_inspect"]
    }
}


def _copy(title, desc, hash_, tags, pin):
    return dict(yt_title=title, yt_desc=desc, yt_hash=hash_, tags=tags, ig=desc.split("\n")[0], ig_hash=hash_ + " #funnyreels #animation", pin=pin)


COPY = {
    "r50_ps5pro_beg": _copy("Begging for a PS5 Pro Just for GTA 6 😂",
                            "Seven hundred dollars for dynamic ray-traced Florida grass? Mom wasn't having it. 🌴\n\nTell me: did you upgrade your setup for GTA 6?\n\nOriginal comedy doodle - no game footage used.",
                            "#shorts #gta6 #ps5pro #gamingmemes", ["gta 6", "ps5 pro", "gta 6 graphics", "gamer begging", "relatable gaming"], "What did you tell your parents or partner to buy a console?"),
    "r51_florida_alligator": _copy("Every NPC in GTA 6 Florida Be Like 🐊",
                            "Walked into a Vice City convenience store and the cashier was an alligator in sunglasses. Florida hospitality at its finest. 😎\n\nWho else is ready for Vice City?\n\nOriginal comedy doodle.",
                            "#shorts #gta6 #floridaman #vicecity", ["gta 6 florida", "vice city npc", "gta 6 alligator", "gaming humor"], "What is the weirdest Florida Man headline you have seen?"),
    "r52_map_travel": _copy("Driving Across the Massive GTA 6 Map 🚗",
                            "Drove twenty real minutes for a haircut, ran out of gas, and walked the rest. The open world is TOO big! ⛽\n\nFast travel or road trip? Tell me below.\n\nOriginal comedy doodle.",
                            "#shorts #gta6 #openworld #mapsize", ["gta 6 map", "open world travel", "gta 6 car", "gaming relatable"], "Do you use fast travel or drive everywhere?"),
    "r53_car_custom": _copy("Spending 4 Hours Customizing a Car in GTA 💸",
                            "Four hours of tuning, custom neon, titanium exhaust... ten seconds later it's at the bottom of the ocean. 🌊\n\nTag a friend who always crashes the getaway car!\n\nOriginal comedy doodle.",
                            "#shorts #gta6 #customization #gamingfails", ["gta 6 cars", "car tuning", "gta 6 fails", "custom cars"], "How long do you spend customizing before crashing?"),
    "r54_pc_coping": _copy("PC Gamers Waiting for GTA 6 Be Like 🖥️",
                            "Sixty-four gigs of RAM, liquid cooling, twenty-four RGB fans... and console players are already playing. We wait with honor. 🧘\n\nConsole now or wait for PC? Comment below!\n\nOriginal comedy doodle.",
                            "#shorts #gta6 #pcgaming #pcmasterrace", ["gta 6 pc", "pc vs console", "pc gamer wait", "gta 6 release"], "Are you waiting for the PC version or playing on console?"),
    "r55_heist_crew": _copy("Assembling the GTA 6 Launch Day Heist Crew 🍕",
                            "Flawless stealth plan destroyed in two seconds because Dave brought a keyboard and ordered three pizzas with my credit card. 💳\n\nWho is that one chaotic friend in your squad?\n\nOriginal comedy doodle.",
                            "#shorts #gta6 #heist #gamingsquad", ["gta 6 heist", "gaming squad", "heist crew fails", "coop gaming"], "Who is the chaotic friend in your heist crew?"),

    "r56_omnimovement_irl": _copy("Trying Omnimovement in Real Life 🤸",
                            "Slide-canceling down the cereal aisle sounded cool until the cornflake display collapsed. Omnimovement needs a real-life nerf! 🥣\n\nHave you tried dolphin diving recently?\n\nOriginal comedy doodle.",
                            "#shorts #callofduty #blackops6 #omnimovement", ["black ops 6", "omnimovement", "cod memes", "movement demon"], "What is the most ridiculous movement in Black Ops 6?"),
    "r57_300gb_update": _copy("The 300GB Call of Duty Update Nightmare 💾",
                            "Deleted three RPGs and my college thesis for a 300GB update... all for a glowing rubber duck gun charm. 🦆\n\nHow much storage do you have left?\n\nOriginal comedy doodle.",
                            "#shorts #callofduty #warzone #storage", ["cod update", "300gb update", "black ops 6 file size", "storage full"], "What game did you sacrifice to download Call of Duty?"),
    "r58_sbmm_nightmare": _copy("Winning One Casual Match in Call of Duty 💀",
                            "Won one relaxing match, and the algorithm placed me against sixteen esports pros sliding from the ceiling. Unplugging the console now. 🔌\n\nWho else feels the SBMM wrath?\n\nOriginal comedy doodle.",
                            "#shorts #callofduty #sbmm #sweats", ["sbmm", "skill based matchmaking", "cod sweats", "esports lobby"], "Does SBMM hit you after 1 match or 2?"),
    "r59_claymore_camper": _copy("The Tactical Corner Camper with Claymores 🛡️",
                            "I'm not camping, I'm providing static atmospheric defense! Enjoy the dual claymore surprise at the door. 💥\n\nCampers or rushers: which one are you?\n\nOriginal comedy doodle.",
                            "#shorts #callofduty #camper #claymore", ["cod camper", "riot shield", "claymore mine", "tactical gaming"], "Be honest: have you ever held down a corner for a whole match?"),
    "r60_anime_camo": _copy("Realistic War Game vs Anime Weapon Skins 🌸",
                            "Gritty authentic military simulation... until my assault rifle starts firing pink sparkles and cute cat sounds. Tactical lethality at its cutest! ✨\n\nDo you buy silly weapon skins?\n\nOriginal comedy doodle.",
                            "#shorts #callofduty #skins #warzone", ["anime camo", "pink gun skin", "cod skins", "silly weapon skins"], "What is the most ridiculous skin in your inventory?"),
    "r61_gulag_betrayal": _copy("The Warzone Gulag Rock-Throwing Experience 🪨",
                            "Threw a tactical rock to distract the enemy, and hit my own teammate right on the forehead. Back to the lobby! 😭\n\nEver betrayed your teammate in the Gulag?\n\nOriginal comedy doodle.",
                            "#shorts #warzone #gulag #gamingfails", ["warzone gulag", "gulag rocks", "gulag betrayal", "warzone funny"], "Have you ever accidentally killed a teammate with a rock?"),

    "r62_milsim_walking_sim": _copy("The 40-Minute Mil-Sim Walking Simulator 🌲",
                            "Twenty minutes of beautiful forest hiking, discovered six bushes... sniped by a pixel three miles away. Running shoes re-equipped! 🥾\n\nWho else loves tactical walking simulators?\n\nOriginal comedy doodle.",
                            "#shorts #hellletloose #squad #milsim", ["hell let loose", "squad game", "walking simulator", "milsim humor"], "How long have you walked in Hell Let Loose without seeing anyone?"),
    "r63_milsim_artillery_danger": _copy("When Commander Says Danger Close Artillery 💣",
                            "Artillery incoming! Misread the grid coordinates by two digits and wiped out the entire friendly trench. Stand by for glory! 💥\n\nEver experienced friendly artillery?\n\nOriginal comedy doodle.",
                            "#shorts #hellletloose #artillery #milsim", ["friendly artillery", "danger close", "trench warfare", "artillery fail"], "What was your worst friendly fire experience in gaming?"),
    "r64_milsim_dollar_mic": _copy("The Squad Leader with a $2 Microphone 🎙️",
                            "His microphone was manufactured inside a working microwave in 1990. My eardrums have been discharged from service! 📢\n\nTag that one friend with the broken mic!\n\nOriginal comedy doodle.",
                            "#shorts #squad #milsim #voicechat", ["broken mic", "squad leader comms", "milsim voice chat", "ear destruction"], "What does your squad leader's mic sound like?"),
    "r65_milsim_building_bunker": _copy("Building a Sandbag Fortress in the Wrong Sector 🏰",
                            "Thirty minutes placing sandbags and machine gun nests... and the battle moved three miles away. But the property value is great! 🏡\n\nEver fortified the wrong position?\n\nOriginal comedy doodle.",
                            "#shorts #squad #engineer #milsim", ["sandbag bunker", "squad engineer", "wrong sector", "fortress gaming"], "Did your team ever abandon your masterfully built fort?"),
    "r66_milsim_medic_panic": _copy("The Panic Combat Medic in Mil-Sim Shooters 💉",
                            "Jabbed my boot three times with morphine, saw a scoped rifle on the ground, and sprinted away forever. Medical degree well earned! 🏃\n\nShoutout to all the dedicated medics!\n\nOriginal comedy doodle.",
                            "#shorts #hellletloose #medic #milsim", ["combat medic", "panic medic", "revive fails", "battlefield medic"], "Do medics in your games actually revive you?"),
    "r67_milsim_tank_stuck": _copy("60-Ton Tank Defeated by a Wooden Fence 🚜",
                            "Sixty tons of hardened steel defeated by a one-foot residential white picket fence. Vibranium landscaping wins again! 🪵\n\nWhat is the funniest physics glitch you have seen?\n\nOriginal comedy doodle.",
                            "#shorts #hellletloose #squad #tankphysics", ["tank physics", "tank stuck", "wooden fence glitch", "gaming physics"], "What's the smallest object that ever stopped your vehicle?"),

    "r68_marvel_5_dps_curse": _copy("The Marvel Rivals 5-DPS Ranked Curse 🧚",
                            "Zero point two seconds into hero select: four duelists locked in, fifth player locks Spider-Man. The healer is the frontline tank now! 🥊\n\nWho plays Support in your games?\n\nOriginal comedy doodle.",
                            "#shorts #marvelrivals #heroshooter #supportmain", ["marvel rivals", "5 dps comp", "support main pain", "hero shooter memes"], "How many DPS heroes does your team usually insta-lock?"),
    "r69_marvel_where_are_heals": _copy("Flanking DPS Screaming WHERE ARE THE HEALS 🎯",
                            "Swings 1v6 into enemy spawn with half a health bar, dies instantly, and blames the support who is 3 miles behind on the payload. Classic! 🥤\n\nTag the flanker who always screams for heals!\n\nOriginal comedy doodle.",
                            "#shorts #marvelrivals #supportmain #gaminghumor", ["where are heals", "flanking duelist", "payload objective", "support diff"], "Are you the flanker or the payload pusher?"),
    "r70_val_instalock_reyna": _copy("The Instalock Duelist Who Goes 2 and 18 🎯",
                            "Instalocked Reyna before the screen rendered, promised an easy carry... finished halftime 2 and 18. The air humidity was off! 💨\n\nDrop your best excuse for bad aim below!\n\nOriginal comedy doodle.",
                            "#shorts #valorant #instalock #reyna", ["instalock reyna", "valorant memes", "bad aim excuses", "competitive ranked"], "What's your go-to excuse when you bottom frag?"),
    "r71_val_lineup_larry": _copy("Lineups Larry Studying Trigonometry for a Smoke 📐",
                            "Forty hours in custom games studying cloud calculus... only to hit a telephone pole and poison himself. Science has failed us! 🧪\n\nDo you learn lineups or just wing it?\n\nOriginal comedy doodle.",
                            "#shorts #valorant #viperlineups #gamermemes", ["valorant lineups", "lineup larry", "viper molly", "lineup fails"], "Do you know any 200 IQ lineups or do you just shoot?"),
    "r72_cs2_flashbang_team": _copy("When Your Teammate Says Flashing Site in CS2 💥",
                            "Flashing site! Grenade bounces off the doorway and permanently vaporizes all four teammates' retinas. Great flash bro! 🕶️\n\nWho is the teammate that always blinds the squad?\n\nOriginal comedy doodle.",
                            "#shorts #cs2 #counterstrike #flashbang", ["cs2 flashbang", "team flash", "cs2 fails", "counter strike funny"], "How many times have you team-flashed your friends this week?"),
    "r73_cs2_knife_inspect": _copy("Inspecting Knife Skins Every 0.5 Seconds in CS2 🗡️",
                            "Mashing F and R so fast my fingers have demonic muscle memory... enemy rounds corner while my knife is in mid-air flip. Worth it! ✨\n\nDo you spam inspect on your knife?\n\nOriginal comedy doodle.",
                            "#shorts #cs2 #butterflyknife #skins", ["knife inspect", "cs2 knife skin", "butterfly knife", "cs2 gameplay funny"], "Which CS2 knife has the best inspection animation?"),
}

THUMBS = {
    "r50_ps5pro_beg": ("RAY TRACING!", "#FFE500", f"{GAMER} on his knees praying desperately before {MOM} holding a mop, living room, empty top"),
    "r51_florida_alligator": ("FLORIDA NPC", "#9BFF5C", "a large green cartoon alligator in pink sunglasses behind a counter sliding a soda can, bright convenience store, empty top"),
    "r52_map_travel": ("MAP TOO BIG", "#FFB347", f"{GAMER} sweating profusely pushing a red car uphill beside an endless highway, sunny coast, empty top"),
    "r53_car_custom": ("FOUR HOURS!", "#FFE500", "a gold sports car flying upside down off a wooden pier into the ocean with splashing water, empty top"),
    "r54_pc_coping": ("WE WILL WAIT", "#38B6FF", f"{GAMER} looking through binoculars through a window beside a glowing rainbow PC tower, empty top"),
    "r55_heist_crew": ("HEIST CREW", "#FF4D4D", f"{GAMER} facepalming beside a knocked over chalkboard while {FRIEND} salutes with a saucepan helmet, empty top"),

    "r56_omnimovement_irl": ("OMNIMOVEMENT!", "#FFE500", f"{GAMER} diving sideways through the air crashing into a mountain of cereal boxes in a supermarket, empty top"),
    "r57_300gb_update": ("300 GIGABYTES", "#FF4D4D", f"{GAMER} staring in pure horror at a TV showing a massive 300GB download progress bar, empty top"),
    "r58_sbmm_nightmare": ("SBMM TRAP", "#FF3B30", f"{GAMER} sweating in terror as red strobe lights sweep the room with an enemy flying upside down, empty top"),
    "r59_claymore_camper": ("CORNER DEFENSE", "#FFE500", f"{GAMER} crouching behind a riot shield in a concrete corner with glowing red laser tripwires, empty top"),
    "r60_anime_camo": ("ANIME GUN?!", "#FF77A9", f"{GAMER} in military gear holding a neon hot-pink rifle firing pastel rainbow sparkles, empty top"),
    "r61_gulag_betrayal": ("GULAG ROCKS", "#FF9500", "a small pebble ricocheting off the back of a teammate's helmet on a catwalk arena, empty top"),

    "r62_milsim_walking_sim": ("40 MIN HIKE", "#9BFF5C", f"{SQUAD_LEAD} jogging down a muddy forest trail looking at a giant paper map covering his face, empty top"),
    "r63_milsim_artillery_danger": ("DANGER CLOSE!", "#FF3B30", "massive explosive fireballs blasting inside a muddy trench tossing sandbags into the air, empty top"),
    "r64_milsim_dollar_mic": ("$2 MICROPHONE", "#FFE500", f"{SQUAD_LEAD} screaming into a tiny battered plastic microphone with jagged soundwaves, empty top"),
    "r65_milsim_building_bunker": ("WRONG SECTOR", "#38B6FF", f"{NOOB} sitting atop an enormous sandbag fortress in an empty valley drinking tea, empty top"),
    "r66_milsim_medic_panic": ("PANIC MEDIC", "#FF4D4D", f"{MEDIC} frantically jabbing a giant syringe into a combat boot while {NOOB} looks on in confusion, empty top"),
    "r67_milsim_tank_stuck": ("TANK VS FENCE", "#FFB347", "a sixty-ton tank teetering stuck on a tiny one-foot white garden picket fence, empty top"),

    "r68_marvel_5_dps_curse": ("FIVE DPS?!", "#FF3B30", f"{HEALER} with angel wings wearing red boxing gloves in an angry combat pose in a neon lobby, empty top"),
    "r69_marvel_where_are_heals": ("WHERE ARE HEALS", "#FFE500", f"{DUELIST} ghost screaming into a microphone in the sky while {HEALER} pushes a cart below, empty top"),
    "r70_val_instalock_reyna": ("TWO AND 18", "#FF3B30", "a glowing scoreboard showing two kills and eighteen deaths while {GAMER} nervously smiles, empty top"),
    "r71_val_lineup_larry": ("LINEUPS LARRY", "#9BFF5C", f"{GAMER} staring up at the clouds where giant mathematical calculus equations glow, empty top"),
    "r72_cs2_flashbang_team": ("FLASHING SITE!", "#FFFFFF", "a blinding bright white explosion flash in a warehouse doorway while teammates cover their eyes, empty top"),
    "r73_cs2_knife_inspect": ("KNIFE OBSESSION", "#FFE500", f"{GAMER} frantically flipping a shiny butterfly knife while an enemy aims a shotgun nearby, empty top"),
}

FINAL = {slug: ("a", 280) for slug in THUMBS}
ONE_LINE = set(THUMBS.keys())
