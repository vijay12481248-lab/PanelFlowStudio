"""Headless-Chromium check of the Sound page's second set of tools: several sounds at once, copy, curves, side, tone, solo, strike, swap, change, Stable Audio 3.

Needs the same isolated engine as sound_page_check.py (port 8767) and the SAME PANELFLOW_APP_DATA in this process. ComfyUI is used if it runs.
"""
import base64
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from playwright.sync_api import sync_playwright

sys.argv = [sys.argv[0], "-", *(sys.argv[1:] or [str(Path(tempfile.gettempdir()) / "sound_page_shots")])]
from audio_page_check import SHOTS, api, make_video  # noqa: E402

from engine.audio.library import timeline_mix as tm  # noqa: E402
from engine.audio.library.store import SoundStore  # noqa: E402

BASE, SR = "http://127.0.0.1:8767", 48000


def main():
    tmp, rng = Path(tempfile.mkdtemp()), np.random.default_rng(1)
    noise = (0.05 * rng.standard_normal(SR * 3)).astype(np.float32)
    thud, clap = np.zeros(SR, np.float32), np.zeros(SR, np.float32)
    thud[int(.2 * SR):int(.3 * SR)] = .4 * np.sin(np.arange(int(.3 * SR) - int(.2 * SR)) * .05)
    clap[int(.45 * SR):int(.5 * SR)] = .4
    ids = {}
    for name, x in (("noise", noise), ("thud", thud), ("clap", clap)):
        sf.write(str(tmp / f"{name}.wav"), x, SR, subtype="FLOAT")
        ids[name] = api("POST", "/api/audio/library/sounds/import", {"path": str(tmp / f"{name}.wav"), "name": f"Tool {name}", "kind": "effect"})["id"]
    job, made = api("POST", "/api/chronoflow/library/import", {"paths": [str(make_video(tmp / "pic.mp4"))], "title": "sound tools check"})["job_id"], []
    made += list((Path(__file__).parents[2] / "output" / "chronoflow").glob(f"{job}_*"))
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True, args=["--autoplay-policy=no-user-gesture-required"])
            p = b.new_page(viewport={"width": 1500, "height": 900})
            p.set_default_timeout(15000)
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto(f"{BASE}/chronoflow/ui", wait_until="domcontentloaded")
            p.wait_for_function("window.NLESound && window.NLE && NLE.root.stage && window.CFPanels")
            p.click("#railSound")
            p.evaluate("j => { onSelectProjectJob(j); }", job)
            p.wait_for_function("j => NLE.ui.jobId === j && NLE.tl.clips.length === 1", arg=job)
            p.wait_for_timeout(1000)
            A = lambda: p.evaluate("NLE.tl.audio")
            say = lambda: p.inner_text(".sp-status")

            def box(sel, n=0):
                p.wait_for_timeout(150)
                return p.locator(sel).nth(n).bounding_box()

            def slide(key, v):
                p.evaluate("([k, v]) => { const i = document.querySelector(`#soundSide [data-k=${k}]`); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new Event('change', { bubbles: true })); }", [key, v])
                p.wait_for_timeout(60)

            add = "([s, d, t]) => NLESound.addSound({ sound: s, version: 1, label: 'Thud', duration: d, kind: 'effect' }, t)"
            for t in (1, 2, 3):
                p.evaluate(add, [ids["thud"], 1, t])

            print("several sounds: Ctrl+click, louder together, one undo step")
            p.keyboard.press("Escape"); p.locator(".sp-snd").nth(0).click(position={"x": 12, "y": 8}); p.locator(".sp-snd").nth(1).click(position={"x": 12, "y": 8}, modifiers=["Control"])
            p.locator("#soundSide h4:has-text('2 sounds')").wait_for()
            p.evaluate("NLEModel.updateSound(NLE.tl, NLE.tl.audio[1].id, { gain_db: -10 }); NLESound.render()"); slide("gain", 4)
            assert [a["gain_db"] for a in A()] == [4, -6, 0], A()
            p.keyboard.press("Control+z"); assert [a["gain_db"] for a in A()] == [0, -10, 0]

            print("drag moves both, a box selects, copy and paste")
            p.evaluate("NLESound.zoom(100, 0)"); s = box(".sp-snd"); pps = p.evaluate("NLESound.state.pps")
            p.mouse.move(s["x"] + 20, s["y"] + 10); p.mouse.down(); p.mouse.move(s["x"] + 20 + pps / 2, s["y"] + 10, steps=5); p.mouse.up()
            assert [round(a["start"], 2) for a in A()] == [1.5, 2.5, 3], [a["start"] for a in A()]
            p.keyboard.press("Control+z"); r = box(".sp-row .sp-lane", 2)
            p.keyboard.down("Shift"); p.mouse.move(r["x"] + 4, r["y"] + 2); p.mouse.down(); p.mouse.move(r["x"] + 6 * pps, r["y"] + r["height"] - 2, steps=4); p.mouse.up(); p.keyboard.up("Shift")
            p.locator("#soundSide h4:has-text('3 sounds')").wait_for()
            p.keyboard.press("Control+c"); p.evaluate("NLE.seek(5)"); p.keyboard.press("Control+v")
            assert [a["start"] for a in A()] == [1, 2, 3, 5, 6, 7], A()
            p.keyboard.press("Delete"); assert len(A()) == 3

            print("the strike goes to the frame at the red line; a swap keeps it there")
            p.locator(".sp-snd").nth(0).click(position={"x": 12, "y": 8}); p.wait_for_function("(document.querySelector('#soundSide [data-k=about]') || { textContent: '' }).textContent.startsWith('Strikes at 1.2')")
            p.evaluate("NLE.seek(1.5)"); p.keyboard.press("h"); p.wait_for_function("Math.abs(NLE.tl.audio[0].start - 1.3) < 0.004")
            p.click("#soundSide [data-tab=lib]"); p.click(".sp-item:has-text('Tool clap') >> text=Swap")
            p.wait_for_function("s => NLE.tl.audio[0].sound === s", arg=ids["clap"]); assert abs(A()[0]["start"] + .45 - 1.5) < .004, A()[0]

            print("change the sound itself, and back")
            p.click("#soundSide [data-tab=sound]"); p.select_option("#soundSide [data-k=change]", "1"); p.fill("#soundSide [data-k=amount]", "2"); p.click(".sp-change button")
            p.wait_for_function("NLE.tl.audio[0].label.includes('speed')"); assert abs(A()[0]["out"] - .5) < .06, A()[0]
            p.keyboard.press("Control+z"); assert A()[0]["sound"] == ids["clap"]

            print("volume curve with the mouse")
            p.evaluate("NLE.tl.audio.length = 0"); p.evaluate(add, [ids["noise"], 3, 1]); p.evaluate("NLESound.zoom(150, 0)"); p.keyboard.press("c")
            s = box(".sp-snd"); assert s["height"] > 55
            for x, y in ((60, .3), (300, .8)):
                p.mouse.move(s["x"] + x, s["y"] + 10); p.mouse.down(); p.mouse.move(s["x"] + x, s["y"] + s["height"] * y, steps=4); p.mouse.up(); p.wait_for_timeout(120)
            c = A()[0]["curve"]; assert len(c) == 2 and abs(c[0][0] - .4) < .02 and abs(c[1][0] - 2) < .02 and c[0][1] > c[1][1] + 25, c
            p.screenshot(path=str(SHOTS / "sound_tools_curve.png"))
            q = box(".sp-snd b", 1); p.mouse.click(q["x"] + 5, q["y"] + 5, button="right"); assert len(A()[0]["curve"]) == 1
            p.keyboard.press("Control+z"); assert len(A()[0]["curve"]) == 2
            p.keyboard.press("Control+z"); assert len(A()[0]["curve"]) == 1; p.keyboard.press("Control+y"); p.keyboard.press("c")

            print("side and tone; the browser and the export make the same samples")
            for k, v in (("pan", -.6), ("low", 8), ("high", -7), ("muffle", .3)):
                slide(k, v)
            a = A()[0]; assert (a["pan"], a["tone"]) == (-.6, {"low": 8, "high": -7, "muffle": .3}), a
            raw = p.evaluate("""async () => {
              const a = NLE.tl.audio[0], ctx = new OfflineAudioContext(2, 48000 * 5, 48000), buf = await ctx.decodeAudioData(await (await fetch(`/api/audio/library/sounds/${a.sound}/file?v=1`)).arrayBuffer());
              const src = ctx.createBufferSource(); src.buffer = buf; const ch = NLE.soundShape(ctx, a, a.start, (t) => t); src.connect(ch[0]); ch.at(-1).connect(ctx.destination); src.start(a.start, a.in, a.out - a.in);
              const r = await ctx.startRendering(), out = []; for (let c = 0; c < 2; c++) { const u = new Uint8Array(r.getChannelData(c).buffer); let s = ''; for (let i = 0; i < u.length; i += 8192) s += String.fromCharCode(...u.subarray(i, i + 8192)); out.push(btoa(s)); } return out; }""")
            page = np.stack([np.frombuffer(base64.b64decode(x), np.float32) for x in raw], 1)
            store = SoundStore(); ours = tm.render_exact(tm.check_items(p.evaluate("NLEModel.toEdl(NLE.tl).audio"), store), store, 5.0)
            rms = lambda x: 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-12)
            print("   difference %.0f dB below the sound" % (rms(ours) - rms(ours - page))); assert rms(ours) - rms(ours - page) > 50 and rms(ours) > -60

            print("solo is heard, not exported")
            p.locator(".sp-row").nth(0).locator("text=S").first.click(); assert "exported film still has every row" in say(), say()
            assert p.evaluate("NLEModel.toEdl(NLE.tl).audio.length") == 1 and p.evaluate("NLE.ui.solo.size") == 1
            level = "async () => { await NLE.seek(1.2); NLE.togglePlay(); let m = 0; for (let i = 0; i < 9; i++) { await new Promise((r) => setTimeout(r, 90)); m = Math.max(m, ...[...document.querySelectorAll('.nle-meter i')].map((x) => parseFloat(x.style.height) || 0)); } NLE.pause(); return m; }"
            p.evaluate("NLE.tl.clips[0].volume = 0"); assert p.evaluate(level) == 0
            p.evaluate("switchResolvePage('edit')"); assert p.evaluate("NLE.ui.solo.size") == 0; p.evaluate("switchResolvePage('sound')"); assert p.evaluate(level) > 5

            print("make a sound with Stable Audio 3")
            p.click("#soundSide [data-tab=make]"); p.fill("#soundSide textarea", "One single deep temple drum hit, close, quiet room"); p.click("text=Make it")
            p.wait_for_function("NLESound.state.making === false", timeout=120000); p.screenshot(path=str(SHOTS / "sound_tools_make.png"))
            if p.locator(".sp-err").count():
                print("   not made:", p.inner_text(".sp-err"))
            else:
                n = len(A()); p.click("#soundSide .sp-item:visible >> nth=0 >> text=+ Add"); p.wait_for_function("n => NLE.tl.audio.length === n + 1", arg=n)
                s = api("GET", f"/api/audio/library/sounds/{A()[-1]['sound']}"); print("  ", s["name"], s["duration_s"], s["provenance"]["licence"])
            p.set_viewport_size({"width": 1000, "height": 700}); p.locator(".sp-snd").nth(0).click(position={"x": 12, "y": 8}); p.wait_for_timeout(300); p.screenshot(path=str(SHOTS / "sound_tools_1000.png"))
            assert p.evaluate("(() => { const s = document.querySelector('#soundSide'); return s.scrollWidth <= s.clientWidth + 1; })()"), "nothing is cut off at the side"
            assert not errors, errors
            b.close()
        print("ALL OK, pictures in", SHOTS)
    finally:
        for f in made:
            Path(f).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
