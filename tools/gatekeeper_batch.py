"""Batch pipeline: Gatekeeper of the Boundless World chapters 1-20 -> per-chapter
ref-style recap videos + one merged compilation, using the measured
manhua-review-editing / narration-recap-studio rules:
  * every chapter page is harvested (count verified against the reader total)
  * Nightsup.net scanlator tags are OCR/template blurred on the pages BEFORE
    any strip/crop is built (tools/blur_scanlator_tags.py)
  * cover/title/credit/warning/promo pages are excluded from script and crops
  * narration is present-tense third person, numbers/facts only from vision
    analysis evidence, segments partition ALL story pages (no missing pages)
  * voice = registered Qwen clone, mastered -14 LUFS, stretched to the
    directed 213 wpm pace, edges trimmed; voice_qa_agent must pass (sim>=0.98)
  * render via tools/manhua_editor_agent.py --style ref (blurred-panel bg,
    flush 1080 fill, no burned captions, SRT sidecar), then frame/loudness QA

Usage:
  gatekeeper_batch.py --chapters 2-20 [--stages harvest,download,blur,strip,analyze,script,voice,qa,render,frameqa]
  gatekeeper_batch.py --merge-only
Resumable: completed stages are skipped when their marker files exist.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WS_ROOT = ROOT / "manhua_reviews"
PY = ROOT / ".venv" / "Scripts" / "python.exe"
TEMPLATE = ROOT / "tools" / "assets" / "nightsup_template.png"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
      "Referer": "https://comix.li/"}
CHAPTER_URLS = {
    1: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162884-chapter-1",
    2: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162885-chapter-2",
    3: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162886-chapter-3",
    4: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162887-chapter-4",
    5: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162898-chapter-5",
    6: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162900-chapter-6",
    7: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162901-chapter-7",
    8: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162902-chapter-8",
    9: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162903-chapter-9",
    10: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162904-chapter-10",
    11: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162905-chapter-11",
    12: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162906-chapter-12",
    13: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162907-chapter-13",
    14: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162908-chapter-14",
    15: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162910-chapter-15",
    16: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162912-chapter-16",
    17: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162914-chapter-17",
    18: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162915-chapter-18",
    19: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162922-chapter-19",
    20: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162923-chapter-20",
    # HiveToons uploads (same group as ch1-20), ids verified against the title chapter list 2026-12-16
    21: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162924-chapter-21",
    22: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162925-chapter-22",
    23: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162926-chapter-23",
    24: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162927-chapter-24",
    25: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162930-chapter-25",
    26: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162931-chapter-26",
    27: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162933-chapter-27",
    28: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162934-chapter-28",
    29: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162935-chapter-29",
    30: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162937-chapter-30",
    31: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162938-chapter-31",
    32: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162939-chapter-32",
    33: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162941-chapter-33",
    34: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162942-chapter-34",
    35: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162943-chapter-35",
    36: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162944-chapter-36",
    37: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162953-chapter-37",
    38: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162954-chapter-38",
    39: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162955-chapter-39",
    40: "https://comix.li/title/2vvd-gatekeeper-of-the-boundless-world/11162956-chapter-40",
}
TARGET_WPS, STRETCH_CAP = 3.55, 1.38
TRIM_AF = ("silenceremove=start_periods=1:start_threshold=0.0056:start_silence=0.08,"
           "areverse,silenceremove=start_periods=1:start_threshold=0.0056:start_silence=0.08,areverse")


def log(*a, **_kw):
    print(*a, flush=True)


def run(cmd, cwd=ROOT, timeout=1800):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"cmd failed {cmd[:3]}...: {(r.stderr or r.stdout)[-1200:]}")
    return r


def ws_for(n):
    return WS_ROOT / f"gatekeeper_ch{n}"


def final_mp4(n):
    if n == 1:
        return ws_for(1) / "Gatekeeper_of_the_Boundless_World_Chapter_1_Review_v5_Ref.mp4"
    return ws_for(n) / f"Gatekeeper_Ch{n}_Review.mp4"


def ollama_chat(prompt, images=None, num_predict=2000, temp=0.2):
    msg = {"role": "user", "content": prompt}
    if images:
        msg["images"] = images
    body = json.dumps({"model": "qwen3.5:9b", "messages": [msg], "stream": False, "think": False,
                       "options": {"temperature": temp, "num_predict": num_predict}}).encode()
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        out = json.loads(r.read().decode())
    return out.get("message", {}).get("content", "")


def parse_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError(f"no JSON in LLM reply: {text[:200]}")
    s = m.group(0)
    try:
        return json.loads(s)
    except Exception:
        return json.loads(re.sub(r",\s*([}\]])", r"\1", s))


# ---------------- harvest (playwright) ----------------
async def _harvest_async(url):
    """Headed Chrome (CDN blocks headless): scroll the virtualised reader and
    capture each image response body in flight (tokens are session-bound, so
    harvest and download must happen in the same session)."""
    from playwright.async_api import async_playwright
    captured = {}

    async def on_response(resp):
        u = resp.url
        if "/hi/" in u and resp.status == 200:
            try:
                body = await resp.body()
                if len(body) > 5000:
                    captured[u] = body
            except Exception:
                pass

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False)
        ctx = await browser.new_context()
        page = await ctx.new_page()
        page.on("response", on_response)
        await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(4000)
        total = await page.evaluate("""() => {
            // Page counters ("4 / 45") repeat per page; the chapter selector ("Ch.2 / 220") appears once.
            const denoms = [...document.body.innerText.matchAll(/(\\d+)\\s*\\/\\s*(\\d+)/g)].map(m => +m[2]);
            if (!denoms.length) return 0;
            const counts = {};
            denoms.forEach(d => { counts[d] = (counts[d] || 0) + 1; });
            return +Object.entries(counts).sort((a, b) => b[1] - a[1])[0][0];
        }""")
        seen = []
        bottom_hits = 0
        for i in range(400):
            urls = await page.evaluate("""() => {
                const main = document.querySelector('main.rpage-main') || document.querySelector('main');
                const imgs = [...document.querySelectorAll('img.rpage-page__img')].map(im => im.currentSrc || im.src).filter(Boolean);
                if (main) { main.style.scrollBehavior = 'auto'; main.scrollTop += main.clientHeight * 0.85; }
                return imgs;
            }""")
            for u in urls:
                if u not in seen:
                    seen.append(u)
            await page.wait_for_timeout(600)
            if total and len(seen) >= total and len(captured) >= total:
                break
            done = await page.evaluate("""() => { const m = document.querySelector('main.rpage-main') || document.querySelector('main'); return m ? (m.scrollTop >= m.scrollHeight - m.clientHeight - 5) : true; }""")
            bottom_hits = bottom_hits + 1 if done else 0
            if bottom_hits >= 4 and total and len(seen) >= total:
                await page.wait_for_timeout(2500)
                break
        await page.wait_for_timeout(2000)
        await browser.close()
        return seen, total, captured


def sniff_ext(data):
    if data[:4] == b"RIFF":
        return ".webp"
    if data[:2] == b"\xff\xd8":
        return ".jpg"
    if data[:4] == b"\x89PNG":
        return ".png"
    return ".webp"


def stage_harvest(n, ws):
    """Combined harvest+download (session-bound image tokens)."""
    marker = ws / "panel_urls.txt"
    meta = ws / "harvest_meta.json"
    if marker.exists() and meta.exists():
        urls = marker.read_text(encoding="utf-8").split()
        total = json.loads(meta.read_text(encoding="utf-8"))["total"]
        have = len(page_files(ws)) if (ws / "pages").exists() else 0
        if len(urls) == total and have == total:
            log(f"ch{n} harvest+download skip ({have}/{total})")
            return
    last_err = ""
    seen = total = captured = None
    for attempt in range(2):
        seen, total, captured = asyncio.run(_harvest_async(CHAPTER_URLS[n]))
        if total and len(seen) != total:
            last_err = f"count {len(seen)} != total {total}"
            continue
        missing = [u for u in seen if u not in captured]
        if missing:
            last_err = f"missing bodies {len(missing)}/{len(seen)}"
            continue
        break
    else:
        raise RuntimeError(f"ch{n} harvest/download failed: {last_err}")
    ws.mkdir(parents=True, exist_ok=True)
    pages = ws / "pages"
    pages.mkdir(parents=True, exist_ok=True)
    for f in pages.glob("page_*.*"):
        f.unlink()
    for i, u in enumerate(seen, 1):
        data = captured[u]
        (pages / f"page_{i:02d}{sniff_ext(data)}").write_bytes(data)
    marker.write_text("\n".join(seen) + "\n", encoding="utf-8")
    meta.write_text(json.dumps({"total": total, "url": CHAPTER_URLS[n]}), encoding="utf-8")
    (ws / "source.json").write_text(json.dumps(
        {"title": f"Gatekeeper of the Boundless World Chapter {n} Review", "source_url": CHAPTER_URLS[n],
         "series": "Gatekeeper Of The Boundless World", "chapter": n}, indent=1), encoding="utf-8")
    log(f"ch{n} harvested+downloaded {len(seen)}/{total} pages")


def stage_download(n, ws):
    stage_harvest(n, ws)


def page_files(ws):
    return sorted(p for p in (ws / "pages").iterdir() if p.suffix.lower() in (".webp", ".jpg", ".jpeg", ".png"))


def stage_blur(n, ws):
    report = ws / "pages" / "blur_report.json"
    if report.exists():
        rep = json.loads(report.read_text(encoding="utf-8"))
        log(f"ch{n} blur skip (regions={sum(v['blurred'] for v in rep.values())})")
        return
    run([str(PY), "tools/blur_scanlator_tags.py", "--pages-dir", str(ws / "pages"),
         "--template", str(TEMPLATE)])
    log(f"ch{n} blur done")


def stage_strip(n, ws):
    if (ws / "strip.png").exists() and (ws / "panel_bands.json").exists():
        log(f"ch{n} strip skip")
        return
    from PIL import Image
    imgs = [Image.open(p).convert("RGB") for p in page_files(ws)]
    W = imgs[0].width
    strip = Image.new("RGB", (W, sum(im.height for im in imgs)))
    bands, y = {"pages": []}, 0
    for i, im in enumerate(imgs):
        strip.paste(im, (0, y))
        bands["pages"].append({"page": i, "y0": y})
        y += im.height
    strip.save(ws / "strip.png")
    (ws / "panel_bands.json").write_text(json.dumps(bands, indent=1), encoding="utf-8")
    log(f"ch{n} strip built {len(imgs)} pages {W}x{y}")


VISION_PROMPT = """Read this manhua page carefully. Reply ONLY in exactly this format (no JSON, no markdown):
KIND: story
PANELS:
- <one short description per panel, in order>
TEXTS:
- <each speech/thought/system/sound text exactly as written, in reading order>
KIND is one of: story (actual story panels), cover (title-cover art page), warning (scanlator warning page), credits (credits block page), promo (promo/discord advertisement page)."""


def parse_analysis(content):
    try:
        d = parse_json(content)
        return {"kind": d.get("kind", "story"), "panels": d.get("panels", []), "texts": d.get("texts", [])}
    except Exception:
        kind_m = re.search(r"KIND:\s*([A-Za-z]+)", content, re.I)
        kind = kind_m.group(1).lower() if kind_m else "story"
        panels, texts, section = [], [], None
        for line in content.splitlines():
            s = line.strip()
            if s.upper().startswith("PANELS"):
                section = "p"
                continue
            if s.upper().startswith("TEXTS"):
                section = "t"
                continue
            if s.startswith("-"):
                s = s[1:].strip()
            if not s:
                continue
            if section == "p":
                panels.append(s)
            elif section == "t":
                texts.append(s)
        if not panels and not texts:
            # Last-resort salvage: keep the raw lines as texts so the page is not
            # lost (story_pages() still excludes Discord/promo pages by content).
            texts = [ln.strip("- ").strip() for ln in content.splitlines() if ln.strip()][:25]
            if not texts:
                raise ValueError("analysis salvage empty")
        return {"kind": kind, "panels": panels, "texts": texts}


def stage_analyze(n, ws):
    out = ws / "agent_analysis.jsonl"
    done = {}
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                done[d["page"]] = d
    files = page_files(ws)
    for i, f in enumerate(files, 1):
        if i in done:
            continue
        img = base64.b64encode(f.read_bytes()).decode()
        rec = None
        for attempt in range(3):
            try:
                d = parse_analysis(ollama_chat(VISION_PROMPT, images=[img], num_predict=900, temp=0.2 if attempt == 0 else 0.0))
                joined = " ".join(d.get("texts", []))
                if "EXACTLY THIS FORMAT" in joined or "KIND is one of" in joined or any(len(t) > 250 for t in d.get("texts", [])):
                    raise ValueError("vision reply echoed the prompt instead of analysing the page")
                rec = {"page": i, **d}
                break
            except Exception as e:
                log(f"ch{n} vision p{i:02d} attempt {attempt+1} parse failed: {e}", flush=True)
        if rec is None:
            raise RuntimeError(f"ch{n} vision failed p{i}")
        done[i] = rec
        out.write_text("\n".join(json.dumps(done[k], ensure_ascii=False) for k in sorted(done)) + "\n", encoding="utf-8")
        log(f"ch{n} vision p{i:02d} kind={rec['kind']} panels={len(rec['panels'])} texts={len(rec['texts'])}", flush=True)
    story = story_pages([done[k] for k in sorted(done)])
    log(f"ch{n} analysis done: story pages {story}")


def load_analysis(ws):
    recs = [json.loads(l) for l in (ws / "agent_analysis.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    return recs


def story_pages(recs):
    # Deterministic exclusion (vision "kind" labels are unreliable for splash/
    # title-ish story pages - verified ch2 p09/p35/p36/p39): exclude only
    # front-matter warning/cover/credits, the last page when it is a promo,
    # and any page whose own text carries a Discord promo signal.
    if not recs:
        return []
    last = max(r["page"] for r in recs)
    out = []
    for r in recs:
        texts = " ".join(r.get("texts", [])).lower()
        p, k = r["page"], r.get("kind", "story")
        # short banner-length entries only: a long entry mentioning these words is
        # a malformed/prompt-echo record, not a promo banner (ch29 p28 regression)
        promo_hit = any(len(t) < 120 and ("discord" in t.lower() or "update notice" in t.lower())
                        for t in r.get("texts", []))
        if promo_hit:
            continue
        if p == last and k == "promo":
            continue
        if p <= 2 and k in ("warning", "cover", "credits"):
            continue
        if p <= 3 and "gatekeeper of the boundless" in texts:
            continue
        out.append(p)
    return out


def _norm_pages(p):
    if isinstance(p, int):
        return [p, p]
    p = list(p)
    if len(p) == 1:
        return [int(p[0]), int(p[0])]
    return [int(p[0]), int(p[-1])]


def _lessons_path():
    return WS_ROOT / "gatekeeper_lessons.jsonl"


def _load_lessons():
    p = _lessons_path()
    if not p.exists():
        return []
    out = []
    for l in p.read_text(encoding="utf-8").splitlines():
        if l.strip():
            try:
                out.append(json.loads(l))
            except Exception:
                pass
    return out


def _append_lesson(entry):
    """Record one chapter's measured outcomes (idempotent per chapter) for the
    next chapters' script prompts — the batch's feedback/memory loop."""
    p = _lessons_path()
    rows = [r for r in _load_lessons() if r.get("chapter") != entry.get("chapter")]
    rows.append(entry)
    rows.sort(key=lambda r: r.get("chapter", 0))
    tmp = p.with_suffix(".tmp.jsonl")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(p)


def _load_feedback():
    p = WS_ROOT / "gatekeeper_feedback.jsonl"
    if not p.exists():
        return []
    out = []
    for l in p.read_text(encoding="utf-8").splitlines():
        if l.strip():
            try:
                out.append(json.loads(l))
            except Exception:
                pass
    return out


def _lessons_text(limit=4):
    rows = _load_lessons()[-limit:]
    lines = []
    for r in rows:
        bits = [f"ch{r.get('chapter')}"]
        if r.get("median_sent_w") is not None:
            bits.append(f"median {r['median_sent_w']}w (need 9-13)")
        if r.get("questions_pct") is not None:
            bits.append(f"questions {r['questions_pct']}% (need 2-8%)")
        if r.get("avg_seg_words") is not None:
            bits.append(f"avg segment {r['avg_seg_words']}w (need >=38)")
        if r.get("delivered_wpm"):
            bits.append(f"pace {r['delivered_wpm']}wpm")
        if r.get("max_gap_s"):
            bits.append(f"max gap {r['max_gap_s']}s (keep <=0.5)")
        lines.append("- " + " | ".join(bits))
    for f in _load_feedback()[-4:]:
        lines.append(f"- owner feedback ch{f.get('chapter')}: rating {f.get('rating')}/10 - {f.get('note', '')}")
    return "\n".join(lines)


def _script_stats(ws):
    try:
        segs = json.loads((ws / "agent_script.json").read_text(encoding="utf-8"))["segments"]
    except Exception:
        return {}
    full = " ".join(s["text"] for s in segs)
    sents = [x for x in re.split(r"(?<=[.!?])\s+", full) if x.strip()]
    lens = [len(x.split()) for x in sents]
    return {"median_sent_w": statistics.median(lens) if lens else 0,
            "questions_pct": round(100 * full.count("?") / max(1, len(sents)), 1),
            "avg_seg_words": round(len(full.split()) / max(1, len(segs)), 1),
            "segments": len(segs)}


SCRIPT_RULES = """Write ONE JSON object: {"segments": [{"pages": [start, end], "shot": "inset|hero", "text": "..."}]}.
Rules (strict):
- The segments' page ranges partition ALL story pages exactly once, in order, no gaps, no repeats.
- Each segment covers 1-3 consecutive story pages and is 45-70 words of narration.
- Present tense, third person. Name Shen Ye constantly; never leave bare pronouns across character changes.
- Sentence lock: most sentences 8-14 words, chained short declaratives (Then/However/Suddenly/But).
- First segment: cold-open mid-action or a premise contrast with a concrete number from the evidence. Never scene-setting.
- Paraphrase all dialogue as story; never quote passages. Questions rare (about 1 per segment max), answered next line.
- Use ONLY facts, names and numbers that appear in the evidence below. Invent nothing.
- Final segment ends mid-action on an unresolved threat/decision. No summary, no CTA, no "next part".
- shot: "hero" only for the first segment, the final segment, or one clear climax segment; otherwise "inset".
Reply ONLY the JSON object, no markdown fences."""


def stage_script(n, ws):
    if (ws / "agent_script.json").exists() and (ws / "crop_plan.json").exists():
        log(f"ch{n} script skip")
        return
    recs = load_analysis(ws)
    story = story_pages(recs)
    evidence = "\n".join(
        f"PAGE {r['page']}: panels={'; '.join(r['panels'])} | texts={'; '.join(r['texts'])}"
        for r in recs if r["page"] in story)
    title_cards = [r for r in recs if r["page"] not in story and r.get("kind") == "cover" and r["page"] > 3]
    if title_cards:
        evidence += "\nTITLE CARDS (context only, do not make segments for these pages):\n" + "\n".join(
            f"PAGE {r['page']} title card texts={'; '.join(r['texts'])}" for r in title_cards)
    lessons = _lessons_text()
    prompt = (f"Chapter {n} of Gatekeeper of the Boundless World. Story pages: {story[0]}..{story[-1]} "
              f"({len(story)} pages, page numbers as listed; cover/credits pages excluded).\n\n{SCRIPT_RULES}"
              + (f"\n\nLESSONS FROM PREVIOUS CHAPTERS (apply these; do not repeat the mistakes):\n{lessons}" if lessons else "")
              + f"\n\nEVIDENCE:\n{evidence}")
    last_err = ""
    segs = None
    for attempt in range(3):
        try:
            data = parse_json(ollama_chat(prompt + (f"\n\nFix these problems from your last answer:\n{last_err}" if last_err else ""), num_predict=5000))
            cand = data.get("segments", [])
            covered = []
            for s in cand:
                a, b = _norm_pages(s["pages"])
                s["pages"] = [a, b]
                covered += list(range(a, b + 1))
        except Exception as e:
            last_err = f"reply must be valid JSON with segments each having pages [start, end]: {e}"
            log(f"ch{n} script attempt {attempt+1} bad reply ({e}), retrying")
            continue
        if covered == story:
            full = " ".join(s["text"] for s in cand)
            sents = [x for x in re.split(r"(?<=[.!?])\s+", full) if x.strip()]
            lens = [len(x.split()) for x in sents]
            med = statistics.median(lens) if lens else 0
            avg_seg = len(full.split()) / max(1, len(cand))
            qpct = 100 * full.count("?") / max(1, len(sents))
            problems = []
            if not (9 <= med <= 13):
                problems.append(f"median sentence length {med} words, need 9-13")
            if not (2 <= qpct <= 8):
                problems.append(f"questions {qpct:.1f}% of sentences, need 2-8% (ask 1-3 genuine questions the next line answers)")
            if avg_seg < 38:
                problems.append(f"average segment only {avg_seg:.0f} words, need >=38 (typically cover 2 story pages per segment with fuller telling)")
            if problems and attempt < 2:
                last_err = "; ".join(problems)
                log(f"ch{n} script attempt {attempt+1} stats problems: {last_err}; retrying")
                continue
            if problems:
                log(f"ch{n} script WARNING accepted with problems: {problems}")
            segs = cand
            break
        last_err = f"page coverage must be exactly {story} in order; you covered {covered[:5]}...{covered[-5:] if covered else []} (len {len(covered)} vs {len(story)})"
        log(f"ch{n} script attempt {attempt+1} coverage mismatch, retrying")
    if segs is None:
        raise RuntimeError(f"ch{n} script coverage failed after retries: {last_err}")
    # stats (warn only)
    full = " ".join(s["text"] for s in segs)
    sents = [x for x in re.split(r"(?<=[.!?])\s+", full) if x.strip()]
    lens = [len(x.split()) for x in sents]
    log(f"ch{n} script: {len(segs)} segments, {len(full.split())} words, median {statistics.median(lens)}w, "
        f"<=15w {100*sum(1 for x in lens if x <= 15)/len(lens):.0f}%, questions {full.count('?')}")
    out_segs, crop_plan, edit_plan = [], [], {}
    bands = json.loads((ws / "panel_bands.json").read_text(encoding="utf-8"))
    y0s = {p["page"]: p["y0"] for p in bands["pages"]}
    ordered = sorted(y0s)
    heights = {}
    for i, pg in enumerate(ordered):
        heights[pg] = (y0s[ordered[i + 1]] - y0s[pg]) if i + 1 < len(ordered) else 0
    strip_h = max(y0s.values()) + heights[ordered[-1]]
    heights[ordered[-1]] = strip_h - y0s[ordered[-1]]
    import numpy as _np
    from PIL import Image as _Im
    strip = _np.asarray(_Im.open(ws / "strip.png").convert("L"), dtype=_np.float32)
    heroes = 0
    for idx, s in enumerate(segs, 1):
        sid = f"s{idx:02d}"
        out_segs.append({"id": sid, "text": s["text"]})
        a, b = _norm_pages(s["pages"])  # analysis page numbers (1-based) -> bands page = n-1
        ba, bb = a - 1, b - 1
        # trim a white disclaimer strip / blank top margin on the segment's first
        # page if present: near-uniform white top rows, then artwork begins.
        y0 = 0
        seg_top = strip[y0s[ba]:y0s[ba] + 200]
        if len(seg_top) > 30 and seg_top[:20].mean() > 235 and seg_top[:20].std() < 40:
            for r in range(0, min(140, len(seg_top) - 10)):
                if seg_top[r:r + 10].mean() < 200:
                    y0 = r
                    break
        y1 = (y0s[bb] + heights[bb]) - y0s[ba]
        crop_plan.append({"id": sid, "page": ba, "local_y0": int(y0), "local_y1": int(y1)})
        shot = s.get("shot", "inset")
        if shot == "hero":
            heroes += 1
            if heroes > 3:
                shot = "inset"
        edit_plan[sid] = {"shot": shot}
    edit_plan[f"s{len(segs):02d}"] = {"shot": "hero"}
    if len(segs) >= 1:
        edit_plan["s01"] = {"shot": "hero"}
    (ws / "agent_script.json").write_text(json.dumps({"segments": out_segs}, indent=1, ensure_ascii=False), encoding="utf-8")
    (ws / "crop_plan.json").write_text(json.dumps(crop_plan, indent=1), encoding="utf-8")
    (ws / "edit_plan.json").write_text(json.dumps(edit_plan, indent=1), encoding="utf-8")
    (ws / "script_pages.json").write_text(json.dumps(
        [{"id": o["id"], "pages": s["pages"]} for o, s in zip(out_segs, segs)], indent=1), encoding="utf-8")
    log(f"ch{n} script written ({len(out_segs)} segments)")


def _vq():
    import importlib.util
    spec = importlib.util.spec_from_file_location("voice_qa", str(ROOT / "tools" / "voice_qa_agent.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _wav_dur(p):
    with wave.open(str(p)) as w:
        return w.getnframes() / w.getframerate()


def _batch_synth(vq, items):
    """Batched Qwen synthesis: model load paid once per worker process instead of
    per segment. With >=4 items, two workers run concurrently on interleaved
    halves (token-by-token decode underuses the GPU); a failed half retries
    sequentially. items: [(sid, text, temp, raw_out_path)] -> list[bool] aligned."""
    if not items:
        return []
    try:  # free VRAM held by the vision model before TTS workers start
        body = json.dumps({"model": "qwen3.5:9b", "keep_alive": 0}).encode()
        req = urllib.request.Request("http://127.0.0.1:11434/api/generate", data=body,
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=60).read()
    except Exception:
        pass
    indexed = list(enumerate(items))
    halves = [[x for x in indexed if x[0] % 2 == 0], [x for x in indexed if x[0] % 2 == 1]] if len(items) >= 4 else [indexed]
    results = {}

    def _tasks_of(half):
        return [{"id": sid, "text": text, "target_path": str(raw),
                 "ref_audio": str(vq.DEFAULT_REF), "ref_text": vq.DEFAULT_REF_TEXT, "language": "English",
                 "temperature": temp, "top_p": 0.85, "top_k": 50, "repetition_penalty": 1.18,
                 "max_new_tokens": max(384, len(text.split()) * 24)} for _, (sid, text, temp, raw) in half]

    procs, files = [], []
    for half in halves:
        if not half:
            continue
        inp = Path(tempfile.mktemp(suffix="_tasks.json"))
        outp = Path(tempfile.mktemp(suffix="_results.json"))
        inp.write_text(json.dumps(_tasks_of(half)), encoding="utf-8")
        files.append((inp, outp, half))
        procs.append(subprocess.Popen([str(vq.QWEN_PY), str(vq.QWEN_RUNNER), "batch", "--input", str(inp), "--output", str(outp)],
                                      cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True))
    for p, (inp, outp, half) in zip(procs, files):
        out_text, _ = p.communicate(timeout=3600)
        res = []
        if p.returncode == 0 and outp.exists():
            try:
                res = json.loads(outp.read_text(encoding="utf-8"))
            except Exception:
                res = []
        if len(res) != len(half):
            log(f"batch half failed rc={p.returncode}: {(out_text or '')[-400:]}; retrying sequentially")
            r = subprocess.run([str(vq.QWEN_PY), str(vq.QWEN_RUNNER), "batch", "--input", str(inp), "--output", str(outp)],
                               cwd=ROOT, capture_output=True, text=True, timeout=3600)
            if r.returncode == 0 and outp.exists():
                try:
                    res = json.loads(outp.read_text(encoding="utf-8"))
                except Exception:
                    res = []
        for (idx, _item), r in zip(half, res):
            results[idx] = bool(r.get("success"))
        inp.unlink(missing_ok=True)
        outp.unlink(missing_ok=True)
    return [results.get(i, False) for i in range(len(items))]


def _finish_voice(vq, raw, text, out_path):
    """Stretch raw synth to the directed pace, master ONCE to -14 LUFS, trim edges."""
    words = len(text.split())
    stretched = Path(tempfile.mktemp(suffix="_s.wav"))
    mastered = Path(tempfile.mktemp(suffix="_m.wav"))
    try:
        factor = min(_wav_dur(raw) / (words / TARGET_WPS), STRETCH_CAP)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af", f"atempo={factor:.4f}",
                        "-ar", "24000", str(stretched)], check=True)
        vq.master(stretched, mastered)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mastered), "-af", TRIM_AF,
                        "-ar", "24000", str(out_path)], check=True)
        return _wav_dur(out_path)
    except Exception as e:
        log(f"finish voice failed: {e}")
        return None
    finally:
        for p in (stretched, mastered):
            p.unlink(missing_ok=True)


def _voice_one(vq, text, sid, out_path, temp=0.7):
    raw = Path(tempfile.mktemp(suffix="_raw.wav"))
    try:
        oks = _batch_synth(vq, [(sid, text, temp, raw)])
        if not oks or not oks[0] or not raw.exists():
            return None
        return _finish_voice(vq, raw, text, out_path)
    finally:
        raw.unlink(missing_ok=True)


def stage_voice(n, ws):
    vdir = ws / "voice_final"
    vdir.mkdir(exist_ok=True)
    script = json.loads((ws / "agent_script.json").read_text(encoding="utf-8"))["segments"]
    vq = _vq()
    missing = [s for s in script if not (vdir / f"{s['id']}.wav").exists()]
    if missing:
        raws = {s["id"]: Path(tempfile.mktemp(suffix=f"_{s['id']}.wav")) for s in missing}
        t0 = time.time()
        oks = _batch_synth(vq, [(s["id"], s["text"], 0.7, raws[s["id"]]) for s in missing])
        log(f"ch{n} batch synth {len(missing)} segs ok={sum(oks)} in {time.time()-t0:.0f}s")
        for s, ok in zip(missing, oks):
            raw = raws[s["id"]]
            if not ok or not raw.exists():
                raise RuntimeError(f"ch{n} voice synth failed {s['id']}")
            d = _finish_voice(vq, raw, s["text"], vdir / f"{s['id']}.wav")
            raw.unlink(missing_ok=True)
            if d is None:
                raise RuntimeError(f"ch{n} voice finish failed {s['id']}")
            log(f"ch{n} voice {s['id']} {d:.1f}s", flush=True)
    tot_w = sum(len(s["text"].split()) for s in script)
    tot_d = sum(_wav_dur(vdir / f"{s['id']}.wav") for s in script)
    log(f"ch{n} voice done: {tot_w:.0f} words / {tot_d:.1f}s = {tot_w / tot_d * 60:.0f} wpm")


QA_NORM_VERSION = "v6"  # bump when voice_qa norm_words changes (qa_cache invalidation)


def _qa_key(wav_path, text):
    h = hashlib.sha256()
    h.update(Path(wav_path).read_bytes())
    h.update(b"\0")
    h.update(text.encode("utf-8"))
    h.update(b"\0")
    h.update(QA_NORM_VERSION.encode())
    return h.hexdigest()


def stage_qa(n, ws):
    """Incremental voice QA: per-line results cached by (wav bytes, script text,
    norm version) in qa_cache.json. Fix rounds only re-transcribe changed lines;
    unchanged lines are served from cache (no Whisper re-run)."""
    vdir = ws / "voice_final"
    script = {s["id"]: s["text"] for s in json.loads((ws / "agent_script.json").read_text(encoding="utf-8"))["segments"]}
    vq = _vq()
    cache_file = ws / "qa_cache.json"
    cache = {"version": QA_NORM_VERSION, "lines": {}}
    if cache_file.exists():
        try:
            old = json.loads(cache_file.read_text(encoding="utf-8"))
            if old.get("version") == QA_NORM_VERSION:
                cache = old
        except Exception:
            pass

    def save_cache():
        tmp = cache_file.with_suffix(".tmp.json")
        tmp.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(cache_file)

    def evaluate(sid):
        key = _qa_key(vdir / f"{sid}.wav", script[sid])
        ent = cache["lines"].get(sid)
        if ent and ent.get("key") == key:
            return ent
        heard, dur = vq.transcribe(vdir / f"{sid}.wav")
        sim, diffs = vq.compare(script[sid], heard)
        ent = {"key": key, "similarity": sim, "diffs": diffs, "heard": heard, "duration_s": dur}
        cache["lines"][sid] = ent
        save_cache()
        return ent

    def is_flagged(ent, sid):
        expected = len(script[sid].split()) / 2.4
        return ent["similarity"] < 0.98 or not (expected * 0.55 <= ent["duration_s"] <= expected * 1.6)

    def write_report(results):
        lines = []
        for sid in script:
            e = results[sid]
            lines.append({"id": sid, "similarity": round(e["similarity"], 4), "diffs": e["diffs"],
                          "duration_s": round(e["duration_s"], 2),
                          "expected_s": round(len(script[sid].split()) / 2.4, 2),
                          "flagged": is_flagged(e, sid), "heard": e["heard"]})
        tmp = ws / "qa_report.tmp.json"
        tmp.write_text(json.dumps({"lines": lines, "fixed": []}, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(ws / "qa_report.json")

    for rnd in range(3):
        results = {sid: evaluate(sid) for sid in script}
        write_report(results)
        flagged = [sid for sid in script if is_flagged(results[sid], sid)]
        if not flagged:
            log(f"ch{n} voice QA PASS (round {rnd}, incremental cache)")
            return
        log(f"ch{n} voice QA flagged {flagged} round {rnd}: targeted regen (batched)")
        cur_sim = {sid: results[sid]["similarity"] for sid in flagged}
        cand_items = [(sid, temp, Path(tempfile.mktemp(suffix="_raw.wav")))
                      for sid in flagged for temp in (0.6, 0.75, 0.65)]
        _batch_synth(vq, [(sid, script[sid], temp, raw) for sid, temp, raw in cand_items])
        best = {}
        for sid, temp, raw in cand_items:
            if not raw.exists():
                continue
            cand = Path(tempfile.mktemp(suffix="_fix.wav"))
            if _finish_voice(vq, raw, script[sid], cand) is None:
                raw.unlink(missing_ok=True)
                continue
            raw.unlink(missing_ok=True)
            h2, _ = vq.transcribe(cand)
            sim, _d = vq.compare(script[sid], h2)
            log(f"ch{n} {sid} cand temp={temp} sim={sim:.3f}")
            if sim > cur_sim.get(sid, 0) + 0.005 and (sid not in best or sim > best[sid][0]):
                if sid in best:
                    best[sid][1].unlink(missing_ok=True)
                best[sid] = (sim, cand)
            else:
                cand.unlink(missing_ok=True)
        for sid, (sim, cand) in best.items():
            shutil.copyfile(cand, vdir / f"{sid}.wav")
            cand.unlink(missing_ok=True)
            cache["lines"].pop(sid, None)
            save_cache()
            log(f"ch{n} {sid} fixed sim={sim:.3f}")
    raise RuntimeError(f"ch{n} voice QA still flagged after fix rounds")


def stage_render(n, ws):
    out = final_mp4(n)
    if out.exists():
        log(f"ch{n} render skip (exists)")
        return
    run([str(PY), "tools/manhua_editor_agent.py", "--workspace", str(ws), "--style", "ref",
         "--voice-dir", "voice_final", "--output", out.name], timeout=1800)
    log(f"ch{n} rendered {out.name}")


def _loudnorm(p):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(p), "-vn", "-af",
                        "loudnorm=print_format=json", "-f", "null", "NUL"], capture_output=True, text=True)
    m = re.search(r"\{\s*\"input_i\".*?\}", r.stderr, re.S)
    return json.loads(m.group(0)) if m else {}


def stage_frameqa(n, ws):
    f = final_mp4(n)
    qa_dir = ws / "qa_frames"
    qa_dir.mkdir(exist_ok=True)
    sheet = qa_dir / "qa_contact.png"
    if (ws / "qa_summary.json").exists() and sheet.exists():
        log(f"ch{n} frameqa skip")
        return
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", str(f)], capture_output=True, text=True)
    dur = float(probe.stdout.strip())
    times = [3.0, dur * 0.3, dur * 0.65, max(dur - 3.0, 0.5)]
    imgs = []
    from PIL import Image
    for i, t in enumerate(times):
        fp = qa_dir / f"f{i}.jpg"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", str(t), "-i", str(f),
                        "-frames:v", "1", "-y", str(fp)], check=True)
        im = Image.open(fp).convert("RGB")
        im = im.resize((640, 360))
        imgs.append(im)
    contact = Image.new("RGB", (1280, 720))
    for i, im in enumerate(imgs):
        contact.paste(im, ((i % 2) * 640, (i // 2) * 360))
    contact.save(sheet)
    loud = _loudnorm(f)
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(f), "-vn", "-af",
                        "silencedetect=noise=-45dB:d=0.5", "-f", "null", "NUL"], capture_output=True, text=True)
    gaps = [float(x) for x in re.findall(r"silence_duration: ([\d.]+)", r.stderr)]
    tl = json.loads((ws / "timeline_ref.json").read_text(encoding="utf-8"))
    words = sum(len(s["text"].split()) for s in json.loads((ws / "agent_script.json").read_text(encoding="utf-8"))["segments"])
    voiced = sum(e["audio_sec"] for e in tl["entries"]) - 0.1 * len(tl["entries"])
    blur_rep = ws / "pages" / "blur_report.json"
    blurred = 0
    if blur_rep.exists():
        blurred = sum(v["blurred"] for v in json.loads(blur_rep.read_text(encoding="utf-8")).values())
    stats = _script_stats(ws)
    summary = {"chapter": n, "duration_s": round(dur, 1), "lufs": loud.get("input_i"), "true_peak": loud.get("input_tp"),
               "lra": loud.get("input_lra"), "words": words, "delivered_wpm": round(words / voiced * 60) if voiced else None,
               "max_gap_s": max(gaps) if gaps else 0, "gaps_over_0p5": len(gaps), "blurred_regions": blurred,
               "contact_sheet": str(sheet), "script_stats": stats}
    (ws / "qa_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    _append_lesson({"chapter": n, "words": words, "delivered_wpm": summary["delivered_wpm"],
                    "max_gap_s": summary["max_gap_s"], "blurred_regions": blurred, **stats})
    log(f"ch{n} frameqa: {summary}")


STAGES = {"harvest": stage_harvest, "download": stage_download, "blur": stage_blur, "strip": stage_strip,
          "analyze": stage_analyze, "script": stage_script, "voice": stage_voice, "qa": stage_qa,
          "render": stage_render, "frameqa": stage_frameqa}


def do_merge(chapters=None):
    chapters = chapters or list(range(1, 21))
    out_dir = WS_ROOT / f"gatekeeper_ch{chapters[0]}-{chapters[-1]}"
    out_dir.mkdir(parents=True, exist_ok=True)
    finals = [final_mp4(n) for n in chapters]
    missing = [n for n, f in zip(chapters, finals) if not f.exists()]
    if missing:
        raise RuntimeError(f"merge blocked, missing chapters: {missing}")
    lst = out_dir / "concat.txt"
    lst.write_text("".join(f"file '{f.resolve().as_posix()}'\n" for f in finals), encoding="utf-8")
    merged = out_dir / f"Gatekeeper_Chapters_{chapters[0]}-{chapters[-1]}.mp4"
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c", "copy", "-movflags", "+faststart", str(merged)], capture_output=True, text=True)
    if r.returncode != 0:
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(merged)])
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", str(merged)], capture_output=True, text=True)
    log(f"MERGED -> {merged} duration={probe.stdout.strip()}s loudnorm={_loudnorm(merged)}")
    return merged


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--chapters", default="2-20", help="e.g. 2, 3-9, 2-20")
    ap.add_argument("--stages", default="harvest,download,blur,strip,analyze,script,voice,qa,render,frameqa")
    ap.add_argument("--merge-only", action="store_true")
    args = ap.parse_args()
    chapters = []
    for part in args.chapters.split(","):
        if "-" in part:
            a, b = part.split("-")
            chapters += list(range(int(a), int(b) + 1))
        else:
            chapters.append(int(part))
    if args.merge_only:
        do_merge(chapters)
        return 0
    stages = [s.strip() for s in args.stages.split(",") if s.strip()]
    def _prefetch(m):
        # CPU/network stages of the NEXT chapter while this chapter's GPU stages run.
        if m == 1:
            return
        w = ws_for(m)
        w.mkdir(parents=True, exist_ok=True)
        stage_harvest(m, w)
        stage_blur(m, w)
        stage_strip(m, w)

    from concurrent.futures import ThreadPoolExecutor
    results = {}
    with ThreadPoolExecutor(max_workers=1) as ex:
        fut = None
        for idx, n in enumerate(chapters):
            if fut is not None:
                try:
                    fut.result()
                except Exception as e:
                    log(f"prefetch ch{chapters[idx]} failed (main loop will retry): {e}")
                fut = None
            if idx + 1 < len(chapters):
                fut = ex.submit(_prefetch, chapters[idx + 1])
            ws = ws_for(n)
            ws.mkdir(parents=True, exist_ok=True)
            log(f"=== CHAPTER {n} stages={stages} ===")
            try:
                for st in stages:
                    t0 = time.time()
                    STAGES[st](n, ws)
                    log(f"ch{n} [{st}] ok {time.time()-t0:.0f}s")
                results[n] = "OK"
            except Exception as e:
                results[n] = f"FAILED: {e}"
                log(f"ch{n} FAILED: {e}")
    log(f"BATCH RESULT: {results}")
    if all(final_mp4(n).exists() for n in chapters):
        do_merge(chapters)
    else:
        log(f"merge skipped; missing finals: {[n for n in chapters if not final_mp4(n).exists()]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
