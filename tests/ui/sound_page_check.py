"""Headless-Chromium check of the Video Studio's Sound page against an isolated test engine (not part of the pytest suite).

    set PANELFLOW_APP_DATA=<tmp> PANELFLOW_ALLOW_INSECURE_LOCAL_API=1
    python -m uvicorn engine.api.app:app --port 8767
    python tests/ui/sound_page_check.py [shots_dir]

Drives the real page with the mouse and keyboard; look at the pictures it saves. It removes the video files it puts in the shared output folder.
"""
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from playwright.sync_api import sync_playwright

sys.argv = [sys.argv[0], "-", *(sys.argv[1:] or [str(Path(tempfile.gettempdir()) / "sound_page_shots")])]
from audio_page_check import SHOTS, api, make_video  # noqa: E402

from engine.audio.library.store import decode  # noqa: E402

BASE, SR = "http://127.0.0.1:8767", 48000


def main():
    tmp = Path(tempfile.mkdtemp())
    t = np.arange(SR * 2) / SR
    for name, f in (("beep", 1200), ("hum", 200)):
        sf.write(str(tmp / f"{name}.wav"), (0.3 * np.sin(2 * np.pi * f * t)).astype(np.float32), SR)
    beep = api("POST", "/api/audio/library/sounds/import", {"path": str(tmp / "beep.wav"), "name": "Test beep", "kind": "effect"})
    imp = api("POST", "/api/chronoflow/library/import", {"paths": [str(make_video(tmp / "pic.mp4"))], "title": "sound page check"})
    job, made = imp["job_id"], []
    out = Path(__file__).parents[2] / "output" / "chronoflow"
    made += list(out.glob(f"{job}_*"))
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True, args=["--autoplay-policy=no-user-gesture-required"])
            p = b.new_page(viewport={"width": 1400, "height": 860})
            p.set_default_timeout(20000)
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto(f"{BASE}/chronoflow/ui", wait_until="domcontentloaded")
            p.wait_for_function("window.NLESound && window.NLE && NLE.root.stage && window.CFPanels")
            p.click("#railSound")
            p.evaluate("j => { onSelectProjectJob(j); }", job)
            p.wait_for_function("j => NLE.ui.jobId === j && NLE.tl.clips.length === 1", arg=job)
            p.wait_for_timeout(1000)   # the project goes to 0:00 once it has finished loading
            item = lambda i=0: p.evaluate("i => NLE.tl.audio[i]", i)
            def box(sel):
                p.wait_for_timeout(150)   # the page redraws just after an edit
                return p.locator(sel).first.bounding_box()
            assert p.locator(".sp-row").count() == 3 and p.evaluate("NLE.tl.rows === undefined"), "looking changes nothing"

            print("add from the library")
            p.evaluate("NLE.seek(2)"); p.click("text=+ Add sound")
            p.click(".sp-item:has-text('Test beep') >> text=+ Add")
            p.wait_for_selector(".sp-snd.sel")
            assert item()["sound"] == beep["id"] and abs(item()["start"] - 2) < 1e-6 and item()["row"] == "effect", item()

            print("volume and fades with the sliders, one undo step each")
            for key, val in (("gain", "-12"), ("fadeIn", "0.5"), ("fadeOut", "0.25")):
                p.evaluate("([k, v]) => { const i = document.querySelector(`#soundSide [data-k=${k}]`); for (const x of [v * .5, v]) { i.value = x; i.dispatchEvent(new Event('input', { bubbles: true })); } i.dispatchEvent(new Event('change', { bubbles: true })); }", [key, val])
            a = item(); assert (a["gain_db"], a["fadeIn"], a["fadeOut"]) == (-12, 0.5, 0.25), a
            p.keyboard.press("Control+z"); a = item(); assert (a["fadeOut"], a["fadeIn"]) == (0, 0.5), ("one step back", a)
            p.keyboard.press("Control+y"); assert item()["fadeOut"] == 0.25

            print("a new named row, drag the sound onto it one second later")
            p.click("text=+ Add row"); p.keyboard.type("My beeps"); p.keyboard.press("Enter")
            assert p.evaluate("NLE.tl.rows.at(-1).name") == "My beeps"
            p.click(".sp-row:last-child .sp-name"); p.keyboard.press("Control+a"); p.keyboard.type("Beeps")   # a redraw while a name is being typed must not eat it
            p.evaluate("NLESound.render()"); p.wait_for_timeout(50); p.keyboard.type(" two"); p.keyboard.press("Enter")
            assert p.evaluate("NLE.tl.rows.at(-1).name") == "Beeps two"; p.keyboard.press("Control+z"); assert p.evaluate("NLE.tl.rows.at(-1).name") == "My beeps"
            p.wait_for_function("document.querySelector('.sp-row:last-child .sp-name').value === 'My beeps'")
            s, row, pps = box(".sp-snd"), box(".sp-row:last-child .sp-lane"), p.evaluate("NLESound.state.pps")
            p.mouse.move(s["x"] + 40, s["y"] + 10); p.mouse.down(); p.mouse.move(s["x"] + 60, s["y"] + 12, steps=3)
            p.mouse.move(s["x"] + 40 + pps, row["y"] + 20, steps=6); p.mouse.up()
            a = item(); assert abs(a["start"] - 3) < 0.05 and a["row"] == p.evaluate("NLE.tl.rows.at(-1).id"), a

            print("trim the right edge, split, delete, undo")
            s = box(".sp-snd"); x = s["x"] + s["width"] - 2
            p.mouse.move(x, s["y"] + 10); p.mouse.down(); p.mouse.move(x - pps * .5, s["y"] + 10, steps=5); p.mouse.up()
            a = item(); assert abs(a["out"] - 1.5) < 0.05, a
            p.evaluate("NLE.seek(3.75)"); p.keyboard.press("s"); assert p.evaluate("NLE.tl.audio.length") == 2
            p.click(".sp-snd >> nth=1"); p.keyboard.press("Delete"); assert p.evaluate("NLE.tl.audio.length") == 1
            p.keyboard.press("Control+z"); assert p.evaluate("NLE.tl.audio.length") == 2

            print("bring in a file, overlap stacks, row volume and mute")
            p.evaluate("NLE.seek(3.2)")
            p.set_input_files("#soundPanel input[type=file]", str(tmp / "hum.wav"))
            p.wait_for_function("NLE.tl.audio.length === 3")
            tops = p.evaluate("[...document.querySelectorAll('.sp-row:last-child .sp-snd')].map(d => d.offsetTop)")
            assert len(tops) == 3 and len(set(tops)) == 2, ("overlapping sounds sit under each other", tops)
            p.wait_for_function("[...document.querySelectorAll('.sp-snd canvas')].every(c => { const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; return d.some(v => v); })")
            p.screenshot(path=str(SHOTS / "sound_page_1400.png"))
            p.click(".sp-row:last-child .sp-mini:has-text('M')"); assert p.evaluate("NLEModel.toEdl(NLE.tl).audio.length") == 0
            p.click(".sp-row:last-child .sp-mini:has-text('M')"); assert p.evaluate("NLEModel.toEdl(NLE.tl).audio.length") == 3

            print("space plays, the sound is heard, space stops")
            p.evaluate("NLE.tl.clips[0].volume = 0; NLE.seek(3)"); p.mouse.click(20, 5)
            p.keyboard.press("Space"); p.wait_for_function("NLE.ui.playing"); p.wait_for_timeout(900); assert "Pause" in p.inner_text(".sp-play")
            level = p.evaluate("Math.max(...[...document.querySelectorAll('.nle-meter i')].map(x => parseFloat(x.style.height) || 0))")
            p.keyboard.press("Space"); assert not p.evaluate("NLE.ui.playing") and level > 15, level
            assert "Play" in p.inner_text(".sp-play")

            print("export: placed and levelled as set")
            p.evaluate("(() => { NLE.tl.audio = NLE.tl.audio.slice(0, 1); Object.assign(NLE.tl.audio[0], { start: 5, in: 0, out: 1, gain_db: -12, fadeIn: 0, fadeOut: 0 }); })()")
            res = p.evaluate("NLE.bakeCut()"); f = Path(res["local_path"]); made.append(f)
            y = decode(f)[:, 0]
            rms = lambda a, b: 20 * np.log10(np.sqrt((y[int(a * SR):int(b * SR)] ** 2).mean()) + 1e-9)
            assert abs(rms(5.2, 5.8) - (20 * np.log10(0.3 / 2 ** .5) - 12)) < 0.6 and rms(3, 4.8) < -60 and rms(6.2, 7) < -60, (rms(5.2, 5.8), rms(3, 4.8), rms(6.2, 7))

            print("an agent's edit shows up with a note, one Ctrl+Z undoes it, and it does not come back")
            p.wait_for_timeout(600); was = p.evaluate("JSON.stringify([NLE.tl.audio, NLE.tl.rows])")
            r = api("POST", f"/api/chronoflow/timeline/{job}/op", {"op": "sound_edit", "args": {"changes": [{"op": "sound_set", "which": {"row": "My beeps"}, "change_db": -3, "fade_out": 0.2},
                                                                                                          {"op": "row_set", "row": "Music", "mute": True}]}})
            p.wait_for_function("NLE.tl.audio[0].gain_db === -15 && NLE.tl.rows[1].mute"); p.wait_for_timeout(200)
            assert r["reapplied"] == 0 and "Agent:" in p.inner_text(".sp-status") and "-3 dB" in p.inner_text(".sp-status"), (r, p.inner_text(".sp-status"))
            p.keyboard.press("Control+z"); assert p.evaluate("JSON.stringify([NLE.tl.audio, NLE.tl.rows])") == was
            p.wait_for_timeout(2500); assert p.evaluate("JSON.stringify([NLE.tl.audio, NLE.tl.rows])") == was

            print("the same rows after a reload, and the other pages still open")
            p.wait_for_timeout(700); p.reload(wait_until="domcontentloaded")
            p.wait_for_function("window.NLESound && window.NLE && NLE.root.stage && window.CFPanels")
            p.evaluate("j => { onSelectProjectJob(j); }", job); p.wait_for_function("j => NLE.ui.jobId === j && NLE.tl.clips.length === 1", arg=job)
            assert p.evaluate("NLE.tl.rows.at(-1).name") == "My beeps"
            for page in ("edit", "audio", "color", "deliver", "sound"):
                p.evaluate("x => switchResolvePage(x)", page); p.wait_for_timeout(150)
                assert p.locator("#soundPanel").is_visible() == (page == "sound"), page
            for w, hh in ((1000, 700), (1900, 1000)):
                p.set_viewport_size({"width": w, "height": hh}); p.wait_for_timeout(250); p.screenshot(path=str(SHOTS / f"sound_page_{w}.png"))
                assert p.evaluate("document.querySelector('#soundSide').getBoundingClientRect().right <= innerWidth + 1"), w
            assert not errors, errors
            b.close()
        print("ALL OK, pictures in", SHOTS)
    finally:
        for f in made:
            Path(f).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
