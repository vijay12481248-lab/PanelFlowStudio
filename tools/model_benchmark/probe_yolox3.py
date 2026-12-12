"""Decode YOLOX with imagenet-norm input using the standard anchor-free grid decode."""
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw

HERE = Path(__file__).parent
sess = ort.InferenceSession(str(HERE / "assets" / "dwpose" / "yolox_l.onnx"), providers=["CPUExecutionProvider"])
img = Image.open(sys.argv[1]).convert("RGB")
w0, h0 = img.size
size = 640
scale = min(size / w0, size / h0)
nw, nh = int(w0 * scale), int(h0 * scale)
canvas = Image.new("RGB", (size, size), (114, 114, 114))
canvas.paste(img.resize((nw, nh), Image.BILINEAR), (0, 0))
base = np.asarray(canvas).astype(np.float32)
mean = np.array([123.675, 116.28, 103.53], dtype=np.float32)
std = np.array([58.395, 57.12, 57.375], dtype=np.float32)
x = ((base - mean) / std).transpose(2, 0, 1)[None]
o = sess.run(None, {sess.get_inputs()[0].name: x})[0][0].copy()
print("xywh col ranges:", [(float(o[:, i].min()), float(o[:, i].max())) for i in range(4)])
strides = [8, 16, 32]
rows = []
start = 0
for stride in strides:
    feat = size // stride
    block = o[start:start + feat * feat]
    gx = np.tile(np.arange(feat), feat)
    gy = np.repeat(np.arange(feat), feat)
    b = block.copy()
    b[:, 0] = (b[:, 0] + gx) * stride
    b[:, 1] = (b[:, 1] + gy) * stride
    b[:, 2] = np.exp(np.clip(b[:, 2], -10, 10)) * stride
    b[:, 3] = np.exp(np.clip(b[:, 3], -10, 10)) * stride
    rows.append(b)
    start += feat * feat
dec = np.concatenate(rows)
score = dec[:, 4] * dec[:, 5]
top = np.argsort(score)[-5:][::-1]
for i in top:
    cx, cy, w, h = dec[i, :4]
    print(f"score={score[i]:.3f} box640=({(cx-w/2)/scale:.0f},{(cy-h/2)/scale:.0f},{(cx+w/2)/scale:.0f},{(cy+h/2)/scale:.0f}) imgpx")
# draw best
i = top[0]; cx, cy, w, h = dec[i, :4]
ov = img.copy(); d = ImageDraw.Draw(ov)
d.rectangle([(cx-w/2)/scale, (cy-h/2)/scale, (cx+w/2)/scale, (cy+h/2)/scale], outline=(255, 0, 0), width=5)
out = HERE / "results" / "yolox_probe_overlay.png"
ov.save(out)
print("saved", out)
