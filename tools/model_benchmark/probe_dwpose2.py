"""Try DWPose input preprocessing variants; correct one gives peaked simcc logits."""
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

HERE = Path(__file__).parent
IMG = sys.argv[1]
sess = ort.InferenceSession(str(HERE / "assets" / "dwpose" / "dw-ll_ucoco_384.onnx"),
                            providers=["CPUExecutionProvider"])
img = Image.open(IMG).convert("RGB")
W0, H0 = img.size
IN_W, IN_H = 288, 384
arr = np.asarray(img.resize((IN_W, IN_H), Image.BILINEAR))

def run(name, x):
    outs = sess.run(None, {"input": x})
    sx, sy = outs
    spread = float(sx.max() - sx.min())
    nose = (int(sx[0, 0].argmax()) / 2 / IN_W * W0, int(sy[0, 0].argmax()) / 2 / IN_H * H0)
    print(f"{name:28s} logit_spread={spread:8.2f} nose_argmax_px={[round(v) for v in nose]}")
    return spread

x255 = arr.astype(np.float32)
mean = np.array([123.675, 116.28, 103.53], dtype=np.float32)
std = np.array([58.395, 57.12, 57.375], dtype=np.float32)
run("imagenet-norm (0-255 scale)", ((x255 - mean) / std).transpose(2, 0, 1)[None])
run("/255 only", (x255 / 255.0).transpose(2, 0, 1)[None])
run("raw 0-255", x255.transpose(2, 0, 1)[None])
run("BGR /255", (x255[:, :, ::-1] / 255.0).transpose(2, 0, 1)[None])
run("BGR imagenet", (((x255[:, :, ::-1] - mean[::-1].copy()) / std[::-1].copy())).transpose(2, 0, 1)[None])
run("-1..1", ((x255 / 255.0) * 2 - 1).transpose(2, 0, 1)[None])
# also try NHWC-ish transposed input spatial (384 wide)
arr2 = np.asarray(img.resize((IN_H, IN_W), Image.BILINEAR)).astype(np.float32) / 255.0
run("/255 resized 384x288(w,h flip)", arr2.transpose(2, 0, 1)[None])
