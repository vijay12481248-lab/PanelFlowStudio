import importlib.util, json, pathlib, subprocess
from PIL import Image
spec = importlib.util.spec_from_file_location("gb", "tools/gatekeeper_batch.py")
gb = importlib.util.module_from_spec(spec); spec.loader.exec_module(gb)

for n in range(1, 21):
    ws = gb.ws_for(n)
    urls = (ws/"panel_urls.txt").read_text(encoding="utf-8").split() if (ws/"panel_urls.txt").exists() else []
    files = gb.page_files(ws) if (ws/"pages").exists() else []
    bad_imgs = 0
    hsum = 0
    for f in files:
        try:
            with Image.open(f) as im:
                im.verify()
            with Image.open(f) as im:
                hsum += im.height
        except Exception:
            bad_imgs += 1
    recs = []
    if (ws/"agent_analysis.jsonl").exists():
        recs = [json.loads(l) for l in (ws/"agent_analysis.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    story = gb.story_pages(recs) if recs else []
    cov = []
    sp = ws/"script_pages.json"
    if sp.exists():
        for s in json.loads(sp.read_text(encoding="utf-8")):
            a, b = s["pages"]
            cov += list(range(a, b+1))
    elif (ws/"crop_plan.json").exists():
        cov = [c["page"]+1 for c in json.loads((ws/"crop_plan.json").read_text(encoding="utf-8"))]
    cov_ok = (cov == story)
    strip_ok = "-"
    if (ws/"strip.png").exists() and (ws/"panel_bands.json").exists():
        bands = json.loads((ws/"panel_bands.json").read_text(encoding="utf-8"))["pages"]
        with Image.open(ws/"strip.png") as im:
            strip_ok = "OK" if (im.height == hsum and len(bands) == len(files)) else f"MISMATCH h={im.height} sum={hsum} bands={len(bands)} files={len(files)}"
    fin = gb.final_mp4(n)
    fin_s = "-"
    if fin.exists():
        r = subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(fin)], capture_output=True, text=True)
        try:
            fin_s = f"{float(r.stdout.strip())/60:.1f}m"
        except Exception:
            fin_s = "yes"
    flag = "OK" if (cov_ok and bad_imgs == 0 and len(files) == len(urls)) else "CHECK"
    print(f"ch{n:02d} urls={len(urls)} pages={len(files)} bad={bad_imgs} vision={len(recs)} story={len(story)} cov={'FULL' if cov_ok else f'GAP({len(cov)}/{len(story)})'} strip={strip_ok} final={fin_s} [{flag}]")
    if not cov_ok and story:
        print(f"      missing: {[p for p in story if p not in cov]}")
