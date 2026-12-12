"""Inspect yolox_l.onnx output layout to fix decode."""
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

HERE = Path(__file__).parent
sess = ort.InferenceSession(str(HERE / "assets" / "dwpose" / "yolox_l.onnx"), providers=["CPUExecutionProvider"])
print("inputs:", [(i.name, i.shape, i.type) for i in sess.get_inputs()])
print("outputs:", [(o.name, o.shape, o.type) for o in sess.get_outputs()])
img = Image.open(sys.argv[1]).convert("RGB")
w0, h0 = img.size
size = 640
scale = min(size / w0, size / h0)
nw, nh = int(w0 * scale), int(h0 * scale)
canvas = Image.new("RGB", (size, size), (114, 114, 114))
canvas.paste(img.resize((nw, nh), Image.BILINEAR), (0, 0))
x = np.asarray(canvas).astype(np.float32) / 255.0
x = x.transpose(2, 0, 1)[None]
out = sess.run(None, {sess.get_inputs()[0].name: x})[0]
print("out shape:", out.shape)
o = out[0] if out.ndim == 3 else out
print("row0[:10]:", np.round(o[0, :10], 3))
obj = o[:, 4]
print("obj conf: max", float(obj.max()), "top5 idx", np.argsort(obj)[-5:])
top = np.argsort(obj)[-1]
print("top-obj row[:6]:", np.round(o[top, :6], 3))
print("col maxes xywh:", [float(o[:, i].max()) for i in range(4)])
print("person conf max:", float((obj * o[:, 5]).max()))
