"""Sound edits for agents on the timeline the Sound page shows: volume, fades, timing, rows, add, remove, split.

The rules (rows, limits, ids) match static/nle/model.js, so an agent's edit looks and exports exactly like one made by hand.
One request is one list of changes: all of them or none, one version, one Ctrl+Z in the studio.

From a shell (works while the studio is open): python -m engine.chronoflow.timeline_sound <job id> ['<json list of changes>']
"""
from __future__ import annotations

import copy
import json
import secrets
import sys
import time
from typing import Any

KINDS = {"voice": "Voice", "music": "Music", "effect": "Effects"}
GAIN = (-40.0, 12.0)
CURVE = (-60.0, 12.0)
TONE = {"low": (-18.0, 18.0), "high": (-18.0, 18.0), "muffle": (0.0, 1.0)}
MIN_FRAMES = 2
SETTLE_S = 4.0   # an open studio adopts a new version within about 2 s; until then the owner may still save an edit made on the older one

GUIDE = {
    "which": "picks sounds; every part given must match: {row: name, kind: voice|music|effect, label: text in the name, ids: [..], from: s, to: s (sounds that START in that time)} "
             "or {all: true}",
    "sound_set": "which + any of: gain_db (volume, -40..12), change_db (louder +, softer -), fade_in, fade_out (seconds), move_by (seconds), row (move there), "
                 "pan (-1 left .. 1 right), low / high (dB, deep and bright tones), muffle (0..1, as if behind a wall), curve ([[film seconds, dB], ..] added to the volume; [] removes it); "
                 "for one sound also: start (seconds), in / out (trim, seconds inside the sound)",
    "sound_fade": "which, at (seconds), seconds (default 1), direction out|in: sounds playing at that time fade out and end (or come in) there",
    "sound_add": "sound (library id), start, row; optional label, gain_db, fade_in, fade_out",
    "sound_copy": "which, at (seconds, where the first copy starts); optional row",
    "sound_swap": "which, sound (library id): another sound in the same place; volume, fades, tone and side stay and the strike keeps its moment",
    "sound_hit": "which, at (seconds): the sound strikes exactly on that frame (several sounds move together, the first one strikes there)",
    "sound_remove": "which",
    "sound_split": "which (one sound), at (seconds)",
    "row_set": "row + any of: gain_db, change_db, mute (true/false), name",
    "row_add": "name, kind (voice|music|effect)",
    "row_remove": "row (its sounds go too)",
}


def _err(msg: str) -> Exception:
    from engine.chronoflow.timeline_ops import TimelineError
    return TimelineError(msg)


def _num(v: Any, what: str, lo: float | None = None, hi: float | None = None) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise _err(f"{what} must be a number, not {v!r}")
    if x != x or x in (float("inf"), float("-inf")) or (lo is not None and x < lo) or (hi is not None and x > hi):
        raise _err(f"{what} must be between {lo:g} and {hi:g}, not {v}" if lo is not None and hi is not None else f"{what} is out of range: {v}")
    return x


def _r6(v: float) -> float:
    return round(v, 6)


def _end(a: dict[str, Any]) -> float:
    return _r6(a["start"] + a["out"] - a["in"])


def _new_id(tl: dict[str, Any], prefix: str) -> str:
    n = int(tl.get("nextId") or 1)
    tl["nextId"] = n + 1
    return f"{prefix}{n}"


# ---------- rows (as rows / rowOf / ensureRows in model.js) ----------
def rows(tl: dict[str, Any]) -> list[dict[str, Any]]:
    return tl.get("rows") or [{"id": k, "name": n, "type": k, "gain_db": 0, "mute": k in (tl.get("mutedTracks") or [])} for k, n in KINDS.items()]


def row_of(tl: dict[str, Any], a: dict[str, Any]) -> dict[str, Any]:
    R = rows(tl)
    return next((r for r in R if r["id"] == a.get("row")), None) or next((r for r in R if r["type"] == a.get("track")), None) or R[0]


def ensure_rows(tl: dict[str, Any]) -> None:
    if not tl.get("rows"):
        tl["rows"], tl["mutedTracks"] = rows(tl), []
    tl.setdefault("audio", [])
    for a in tl["audio"]:
        r = row_of(tl, a)
        a["row"], a["track"] = r["id"], r["type"]


def _row(tl: dict[str, Any], want: Any) -> dict[str, Any]:
    R, w = tl["rows"], str(want or "").strip().lower()
    hits = [r for r in R if r["id"] == want] or [r for r in R if r["name"].lower() == w] or [r for r in R if w and w in r["name"].lower()]
    if len(hits) != 1:
        raise _err(f"{'more than one row matches' if hits else 'no row called'} {want!r}; the rows are: {', '.join(r['name'] for r in R)}")
    return hits[0]


def summary(tl: dict[str, Any]) -> list[dict[str, Any]]:
    """Rows with their sounds, in time order: what an agent reads before it edits."""
    out = {r["id"]: {**{k: r.get(k) for k in ("id", "name", "gain_db", "mute")}, "kind": r["type"], "sounds": []} for r in rows(tl)}
    for a in sorted(tl.get("audio") or [], key=lambda a: a["start"]):
        s = {"id": a["id"], "label": a.get("label"), "start": round(a["start"], 3), "end": round(_end(a), 3), "gain_db": round(a.get("gain_db", 0), 2)}
        s.update({n: a[k] for n, k in (("fade_in", "fadeIn"), ("fade_out", "fadeOut"), ("pan", "pan")) if a.get(k)})
        s.update(a.get("tone") or {})
        if a.get("curve"):
            s["curve"] = [[round(t - a["in"] + a["start"], 3), v] for t, v in a["curve"]]
        out[row_of(tl, a)["id"]]["sounds"].append(s)
    return list(out.values())


# ---------- picking ----------
_WHICH = {"row", "kind", "label", "ids", "from", "to", "all"}


def _find(tl: dict[str, Any], which: Any) -> list[dict[str, Any]]:
    if not isinstance(which, dict) or not which or set(which) - _WHICH:
        raise _err(f"`which` picks the sounds: {GUIDE['which']}")
    hits = list(tl["audio"])
    if which.get("row") is not None:
        rid = _row(tl, which["row"])["id"]
        hits = [a for a in hits if a["row"] == rid]
    if which.get("kind") is not None:
        if which["kind"] not in KINDS:
            raise _err(f"kind must be voice, music or effect, not {which['kind']!r}")
        hits = [a for a in hits if a["track"] == which["kind"]]
    if which.get("label") is not None:
        hits = [a for a in hits if str(which["label"]).lower() in str(a.get("label", "")).lower()]
    if which.get("ids") is not None:
        ids = {str(i) for i in (which["ids"] if isinstance(which["ids"], list) else [which["ids"]])}
        if missing := ids - {a["id"] for a in tl["audio"]}:
            raise _err(f"no sound with id {', '.join(sorted(missing))}")
        hits = [a for a in hits if a["id"] in ids]
    if which.get("from") is not None:
        hits = [a for a in hits if a["start"] >= _num(which["from"], "from") - 1e-6]
    if which.get("to") is not None:
        hits = [a for a in hits if a["start"] <= _num(which["to"], "to") + 1e-6]
    if not hits:
        raise _err(f"no sound matches {json.dumps(which)}; read the timeline for the rows and names")
    return sorted(hits, key=lambda a: a["start"])


def _one(tl: dict[str, Any], which: Any, why: str) -> dict[str, Any]:
    hits = _find(tl, which)
    if len(hits) != 1:
        raise _err(f"{why} needs exactly one sound, but {len(hits)} match")
    return hits[0]


def _store() -> Any:
    from engine.audio.library.store import SoundStore
    return SoundStore()


def _library_sound(sid: Any) -> tuple[Any, Any]:
    store = _store()
    try:
        s = store.load(str(sid or ""))
    except (FileNotFoundError, ValueError):
        raise _err(f"no sound {sid!r} in the library")
    if s.trashed:
        raise _err(f"{s.name!r} is in the library's trash")
    return store, s


def _hit(store: Any, sound: str, version: int, a: float, b: float) -> float:
    """Where the sound strikes, in seconds inside its file."""
    from engine.audio.library.hits import hit_time
    from engine.audio.library.ops import SR
    return a + hit_time(store.read(sound, version)[int(a * SR):int(b * SR)], SR)


def _curve(a: dict[str, Any], points: Any) -> list[list[float]]:
    """Film-time points as the timeline keeps them: seconds inside the sound file, cut to its length with the level kept at the cut."""
    if not isinstance(points, list) or any(not isinstance(p, (list, tuple)) or len(p) != 2 for p in points):
        raise _err("curve must be a list of [film seconds, dB]")
    pts = sorted((_num(t, "curve time", 0, 86400) - a["start"] + a["in"], _num(v, "curve dB", *CURVE)) for t, v in points)
    if not pts:
        return []
    import numpy as np
    T, V, d = [p[0] for p in pts], [p[1] for p in pts], a["srcDur"]
    keep = [p for p in pts if 0 <= p[0] <= d]
    ends = [(x, float(np.interp(x, T, V))) for x, out in ((0.0, T[0] < 0), (d, T[-1] > d)) if out]
    return [[_r6(t), _r6(v)] for t, v in sorted({*keep, *ends})]


# ---------- the changes ----------
def _fit_fades(a: dict[str, Any]) -> None:
    half = (a["out"] - a["in"]) / 2
    a["fadeIn"], a["fadeOut"] = _r6(min(a.get("fadeIn") or 0, half)), _r6(min(a.get("fadeOut") or 0, half))


def _names(tl: dict[str, Any], sounds: list[dict[str, Any]]) -> str:
    """The picked sounds as the owner reads them in the studio."""
    if len(sounds) == 1:
        return f'"{sounds[0].get("label")}"'
    on = list(dict.fromkeys(row_of(tl, a)["name"] for a in sounds))
    return f"{len(sounds)} sounds on {', '.join(on[:3])}{f' and {len(on) - 3} more' if len(on) > 3 else ''}"


def _gain(item: dict[str, Any], c: dict[str, Any]) -> str:
    """Volume of a sound or row. An exact volume outside the limits is refused; a louder/softer step stops at them."""
    if c.get("gain_db") is not None and c.get("change_db") is not None:
        raise _err("give gain_db (exact) or change_db (louder or softer), not both")
    if c.get("gain_db") is not None:
        item["gain_db"] = _num(c["gain_db"], "gain_db", *GAIN)
        return f"at {item['gain_db']:g} dB"
    if c.get("change_db") is not None:
        d = _num(c["change_db"], "change_db", -52, 52)
        item["gain_db"] = _r6(min(GAIN[1], max(GAIN[0], float(item.get("gain_db") or 0) + d)))
        return f"{d:+g} dB"
    return ""


def sound_set(tl: dict[str, Any], c: dict[str, Any]) -> str:
    single = [k for k in ("start", "in", "out") if c.get(k) is not None]
    hits = [_one(tl, c.get("which"), "/".join(single))] if single else _find(tl, c.get("which"))
    names = _names(tl, hits)
    row = _row(tl, c["row"]) if c.get("row") is not None else None
    md, said = MIN_FRAMES / float(tl.get("fps") or 24), []
    for a in hits:
        said = [s for s in [_gain(a, c)] if s]
        if c.get("in") is not None or c.get("out") is not None:
            i, o = _num(c.get("in", a["in"]), "in", 0, a["srcDur"]), _num(c.get("out", a["out"]), "out", 0, a["srcDur"])
            if o - i < md:
                raise _err(f"the trim leaves nothing: in {i:g}, out {o:g}")
            a["in"], a["out"] = _r6(i), _r6(o)
            said.append("trimmed")
        for key, name in (("fade_in", "fadeIn"), ("fade_out", "fadeOut")):
            if c.get(key) is not None:
                a[name] = _num(c[key], key, 0, 600)
                said.append(f"{key.replace('_', ' ')} {a[name]:g} s")
        if c.get("pan") is not None:
            a["pan"] = _num(c["pan"], "pan", -1, 1)
            said.append(f"{abs(a['pan']) * 100:.0f}% {'left' if a['pan'] < 0 else 'right'}" if a["pan"] else "in the middle")
            if not a["pan"]:
                del a["pan"]
        if any(c.get(k) is not None for k in TONE):
            tone = dict(a.get("tone") or {})
            for k, lim in TONE.items():
                if c.get(k) is not None:
                    tone[k] = _num(c[k], k, *lim)
                    said.append(f"{k} {tone[k]:g}" if k == "muffle" else f"{'deep' if k == 'low' else 'bright'} tones {tone[k]:+g} dB")
            a["tone"] = {k: v for k, v in tone.items() if v}
            if not a["tone"]:
                del a["tone"]
        if c.get("curve") is not None:
            a["curve"] = _curve(a, c["curve"])
            said.append("volume curve" if a["curve"] else "volume curve removed")
            if not a["curve"]:
                del a["curve"]
        if c.get("start") is not None:
            a["start"] = _r6(_num(c["start"], "start", 0, 86400))
            said.append(f"starts at {a['start']:g} s")
        if c.get("move_by") is not None:
            d = _num(c["move_by"], "move_by", -86400, 86400)
            a["start"] = _r6(max(0.0, a["start"] + d))
            said.append(f"moved {d:+g} s")
        if row:
            a["row"], a["track"] = row["id"], row["type"]
            said.append(f"to {row['name']}")
        _fit_fades(a)
    if not said:
        raise _err(f"nothing to change; sound_set takes {GUIDE['sound_set']}")
    return f"{names} {', '.join(said)}"


def sound_fade(tl: dict[str, Any], c: dict[str, Any]) -> str:
    at, secs, way = _num(c.get("at"), "at", 0, 86400), _num(c.get("seconds", 1), "seconds", 0.01, 600), c.get("direction", "out")
    if way not in ("out", "in"):
        raise _err("direction must be out or in")
    md = MIN_FRAMES / float(tl.get("fps") or 24)
    found = _find(tl, c.get("which"))
    hits = [a for a in found if a["start"] + md < at < _end(a) - md]
    if not hits:
        raise _err(f"none of the {len(found)} matching sounds is playing at {at:g} s")
    for a in hits:
        if way == "out":
            a["out"] = _r6(min(a["out"], a["in"] + (at - a["start"]) + secs))
            a["fadeOut"] = _r6(min(secs, _end(a) - at))
        else:
            a["in"], a["start"] = _r6(a["in"] + at - a["start"]), _r6(at)
            a["fadeIn"] = secs
        _fit_fades(a)
    later = [a for a in found if a["start"] >= at] if way == "out" else []
    return f"{_names(tl, hits)} fade {way} at {at:g} s" + (f" ({len(later)} matching sound{'s start' if len(later) > 1 else ' starts'} after that and still play{'' if len(later) > 1 else 's'})" if later else "")


def sound_copy(tl: dict[str, Any], c: dict[str, Any]) -> str:
    hits, at = _find(tl, c.get("which")), _num(c.get("at"), "at", 0, 86400)
    row = _row(tl, c["row"]) if c.get("row") is not None else None
    first = hits[0]["start"]
    for a in hits:
        b = {**copy.deepcopy(a), "id": _new_id(tl, "a"), "start": _r6(at + a["start"] - first)}
        b.pop("origin", None)
        if row:
            b["row"], b["track"] = row["id"], row["type"]
        tl["audio"].append(b)
    return f"copied {_names(tl, hits)} to {at:g} s"


def sound_swap(tl: dict[str, Any], c: dict[str, Any]) -> str:
    hits = _find(tl, c.get("which"))
    names = _names(tl, hits)
    store, s = _library_sound(c.get("sound"))
    d, md = _r6(s.duration_s), MIN_FRAMES / float(tl.get("fps") or 24)
    new = _hit(store, s.id, s.current, 0.0, d)
    for a in hits:
        try:
            was = _hit(store, a["sound"], a["version"], a["in"], a["out"])
            at = a["start"] + was - a["in"] - new
        except (FileNotFoundError, KeyError, ValueError):   # the old file is gone: same start
            at = a["start"]
        a.update({"sound": s.id, "version": s.current, "label": s.name, "url": "", "srcDur": d, "in": _r6(min(max(0.0, -at), d - md)), "out": d, "start": _r6(max(0.0, at))})
        a.pop("curve", None)
        a.pop("origin", None)
        _fit_fades(a)
    return f'swapped {names} for "{s.name}"'


def sound_hit(tl: dict[str, Any], c: dict[str, Any]) -> str:
    hits, fps = _find(tl, c.get("which")), float(tl.get("fps") or 24)
    at = round(_num(c.get("at"), "at", 0, 86400) * fps) / fps
    a = hits[0]
    try:
        was = a["start"] + _hit(_store(), a["sound"], a["version"], a["in"], a["out"]) - a["in"]
    except (FileNotFoundError, KeyError):
        raise _err(f'the file of "{a.get("label")}" is gone from the library')
    d = at - was
    if min(x["start"] for x in hits) + d < 0:
        raise _err(f"it cannot strike at {at:g} s: it would have to start before the film")
    for x in hits:
        x["start"] = _r6(x["start"] + d)
    return f"{_names(tl, hits)} strike{'s' if len(hits) == 1 else ''} at {at:.3f} s (moved {d:+.3f} s)"


def sound_add(tl: dict[str, Any], c: dict[str, Any]) -> str:
    _, s = _library_sound(c.get("sound"))
    r = _row(tl, c["row"]) if c.get("row") is not None else next((r for r in tl["rows"] if r["type"] == s.kind), tl["rows"][0])
    d = _r6(s.duration_s)
    a = {"id": _new_id(tl, "a"), "sound": s.id, "version": s.current, "url": "", "label": str(c.get("label") or s.name)[:120], "track": r["type"], "row": r["id"],
         "start": _r6(_num(c.get("start"), "start", 0, 86400)), "in": 0, "out": d, "srcDur": d, "gain_db": _num(c.get("gain_db", 0), "gain_db", *GAIN),
         "fadeIn": _num(c.get("fade_in", 0), "fade_in", 0, 600), "fadeOut": _num(c.get("fade_out", 0), "fade_out", 0, 600)}
    _fit_fades(a)
    tl["audio"].append(a)
    return f'added "{a["label"]}" to {r["name"]} at {a["start"]:g} s'


def sound_remove(tl: dict[str, Any], c: dict[str, Any]) -> str:
    hits = _find(tl, c.get("which"))
    names = _names(tl, hits)
    gone = {a["id"] for a in hits}
    tl["audio"] = [a for a in tl["audio"] if a["id"] not in gone]
    return f"removed {names}"


def sound_split(tl: dict[str, Any], c: dict[str, Any]) -> str:
    a, at, md = _one(tl, c.get("which"), "a split"), _num(c.get("at"), "at", 0, 86400), MIN_FRAMES / float(tl.get("fps") or 24)
    if not a["start"] + md < at < _end(a) - md:
        raise _err(f"{at:g} s is not inside the sound ({a['start']:g} to {_end(a):g} s)")
    cut = _r6(a["in"] + at - a["start"])
    b = {**copy.deepcopy(a), "id": _new_id(tl, "a"), "start": _r6(at), "in": cut, "fadeIn": 0}
    a["out"], a["fadeOut"] = cut, 0
    _fit_fades(a)
    _fit_fades(b)
    tl["audio"].append(b)
    return f"split {_names(tl, [a])} at {at:g} s"


def row_set(tl: dict[str, Any], c: dict[str, Any]) -> str:
    r = _row(tl, c.get("row"))
    was, said = r["name"], [s for s in [_gain(r, c)] if s]
    if c.get("mute") is not None:
        if not isinstance(c["mute"], bool):
            raise _err("mute must be true or false")
        r["mute"] = c["mute"]
        said.append("muted" if r["mute"] else "on again")
    if str(c.get("name") or "").strip():
        r["name"] = str(c["name"]).strip()[:40]
        said.append(f"now called {r['name']}")
    if not said:
        raise _err(f"nothing to change; row_set takes {GUIDE['row_set']}")
    return f"row {was} {', '.join(said)}"


def row_add(tl: dict[str, Any], c: dict[str, Any]) -> str:
    name, kind = str(c.get("name") or "").strip()[:40], c.get("kind", "effect")
    if not name or kind not in KINDS:
        raise _err(f"row_add takes {GUIDE['row_add']}")
    if any(r["name"].lower() == name.lower() for r in tl["rows"]):
        raise _err(f"there is already a row called {name!r}")
    tl["rows"].append({"id": _new_id(tl, "r"), "name": name, "type": kind, "gain_db": 0, "mute": False})
    return f"new row {name}"


def row_remove(tl: dict[str, Any], c: dict[str, Any]) -> str:
    r = _row(tl, c.get("row"))
    if len(tl["rows"]) < 2:
        raise _err("the last row stays")
    n = len(tl["audio"])
    tl["audio"], tl["rows"] = [a for a in tl["audio"] if a["row"] != r["id"]], [x for x in tl["rows"] if x["id"] != r["id"]]
    return f"removed row {r['name']} with {n - len(tl['audio'])} sounds"


CHANGES = {f.__name__: f for f in (sound_set, sound_fade, sound_add, sound_copy, sound_swap, sound_hit, sound_remove, sound_split, row_set, row_add, row_remove)}
_KEYS = {"sound_set": {"which", "gain_db", "change_db", "fade_in", "fade_out", "move_by", "row", "start", "in", "out", "pan", "low", "high", "muffle", "curve"},
         "sound_copy": {"which", "at", "row"}, "sound_swap": {"which", "sound"}, "sound_hit": {"which", "at"}, "sound_fade": {"which", "at", "seconds", "direction"},
         "sound_add": {"sound", "start", "row", "label", "gain_db", "fade_in", "fade_out"}, "sound_remove": {"which"}, "sound_split": {"which", "at"},
         "row_set": {"row", "gain_db", "change_db", "mute", "name"}, "row_add": {"name", "kind"}, "row_remove": {"row"}}


def apply_changes(tl: dict[str, Any], changes: Any) -> tuple[dict[str, Any], list[str]]:
    """A changed copy of the timeline and one line per change. Any bad change refuses the whole list, naming it."""
    if not isinstance(changes, list) or not changes:
        raise _err(f"changes must be a list like [{{\"op\": \"sound_set\", \"which\": {{\"row\": \"Kite\"}}, \"change_db\": -4}}]; ops: {', '.join(CHANGES)}")
    new, said = copy.deepcopy(tl), []
    ensure_rows(new)
    for i, c in enumerate(changes, 1):
        op = c.get("op") if isinstance(c, dict) else None
        try:
            if op not in CHANGES:
                raise _err(f"unknown op {op!r}; ops: {', '.join(CHANGES)}")
            if extra := set(c) - _KEYS[op] - {"op"}:
                raise _err(f"{op} does not take {', '.join(sorted(extra))}; it takes {GUIDE[op]}")
            said.append(CHANGES[op](new, c))
        except ValueError as e:
            raise _err(f"change {i}: {e}")
    return new, said


def edit(job_id: str, changes: Any, settle: float = SETTLE_S) -> dict[str, Any]:
    """Apply the changes to the saved timeline and stay a moment. If the owner's own edit was saved over them, they are applied again on top of it;
    if the owner undid them, they stay undone."""
    from engine.chronoflow import timeline_ops as ops
    for attempt in range(3):
        rec = ops.load(job_id)
        if not rec:
            raise _err("no timeline for this job yet: open the job once in the ChronoFlow Video Studio")
        new, said = apply_changes(rec["timeline"], changes)
        mark = secrets.token_hex(6)
        new["agentEdit"] = {"id": mark, "note": "; ".join(said)[:200]}   # the studio shows the note; a later save without the mark had not seen this edit
        saved = ops.save(job_id, new, "agent")
        end = time.monotonic() + settle
        while True:
            now = ops.load(job_id)
            lost = bool(now) and now["version"] > saved["version"] and (now["timeline"].get("agentEdit") or {}).get("id") != mark
            if lost or time.monotonic() >= end:
                break
            time.sleep(0.1)
        if not lost:
            return {"version": saved["version"], "did": said, "reapplied": attempt}
        if now["timeline"] == rec["timeline"]:
            return {"version": now["version"], "did": [], "undone_by_owner": True, "note": "the owner undid this in the studio, so it stays undone"}
    raise _err("the timeline is being edited in the studio right now, so the change did not stay; try again in a moment")


if __name__ == "__main__":
    from engine.chronoflow import timeline_ops
    if len(sys.argv) > 2:
        try:
            print(json.dumps(edit(sys.argv[1], json.loads(sys.argv[2])), indent=1, ensure_ascii=False))
        except ValueError as e:
            sys.exit(f"Not changed. {e}")
    else:
        found = timeline_ops.load(sys.argv[1]) if len(sys.argv) > 1 else None
        sys.exit("no timeline with that job id") if not found else print(json.dumps(summary(found["timeline"]), ensure_ascii=False))
