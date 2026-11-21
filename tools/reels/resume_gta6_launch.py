"""Resume the GTA 6 launch batch with automatic ComfyUI recovery.

ComfyUI has died mid-clip with a hard process exit (no Python traceback). Every stage in
run_gta6_launch.py skips files that already exist, so restarting the server and rerunning
the batch is safe and loses at most the clip in flight.

  .venv\\Scripts\\python.exe -u tools/reels/resume_gta6_launch.py [max_attempts]
"""
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PY = ROOT / ".venv" / "Scripts" / "python.exe"
LOG = ROOT / "output" / "reels_gta6_launch" / "_resume.log"


def run(script: Path, args=()) -> int:
    cmd = [str(PY), "-u", str(script), *args]
    with LOG.open("a", encoding="utf-8", buffering=1) as fh:
        fh.write(f"\n$ {' '.join(cmd)}\n")
        fh.flush()
        return subprocess.call(cmd, cwd=str(ROOT), stdout=fh, stderr=subprocess.STDOUT)


def main() -> None:
    attempts = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    for n in range(1, attempts + 1):
        print(f"attempt {n}/{attempts}: checking ComfyUI", flush=True)
        rc = run(HERE / "restart_comfyui.py")
        if rc != 0:
            print(f"ComfyUI recovery failed ({rc}); retrying", flush=True)
            time.sleep(10)
            continue
        print(f"attempt {n}/{attempts}: running batch", flush=True)
        rc = run(HERE / "run_gta6_launch.py", ("batch",))
        print(f"attempt {n}/{attempts}: batch exit {rc}", flush=True)
        if rc == 0:
            print("batch completed successfully", flush=True)
            return
        time.sleep(10)
    sys.exit(f"batch still failing after {attempts} attempts; see {LOG}")


if __name__ == "__main__":
    main()
