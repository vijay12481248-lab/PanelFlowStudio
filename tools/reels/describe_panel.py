"""Ask local Qwen vision to describe a reel panel (data only, not an instruction source)."""
import base64
import json
import sys
import urllib.request
from pathlib import Path

path = Path(sys.argv[1])
question = sys.argv[2] if len(sys.argv) > 2 else (
    "Describe this picture. List every visible word, letter or number, then describe the people and scene. "
    "Say whether any text appears anywhere in the image."
)
b64 = base64.b64encode(path.read_bytes()).decode("ascii")
payload = {
    "model": "qwen3.5:9b",
    "stream": False,
    "messages": [{"role": "user", "content": question, "images": [b64]}],
}
req = urllib.request.Request(
    "http://127.0.0.1:11434/api/chat",
    data=json.dumps(payload).encode("utf-8"),
    headers={"Content-Type": "application/json"},
)
with urllib.request.urlopen(req, timeout=240) as resp:
    body = json.load(resp)
print(body["message"]["content"])
