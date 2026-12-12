"""Probe DWPose ONNX decode against one generated pose image; writes an overlay to eyeball."""
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageDraw

HERE = Path(__file__).parent
IMG = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "results" / "run1_pose" / "zimage_turbo_pose" / "p01_t_pose_s1234.png"

sess = ort.InferenceSession(str(HERE / "assets" / "dwpose" / "dw-ll_ucoco_384.onnx"),
                            providers=["CPUExecutionProvider"])
img = Image.open(IMG).convert("RGB")
W0, H0 = img.size
IN_W, IN_H = 288, 384
resized = img.resize((IN_W, IN_H), Image.BILINEAR)
# yzd-v ONNX has normalization baked in: feed raw 0-255 (probe_dwpose2 measured logit spread 65 vs ~1.3)
x = np.asarray(resized).astype(np.float32)
x = x.transpose(2, 0, 1)[None]
outs = sess.run(None, {"input": x})
simcc_x, simcc_y = outs
print("simcc_x", simcc_x.shape, "simcc_y", simcc_y.shape)
K = simcc_x.shape[1]
split_x = simcc_x.shape[2] / IN_W
split_y = simcc_y.shape[2] / IN_H
print(f"K={K} split_x={split_x} split_y={split_y}")
# softmax-weighted decode is stabler than hard argmax for simcc
def decode_bin(vals: np.ndarray) -> float:
    m = vals.max()
    e = np.exp(vals - m)
    return float((e * np.arange(len(vals))).sum() / e.sum())

pts = []
for k in range(K):
    bx = decode_bin(simcc_x[0, k]); by = decode_bin(simcc_y[0, k])
    pts.append((bx / split_x / IN_W * W0, by / split_y / IN_H * H0))
print("logit range x0:", float(simcc_x[0, 0].min()), float(simcc_x[0, 0].max()),
      "argmax bins:", int(simcc_x[0, 0].argmax()), int(simcc_y[0, 0].argmax()))
pts_argmax = [(float(simcc_x[0, k].argmax()) / split_x / IN_W * W0,
               float(simcc_y[0, k].argmax()) / split_y / IN_H * H0) for k in range(K)]
print("argmax first 6:", [[round(v, 1) for v in p] for p in pts_argmax[:6]])

draw_img = img.copy()
d = ImageDraw.Draw(draw_img)
bones = [(0,1),(1,2),(2,3),(3,4),(1,5),(5,6),(6,7),(1,8),(8,9),(9,10),(1,11),(11,12),(12,13),(8,11)]
for a, b in bones:
    d.line([pts[a], pts[b]], fill=(255, 255, 0), width=4)
for i, p in enumerate(pts[:18]):
    d.ellipse([p[0]-7, p[1]-7, p[0]+7, p[1]+7], fill=(255, 0, 0))
    d.text((p[0]+8, p[1]-6), str(i), fill=(255, 255, 0))
out = HERE / "results" / "dwpose_probe_overlay.png"
out.parent.mkdir(parents=True, exist_ok=True)
draw_img.save(out)
print("first 18 pts (image px):")
for i, p in enumerate(pts[:18]):
    print(i, [round(v, 1) for v in p])
print("saved", out)
