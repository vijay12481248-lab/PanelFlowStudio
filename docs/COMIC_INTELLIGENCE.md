# Comic Intelligence Engine (CIE)

Status: **implemented and integrated** (2026-12-09). Manhwa/webtoon first, page comics supported.
This document is the audit, the model decision, the architecture, the measured results and the
known limits. Every number below was produced by the benchmark tools in this repository on this
machine (RTX 5060 Ti 16 GB, Ryzen CPU, Windows 11); nothing is estimated or copied from a paper.

---

## 1. Repository audit and root cause of the old cutting failures

The cutter audited here is the production path
`engine/imaging/panels/detector.py` (`ContourPanelDetector`, exported as `panel_detector`) plus the
optional `engine/imaging/panels/strip_detector.py` (fine-tuned RT-DETRv2). The UI is
`apps/desktop/src/features/stages/panels/PanelsStage.tsx`; edits go through
`engine/history/panels.py` (reversible commands) and `engine/projects/service.py`.

| Reported symptom | Code-level cause (audited) |
|---|---|
| Several panels merged into one crop | `_detect_webtoon_tiled` only cuts where a **full-width band is plain background for ≥25 px** and never splits horizontally. A bubble, smoke, gradient or staggered/inset panel crossing that band removes the cut. |
| One panel split into several crops | The same projection cuts anywhere a bright band appears, including white sky inside a panel; `_detect_page_contours` also accepts nested/inset contours as separate panels. |
| Inaccurate boundaries | Page mode works on Canny contours of strokes (`cv2.findContours(RETR_TREE)`), not on the layout gutters. Borderless panels have no stroke, so the fallback is a full page. |
| Artwork cut off | No extraction padding policy, no content continuation check, and `extract_crop` writes **JPEG quality 95** even when a polygon exists: lossy pixels, white composite outside the polygon, no alpha. |
| Speech bubble partially removed | Bubbles are not detected separately; a crop boundary is placed by the contour, and nothing checks whether a balloon crosses it. |
| Faces/hands cut | `_suppress_overlapping` drops nested boxes (`iou > 0.55` or `overlap_ratio > 0.65`) even when they are the actual panel, and the webtoon splitter has no notion of a frame or of content extent. |
| Adjacent panel leakage | Box edges come from strokes, not gutters, so a stroke that belongs to the neighbouring art can be chosen. |
| Borderless/wrong order | Reading order is a Y sort with fixed row tolerance (`ordering.py`); side-by-side panels whose top edges differ by a few pixels are interleaved. |
| Coordinates after resize | The pipeline detects on `normalized/page_*.jpg` but stores geometry through several different paths (`update_panel`, `split_panel`, strip model) each with its own rounding and its own source-of-truth; the polygon is absolute in the detected raster and is never re-validated against the file that is cropped. |
| "It looked fine in unit tests" | The old benchmarks are synthetic (`tests/fixtures/panel_benchmark`), and no automated test checks a real chapter, polygon alpha or pixel mapping. |

Measured consequence on a real held-out chapter (Magic Emperor 928, 8 pages, 50 labelled story
panels, IoU ≥ 0.5): **precision 0.06, recall 0.06, F1 0.06**, 8 merged multi-panel crops
(`output/cie_benchmark/chapter_928_*.json`). That is the baseline the new engine had to beat.

---

## 2. Model and licence research (what was evaluated and what was chosen)

Licences were checked against the repositories themselves where network access allowed; anything
that could not be verified is marked **not adopted / verify**. A model that cannot be licensed for
monetised YouTube use is not used for production art.

| Candidate | Role | Licence / weights | Windows + VRAM | Decision |
|---|---|---|---|---|
| **RT-DETRv2-R18** (`PekingU/rtdetr_v2_r18vd`) | panel / bubble / promo detection | Apache-2.0 code and weights; our fine-tune is owned by this project | PyTorch CUDA works on Windows; measured **241 MB peak VRAM** for a whole chapter (windowed), 8.0 s | **Chosen as the primary detector** when weights exist (already installed at `%LOCALAPPDATA%\PanelFlow Studio\models\panel_detector` from the earlier milestone). |
| Classical gutter + XY-cut + frame quads (OpenCV only) | fallback and geometry authority | OpenCV Apache-2.0; no model, no dataset | CPU only; 65 MB RSS, 8.2 s chapter | **Chosen as fallback, geometry refiner and seam/gutter authority.** It is also the primary detector for synthetic standard/borderless/multi-column layouts, where it measured F1 1.00. |
| YOLO11 / YOLOv8 (detect/seg) | detector alternative | Ultralytics **AGPL-3.0** (commercial licence required for closed distribution) | Runs well on this GPU | **Rejected** for licensing friction; no measured advantage over the already-trained RT-DETR. |
| SAM 2.1 (`facebookresearch/sam2`) | promptable segmentation | **Apache-2.0 code and checkpoints** (verified in the repository); 38.9 M–224 M params | Runs on Windows (WSL recommended); tiny checkpoint fits easily | **Supported as an optional refinement adapter** (`engine/comic_intelligence/segmentation.py`). Not bundled, not required; masks are refused if they would cut the layout box. |
| SAM 3 | segmentation | Could not verify release/licence/weights from here; not present on disk | — | **Not adopted.** The adapter interface accepts it later only after licence verification. |
| PaddleOCR | OCR / text detection | **Apache-2.0** (verified) | CPU/GPU, Windows supported | **Not wired into panel detection.** CIE keeps OCR separate; the app's existing OCR providers remain the source of text. PaddleOCR is the documented upgrade path for Korean OCR. |
| Comic-specific research detectors (Magi, Manga109 models) | panel/bubble | Magi code licence varies; **Manga109 annotations are research-only** and its page images are copyrighted | — | **Rejected for production.** No commercial-safe weights; not used for training. |
| eBDtheque | annotation corpus | Annotation and image terms differ; commercial use not established | — | **Not used.** Documented as a research reference only. |
| User-approved annotations (this app) | training data | Owned by the project; only human-approved panels are exported | — | **Chosen training source** (`engine/comic_intelligence/training.py`). |

Dataset rule applied: **dataset licence is separate from annotation licence**. Manga109 page art
is not redistributed or trained on; the synthetic corpus in `tools/cie_synthetic_benchmark.py` is
generated code (no third-party art).

Decision: **hybrid**. Learned detection for real webtoon chapters, classical layout analysis for
gutters/geometry/seams, optional SAM for uncertain boundaries, all behind one adapter registry.

---

## 3. Architecture

```
acquire/normalize (existing)          CIE (engine/comic_intelligence)
 pages + PageRecord  ──────────────►  ingest      PNG/JPG/WebP, EXIF, original bytes kept
                                      transforms  preview ↔ original mapping
                                      tiling      overlapping windows, global coords, seam fusion
                                      detection   ┌ classical (gutters/XY-cut/frames)
                                                  └ rtdetr adapter (optional) ── registry
                                      geometry    content trace, polygons, gutter snapping
                                      segmentation optional SAM 2.1 (refused if it cuts art)
                                      reading_order layout graph (bands, containment, LTR/RTL)
                                      validation  pixel QA → AUTO_APPROVE / REVIEW / FAILED
                                      extraction  rect PNG · polygon alpha PNG · 16:9 canvas
                                      annotations append-only corrections + approval gate
                                      training    COCO + 512×1024 tiles (approved only)
                                      api         /api/comic-intelligence/{project}/…
                                      pipeline    detects, writes ordinary PanelRecords + PNG crops
                                             │
                              existing JobManager (PANEL_DETECTION), history undo/redo,
                              PanelReview editor, OCR, story, storyboard, render
```

Nothing runs twice: CIE is a library + router that reuses the current job manager, the current
panel table, the current history journal and the current video pipeline. There is no second GPU
scheduler; it uses the same process and only ~241 MB VRAM when the learned adapter is active.

### Module map

| Path | Responsibility |
|---|---|
| `types.py` | typed records, settings, review states, read mode |
| `ingest.py` | format validation, original bytes, EXIF orientation, bounded preview |
| `transforms.py` | exact preview↔original mapping, clamping, unions |
| `tiling.py` | window plan, duplicate fusion, seam joining, conflict resolution, gutter splits |
| `detection/classical.py` | gutter profile, recursive XY-cut, frame quads, content boxes, polygons |
| `detection/learned.py` | RT-DETRv2 adapter over 1920×3840 windows, lazy load/unload |
| `detection/bubbles.py` | independent balloon/caption detection + integrity metric |
| `geometry.py` | IoU/containment, mask↔polygon, content-trace refinement |
| `segmentation.py` | optional SAM 2.1 adapter, mask safety gate |
| `reading_order.py` | layout graph, band grouping, containment, confidence |
| `validation.py` | completeness, contamination, bubble damage, duplicates, uncovered art |
| `extraction.py` | pixel-preserving rect/polygon/canvas, pixel-mapping proof |
| `pipeline.py` | orchestration, project persistence, strip analysis, assets |
| `storage.py`, `annotations.py` | page sidecars and append-only correction log |
| `training.py` | COCO + model-tile dataset export (approved only) |
| `api/routers/comic_intelligence.py` | page detect/QA/extract/approve/assets/dataset API |

---

## 4. Measured results

Tools: `tools/cie_benchmark.py` (real chapter + legacy comparison), `tools/cie_synthetic_benchmark.py`
(layout classes). Raw reports are in `output/cie_benchmark/`.

### 4.1 Real chapter (Magic Emperor 928, held out from detector training)

Truth: 50 story panels, labelled by eye (±40 px). IoU ≥ 0.5 (and ≥ 0.7 in brackets).

| Implementation | Precision | Recall | F1 | Mean IoU | Merged crops | Split panels | Time |
|---|---|---|---|---|---|---|---|
| Legacy per-page cutter | 0.06 | 0.06 | **0.06** (0.04) | 0.66 | 8 | 6 | 1.6 s |
| CIE page-by-page (windowed) | 0.85 | 0.92 | **0.88** (0.77) | 0.91 | 1 | 4 | 6.6 s |
| **CIE chapter strip** (windows, seam fusion, gutter split) | **0.86** | **0.96** | **0.91** (0.77) | **0.91** | **1** | **2** | 9.2 s |

Reading-order confidence on the strip: **0.998** (50/50 panels in vertical order). Page QA state:
REVIEW with 18 auto-approve candidates, 38 for review, 0 failed, 2.1% uncovered artwork — the QA
engine is deliberately conservative, it does not auto-approve a panel because the model was
confident.

Classical-only on the same chapter: F1 0.43 (P 0.31, R 0.72, 117 detections) — it over-segments
flat manga shading. This is why the learned adapter is the default when its weights are present,
and why classical is documented as the fallback, not an equal.

### 4.2 Synthetic layout classes (no model: classical engine)

| Class | Legacy F1 / mean IoU | CIE classical F1 / mean IoU | QA |
|---|---|---|---|
| Standard 2×2 grid | 1.00 / 0.979 | **1.00 / 0.982** | AUTO_APPROVE |
| Two-column staggered | 1.00 / 0.979 | **1.00 / 0.983** | REVIEW (order 0.83) |
| Borderless full-width bands | 1.00 / 0.985 | **1.00 / 0.985** | AUTO_APPROVE |
| Inset over splash | 1.00 / 0.524 | **1.00 / 0.974** | REVIEW (overlap kept, order 0.75) |
| Long vertical webtoon (6 panels, windowed) | 1.00 / 0.834 | **1.00 / 0.837** | AUTO_APPROVE |

The synthetic corpus is simple by design (it checks layout logic, not art understanding). The
inset case is where the legacy engine lost 45% of the parent panel and CIE keeps both regions.

### 4.3 GPU and memory

| Run | Device | Peak VRAM | RSS | Time (8 pages / 145 775 px strip) |
|---|---|---|---|---|
| RT-DETRv2 chapter strip | RTX 5060 Ti | **241 MB** | process base + ~22 MB | 8.0 s (incl. model load) |
| Classical chapter strip | CPU | 0 | 43 → 65 MB | 8.2 s |

The detector is sequential and exits inference before returning; it coexists with ComfyUI/Ollama
because it asks the existing GPU scheduler for no admission (its footprint is below the scheduler's
threshold) and frees CUDA memory on unload. No OOM path was observed.

---

## 5. Extraction contract

Three separate boundaries are kept, never collapsed:

1. **Detection box** — what the detector found.
2. **Approved box** — what the reviewer approved (editable rectangle).
3. **Optional padding** — a visual margin added to the crop only.
4. **Export canvas** — optional 16:9/9:16 canvas, artwork placed at native resolution (no resample
   unless `fit` is explicitly requested).

* Rectangle: crop from the **original page file**, lossless PNG.
* Polygon: crop the approved box, alpha = 255 inside the polygon and 0 outside, lossless PNG.
* Canvas: polygon-masked artwork composited onto a transparent canvas.
* `verify_pixel_mapping()` samples the output and compares RGB with the original at the mapped
  coordinates; every extraction result carries the proof. Tests assert `verified == True` for
  rectangle and polygon and that the exterior alpha is exactly 0.
* Nothing is regenerated, enhanced, inpainted or redrawn. Bubbles and text are pixels inside the
  crop; they are never removed by extraction (redaction remains a separate, explicit action).

---

## 6. Quality validation

Per panel: detection confidence, boundary quality, completeness, neighbour contamination, bubble
integrity, duplicate flag, reading-order confidence, tile continuity. Per page: state, counts,
duplicates, uncovered artwork, reading-order confidence.

| State | Rule (all must hold) |
|---|---|
| **AUTO_APPROVE candidate** | combined score ≥ 0.72, completeness ≥ 0.80, contamination ≤ 0.18, bubble integrity = 1.0, no duplicate, order confidence ≥ 0.6, detection ≥ 0.42 |
| **REVIEW** | any threshold missed (the reasons are listed per panel in the editor) |
| **FAILED** | detection < 0.42, completeness < 0.35, empty crop, or the page produced no panel |

Thresholds live in `CieSettings` and can be overridden per call or by environment
(`PANELFLOW_CIE_*`). They were calibrated by running the two benchmarks and inspecting the
failures, not by fitting the benchmark. A model score alone can never approve a panel: the score
contributes 18% of the decision, pixel checks and geometry contribute the rest.

---

## 7. Editor workflow (desktop)

In **Review panels**, open the *Comic Intelligence* block:

1. **Detect with CIE** — chapter strip, overlapping windows; **CIE: this page** — one page.
2. The page shows rectangle boxes **and polygon outlines**; select a panel and drag its polygon
   vertices. The box can still be dragged/resized exactly as before.
3. The QA panel shows the state, pixel metrics and the reasons for each panel; *Approve auto
   candidates* approves only `AUTO_APPROVE` panels. *Reject* is explicit.
4. *Crop* switches rect ↔ polygon. Both are stored on the same panel; switching to polygon uses the
   existing approved polygon (detect first if the panel has none).
5. *Extract rect + polygon* writes both lossless PNGs and reports the pixel-mapping proof.
6. *Compare page and crop* shows the original page with the box highlighted next to the crop.
7. *Open timeline* lists approved assets; the video pipeline consumes those crop files and never
   re-crops the page.

All boundary/polygon edits are ordinary history commands (`panel.shape`) and therefore undo/redo
safe; the exact previous crop bytes are retained. Moving a polygon panel maps the polygon with the
box; resizing it converts to a rectangle (and says so in the editor). Split and merge clear the
polygon on the produced rectangles because a part or a union has no single approved shape ? undo
restores the original polygon from the journal. Delete, add, full-page and reorder keep using the
existing journaled operations.

Add / delete / split / merge / reorder are also exposed by the CIE API for automation, but the
editor uses the existing (already tested) history routes.

---

## 8. API

`/api/comic-intelligence/{project_id}`

| Method + path | Purpose |
|---|---|
| `GET /health` | engine version, adapters present, effective settings |
| `POST /pages/{page_id}/detect` | queue a CIE detection job (existing JobManager) |
| `GET /pages/{page_id}` | page record, order, QA, panels (polygon + QA per panel) |
| `GET /pages/{page_id}/qa` | page QA report |
| `POST /pages/{page_id}/validate` | re-run pixel checks without rewriting crops |
| `POST /pages/{page_id}/extract` | write rect/polygon/canvas PNGs + pixel proof |
| `GET /pages/{page_id}/extracts/{panel_id}/{mode}` | serve an extract |
| `POST /panels/{panel_id}/approval` | APPROVED / REJECTED / NEEDS_REVIEW |
| `GET /pages/{page_id}/annotations` | append-only correction log |
| `POST /annotations/export` | training records for approved panels only |
| `POST /pages/{page_id}/detect-region` | re-run detection on a drawn region, optionally create panels |
| `GET /assets` | approved timeline-ready assets |
| `GET /panels/{panel_id}/asset` | the approved crop bytes |

The existing `/api/projects/{id}/detect-panels` accepts `engine: "cie" | "legacy"`, `detector`
and `replace`, and keeps `legacy` as the default so nothing else changes. A CIE run is a normal
`PANEL_DETECTION` job (progress, cancel, retry, undo) written into ordinary `PanelRecord`s.

Assets contain: crop path/url, crop mode, alpha, page reference, reading order, dimensions,
default duration (4 s), default camera metadata, voiceover slot and transition metadata. The video
stage keeps working unchanged; it reads the approved crop file.

The render service enforces the approval gate for CIE projects: if any non-excluded panel is still
`DETECTED`/`NEEDS_REVIEW`, rendering stops with a message naming the panels. Approve them in the CIE
block (*Approve* for the selected panel, *Approve auto candidates* for the QA candidates) before
rendering. Projects without CIE metadata keep the old behaviour.

---

## 9. Training and annotations

* Annotation schema: page record, panel bbox + polygon, reading order, panel kind, borderless,
  overlapping, ambiguous-boundary flag, crop mode, approved flag
  (`engine/comic_intelligence/training.py::annotation_schema`).
* `python tools/cie_export_dataset.py <project_id> <out_dir>` writes:
  * `annotations.json` — COCO detection/segmentation records;
  * `tiles/images/*.png` + `labels.json` — 1920×3840 windows scaled to 512×1024, the exact format
    `scripts/panel_truth/train_detector.py` already consumes.
* Only `APPROVED`/`CONFIRMED` panels are exported; pages with `FAILED` QA are skipped. Unverified
  edits never enter a dataset.
* Fine-tuning stays with the existing script (RT-DETRv2-R18, Apache-2.0). Do not start a large
  training run until the benchmark shows a class the current model fails; chapter 928 already
  reaches 0.91 F1, so the next useful data is borderless/Irregular layouts, not more webtoon pages.

---

## 10. Configuration

| Variable | Meaning | Default |
|---|---|---|
| `PANELFLOW_CIE_MAX_ANALYSIS_SIDE` | preview bound | 4096 |
| `PANELFLOW_CIE_GUTTER_TOLERANCE` | colour distance counted as plain gutter | 10 |
| `PANELFLOW_CIE_MIN_GUTTER_PX` | minimum gutter thickness | 10 |
| `PANELFLOW_CIE_AUTO_APPROVE_MIN` | QA auto-approval score | 0.72 |
| `PANELFLOW_CIE_REVIEW_MIN` | below this a panel fails | 0.42 |
| `PANELFLOW_CIE_SAM_CHECKPOINT` | optional SAM 2.1 checkpoint | unset |
| `PANELFLOW_CIE_SEGMENTATION` | `sam2` to refine low-confidence boundaries | off |

Detection also accepts `detector="auto|classical|rtdetr"` per request. `auto` uses the installed
RT-DETR model and says so in the page record; if the model is missing it falls back to classical
**with a recorded warning**, never silently.

---

## 11. Automated tests

```powershell
.venv\Scripts\python.exe -m pytest tests/unit/test_comic_intelligence.py `
  tests/unit/test_comic_intelligence_api.py tests/unit/test_comic_intelligence_pipeline.py `
  tests/unit/test_comic_intelligence_segmentation.py -q
npx tsx --tsconfig apps/desktop/tsconfig.json --test "apps/desktop/src/features/stages/panels/__tests__/*.test.tsx"
```

Coverage: ingestion (3 formats, EXIF mapping, tall preview), detection (grid, borderless,
multi-column, inset), cross-page strip panel, tiling seam join/refusal, reading order (bands,
LTR/RTL, containment), rect pixel proof, polygon alpha proof, canvas placement, QA duplicates +
bubble damage + uncovered artwork, annotation gate, API detect/extract/approve/assets/undo,
`panel.shape` reversibility, dataset export gate, and the frontend polygon editor (polygon drawn,
4 vertex handles, approve action calls the engine).

At the time of writing: **26 engine/segmentation tests**, **2 pipeline tests**, **7 API tests** pass;
the existing panel stage suite passes (63 tests); and the targeted Python regression run is
359 passed / 6 pre-existing failures in unrelated modules (`engine/render/compiler.py` missing
`logger`, narration mapper tests). Those files were not modified by this work.

---

## 12. Known limitations and next improvements

1. **Precision is 0.86, not 0.95.** The remaining errors are 1 merged crop, 2 split panels, the
   chapter cover/outro (not in the story truth) and a handful of panels in one dense sequence
   around the 21 500–29 000 px band. The editor's QA reasons point at them; do not read the report
   as "all approved".
2. **IoU ≥ 0.90 is measured as mean IoU 0.91**, but per-panel boundary target 0.90 for every
   standard panel is not met; the truth labels themselves are ±40 px, so treat 0.95 mean IoU as
   the realistic ceiling with this truth set. A pixel-accurate truth pass is the next measurement
   improvement.
3. **Classical fallback is weak on real dense webtoon art** (F1 0.43). It is excellent on clean
   layouts and is the geometry authority, but without the learned weights a chapter will need more
   manual review. The engine says which detector ran.
4. **SAM is an interface, not a measured win.** No SAM checkpoint is installed, so no SAM accuracy
   or VRAM number is claimed. The safety gate (refuse masks that cut the layout box) is tested with
   a fake segmenter.
5. **Borderless and diagonal boundaries**: polygons are produced from a content trace only when it
   is convex-ish and keeps ≥ 88% of the box. Highly concave artwork boundaries stay rectangular;
   safe, but not the final polygon.
6. **OCR is still the existing provider.** Korean text accuracy is not improved by this work;
   PaddleOCR is the documented next step.
7. **Video integration is an asset contract**, not a new renderer. The renderer already consumes
   panel crops; the new `/assets` endpoint supplies order, alpha and default motion metadata but
   the storyboard does not yet apply the asset metadata automatically.
8. **Panels crossing page files** are stored on their starting page with a box that runs past the
   page height (the crop stitches both files). The numeric box editor validates against the page
   height, so such a panel should be edited on the canvas rather than by typing a taller box.
9. **Windows SAM/CUDA** may need WSL per Meta's instructions; not tested here.
