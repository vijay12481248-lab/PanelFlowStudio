"""Visual Animation Review Interface generator (self-contained HTML5 canvas reviewer)."""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path

from engine.animation_pipeline.schemas import AnimationPackage


def generate_review_html(package: AnimationPackage, out_html: Path) -> Path:
    """Build an interactive HTML5 sprite-animation & QA review dashboard."""
    clips_payload = []
    qa_by_name = {m.clip_name: m for m in (package.qa_report.clip_metrics if package.qa_report else [])}

    for clip in package.animations:
        sheet_b64 = ""
        sp = Path(clip.sheet_path)
        if sp.exists():
            sheet_b64 = base64.b64encode(sp.read_bytes()).decode("ascii")
        m = qa_by_name.get(clip.name)
        clips_payload.append(
            {
                "name": clip.name,
                "fps": clip.fps,
                "fw": clip.frame_width,
                "fh": clip.frame_height,
                "count": clip.frame_count,
                "pivot": clip.pivot,
                "loop": clip.loop,
                "events": [{"frame": e.frame, "name": e.name} for e in clip.events],
                "sheet": f"data:image/png;base64,{sheet_b64}" if sheet_b64 else "",
                "qa": {
                    "passed": m.passed if m else True,
                    "sim": m.identity_similarity_min if m else 1.0,
                    "prop_cv": m.proportion_cv if m else 0.0,
                    "jump": m.max_centroid_jump_px if m else 0.0,
                    "loop_iou": m.loop_iou if m else None,
                    "ground": m.ground_contact_ratio if m else 1.0,
                    "slide": m.foot_slide_px if m else 0.0,
                    "dups": m.duplicate_pairs if m else 0,
                },
            }
        )

    qa_status = "PASS" if (package.qa_report and package.qa_report.passed) else "FAIL"
    data_json = json.dumps(clips_payload)
    title = html.escape(f"{package.character_name} ({package.role}) — Animation QA Review")

    doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>{title}</title>
<style>
  body {{ font-family: system-ui, sans-serif; background: #0d101b; color: #e6ecf5; margin: 24px; }}
  h1 {{ margin: 0 0 8px; font-size: 20px; }}
  .meta {{ color: #a8bacb; font-size: 13px; margin-bottom: 18px; }}
  .badge {{ display:inline-block; padding:2px 8px; border-radius:4px; font-weight:700; font-size:12px; }}
  .pass {{ background:#10b98133; color:#34d399; border:1px solid #10b981; }}
  .fail {{ background:#e8294a33; color:#ff5c77; border:1px solid #e8294a; }}
  .grid {{ display:grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap:16px; }}
  .card {{ background:#141b29; border:1px solid #263345; border-radius:10px; padding:12px; }}
  .card-head {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; }}
  canvas {{ background: repeating-conic-gradient(#1b2436 0% 25%, #121826 0% 50%) 50% / 16px 16px; image-rendering: pixelated; border:1px solid #314154; display:block; margin: 0 auto 8px; }}
  .stats {{ font-size:12px; color:#a8bacb; line-height:1.5; }}
  .events {{ margin-top:6px; display:flex; flex-wrap:wrap; gap:4px; }}
  .ev {{ background:#2ce8f522; color:#2ce8f5; border:1px solid #2ce8f566; border-radius:4px; padding:1px 6px; font-size:11px; }}
</style>
</head>
<body>
  <h1>{title} <span class="badge {'pass' if qa_status == 'PASS' else 'fail'}">QA: {qa_status}</span></h1>
  <div class="meta">Backend: <code>{html.escape(package.source_backend)}</code> | Rig: <code>{html.escape(package.rig_type)}</code> | Clips: {len(package.animations)}</div>
  <div class="grid" id="grid"></div>
<script>
const CLIPS = {data_json};
const grid = document.getElementById('grid');
CLIPS.forEach((clip) => {{
  const card = document.createElement('div');
  card.className = 'card';
  const badge = clip.qa.passed ? '<span class="badge pass">PASS</span>' : '<span class="badge fail">FAIL</span>';
  const evHtml = clip.events.map(e => `<span class="ev">f${{e.frame}}: ${{e.name}}</span>`).join('');
  card.innerHTML = `
    <div class="card-head"><strong>${{clip.name}}</strong>${{badge}}</div>
    <canvas width="192" height="192"></canvas>
    <div class="stats">
      ${{clip.count}}f @ ${{clip.fps}}fps | loop=${{clip.loop}} | pivot=[${{clip.pivot[0]}},${{clip.pivot[1]}}]<br/>
      idSim=${{clip.qa.sim}} | propCV=${{clip.qa.prop_cv}} | jump=${{clip.qa.jump}}px<br/>
      ground=${{clip.qa.ground}} | slide=${{clip.qa.slide}}px | dups=${{clip.qa.dups}} | loopIoU=${{clip.qa.loop_iou ?? 'n/a'}}
    </div>
    <div class="events">${{evHtml}}</div>
  `;
  grid.appendChild(card);
  const canvas = card.querySelector('canvas');
  const ctx = canvas.getContext('2d');
  ctx.imageSmoothingEnabled = false;
  const img = new Image();
  img.src = clip.sheet;
  let frame = 0;
  let last = performance.now();
  function tick(now) {{
    const interval = 1000 / Math.max(1, clip.fps);
    if (now - last >= interval) {{
      last = now;
      frame = (frame + 1) % clip.count;
    }}
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (img.complete && img.naturalWidth > 0) {{
      ctx.drawImage(img, frame * clip.fw, 0, clip.fw, clip.fh, 0, 0, 192, 192);
    }}
    ctx.strokeStyle = 'rgba(255, 209, 71, 0.55)';
    ctx.beginPath();
    const px = (clip.pivot[0] / clip.fw) * 192;
    const py = (clip.pivot[1] / clip.fh) * 192 - 3;
    ctx.moveTo(px - 10, py); ctx.lineTo(px + 10, py);
    ctx.moveTo(px, py - 10); ctx.lineTo(px, py + 2);
    ctx.stroke();
    requestAnimationFrame(tick);
  }}
  requestAnimationFrame(tick);
}});
</script>
</body>
</html>"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(doc, encoding="utf-8")
    return out_html
