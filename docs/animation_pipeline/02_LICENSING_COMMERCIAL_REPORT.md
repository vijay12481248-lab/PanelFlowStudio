# Licensing & Commercial-Use Compliance Report

## 1. Commercial-Use Risk Classification

> **Rule:** A free tier or public GitHub repo does **not** grant commercial distribution rights. Every tool in the PanelFlow animation pipeline is classified below.

### Tier A — Safe for Commercial Games & Internal Studio Tooling (\$0 Royalties)
| Technology | License | Commercial Game Outputs? | Bundling in PanelFlow? | Obligations |
| :--- | :--- | :--- | :--- | :--- |
| **Godot Engine 4.7.2** | **MIT** | **YES** | CLI/runtime | Include MIT copyright notice in game credits / `THIRD_PARTY_NOTICES.txt` |
| **Rigby2D** | **MIT / Apache-2.0** | **YES** | **YES** | Retain copyright + license notice |
| **OpenBone** | **MIT** | **YES** | **YES** | Retain MIT notice |
| **Blender 4.x** | **GPL-3.0** | **YES** (rendered PNGs/GLBs/frames are **not** GPL-infected) | Invoke as external subprocess (`blender -b -P`) — do **not** link `bpy` into proprietary closed binaries | Keep GPL-3.0 boundary at subprocess CLI |
| **RTMPose / MMPose** | **Apache-2.0** | **YES** (code + official weights) | **YES** | Retain Apache-2.0 notice; verify any third-party fine-tuned weights |
| **MediaPipe** | **Apache-2.0** | **YES** | **YES** | Retain Apache-2.0 notice |
| **Practical-RIFE** | **MIT** | **YES** | **YES** | Retain MIT notice |
| **DragonBones** | **MIT** (runtimes) | **YES** | **YES** | Retain MIT notice |
| **OpenCV / NumPy / Pillow / PyTorch / ONNX Runtime** | **Apache-2.0 / BSD / MIT** | **YES** | **YES** | Standard attribution notices |

### Tier B — Conditional / Paid Commercial Only (Do Not Use Free Tiers for Commercial Games)
| Technology | Free Tier Restriction | Commercial Unlock Requirement | Recommendation |
| :--- | :--- | :--- | :--- |
| **Spine 2D** | Trial / Essential limits | **Every** developer/distributor using Spine Runtimes in a commercial product must hold a paid Spine Editor license | **Avoid** as default open-source backend; support only as optional import if user owns Spine |
| **Sloyd AI** | Free/Guest tier is **personal-use only** | Paid *Plus/Pro* subscription (\$15/mo) or prepaid API credits (~\$12 / 900 credits) | **Optional cloud backend**; disable by default |
| **DeepMotion** | Free tier is **non-commercial only** | Paid *Starter+* subscription (\$9–\$15/mo) or custom Enterprise API contract | **Avoid** for default pipeline; replace with local **RTMPose + Skeletal Retargeting** |

### Tier C — Web AI Providers via PanelFlow Browser Bridge (Google Flow / Gemini)
- Subject to each provider's Terms of Service (e.g., Google AI / Labs ToS for commercial output rights and rate limits).
- **Mandate**: Keep `AI Video + ChromaSprite` as an *opt-in* backend for stylized FX/cutscenes or reference motion capture (fed into local RTMPose), never the sole unverified locomotion generator.
