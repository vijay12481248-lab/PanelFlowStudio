# Google Flow Image Generation & Editing Workflows

## Image Generation Workflow (Keyframes & Ingredients)
1. Define target audience, channel style lock, and shot purpose (keyframe for video vs standalone visual vs thumbnail base).
2. Switch Google Flow composer to **Image** mode (Nano Banana / Imagen).
3. Set aspect ratio (`9:16` for Shorts keyframes, `16:9` for landscape/thumbnails).
4. Submit prompt using the 5-part grammar.
5. Inspect output for:
   - Composition & Shorts safe zones (top ≥150 px, bottom ≥380 px, right ≥120 px clear)
   - Subject clarity & silhouette readability
   - Style consistency with channel bible
   - Anatomical/hand correctness & stray gibberish text
   - Commercial suitability (no trademarked logos or unconsented likenesses)
6. Approve or edit/regenerate; save approved asset into project output folder with prompt + seed/source metadata.

## Image Editing Workflow (Nano Banana)
1. Open base generated or imported image in Flow's image edit workspace.
2. Choose surgical edit mode: natural-language prompt, box/lasso selection, or brush/doodle annotation.
3. Request **one localized change per iteration** (outfit swap, background change, lighting shift, object removal/addition) while explicitly locking identity/pose/framing.
4. Inspect diff before accepting; repeat only if needed (watch daily caps on Free tier).
5. Export approved frame as an **Ingredient** or **Start/End Frame** for video generation.
