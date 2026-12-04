# PanelFlow Studio — Universal Web AI Frontier Bridge

A zero-cost, zero-VRAM hybrid architecture that leverages frontier-tier consumer AI browser sessions (**ChatGPT**, **Google Gemini**, **Meta AI**, and **Google Flow / VideoFX**) directly into PanelFlow Studio's creative engines.

---

## 1. Architectural Overview

```mermaid
flowchart TD
    subgraph PanelFlow_Studio ["PanelFlow Studio (:8765)"]
        UI["Dedicated Web AI Bridge Screen"]
        NLE["ChronoFlow NLE Video Studio"]
        SD["Script Director Studio"]
        TEAM["Studio Team (Backend.WEB_BRIDGE)"]
        JUDGE["WebBridgeVisionJudge (Anatomy Review)"]
        REEL["tools/reels/frontier_reel.py"]
        
        Router["/api/browser-bridge Router"]
        StateManager["BridgeStateManager (In-Memory Bus)"]
        
        UI --> Router
        NLE --> Router
        SD --> Router
        TEAM --> Router
        JUDGE --> Router
        REEL --> Router
        Router <--> StateManager
    end

    subgraph Native_Host ["Windows Native Messaging Host"]
        HostProc["com.panelflow.studio.bridge (Python Daemon)"]
        StateManager <-->|Framed JSON Pipe (stdio)| HostProc
    end

    subgraph Chrome_Extension ["Chrome Manifest V3 Extension"]
        SW["Service Worker (Session & Tab Manager)"]
        HostProc <-->|chrome.runtime.connectNative| SW
        SW <-->|HTTP Polling Fallback| Router
        
        subgraph Active_Tabs ["Target Browser Tabs"]
            TabMeta["Meta AI (Imagine)"]
            TabGPT["ChatGPT (GPT-4o, DALL-E)"]
            TabGemini["Google Gemini (Imagen 3)"]
            TabFlow["Google Flow / VideoFX (Veo)"]
        end
        
        SW -->|Content Script Injection| TabMeta
        SW -->|Content Script Injection| TabGPT
        SW -->|Content Script Injection| TabGemini
        SW -->|Content Script Injection| TabFlow
    end
```

---

## 2. Supported Modalities & Portals

| Modality | Capabilities | Supported Portals | Zero-Cost Mechanisms |
| :--- | :--- | :--- | :--- |
| **🎨 Art & Image** | Text-to-Image (16:9, 9:16, 1:1), prompt styling, high-res canvas/DOM extraction | Meta AI, ChatGPT (DALL-E 3), Google Gemini (Imagen 3) | Session-authenticated `fetch()` and HTML5 Canvas extraction |
| **🎥 Video Gen** | Text-to-Video, Camera motion steering, direct ChronoFlow timeline placement | Google Flow / VideoFX (`labs.google/fx/tools/video-fx`) | In-page `blob:` URL fetch, chunked Base64 relay, automated MP4 file saving |
| **📝 Script & Text** | Episodic scripts, narrative breakdowns, multi-turn continuity | ChatGPT, Google Gemini, Meta AI | Real-time DOM stream tracking, stabilization detection, multi-turn element parsing |
| **🔍 Vision Review** | Anatomy inspection (fingers, extra limbs), lighting, stray text | ChatGPT, Google Gemini | Simulated clipboard `paste` (`DataTransfer` File payload) into chat input |

---

## 3. Subsystem Integrations

### A. Studio Team Brain Layer (`engine/studio_team/backends/web_bridge.py`)
- Registered as `Backend.WEB_BRIDGE = "web_bridge"` in `engine/studio_team/schemas.py`.
- Enables Studio Team roles (Writer, Director, Critic, Producer) to dispatch complex reasoning tasks to active frontier browser sessions.
- Automatically records **$0.00** in the Studio Team token ledger.

### B. Script Director Frontier Collaboration (`engine/script_director/frontier.py`)
- Direct integration via `generate_frontier_treatment` and `generate_frontier_screenplay`.
- Supports toggle in Desktop Script Director UI: `⚡ Frontier AI (Zero VRAM)`.
- If browser tab is unavailable, falls back cleanly to local synthesizer without crashing.

### C. Frontier Anatomy Review Judge (`engine/original/judges.py`)
- `WebBridgeVisionJudge` implements the PanelFlow `Judge` protocol.
- Enabled via `REEL_ANATOMY_FRONTIER=1` in the Shorts and Reels production pipeline.
- Cross-checks comic panels against local vision judges without consuming GPU VRAM.

### D. Frontier Vertical Reels Pipeline (`tools/reels/frontier_reel.py`)
- Fully autonomous 9:16 vertical Short creation tool:
  ```powershell
  .venv\Scripts\python.exe tools\reels\frontier_reel.py --prompt "A terrified young boy runs through neon alleyways" --provider chatgpt --scenes 3
  ```
- Generates beat sheet, animates visual clips, creates animated `.ass` subtitles, and composites final 1080×1920 MP4.

---

## 4. REST API Reference

All endpoints are hosted on the primary PanelFlow Engine (`http://127.0.0.1:8765`):

- `GET /api/browser-bridge/status`: Connection health, native host status, open tabs, and staged prompts.
- `POST /api/browser-bridge/open-tab`: Command extension to open or focus a portal tab (`{ "provider_id": "google_flow" }`).
- `POST /api/browser-bridge/execute-automated`: Run automated image generation.
- `POST /api/browser-bridge/execute-video`: Run automated generative video creation on Google Flow.
- `POST /api/browser-bridge/execute-text`: Run automated text/screenplay generation.
- `POST /api/browser-bridge/inspect-image`: Run multimodal vision critique.
- `GET /api/browser-bridge/poll-commands`: Polled by extension for pending commands.
- `POST /api/browser-bridge/command-step`: Report live execution steps to automation terminal.
- `POST /api/browser-bridge/command-result`: Ingest scraped assets, text, or video blobs into database.
- `GET /api/browser-bridge/recent-assets`: List extracted web AI media.

---

## 5. Testing & Verification

Run the dedicated test suite:
```powershell
.venv\Scripts\python.exe -m pytest tests/unit/test_universal_browser_bridge.py -p no:cacheprovider
```
Run desktop TypeScript type check:
```powershell
cd apps\desktop; npx tsc --noEmit -p .
```
Both test suites pass with **0 errors**.
