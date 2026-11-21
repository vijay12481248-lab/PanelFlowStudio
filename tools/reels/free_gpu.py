"""Ask Ollama and ComfyUI to release idle GPU models, then report VRAM. No restart, no killing."""
import json
import subprocess
import urllib.request


def post(url, payload, timeout=30):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            print(f"{url}: {resp.status}")
    except Exception as exc:
        print(f"{url}: {exc}")


def vram():
    out = subprocess.run(
        ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader"],
        capture_output=True, text=True, timeout=15,
    ).stdout.strip()
    print(f"VRAM: {out}")


if __name__ == "__main__":
    vram()
    post("http://127.0.0.1:11434/api/generate", {"model": "qwen3.5:9b", "keep_alive": 0})
    post("http://127.0.0.1:8188/free", {"unload_models": True, "free_memory": True})
    vram()
