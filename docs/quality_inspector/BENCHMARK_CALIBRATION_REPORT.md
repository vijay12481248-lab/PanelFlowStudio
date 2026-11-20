# AI Visual Quality Inspector — Reliability & Calibration Benchmark Report

> **WARNING - STALE NUMBERS.** The figures in this report (recall 2/4, FPR 19.6%, gate FAIL) were measured at 16:23:46 on 2026-11-20, **BEFORE the people-count fix**
> (`topology.py` / `image_inspector.py` `count_known`, `tests/unit/test_inspector_people_count.py`), although that fix is in the same commit. They do **not** describe the
> current inspector. The people-count fix is meant to remove the handshake/hug false positives that make up much of the 10 flagged clean pictures; its effect is
> **unmeasured**. The benchmark is re-run on real pictures in the landing run (Task 3 of the studio-team plan A) and this report is regenerated then.

- **Date**: 2026-11-20 16:23:46
- **Dataset**: `tests/data/anatomy_labels.json` (65 labelled pictures: 14 with a labelled defect, 51 clean, 0 unverified), agent-labelled, small
- **VLM enabled in this run**: `True`
- **Labelled people count given to the inspector**: `False`

## 1. Executive Performance Summary

| Metric | Target | Measured | Verdict |
|---|---|---|---|
| **Recall on gated kinds** (extra_hands, duplicate_object) | &ge; 90% | **2/4** | ❌ FAIL |
| **False Positive Rate (FPR)** | &lt; 2% on clean pictures | **19.6%** (10/51) | ❌ FAIL |
| **Unverified pictures** (a stage did not run) | 0 | **0** | ✅ none |
| **Mean latency per picture** | informational | **14127 ms** | n/a |

## 2. Image Confusion Matrix & Ground-Truth Evaluation

A hit is a defect of the expected kind. Minor (suspected) flags are listed in the breakdown but do not count as detections.

```
               Defective (Actual)    Clean (Actual)
Detected (Pos)        2                   10        
Clean    (Neg)        12                  41        
Unverified            (counted apart)             0
```

- Overall recall (any labelled kind): **14.3%** (2/14)
- Recall by kind: `duplicate_object` 0%, `extra_hands` 100%, `merged_bodies` 0%, `pose_missing` 0%, `stray_text` 0%
- Gate: **FAIL**

## 3. Video Temporal Consistency Benchmark

One clip, `bench_cpu.mp4` (150 frames, 5.0 s), inspected on CPU in 18.48 s. **It measures false alarms on one clean clip only; there is no labelled defective video, so video recall is UNMEASURED.**

| Video metric | Measured |
|---|---|
| Temporal defects found | 0 |
| Score / status | 100.0 / `PASS` |
| Stages that did not run | none |

## 4. Detailed Sample Breakdown

| Sample ID | Expected | Detected (incl. minor) | Score | Status | Incomplete |
|---|---|---|---|---|---|
| `klein/cross_legged/101` | extra_hands | extra_hands | 72.4 | `RETRY` |  |
| `klein/cross_legged/102` | pose_missing|hands_on_knees | None | 100.0 | `PASS` |  |
| `klein/cross_legged/103` | extra_hands | extra_hands | 72.4 | `RETRY` |  |
| `klein/cross_legged/104` | pose_missing|hands_on_knees | pose_missing | 94.8 | `PASS` |  |
| `klein/high_kick/101` | Clean | None | 100.0 | `PASS` |  |
| `klein/high_kick/102` | Clean | None | 100.0 | `PASS` |  |
| `klein/high_kick/103` | Clean | stray_text | 94.8 | `PASS` |  |
| `klein/high_kick/104` | Clean | stray_text | 94.8 | `PASS` |  |
| `klein/running/101` | Clean | stray_text | 94.8 | `PASS` |  |
| `klein/running/102` | Clean | None | 100.0 | `PASS` |  |
| `klein/running/103` | Clean | None | 100.0 | `PASS` |  |
| `klein/running/104` | Clean | stray_text | 94.8 | `PASS` |  |
| `klein/tie_shoe/101` | Clean | stray_text | 94.8 | `PASS` |  |
| `klein/tie_shoe/102` | Clean | stray_text | 94.8 | `PASS` |  |
| `klein/tie_shoe/103` | Clean | None | 100.0 | `PASS` |  |
| `klein/tie_shoe/104` | Clean | None | 100.0 | `PASS` |  |
| `klein/sword_overhead/101` | duplicate_object | duplicate_object, pose_missing | 89.6 | `PASS` |  |
| `klein/sword_overhead/102` | pose_missing|two_hands | duplicate_object | 94.8 | `PASS` |  |
| `klein/sword_overhead/103` | duplicate_object, pose_missing|two_hands | duplicate_object, stray_text, pose_missing | 84.4 | `RETRY` |  |
| `klein/sword_overhead/104` | Clean | duplicate_object, stray_text | 89.6 | `PASS` |  |
| `klein/handshake/101` | Clean | extra_head | 84.2 | `RETRY` |  |
| `klein/handshake/102` | Clean | extra_head, duplicate_object | 79.0 | `RETRY` |  |
| `klein/handshake/103` | Clean | duplicate_object | 94.8 | `PASS` |  |
| `klein/handshake/104` | Clean | extra_head, stray_text | 79.0 | `RETRY` |  |
| `klein/hug/101` | Clean | extra_limbs, stray_text | 87.7 | `PASS` |  |
| `klein/hug/102` | Clean | None | 100.0 | `PASS` |  |
| `klein/hug/103` | Clean | extra_limbs, stray_text | 86.5 | `PASS` |  |
| `klein/hug/104` | Clean | extra_limbs | 92.8 | `PASS` |  |
| `klein/fingers/101` | Clean | None | 100.0 | `PASS` |  |
| `klein/fingers/102` | Clean | None | 100.0 | `PASS` |  |
| `klein/fingers/103` | Clean | None | 100.0 | `PASS` |  |
| `klein/fingers/104` | Clean | stray_text | 94.8 | `PASS` |  |
| `zimage/cross_legged/101` | pose_missing|hands_on_knees | pose_missing | 94.8 | `PASS` |  |
| `zimage/cross_legged/102` | pose_missing|hands_on_knees | pose_missing | 94.8 | `PASS` |  |
| `zimage/cross_legged/103` | pose_missing|hands_on_knees | pose_missing | 94.8 | `PASS` |  |
| `zimage/cross_legged/104` | pose_missing|hands_on_knees | pose_missing | 94.8 | `PASS` |  |
| `zimage/high_kick/101` | Clean | None | 100.0 | `PASS` |  |
| `zimage/high_kick/102` | Clean | None | 100.0 | `PASS` |  |
| `zimage/high_kick/103` | Clean | None | 100.0 | `PASS` |  |
| `zimage/high_kick/104` | Clean | None | 100.0 | `PASS` |  |
| `zimage/running/101` | Clean | None | 100.0 | `PASS` |  |
| `zimage/running/102` | Clean | None | 100.0 | `PASS` |  |
| `zimage/running/103` | Clean | None | 100.0 | `PASS` |  |
| `zimage/running/104` | Clean | None | 100.0 | `PASS` |  |
| `zimage/tie_shoe/101` | Clean | None | 100.0 | `PASS` |  |
| `zimage/tie_shoe/102` | Clean | duplicate_object | 94.8 | `PASS` |  |
| `zimage/tie_shoe/103` | Clean | None | 100.0 | `PASS` |  |
| `zimage/tie_shoe/104` | Clean | None | 100.0 | `PASS` |  |
| `zimage/sword_overhead/101` | Clean | duplicate_object | 94.8 | `PASS` |  |
| `zimage/sword_overhead/102` | Clean | duplicate_object | 94.8 | `PASS` |  |
| `zimage/sword_overhead/103` | Clean | stray_text, duplicate_object | 89.6 | `PASS` |  |
| `zimage/sword_overhead/104` | Clean | stray_text, duplicate_object | 89.6 | `PASS` |  |
| `zimage/handshake/101` | Clean | extra_head | 84.2 | `RETRY` |  |
| `zimage/handshake/102` | Clean | extra_head | 84.2 | `RETRY` |  |
| `zimage/handshake/103` | Clean | None | 100.0 | `PASS` |  |
| `zimage/handshake/104` | Clean | extra_head | 84.2 | `RETRY` |  |
| `zimage/hug/101` | merged_bodies | extra_limbs, extra_limbs | 85.1 | `PASS` |  |
| `zimage/hug/102` | Clean | None | 100.0 | `PASS` |  |
| `zimage/hug/103` | merged_bodies | merged_bodies | 94.8 | `PASS` |  |
| `zimage/hug/104` | Clean | extra_limbs | 91.5 | `PASS` |  |
| `zimage/fingers/101` | Clean | None | 100.0 | `PASS` |  |
| `zimage/fingers/102` | Clean | None | 100.0 | `PASS` |  |
| `zimage/fingers/103` | Clean | None | 100.0 | `PASS` |  |
| `zimage/fingers/104` | Clean | None | 100.0 | `PASS` |  |
| `owner/owner_hug_00084.png` | stray_text | extra_limbs, stray_text, duplicate_object | 79.7 | `RETRY` |  |

## 5. Architectural Verification & Commercial Monetization
- Face stage: YuNet and SFace (Apache 2.0); pose: DWPose (Apache 2.0, ONNX); inpaint checkpoint: Animagine XL (CreativeML Open RAIL++-M). InsightFace antelopev2 and Qwen Image 2.1 are not used (non-commercial).
- The CPU stage runs in ONNX Runtime / OpenCV on CPU (no GPU memory). The VLM stage uses Ollama and does use GPU memory.
- Source assets are never mutated; repaired images and videos are written to new UUID-tagged files.