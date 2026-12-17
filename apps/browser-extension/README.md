# PanelFlow Studio – Universal Web AI Frontier Bridge Extension

Manifest V3 browser extension connecting PanelFlow Studio with frontier browser-based AI creative services (**ChatGPT**, **Google Gemini**, **Meta AI**, and **Google Flow / VideoFX**) with **zero subscription/API fees** and **zero GPU VRAM usage**.

---

## Capabilities

1. 🎨 **Artwork & Comic Panels**: Automated text-to-image synthesis and high-resolution extraction across Meta AI, ChatGPT (DALL-E 3), and Google Gemini (Imagen 3).
2. 🎥 **Generative Video Synthesis**: Text-to-video generation and automated MP4 blob extraction across Google Flow / VideoFX (`labs.google/fx/tools/video-fx`). Direct 1-click sequencing onto ChronoFlow NLE timeline.
3. 📝 **Screenplays, Dialogue & Beat Sheets**: Frontier reasoning and multi-scene dramatic screenwriting with ongoing multi-turn session memory via ChatGPT and Google Gemini.
4. 🔍 **Multimodal Vision Inspection**: Zero-VRAM panel review for anatomical defects (hands, fingers, extra limbs), lighting, and stray text via clipboard image attachment to ChatGPT and Gemini.
5. ⚡ **100% Automated Execution**: Auto-types prompts, triggers submission, tracks response streaming, and scrapes generated assets directly into PanelFlow Studio without manual clicks.

---

## Setup Instructions

### 1. Register Native Messaging Host (One-Time)
Run the registration script using the project's virtual environment:
```cmd
.venv\Scripts\python.exe scripts\register_native_host.py
```
This registers `com.panelflow.studio.bridge` in the Windows Registry (`HKCU\Software\Google\Chrome\NativeMessagingHosts` and Microsoft Edge).

### macOS / Linux
```bash
.venv/bin/python scripts/register_native_host.py   # installs ~/.panelflow/native_messaging host + Chrome/Chromium manifest
cd apps/browser-extension && npm install && npm run build
```
Then load unpacked (step 2 below) selecting this `apps/browser-extension` folder — or unzip
`panelflow-browser-bridge.zip` (pre-built, `manifest.json` at zip root) anywhere and select that folder.
The manifest `key` pins the extension ID to `bdamdampopknfcfmgogieplbmfoglgke`, which is the
native host's allowed origin. Browser notes: if you later install Edge, re-run the register
script to add its NativeMessagingHosts entry.

### 2. Load Extension in Google Chrome
1. Open Google Chrome and navigate to `chrome://extensions/`.
2. Turn on **Developer mode** (toggle in the top-right corner).
3. Click **Load unpacked**.
4. Select the folder:
   ```
   E:\VIJAY SEKAR\PanelFlow Studio\apps\browser-extension
   ```
5. Note: If rebuilding after edits, run:
   ```powershell
   cd apps\browser-extension; npm run build
   ```
   and click the circular **Reload** icon on the extension card in `chrome://extensions/`.

---

## Supported AI Portals & Capabilities

| Portal | URL | Capabilities | Modalities |
| :--- | :--- | :--- | :--- |
| **Google Flow / VideoFX** | `https://labs.google/fx/tools/video-fx` | Text-to-Video, Camera Motions, MP4 Blob Extraction | 🎥 Video |
| **ChatGPT / DALL-E** | `https://chatgpt.com` | Scriptwriting, Vision Critique, DALL-E 3 Art | 📝 Script · 🎨 Art · 🔍 Vision |
| **Google Gemini** | `https://gemini.google.com` | Million-Token Architecture, Imagen 3 Art, Vision Review | 📝 Script · 🎨 Art · 🔍 Vision |
| **Meta AI / Imagine** | `https://www.meta.ai` | Fast Cinematic 16:9 / 9:16 Art, Character Concepting | 🎨 Art |

---

## How to Use from PanelFlow Studio

1. **Dedicated Web AI Bridge Tab**:
   - In ChronoFlow Studio header or Tauri Desktop Create Hub (`/create/web-bridge`), click **`🌐 Web AI Bridge`**.
   - Check the connection indicators: Native Host, Extension Active, and Portal Tabs.
   - Click any portal button (`VideoFX ↗`, `ChatGPT ↗`, `Gemini ↗`, `Meta AI ↗`) to automatically launch or focus that tab.
2. **Execute Automated Tasks**:
   - Select your target modality (Art, Video, Script, or Vision).
   - Enter your prompt or select one of the built-in Hollywood / Anime presets.
   - Click **Run 100% Automated Generation**.
   - Watch the Live Automation Monitor as the extension types, clicks send, waits for completion, and automatically ingests the generated assets into your project library!
3. **Send Directly to Timelines**:
   - Extracted videos can be sent directly to the ChronoFlow NLE timeline with 1 click (**🎞️ Timeline**).
   - Extracted screenplays can be copied or routed directly into Script Director (**🎬 Send to Script Director**).
   - Extracted artwork can be inspected (**🔍 Review**) or sent to the image editor (**🖌️ Edit**).
