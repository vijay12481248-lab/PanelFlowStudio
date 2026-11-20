"""Atlas command line: build the capability catalog, ask it a question, check it for drift.

    .venv\\Scripts\\python.exe tools/studio_team/atlas.py build
    .venv\\Scripts\\python.exe tools/studio_team/atlas.py ask "how do I remove a watermark" --role editor
    .venv\\Scripts\\python.exe tools/studio_team/atlas.py check

The built file goes to ``<app data>/atlas/atlas.json`` (``--out DIR`` to use another folder). Nothing is written into
the repository, no network is used, no model is called.

Exit codes: build 0 ok / 2 error; ask 0 (also when nothing matches) / 2 not built or bad role;
check 0 fresh / 1 drift found / 2 not built or error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

from engine.studio_team.atlas import service  # noqa: E402
from engine.studio_team.atlas.models import AtlasBuildError, AtlasNotBuilt  # noqa: E402


def render(answer: dict) -> str:
    if not answer["results"]:
        return "No entry matches that question. Try other words, or name a role with --role."
    out = []
    for r in answer["results"]:
        out.append(f"== {r['title']}  [{r['kind']}, owner {r['owner']}, score {r['score']}]")
        out.append(f"source: {r['source']}   verified: {r['verified']}")
        out.append(r["snippet"])
        if r["calls"]:
            out.append("calls: " + " | ".join(r["calls"]))
        out.append("")
    return "\n".join(out).rstrip()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, default=None, help="Atlas folder (default: <app data>/atlas)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build", help="generate the Atlas from the real sources")
    a = sub.add_parser("ask", help="ask the built Atlas a question")
    a.add_argument("question")
    a.add_argument("--role", default=None)
    a.add_argument("-k", type=int, default=4)
    a.add_argument("--json", action="store_true")
    c = sub.add_parser("check", help="compare the built Atlas with the registry, MCP tools, sources and git HEAD")
    c.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    try:
        if args.cmd == "build":
            summary = service.build(ROOT, args.out)
            print(json.dumps(summary, indent=2))
            return 0
        if args.cmd == "ask":
            answer = service.ask(args.question, args.role, args.k, args.out)
            print(json.dumps(answer, indent=2, ensure_ascii=False) if args.json else render(answer))
            return 0
        st = service.status(args.out, ROOT)
        if not st["built"]:
            print(st["detail"], file=sys.stderr)
            return 2
        rep = st["drift"]
        if args.json:
            print(json.dumps(rep, indent=2))
        else:
            print("DRIFT" if rep["drift"] else "fresh", f"({st['entries']} entries, built {st['built_at']})")
            for item in rep["items"]:
                print(" -", item)
            if rep["head_moved"]:
                print(f"note: git HEAD moved since the build ({str(rep['built_head'])[:8]} -> {str(rep['current_head'])[:8]}); not drift by itself.")
        return 1 if rep["drift"] else 0
    except AtlasNotBuilt as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (AtlasBuildError, ValueError) as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
