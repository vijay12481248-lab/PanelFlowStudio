"""YOLOX input-scale variants: correct one gives peaked objectness."""
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

HERE = Path(__file__).parent
sess = ort.InferenceSession(str(HERE / "assets" / "dwpose" / "yolox_l.onnx"), providers=["CPUExecutionProvider"])
img = Image.open(sys.argv[1]).convert("RGB")
w0, h0 = img.size
size = 640
scale = min(size / w0, size / h0)
canvas = Image.new("RGB", (size, size), (114, 114, 114))
canvas.paste(img.resize((int(w0 * scale), int(h0 * scale)), Image.BILINEAR), (0, 0))
base = np.asarray(canvas).astype(np.float32)

def run(name, x):
    o = sess.run(None, {sess.get_inputs()[0].name: x})[0][0]
    obj = o[:, 4]
    # try both raw obj and sigmoid(obj)
    sig = 1 / (1 + np.exp(-obj))
    print(f"{name:22s} obj_max={obj.max():.4f} sigmoid_obj_max={sig.max():.4f} "
          f"person_sig={float((sig * (1/(1+np.exp(-o[:,5])))).max()):.4f}")

run("/255", (base / 255.0).transpose(2, 0, 1)[None])
run("raw 0-255", base.transpose(2, 0, 1)[None])
mean = np.array([123.675, 116.28, 103.53], dtype=np.float32)
std = np.array([58.395, 57.12, 57.375], dtype=np.float32)
run("imagenet-norm", (((base - mean) / std)).transpose(2, 0, 1)[None])
run("BGR /255", (base[:, :, ::-1] / 255.0).transpose(2, 0, 1)[None])
