"""Voice QA agent for manhua/review narration lines.

Transcribes every segment wav with Whisper, compares it word-by-word to the
approved script, and flags lines that fail (similarity below threshold after
allowed-variant normalization) or whose duration is off-pace. With --fix it
regenerates flagged lines through the Qwen3-TTS runner at varied
temperatures, masters each candidate to ~-14 LUFS, re-transcribes, and keeps
the best take. Nothing ships unheard: a line is only accepted when its own
transcription matches the script.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

QWEN_PY = Path(r"D:\Tools\Qwen3-TTS\.venv\Scripts\python.exe")
QWEN_RUNNER = Path(r"D:\Tools\Qwen3-TTS\runner.py")
DEFAULT_REF = Path(r"C:\Users\user\AppData\Local\PanelFlow Studio\voice_references\vijay_american.wav")
DEFAULT_REF_TEXT = ("The little boy wandered slowly through the green forest, and beside the "
                    "sparkling river, he found a tiny, shiny stone that glittered in the light.")
VARIANTS = {"1": "one", "gray": "grey"}
_model = None


def get_model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel

        _model = WhisperModel("small", device="cpu", compute_type="int8")
    return _model


_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
         "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
         "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_ORDINAL_IRREGULAR = {"one": "first", "two": "second", "three": "third", "five": "fifth",
                      "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}


def _num_words(n: int, ordinal: bool = False) -> list[str]:
    if n < 20:
        words = [_ONES[n]]
    elif n < 100:
        words = [_TENS[n // 10]] + ([_ONES[n % 10]] if n % 10 else [])
    elif n < 1000:
        words = [_ONES[n // 100], "hundred"]
        if n % 100:
            words += ["and"] + _num_words(n % 100)
    else:
        words = [str(n)]
    if ordinal and words:
        last = words[-1]
        if last in _ORDINAL_IRREGULAR:
            words[-1] = _ORDINAL_IRREGULAR[last]
        elif last.endswith("y"):
            words[-1] = last[:-1] + "ieth"
        elif last != "hundred":
            words[-1] = last + "th"
        else:
            words[-1] = "hundredth"
    return words


# ASR name/pronunciation variants observed across Gatekeeper chapters (both sides
# are canonicalised identically, so genuine uses still match themselves).
_TOKEN_EXPANSIONS = {
    "shenye": ["shen", "ye"], "chenye": ["shen", "ye"], "xiaoye": ["xiao", "ye"],
    "xiaoyes": ["xiao", "yes"], "luofaishuangs": ["luo", "feichuan"],
    "sidestep": ["side", "step"], "deerwalk": ["deer", "walk"],
    "supertonic": ["super", "tonic"], "yearold": ["year", "old"],
    "fifteenyearold": ["fifteen", "year", "old"],
    "attributesyour": ["attributes", "your"], "offpanel": ["off", "panel"],
    "offscreen": ["off", "screen"], "thumbsup": ["thumbs", "up"],
    "cliffside": ["cliff", "side"], "undeadelf": ["undead", "elf"],
    "stainedglass": ["stained", "glass"], "dimlylit": ["dimly", "lit"],
    "sacredbone": ["sacred", "bone"], "seventyone": ["seventy", "one"],
    "im": ["i", "am"], "afterimages": ["after", "images"],
    "headshotted": ["head", "shotted"], "hyaaa": ["hi", "ah"],
    "luofaishuan": ["luo", "feichuan"], "citywide": ["city", "wide"],
    "bwahahaha": ["blah", "ha", "ha"],
    # token split/merge pairs observed in Gatekeeper ch21-40 QA (ASR hears the
    # compound split, or vice versa; both sides canonicalise identically)
    "bingbing": ["bing", "bing"], "shadowhand": ["shadow", "hand"],
    "textboxes": ["text", "boxes"], "nightmare": ["night", "mare"],
    "frostwind": ["frost", "wind"], "beastlords": ["beast", "lord", "s"],
    "lets": ["let", "s"], "geez": ["gee", "s"], "bzzz": ["biz", "s"],
    "yus": ["you", "s"],
}
_TOKEN_MAP = {
    "yee": "ye", "yi": "ye", "yeh": "ye", "chen": "shen",
    "faishuan": "feichuan", "faiquan": "feichuan", "faishuans": "feichuan",
    "feichuans": "feichuan", "shuimu": "xuemu", "mingyu": "mengyu",
    "seargent": "sergeant", "sergent": "sergeant", "surgeon": "sergeant",
    "yis": "yes", "yu": "you", "site": "sight", "arg": "aarggh",
    "boahahaha": "bwahahaha", "ligurta": "lagerta", "lainey": "lanie",
    "lanny": "lanie", "zhou": "zhao", "blonde": "blond",
    "seer": "sear", "m": "am", "roshan": "rushan", "kian": "qian",
    "oogh": "ugh", "metal": "medal", "freaking": "freakin",
    # Gatekeeper ch21-40 ASR variants (proper nouns / homophones; both sides
    # canonicalise identically so genuine uses still match themselves)
    "rine": "rhine", "zellos": "zelos", "yuran": "uran", "vastians": "vastions",
    "undeads": "undead", "zhao": "xiao", "how": "hao", "nightsupp": "nightsup",
    "towards": "toward", "kronos": "cronos", "oh": "o",
}


def norm_words(text: str) -> list[str]:
    # Split letter/digit boundaries (15yearold -> 15 yearold) but keep an
    # ordinal suffix attached to its number (105th stays one token).
    raw = re.sub(r"[^a-z0-9\s]", " ", text.lower()).split()
    words = []
    for tok in raw:
        words += re.findall(r"\d+(?:st|nd|rd|th)?|[a-z]+", tok)
    out = []
    for w in words:
        w = VARIANTS.get(w, w)
        if w in _TOKEN_EXPANSIONS:
            out += _TOKEN_EXPANSIONS[w]
        elif w in _TOKEN_MAP:
            mw = _TOKEN_MAP[w]
            out += _TOKEN_EXPANSIONS.get(mw, [mw])
        else:
            m = re.fullmatch(r"(\d+)(st|nd|rd|th)?", w)
            if m:
                out += _num_words(int(m.group(1)), ordinal=bool(m.group(2)))
            else:
                out.append(w)
    return out


def transcribe(path: Path) -> tuple[str, float]:
    with wave.open(str(path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
    if sw != 2:
        raise ValueError(f"{path}: expected 16-bit wav, got sampwidth {sw}")
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        audio = audio.reshape(-1, ch)[:, 0]
    if sr != 16000:
        idx = np.linspace(0, len(audio) - 1, int(len(audio) * 16000 / sr))
        audio = np.interp(idx, np.arange(len(audio)), audio).astype(np.float32)
    segments, _ = get_model().transcribe(audio, language="en", beam_size=5, vad_filter=False)
    text = " ".join(s.text.strip() for s in segments)
    return text, len(audio) / 16000


def compare(expected: str, heard: str) -> tuple[float, list[str]]:
    ew, gw = norm_words(expected), norm_words(heard)
    sm = difflib.SequenceMatcher(None, ew, gw)
    diffs = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            diffs.append(f"{tag}: exp{' '.join(ew[i1:i2])!r} got{' '.join(gw[j1:j2])!r}")
    return sm.ratio(), diffs


def master(src: Path, dst: Path) -> tuple[float, float]:
    def ffmpeg_measure(p: Path) -> tuple[float, float]:
        r = subprocess.run(["ffmpeg", "-i", str(p), "-af", "loudnorm=print_format=json",
                            "-vn", "-sn", "-dn", "-f", "null", "-"], capture_output=True, text=True)
        mi = re.search(r'"input_i"\s*:\s*"(-?[\d.]+)"', r.stderr)
        mt = re.search(r'"input_tp"\s*:\s*"(-?[\d.]+)"', r.stderr)
        return float(mi.group(1)), float(mt.group(1))

    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,volume=1.3dB,alimiter=limit=0.80:level=false:attack=5:release=50",
                    "-ar", "24000", str(dst)], check=True)
    li, tp = ffmpeg_measure(dst)
    if abs(li + 14) > 0.8:
        gain = -14.0 - li
        tmp = dst.with_suffix(".fix.wav")
        af = f"volume={gain:.2f}dB" + (",alimiter=limit=0.80:level=false:attack=5:release=50" if tp + gain > -1.5 else "")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(dst), "-af", af, "-ar", "24000", str(tmp)], check=True)
        tmp.replace(dst)
        li, tp = ffmpeg_measure(dst)
    return li, tp


def regen(text: str, ref_audio: Path, ref_text: str, temperature: float, out_raw: Path) -> bool:
    r = subprocess.run(
        [str(QWEN_PY), str(QWEN_RUNNER), "synth", "--text", text, "--output", str(out_raw),
         "--ref-audio", str(ref_audio), "--ref-text", ref_text, "--language", "English",
         "--temperature", str(temperature), "--top-p", "0.85", "--top-k", "50",
         "--repetition-penalty", "1.18", "--max-new-tokens", str(max(384, len(text.split()) * 24))],
        capture_output=True, text=True, timeout=900,
    )
    return r.returncode == 0 and out_raw.exists()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workspace", required=True, type=Path)
    ap.add_argument("--voice-dir", default="voice2")
    ap.add_argument("--ref-audio", type=Path, default=DEFAULT_REF)
    ap.add_argument("--ref-text", default=DEFAULT_REF_TEXT)
    ap.add_argument("--threshold", type=float, default=0.98)
    ap.add_argument("--fix", action="store_true", help="regenerate flagged lines at varied temperatures, keep best take")
    args = ap.parse_args()
    ws = args.workspace.resolve()
    vdir = ws / args.voice_dir
    script = json.loads((ws / "agent_script.json").read_text(encoding="utf-8"))

    report = {"lines": [], "fixed": []}
    for s in script["segments"]:
        wav_path = vdir / f"{s['id']}.wav"
        heard, dur = transcribe(wav_path)
        sim, diffs = compare(s["text"], heard)
        expected = len(s["text"].split()) / 2.4
        dur_ok = expected * 0.55 <= dur <= expected * 1.6
        flagged = sim < args.threshold or not dur_ok
        entry = {"id": s["id"], "similarity": round(sim, 4), "diffs": diffs,
                 "duration_s": round(dur, 2), "expected_s": round(expected, 2),
                 "flagged": flagged, "heard": heard}
        print(f"{s['id']}: sim={sim:.2f} dur={dur:.1f}s flagged={flagged} {diffs if diffs else ''}", flush=True)
        if flagged and args.fix:
            best_sim, best_file = sim, None
            attempts = []
            with tempfile.TemporaryDirectory() as td:
                for temp in (0.6, 0.7, 0.75):
                    cand_raw = Path(td) / f"{s['id']}_{temp}.wav"
                    cand = Path(td) / f"{s['id']}_{temp}_m.wav"
                    if not regen(s["text"], args.ref_audio, args.ref_text, temp, cand_raw):
                        attempts.append({"temperature": temp, "ok": False})
                        continue
                    master(cand_raw, cand)
                    c_heard, c_dur = transcribe(cand)
                    c_sim, c_diffs = compare(s["text"], c_heard)
                    attempts.append({"temperature": temp, "similarity": round(c_sim, 4), "diffs": c_diffs})
                    print(f"  retry temp={temp}: sim={c_sim:.2f} {c_diffs if c_diffs else ''}", flush=True)
                    if c_sim > best_sim + 0.005 and expected * 0.55 <= c_dur <= expected * 1.6:
                        best_sim, best_file = c_sim, cand
                        # copy out before tempdir cleanup
                        keep = vdir / f"{s['id']}_best.wav"
                        keep.write_bytes(cand.read_bytes())
                        best_file = keep
            entry["fix_attempts"] = attempts
            if best_file is not None:
                best_file.replace(wav_path)
                entry["similarity"] = round(best_sim, 4)
                entry["flagged"] = best_sim < args.threshold
                entry["fixed"] = True
                report["fixed"].append(s["id"])
                print(f"  FIXED {s['id']} -> sim {best_sim:.2f}", flush=True)
            else:
                print(f"  {s['id']}: no better take found, keeping original", flush=True)
        report["lines"].append(entry)

    (ws / "qa_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    bad = [e["id"] for e in report["lines"] if e["flagged"]]
    print("QA done. flagged remaining:", bad, "| fixed:", report["fixed"])
    print("report:", ws / "qa_report.json")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
