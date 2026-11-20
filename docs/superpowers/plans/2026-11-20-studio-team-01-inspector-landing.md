# Inspector Landing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the picture check trustworthy enough to gate monetised uploads: verify and commit the 2026-11-20 audit fixes already in the working tree, and stop inpainted repairs from being treated as finished work without owner review.

**Architecture:** The audit fixes (fail-loud decisions, honest benchmark, tile localisation, strict repair acceptance) already exist uncommitted. This plan proves them with tests and a real run, commits only inspector-related files, then adds one safety rule on `RepairResult`.

**Tech Stack:** Python 3.14 (`.venv\Scripts\python.exe`), pytest, existing `engine/inspector/`, `engine/original/anatomy/`.

**Spec:** `docs/superpowers/specs/2026-11-20-studio-team-agents-design.md` (section 9, first step of P1); evidence in `docs/quality_inspector/AUDIT_2026-11-20.md`.

## Global Constraints

- Tests: `.venv\Scripts\python.exe -m pytest <paths> -p no:cacheprovider`.
- Verify on real data: say plainly what was not verified; do not grade the work from tests alone.
- Commit per milestone; do not commit unrelated files other work left in the tree (`engine/comfyui/*`, `engine/api/routers/original.py`, `engine/api/routers/video_watermark.py`, `engine/chronoflow/vault/*`, `engine/original/animate.py`, `engine/system/setup.py`, `engine/video/watermark/flow_inpainter.py`, `tests/unit/test_challenger_s3_reference_validation.py`, `tests/unit/test_original_series.py`, the `wan_animate_2` / `download_wan_animate2` files).
- A model download needs the owner's approval with exact file, size and source first. Do not download an inpaint model in this plan.

## Review Focus

- A picture whose inspection was incomplete (weights missing, judge down) must never read as PASS or `publishable`.
- A repair that removes the original defect but is an inpaint must not be reported publishable.
- A redraw that resolves the defect with a complete PASS must stay publishable (the rule must not block everything).
- A repair with `success=False` is never publishable whatever the strategy.
- Old saved results without the new field must still load.

---

### Task 1: Verify and land the audit fixes

**Files:**
- Modify (already edited, uncommitted): `engine/inspector/{decision,image_inspector,mask_gen,repair,schema,temporal}.py`, `engine/original/anatomy/{review,rules,tiles}.py`, `tools/inspector/calibrate_inspector.py`, `docs/quality_inspector/{CAPABILITY_MATRIX,EXECUTIVE_SUMMARY}.md`
- Create (already written, untracked): `docs/quality_inspector/AUDIT_2026-11-20.md`, `tests/unit/test_inspector_{fail_loud,calibration_honesty,localisation,repair_acceptance}.py`

**Interfaces:**
- Produces: a commit on `main` containing exactly the files above, with every inspector and anatomy unit test green.

- [ ] **Step 1: Run the inspector and anatomy suites**

Run: `.venv\Scripts\python.exe -m pytest tests/unit/test_inspector_phase0.py tests/unit/test_inspector_phase1.py tests/unit/test_inspector_phase2.py tests/unit/test_inspector_phase3.py tests/unit/test_inspector_phase4.py tests/unit/test_inspector_phase5.py tests/unit/test_inspector_phase6.py tests/unit/test_inspector_phase8.py tests/unit/test_inspector_people_count.py tests/unit/test_inspector_fail_loud.py tests/unit/test_inspector_calibration_honesty.py tests/unit/test_inspector_localisation.py tests/unit/test_inspector_repair_acceptance.py tests/unit/test_anatomy_api.py tests/unit/test_anatomy_calibrate.py -p no:cacheprovider -q`
Expected: all pass. Any failure is fixed in the source (not by weakening the test) before continuing.

- [ ] **Step 2: Scan for the fail-open pattern the audit named**

Run: `git grep -n "except Exception:\s*$" -- engine/inspector` then read each hit.
Expected: every handler either records the stage in `decision.incomplete` or re-raises. Fix any that silently pass.

- [ ] **Step 3: Review the diff for unrelated changes**

Run: `git diff --stat -- engine/inspector engine/original/anatomy tools/inspector docs/quality_inspector`
Expected: only the files listed above. `engine/inspector/topology.py` also shows as changed in the diff stat: read its diff and include it only if the change belongs to the audit fixes, otherwise leave it out and tell the owner.

- [ ] **Step 4: Commit only these files**

```bash
git add engine/inspector engine/original/anatomy tools/inspector docs/quality_inspector tests/unit/test_inspector_fail_loud.py tests/unit/test_inspector_calibration_honesty.py tests/unit/test_inspector_localisation.py tests/unit/test_inspector_repair_acceptance.py
git commit -m "fix(inspector): fail loud, honest benchmark, tile localisation, strict repair acceptance"
```
Expected: `git status --short` still lists the unrelated files from Global Constraints as modified/untracked and nothing inspector-related.

### Task 2: Inpainted repairs are never auto-approved

**Files:**
- Modify: `engine/inspector/repair.py` (`RepairResult`, lines 40-65)
- Modify: `engine/api/routers/inspector.py` (wherever a repair result is serialised: add the two fields)
- Test: `tests/unit/test_inspector_repair_publishable.py`

**Interfaces:**
- Produces: `RepairResult.owner_reviewed: bool = False` (dataclass field) and `RepairResult.publishable -> bool` (property) = `success and complete PASS and (strategy_used != "inpaint" or owner_reviewed)`. Later plans (the Quality Reviewer, Plan F) read `publishable`, not `success`.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_inspector_repair_publishable.py`. Build `RepairResult` directly with a `QualityDecision(overall_score=95, status="PASS", clean=True)`:
  - `test_redraw_success_is_publishable`: `strategy_used="redraw", success=True` -> `publishable is True`
  - `test_inpaint_success_is_not_publishable_until_reviewed`: `strategy_used="inpaint", success=True` -> `False`; with `owner_reviewed=True` -> `True`
  - `test_failed_repair_never_publishable`: `success=False` for both strategies -> `False`
  - `test_incomplete_revalidation_never_publishable`: decision with `incomplete=["vlm"]`, `status="MANUAL_REVIEW"`, `success=True` -> `False`

- [ ] **Step 2: Run to verify it fails**

Run: `.venv\Scripts\python.exe -m pytest tests/unit/test_inspector_repair_publishable.py -p no:cacheprovider -q`
Expected: FAIL (`AttributeError: ... publishable` / unexpected keyword `owner_reviewed`).

- [ ] **Step 3: Implement** the field and property on `RepairResult`; `publishable` must also require `revalidated_decision.status == "PASS" and not revalidated_decision.incomplete`.

- [ ] **Step 4: Expose both fields** in the inspector router's repair response model (find it with `git grep -n "strategy_used" engine/api/routers/inspector.py`); extend the existing router test if there is one for that response.

- [ ] **Step 5: Run the tests**

Run: `.venv\Scripts\python.exe -m pytest tests/unit/test_inspector_repair_publishable.py tests/unit/test_inspector_repair_acceptance.py tests/unit/test_inspector_phase3.py -p no:cacheprovider -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add engine/inspector/repair.py engine/api/routers/inspector.py tests/unit/test_inspector_repair_publishable.py
git commit -m "feat(inspector): inpainted repairs need owner review before they count as publishable"
```

### Task 3: Re-run on real pictures and record what was measured

**Files:**
- Modify: `docs/quality_inspector/AUDIT_2026-11-20.md` (append a "Landing run" section)

**Interfaces:**
- Consumes: ComfyUI on :8188 and Ollama `qwen3.5:9b` on :11434 running (see `AGENTS.md`); labelled pictures in `output/anatomy_labels/`.

- [ ] **Step 1: Run the honest benchmark with the VLM stage on**

Run: `.venv\Scripts\python.exe tools/inspector/calibrate_inspector.py` (add the VLM flag the script documents in its `--help`).
Expected: report prints recall on `extra_hands` + `duplicate_object` computed from the 14 labelled defects, unverified pictures counted separately.

- [ ] **Step 2: Look at the proof pictures by eye at full size** (`output/inspector_proof_2026-11-20/`) and note, per picture, whether the result is publishable.

- [ ] **Step 3: Append the numbers and the by-eye verdicts** to the audit file, including any recall below 90% as FAIL and what was not verified (video recall, repair artefacts outside the extra hands).

- [ ] **Step 4: Commit**

```bash
git add docs/quality_inspector/AUDIT_2026-11-20.md
git commit -m "docs(inspector): record landing run results"
```
