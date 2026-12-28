import os, pathlib, sys
os.environ.setdefault("PANELFLOW_COMFYUI_WORKFLOW_DIR", r"E:\VIJAY SEKAR\ComfyUI\workflow")
sys.path.insert(0, ".")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from PIL import Image, ImageDraw, ImageFont, ImageEnhance
from engine.comfyui.art import ArtEngine

OUT = pathlib.Path("manhua_reviews/gatekeeper_ch1-20")
PROMPT = ("Polished YouTube thumbnail manhua webtoon illustration, dramatic split-screen before and after "
          "divided by a jagged lightning crack: left side a frightened young blue-haired man in a white "
          "hoodie waking in a dim hospital room looking powerless, right side a crowned skeletal king in a "
          "fur-trimmed robe holding a glowing golden sword on a throne surrounded by swirling purple magic "
          "energy, vibrant saturated colors, glossy cel shading, high contrast, cinematic rim lighting, "
          "no text, no letters, no watermark, no speech bubbles")

eng = ArtEngine()
print("preflight edit:", eng.registry.preflight("zimage_edit")["ready"])
print("preflight txt2img:", eng.registry.preflight("zimage_turbo")["ready"])

# A) image-to-image: feed our composite thumbnail + prompt
ref = OUT / "thumb_merged.png"
res_a = eng.edit(PROMPT, reference_images=[ref], width=1280, height=720, seed=42, prefix="gatekeeper_thumb_edit")
(OUT / "thumb_zimage_edit_raw.png").write_bytes(res_a.png)
print("EDIT done", res_a.width, res_a.height, "seed", res_a.seed)

# B) text-to-image base art (no text in image; overlay after)
res_b = eng.generate(PROMPT, "text, letters, words, watermark, logo, speech bubble, caption, blurry, low quality",
                     width=1280, height=720, seed=42, prefix="gatekeeper_thumb_txt", timeout=900)
(OUT / "thumb_zimage_base.png").write_bytes(res_b.png)
print("TXT2IMG done", res_b.width, res_b.height, "seed", res_b.seed)


def overlay(base_path, out_path):
    im = Image.open(base_path).convert("RGB")
    im = ImageEnhance.Color(im).enhance(1.15)
    im = ImageEnhance.Contrast(im).enhance(1.06)
    d = ImageDraw.Draw(im)
    W, H = im.size
    cx = W // 2
    pts = [(cx + ((-1) ** i) * (26 if i % 2 else 10), H * i / 12) for i in range(13)]
    d.line(pts, fill=(255, 220, 60), width=14)
    d.line(pts, fill=(255, 255, 255), width=6)
    try:
        f_label = ImageFont.truetype(r"C:\Windows\Fonts\arialbi.ttf", 64)
        f_num = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 110)
    except Exception:
        f_label = ImageFont.load_default(); f_num = f_label
    d.text((28, H - 92), "POWERLESS", font=f_label, fill=(255, 212, 0), stroke_width=7, stroke_fill=(0, 0, 0))
    tw = d.textlength("POWERFUL", font=f_label)
    d.text((W - 28 - tw, H - 92), "POWERFUL", font=f_label, fill=(255, 212, 0), stroke_width=7, stroke_fill=(0, 0, 0))
    tw = d.textlength("20", font=f_num)
    d.text((W - tw - 36, 18), "20", font=f_num, fill=(232, 24, 24), stroke_width=8, stroke_fill=(0, 0, 0))
    im.save(out_path)
    print("saved", out_path)


overlay(OUT / "thumb_zimage_edit_raw.png", OUT / "thumb_zimage_edit.png")
overlay(OUT / "thumb_zimage_base.png", OUT / "thumb_zimage_txt2img.png")
print("ALL DONE")
