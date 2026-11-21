"""Write an INDEX.md for the staged GTA 6 launch reels from the spec and measured QA data."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import spec_gta6_launch as spec  # noqa: E402

OUT = ROOT / "output" / "reels_gta6_launch"
QA = json.loads((OUT / "GTA6_LAUNCH_QA.json").read_text(encoding="utf-8"))
READY = OUT / "_READY_TO_UPLOAD"


def main() -> None:
    lines = [
        "# GTA 6 launch-week Shorts - ready to review (r29-r38)",
        "",
        "Ten original 9:16 Shorts in three channel styles. Recorded 2026-11-21.",
        "Nothing has been uploaded. Upload privacy defaults to PRIVATE; public/scheduled needs your explicit approval.",
        "Tick YouTube's 'altered or synthetic content' disclosure: AI artwork, AI voices and AI music are used.",
        "",
        "| # | File | Channel | Hook | Length | LUFS | WER |",
        "|---|---|---|---|---|---|---|",
    ]
    n = 0
    for key, ch in spec.CHANNELS.items():
        for slug in ch["reels"]:
            n += 1
            reel = next(r for r in spec.REELS if r["slug"] == slug)
            q = QA[slug]
            lines.append(
                f"| {n} | `{slug}.mp4` | {key} {ch['name']} | {reel['hook']} | "
                f"{q['duration']:.1f}s | {q['lufs']} | {q['wer']:.3f} |"
            )
    lines += [
        "",
        "## Verification performed on the real mp4 files",
        "",
        f"- 1080x1920, 30 fps, {min(q['duration'] for q in QA.values()):.1f}-{max(q['duration'] for q in QA.values()):.1f} s; integrated loudness {min(q['lufs'] for q in QA.values())} to {max(q['lufs'] for q in QA.values())} LUFS; true peak {min(q['true_peak'] for q in QA.values())} to {max(q['true_peak'] for q in QA.values())} dBFS.",
        f"- Whisper transcript against the script: word error rate {min(q['wer'] for q in QA.values()):.3f}-{max(q['wer'] for q in QA.values()):.3f} (spelling differences such as '13' for 'thirteen', 'GTA VI', not wrong narration).",
        f"- ffmpeg blackdetect: {sum(q['frame_scan']['black_events'] for q in QA.values())} black events in total; freezedetect: {sum(q['frame_scan']['freeze_over_3s'] for q in QA.values())} holds over 3 s.",
        "- Frames looked at by eye: 10 frames per finished video (and a five-frame strip of every clip), at the time of the first assembly and again after the fixes below.",
        "",
        "## Defects found and fixed in this pass (the first QA of this batch said 'no stray text'; that was wrong)",
        "",
        "- The H3 animation model drew speech/thought bubbles with invented Chinese or garbled English text and manga bursts in the clips of r32, r33, r34, r36 (and an invented spear and a '?' in r37). The still pictures were clean; the text came from the clips.",
        "- Cause 1: the shared clip prompt in make_reel.py says 'fixed on a tripod', which made H3 draw camera tripods (4 of the first 20 clips). Removed for this batch only (override in run_gta6_launch.py); the shared file still has it.",
        "- Cause 2: H3 invents speech in scenes where two characters face each other. Fix that worked: render the clip with a SILENT audio anchor (tools/reels/silent_clips.py, the H3 skill's 'quiet shot'). Wording alone ('no text', 'silent pantomime', a soundscape line) fixed only some clips.",
        "- 19 clips were re-rendered, 9 of them with the silent anchor (r32 s1/s2/s4, r33 s5, r34 s5, r36 s2-s4, r37 s2). The stray-text judge (tools/reels/scan_clip_text.py) flagged 13 of 50 clips before the fix; it was not re-run on every clip after the fix, the final check was by eye on sampled frames.",
        "- Pictures redrawn after review: a ghost-like see-through gamer, a doubled gamer, letters on cans, a face on a mango, an empty speech bubble, characters leaking into solo shots (10 + 3 + 6).",
        "- Caption groups overlapped for a frame or two when Whisper's word times overlapped: fixed in cine.py (each group now ends when the next starts) and all ten videos were rebuilt.",
        "",
        "## Known remaining weaknesses",
        "",
        "- r38 is drawn in a richer illustrated style (HiDream), unlike the stick figures of the other nine.",
        "- Small wobbles remain in a few clips (for example the grin on the gamer in r36 scene 4). Frames between the sampled ones were not all viewed.",
        "",
        "## Not verified",
        "",
        "- No human listening test of the nine voices and the music (voices other than marcus, aria and seraphina are pitch-shifted copies; nobody has heard them).",
        "- No audience joke testing, retention or CTR data (nothing published).",
        "- Licences of the image, video, voice and music models are not cleared for monetisation; check before monetising.",
        "",
        "## Production notes",
        "",
        "- r29-r37 were drawn with Z-Image; r38 was drawn with HiDream after Z-Image hit a repeatable VAE-decode CUDA OOM on this machine.",
        "- ComfyUI crashed once during clip generation; a supervised restart-and-resume wrapper (`tools/reels/resume_gta6_launch.py`) finished the remaining clips without losing completed files.",
        "- Full title/description/tag copy: `_READY_TO_UPLOAD/PUBLISH_ALL.md` (and `PUBLISH.md` beside each reel).",
        "- Research and concept rationale: `GTA6_LAUNCH_CONCEPTS.md`.",
        "- Raw QA data: `GTA6_LAUNCH_QA.json`.",
    ]
    dest = READY / "INDEX.md"
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("wrote", dest)


if __name__ == "__main__":
    main()
