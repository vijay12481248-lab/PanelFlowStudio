"""CLI Tool: Generate billion-dollar cinema screenplays and directorial blueprints.

Runs the autonomous bilateral collaboration between the Scriptwriter and Director agents.
Outputs industry-standard Courier screenplay, Fountain file, rich Markdown presentation,
and shot blueprints with AI generation prompts.

Usage:
  .venv\\Scripts\\python.exe tools/script_director/create_script.py ^
    --input "a detective interrogates an AI that claims to remember being human" ^
    --format cinematic_short_film ^
    --out output/scripts/detective_ai
"""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import sys

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from engine.script_director import ScriptDirectorCollaborator

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("create_script")


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous Scriptwriter & Director Collaboration Tool")
    parser.add_argument("--input", "-i", required=True, help="Raw user copy, concept, or story brief")
    parser.add_argument(
        "--format", "-f",
        default="cinematic_short_film",
        choices=["cinematic_short_film", "vertical_reel_short", "anime_episode_scene", "commercial_teaser", "explainer_narrative"],
        help="Target production format",
    )
    parser.add_argument("--genre", "-g", default=None, help="Optional genre override (e.g. sci_fi, cyberpunk, drama, thriller, comedy)")
    parser.add_argument("--style", "-s", default=None, help="Optional visual style description")
    parser.add_argument("--duration", "-d", type=float, default=30.0, help="Target duration in seconds")
    parser.add_argument("--out", "-o", default=None, help="Output directory path (defaults to output/scripts/<title>)")

    args = parser.parse_args()

    print("=" * 70)
    print(" PANELFLOW STUDIO: SCRIPTWRITER & DIRECTOR COLLABORATION ENGINE")
    print("=" * 70)
    print(f"Raw Input:       {args.input}")
    print(f"Target Format:   {args.format}")
    print(f"Duration Target: {args.duration:.1f}s")
    print("-" * 70)

    collaborator = ScriptDirectorCollaborator()
    package = collaborator.collaborate(
        raw_copy=args.input,
        target_format=args.format,
        genre=args.genre,
        visual_style=args.style,
        target_duration_s=args.duration,
    )

    # Determine output folder
    slug = package.directorial_brief.title.lower().replace(" ", "_")
    slug = "".join(c for c in slug if c.isalnum() or c == "_")[:30] or "production_script"
    out_dir = Path(args.out) if args.out else REPO_ROOT / "output" / "scripts" / slug
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Courier Formatted Screenplay
    screenplay_txt = out_dir / f"{slug}_screenplay.txt"
    screenplay_txt.write_text(package.screenplay.formatted_courier_text, encoding="utf-8")

    # 2. Fountain Screenplay
    fountain_file = out_dir / f"{slug}.fountain"
    fountain_file.write_text(package.screenplay.fountain_text, encoding="utf-8")

    # 3. Executive Presentation Markdown
    presentation_md = out_dir / f"{slug}_presentation.md"
    presentation_md.write_text(package.executive_presentation_markdown, encoding="utf-8")

    # 4. Shot Blueprint & Prompts JSON
    blueprint_json = out_dir / f"{slug}_blueprint.json"
    blueprint_json.write_text(
        json.dumps([s.model_dump() for s in package.shot_blueprint], indent=2),
        encoding="utf-8",
    )

    # 5. Full Collaboration Transcript JSON
    transcript_json = out_dir / f"{slug}_transcript.json"
    transcript_json.write_text(
        package.collaboration_transcript.model_dump_json(indent=2),
        encoding="utf-8",
    )

    # 6. Compiled Production Bundle JSON (Model-Specific Prompt Assets)
    if package.compiled_bundle:
        bundle_json = out_dir / f"{slug}_compiled_bundle.json"
        bundle_json.write_text(json.dumps(package.compiled_bundle, indent=2), encoding="utf-8")

    # 7. Reel Spec JSON (if reel format)
    if package.reel_spec:
        reel_json = out_dir / f"{slug}_reel.json"
        reel_json.write_text(json.dumps(package.reel_spec, indent=2), encoding="utf-8")

    # 8. Complete Production Package JSON
    package_json = out_dir / f"{slug}_package.json"
    package_json.write_text(package.model_dump_json(indent=2), encoding="utf-8")

    print("\n" + "=" * 70)
    print(" COLLABORATION COMPLETE - PRODUCTION ARTIFACTS GENERATED")
    print("=" * 70)
    print(f"Title:         {package.directorial_brief.title}")
    print(f"Logline:       {package.screenplay.logline}")
    print(f"Director Memo: {package.directorial_brief.directorial_vision_statement[:100]}...")
    print(f"Scenes:        {len(package.screenplay.scenes)}")
    print(f"Shots:         {len(package.shot_blueprint)}")
    print("-" * 70)
    print(f"Screenplay (Courier):   {screenplay_txt}")
    print(f"Screenplay (Fountain):  {fountain_file}")
    print(f"Executive Presentation: {presentation_md}")
    print(f"Shot Blueprint & Prompts: {blueprint_json}")
    print(f"Agent Dialogue Log:     {transcript_json}")
    print("=" * 70)


if __name__ == "__main__":
    main()
