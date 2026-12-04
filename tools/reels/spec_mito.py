"""r17: 'The Powerhouse of the Cell' - a ~60 s educational explainer of the mitochondrion and its parts.

Built with the cinematic path (tools/reels/cine.py): each shot highlights one part with a glow and a camera push, the part is named in the
narration + word-by-word captions (the pictures carry NO text), cuts snap to the music beat, and sound effects are planned from what each shot
shows. Keys as in spec_mosquito.py: cam, tr, grade, sfx, beat, music.

Biology (verified against NCBI Bookshelf NBK9896 / Wikipedia 'Mitochondria'): double membrane (outer + inner), intermembrane space (proton
reservoir), inner membrane folded into cristae (ETC + ATP synthase, more surface), matrix (Krebs cycle, mtDNA, ribosomes), ATP synthase makes
ATP, mtDNA is a relic of an endosymbiotic bacterium. No source video was used; concept and lines written fresh.
"""

STYLE = (
    "clean modern 2D educational science illustration, flat vector cartoon, bold smooth black outlines, bright saturated colors, "
    "soft glowing highlights, dark navy background, biology textbook diagram aesthetic, vertical 9:16 composition, "
    "no text, no letters, no numbers, no words, no labels, no speech bubbles"
)

CHARS = (
    "the mitochondrion in consistent colors: a coral-orange outer membrane, a golden-yellow inner membrane folded into cristae, "
    "and a glowing teal-green matrix inside, clean flat science diagram cartoon with soft glow"
)

MITO = dict(
    slug="r17_mito_powerhouse", cine=True,
    title="The Powerhouse of the Cell (Mitochondria Explained)",
    hook="THE POWERHOUSE OF THE CELL",
    voice="aria_female",
    music=("curious uplifting educational instrumental, bright marimba and pizzicato strings, gentle warm synth pads, light percussion, "
           "a sense of wonder and discovery, clean science documentary feel, instrumental"),
    bpm=100, key="C Major", music_sec=64,
    palette="dark navy background with soft glowing light, clean bright biology diagram colors",
    style=STYLE,
    clip_style=("everything else stays exactly as drawn in the same clean flat 2D science illustration style, soft glow, "
                "no new objects appear, no text or letters appear."),
    chars=CHARS,
    tags="#shorts #mitochondria #biology #cell #science #education #anatomy #powerhouse #atp #learn",
    scenes=[
        dict(img="wide view of a single glowing bean-shaped mitochondrion floating in a dark cell, soft cyan glow around it, tiny lightning sparks of energy radiating outward, the coral outer membrane and golden folded inner membrane visible, teal matrix glowing inside",
             act="the mitochondrion pulses gently with light and tiny energy sparks radiate outward from it",
             line="Meet the powerhouse of the cell, the amazing mitochondrion.",
             cam=[("push", 0.0, (0.5, 0.5))], tr="dip", grade="night", sfx=[("zap", 0.3)]),
        dict(img="cross-section diagram of the mitochondrion showing two distinct walls: a smooth coral outer membrane and a golden inner membrane, with a narrow gap between them, teal matrix inside, clean diagram, soft glow",
             act="the two membranes shimmer gently and a soft light sweeps across the cross-section",
             line="It is wrapped in two membranes, an outer and an inner wall.",
             cam=[("push", 0.0, (0.5, 0.5))], tr="cut", grade="calm", sfx=[("sparkle", 0.2)]),
        dict(img="close-up of the smooth coral-orange outer membrane of the mitochondrion glowing highlighted, tiny small molecules drifting through pores in the wall, the golden inner membrane faint behind it",
             act="tiny molecules drift slowly through the pores of the glowing outer membrane",
             line="The smooth outer membrane is a gate, letting small molecules pass.",
             cam=[("push", 0.0, (0.5, 0.45))], tr="zoom", grade="day"),
        dict(img="close-up of the narrow gap between the outer and inner membranes, the intermembrane space glowing bright, filled with tiny glowing proton dots like a charged battery, coral wall above and golden wall below",
             act="the tiny proton dots in the gap glow and jitter with stored energy",
             line="The gap between the walls stores protons, like a charged battery.",
             cam=[("push", 0.0, (0.5, 0.5))], tr="cut", grade="cold", sfx=[("sparkle", 0.2)]),
        dict(img="close-up of the golden-yellow inner membrane folded into shelves glowing highlighted, studded with tiny protein machines like beads, the teal matrix on one side",
             act="the protein machines on the inner membrane pulse with light one after another",
             line="The inner membrane holds the protein machines that harvest energy.",
             cam=[("drift", 0.0, (0.3, 0.5)), ("push", 0.5, (0.5, 0.5))], tr="whip", grade="warm"),
        dict(img="the golden inner membrane folded into many deep shelf-like cristae folds glowing, showing huge surface area, tiny energy sparks along the folds, teal matrix between the folds",
             act="the cristae folds glow brighter and tiny energy sparks travel along them",
             line="Its folds, called cristae, pack in far more power stations.",
             cam=[("pull", 0.0, (0.5, 0.5))], tr="cut", grade="warm", sfx=[("zap", 0.3)]),
        dict(img="deep inside the mitochondrion the glowing teal-green matrix fluid filled with floating enzyme shapes and a circular arrow cycle of molecules, the Krebs cycle, golden cristae walls around it",
             act="the molecules in the matrix flow around a glowing circular cycle",
             line="Inside, the matrix fluid runs the Krebs cycle to release energy.",
             cam=[("push", 0.0, (0.5, 0.55))], tr="zoom", grade="calm", sfx=[("sparkle", 0.2)]),
        dict(img="a small glowing circular ring of DNA floating in the teal matrix like a tiny bacterial chromosome, with small ribosome dots around it, golden cristae in the background, mysterious glow",
             act="the circular DNA ring rotates slowly and glows while ribosome dots drift nearby",
             line="It even carries its own DNA, a relic of ancient bacteria.",
             cam=[("push", 0.0, (0.5, 0.5))], tr="cut", grade="night", beat="reveal", sfx=[("sparkle", 0.2)]),
        dict(img="a glowing turbine-shaped ATP synthase protein embedded in the golden inner membrane spinning like a tiny water wheel, protons flowing through it, bright ATP coins popping out into the matrix",
             act="the ATP synthase turbine spins and glowing ATP coins pop out of it",
             line="ATP synthase spins like a turbine, minting fresh energy coins.",
             cam=[("push", 0.0, (0.5, 0.5)), ("punch", 0.62, (0.5, 0.5))], tr="whip", grade="warm", sfx=[("pop", 0.4)]),
        dict(img="many glowing golden ATP coins radiating bright light spreading out from the mitochondrion into the dark cell, energy sparks everywhere, the bean-shaped organelle glowing behind them",
             act="the glowing ATP coins spread outward and pulse with bright energy",
             line="ATP is the energy currency that every single cell spends.",
             cam=[("pull", 0.0, (0.5, 0.5))], tr="zoom", grade="day", sfx=[("sparkle", 0.2)]),
        dict(img="a glowing heart muscle cell packed with hundreds of tiny bean-shaped mitochondria all glowing and working, soft red muscle fibers around them, energy sparks, a sense of huge scale",
             chars="hundreds of tiny bean-shaped mitochondria, each with a coral outer membrane, golden folded inner membrane and teal matrix, all glowing inside a red heart muscle cell, clean science diagram cartoon",
             act="the hundreds of tiny mitochondria pulse with light together inside the muscle cell",
             line="Thousands of them power each muscle cell, every single second.",
             cam=[("drift", 0.0, (0.3, 0.5)), ("push", 0.5, (0.5, 0.5))], tr="cut", grade="warm", sfx=[("heart", 0.3)]),
        dict(img="the glowing bean-shaped mitochondrion centered radiating warm golden light and tiny energy sparks, a friendly inviting glow, dark navy background, clean science diagram cartoon",
             act="the mitochondrion glows warmly and tiny energy sparks float upward around it",
             line="Follow for more tiny machines working inside you right now.",
             cam=[("push", 0.0, (0.5, 0.5))], tr="dip", grade="warm", beat="win", sfx=[("sparkle", 0.2)]),
    ])
