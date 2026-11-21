"""Run the nine GTA 6 launch-week reels (r29-r37, three channel styles) without touching shared spec files.

  .venv\\Scripts\\python.exe -u tools/reels/run_gta6_launch.py batch        # voices, tts, music, art, clips, cine assemble, covers, publish copy
  .venv\\Scripts\\python.exe -u tools/reels/run_gta6_launch.py voices|tts|music|art|clips|cine|thumbart|thumbcompose|publish|stage|status [slug-prefix ...]

Writes to output/reels_gta6_launch/ (never mixes with older reels). Resumable: every stage skips files that exist.
Shared machine: before each GPU stage it waits until no other job holds the GPU, ComfyUI's queue is empty and Windows has enough
free commit memory (the Qwen3-TTS load failed with 'paging file too small' while other sessions were running). It never kills or
restarts anything. REEL_GATE=0 turns the wait off.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
os.environ.setdefault("REEL_OUT_DIR", "reels_gta6_launch")
os.environ.setdefault("REEL_IMG_WORKFLOW", "zimage_turbo")      # Z-Image draws no stray text (owner 2026-11-17)
os.environ.setdefault("PANELFLOW_COMFYUI_WORKFLOW_DIR", r"E:\VIJAY SEKAR\ComfyUI\workflow")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import specs  # noqa: E402
import thumbs  # noqa: E402
import publish  # noqa: E402
import make_reel  # noqa: E402
import make_voices  # noqa: E402
import importlib  # noqa: E402

_SPEC = importlib.import_module(os.environ.get("REEL_SPEC", "spec_gta6_launch"))   # REEL_SPEC=spec_trend10 runs another batch with the same stages
CHANNELS, COPY, REELS = _SPEC.CHANNELS, _SPEC.COPY, _SPEC.REELS
FINAL, ONE_LINE, THUMBS = getattr(_SPEC, "FINAL", {}), getattr(_SPEC, "ONE_LINE", set()), getattr(_SPEC, "THUMBS", {})

for _r in REELS:
    specs.REELS.append(_r)
    if _r.get("noref"):
        specs.NO_REF[_r["slug"]] = set(_r["noref"])
for _slug, _entry in THUMBS.items():
    thumbs.THUMBS[_slug] = _entry
    thumbs.FINAL[_slug] = FINAL[_slug]
thumbs.ONE_LINE.update(ONE_LINE)
publish.COPY.update(COPY)

SLUGS = [r["slug"] for r in REELS]
OUT = make_reel.OUT
READY = OUT / "_READY_TO_UPLOAD"
MIN_FREE_COMMIT_GB = 14.0     # Qwen3-TTS needs ~6 GB, ACE-Step / ComfyUI more; keep headroom
MAX_GPU_USED_MIB = 5000       # above this another job is holding the GPU


# ------------------------------------------------------------------ voices: pass the transcript of derived references to Qwen3-TTS
_orig_tts_tasks = make_reel._tts_tasks


def _tts_tasks(reel, out):
    tasks = _orig_tts_tasks(reel, out)
    for t in tasks:
        name = Path(t["ref_audio"]).stem
        if name in make_voices.REF_TEXT:
            t["ref_text"] = make_voices.REF_TEXT[name]      # the runner only knows six file names; this keeps clone fidelity for the rest
    return tasks


make_reel._tts_tasks = _tts_tasks


# ------------------------------------------------------------------ clip prompt: make_reel.turbo_prompt says "fixed on a tripod", and H3 then draws a camera on a tripod
# (4 of the first 20 clips). Same prompt without the word, for this batch only; the shared file is left as it is.
def _turbo_prompt(r, s):
    # "Silent pantomime": H3 draws speech bubbles with invented (often Chinese) writing in talking-looking scenes (measured on r32-r36, 13 of 50 clips).
    return (f"{r['chars']}. {s['act']}. Static Shot with completely fixed framing. A silent pantomime: nobody speaks, mouths only smile or frown, "
            "and the picture stays the same clean illustration with nothing added to it. Only the action of this moment moves; "
            "overall_soundscape: no speech and no singing, only soft room ambience. non_diegetic_music: none. "     # H3 skill: silent shots need this stated
            + r.get("clip_style", "everything else stays exactly as drawn in the same flat hand-drawn doodle cartoon style, no new objects appear."))


make_reel.turbo_prompt = _turbo_prompt


# make_reel's picture seed ignores REEL_SEED_BUMP (that variable only re-rolls clips): REEL_PIC_SEED re-rolls pictures, so a redraw is a different picture.
_orig_pictures_one = make_reel._pictures_one


def _pictures_one(engine, r, out, img_wf, seed_bump=0, redraw=False):
    return _orig_pictures_one(engine, r, out, img_wf, seed_bump + int(os.environ.get("REEL_PIC_SEED", "0")), redraw)


make_reel._pictures_one = _pictures_one


# ------------------------------------------------------------------ shared-machine gate
class _MemStatus(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]


def free_commit_gb() -> float:
    m = _MemStatus()
    m.dwLength = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullAvailPageFile / 2 ** 30


def gpu_used_mib() -> int:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=15).stdout
        return int(out.strip().splitlines()[0])
    except Exception:
        return 0


def comfy_busy() -> bool:
    try:
        q = json.load(urllib.request.urlopen("http://127.0.0.1:8188/queue", timeout=5))
        return bool(q.get("queue_running") or q.get("queue_pending"))
    except Exception:
        return False


def wait_free(stage: str, gpu_stage: bool = True, hours: float = 4.0) -> None:
    if os.environ.get("REEL_GATE") == "0":
        return
    deadline, said = time.time() + hours * 3600, 0.0
    while True:
        commit, used, busy = free_commit_gb(), gpu_used_mib(), comfy_busy()
        # ComfyUI + Ollama keep models resident between jobs (up to ~13 GB): that alone is not "busy". Busy = a queued/running ComfyUI job,
        # too little commit memory, or (for TTS/music, which need their own VRAM) the GPU being nearly full.
        ok = commit >= MIN_FREE_COMMIT_GB and not busy and (not gpu_stage or stage not in ("tts", "music") or used < MAX_GPU_USED_MIB)
        if ok:
            print(f"[gate] {stage}: free commit {commit:.1f} GB, gpu {used} MiB, comfy busy={busy}: go", flush=True)
            return
        if time.time() - said > 300:
            print(f"[gate] {stage}: waiting (free commit {commit:.1f} GB, gpu {used} MiB, comfy busy={busy})", flush=True)
            said = time.time()
        if time.time() > deadline:
            sys.exit(f"[gate] {stage}: machine still busy after {hours} h")
        time.sleep(30)


def free_idle_models() -> None:
    """Ask Ollama to drop its resident model and ComfyUI to free idle ones (no restart). Only when nothing is queued."""
    try:
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/api/generate", data=b'{"model":"qwen3.5:9b","keep_alive":0}'), timeout=20).read()
    except Exception:
        pass
    if not comfy_busy():
        try:
            urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8188/free", data=b'{"unload_models":true,"free_memory":true}',
                                                          headers={"Content-Type": "application/json"}), timeout=20).read()
        except Exception:
            pass
    time.sleep(3)


# ------------------------------------------------------------------ stages
def _pick(prefixes):
    return [r for r in REELS if not prefixes or any(r["slug"].startswith(p) for p in prefixes)]


def s_voices(_):
    make_voices.main()


def s_cine(prefixes):
    import cine
    for r in _pick(prefixes):
        if make_reel.have(make_reel.rdir(r, f"{r['slug']}.mp4")):
            print(f"cine: {r['slug']} already assembled", flush=True)
            continue
        print(f"cine: {r['slug']} ...", flush=True)
        cine.build(r, 1.0, False)


def _publish(_=None):
    parts = ["# Titles, descriptions and tags - ten GTA 6 launch-week Shorts (three channels)\n"]
    n = 0
    for key, ch in CHANNELS.items():
        parts.append(f"\n## Channel {key}: {ch['name']} ({ch['look']})\n")
        for slug in ch["reels"]:
            n += 1
            reel = next(r for r in REELS if r["slug"] == slug)
            _, md = publish.build(reel, COPY[slug])
            dest = make_reel.rdir(reel, "PUBLISH.md")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(md, encoding="utf-8")
            parts.append(md.replace("# ", f"# {n}. ", 1))
    READY.mkdir(parents=True, exist_ok=True)
    (READY / "PUBLISH_ALL.md").write_text("\n---\n\n".join(parts), encoding="utf-8")
    print("publish copy written", flush=True)


def _stage(_=None):
    """Copy finished videos and chosen covers into <out>/_READY_TO_UPLOAD/<channel>/ (a copy, never a move)."""
    for key, ch in CHANNELS.items():
        d = READY / f"{key}_{ch['name'].replace(' ', '_')}"
        d.mkdir(parents=True, exist_ok=True)
        for slug in ch["reels"]:
            reel = next(r for r in REELS if r["slug"] == slug)
            src = make_reel.rdir(reel, f"{slug}.mp4")
            if make_reel.have(src):
                shutil.copy2(src, d / f"{slug}.mp4")
            cover = make_reel.rdir(reel, "thumb", f"thumb_{FINAL[slug][0]}.jpg")
            if make_reel.have(cover):
                shutil.copy2(cover, d / f"{slug}_cover.jpg")
            print(f"staged {slug}: video {'yes' if make_reel.have(src) else 'NO'} cover {'yes' if make_reel.have(cover) else 'NO'}", flush=True)


GPU_STAGES = {"tts", "music", "art", "clips", "thumbart"}


def run_stage(name, prefixes):
    if name in GPU_STAGES:
        if name in ("tts", "music") and not comfy_busy():
            free_idle_models()      # resident-but-idle models would otherwise make the gate wait on themselves
        wait_free(name)
    if name == "voices":
        s_voices(prefixes)
    elif name == "cine":
        s_cine(prefixes)
    elif name == "thumbart":
        thumbs.stage_art([r["slug"] for r in _pick(prefixes)])
    elif name == "thumbcompose":
        thumbs.stage_compose([r["slug"] for r in _pick(prefixes)])
    elif name == "publish":
        _publish()
    elif name == "stage":
        _stage()
    elif name == "clips" and os.environ.get("REEL_SILENT_CLIPS") == "1":
        import silent_clips   # every scene through the silent-anchor path (H3 draws speech bubbles with invented text otherwise)
        for r in _pick(prefixes):
            silent_clips.render(OUT, r, list(range(1, len(r["scenes"]) + 1)), 7000 + 10 * make_reel.ridx(r))
    else:
        make_reel.STAGES[name](_pick(prefixes))


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, prefixes = sys.argv[1], sys.argv[2:]
    if cmd == "batch":
        for name in ("voices", "tts", "music", "art", "clips", "cine", "thumbart", "thumbcompose", "publish", "stage"):
            print(f"\n===== STAGE {name} =====", flush=True)
            run_stage(name, prefixes)
        make_reel.stage_status(REELS)
    else:
        run_stage(cmd, prefixes)


if __name__ == "__main__":
    main()
