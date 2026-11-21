"""Launch flags for ComfyUI: ensure safe memory allocation and dynamic VRAM staging for HiDream/Z-Image."""
from pathlib import Path

from engine.system.setup import comfyui_launch_command


def test_launch_command_includes_safety_flags_and_dynamic_vram():
    # Dynamic VRAM is required for HiDream-I1 Fast (33 GB weights on 16 GB RTX 5060 Ti).
    # --disable-cuda-malloc and --disable-mmap prevent c10.dll/VCRUNTIME memory corruptions.
    cmd = comfyui_launch_command(Path("C:/py/python.exe"), Path("E:/ComfyUI/main.py"), "127.0.0.1", 8188)
    assert cmd == [
        str(Path("C:/py/python.exe")), str(Path("E:/ComfyUI/main.py")),
        "--listen", "127.0.0.1", "--port", "8188",
        "--disable-auto-launch", "--enable-cors-header", "*",
        "--disable-cuda-malloc", "--disable-mmap",
    ]


def test_the_disable_dynamic_vram_flag_can_be_explicitly_requested():
    cmd = comfyui_launch_command(Path("py.exe"), Path("main.py"), "127.0.0.1", 8188, disable_dynamic_vram=True)
    assert "--disable-dynamic-vram" in cmd
    assert "--disable-cuda-malloc" in cmd
    assert "--disable-mmap" in cmd


def test_ensure_running_launches_safely(monkeypatch, tmp_path):
    import subprocess

    from engine.system import setup

    launches = []

    class Proc:
        def __init__(self, cmd):
            self.pid, self.cmd = 1000 + len(launches), cmd

        def poll(self):
            return None

    def fake_popen(cmd, **kw):
        launches.append(cmd)
        return Proc(cmd)

    mgr = setup.ComfyUIManager()
    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    monkeypatch.setattr(mgr, "locate", lambda: {"installed": True, "root": "C:/c", "python": "py.exe", "main_py": "main.py"})
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    def up_after_first(host="127.0.0.1", port=8188):
        return len(launches) >= 1

    monkeypatch.setattr(mgr, "is_running", up_after_first)
    res = mgr.ensure_running(timeout_s=3.0)
    assert len(launches) == 1
    assert "--disable-cuda-malloc" in launches[0]
    assert "--disable-mmap" in launches[0]
    assert "--disable-dynamic-vram" not in launches[0]
    assert res["running"] is True
