/**
 * Content Script for PanelFlow Universal Browser Bridge
 * Injected into AI Provider domains (e.g. meta.ai)
 */

import { providerRegistry } from "../providers";
import {
  cancelYouTubeUpload,
  detectYouTubeChannel,
  executeYouTubeUpload,
} from "./youtube_uploader";
import { inspectPageState } from "./page_inspector";
import type {
  ImageCandidate,
  NativeHostMessage,
  PreparedPrompt,
  ProviderId,
  YouTubeUploadTask,
} from "../shared/types";

(() => {
  if ((window as any).__PANELFLOW_CS_LOADED__) {
    return;
  }
  (window as any).__PANELFLOW_CS_LOADED__ = true;

  const currentUrl = window.location.href;
  const isYouTube =
    currentUrl.includes("studio.youtube.com") || currentUrl.includes("www.youtube.com");
  const activeAdapter = providerRegistry.findByUrl(currentUrl);

  if (!activeAdapter && !isYouTube) {
    return;
  }

  let stagedPromptCache: PreparedPrompt | null = null;

  // Relay passive API completion events from MAIN-world net_interceptor.js to adapters
  const netEventsBuffer: any[] = [];
  (window as any).__PANELFLOW_NET_EVENTS__ = netEventsBuffer;
  window.addEventListener("message", (event: MessageEvent) => {
    if (event.source !== window || !event.data || event.data.source !== "panelflow-net") return;
    if (event.data.type === "API_RESPONSE") {
      netEventsBuffer.push(event.data);
      if (netEventsBuffer.length > 25) netEventsBuffer.shift();
      window.dispatchEvent(new CustomEvent("panelflow-api-response", { detail: event.data }));
    }
  });

  // Mount non-intrusive Floating Assistive Pill
  function mountAssistiveHUD() {
    if (document.getElementById("panelflow-bridge-hud")) {
      return;
    }

    const container = document.createElement("div");
    container.id = "panelflow-bridge-hud";
    container.style.position = "fixed";
    container.style.bottom = "12px";
    container.style.left = "12px";
    container.style.zIndex = "999999";
    container.style.fontFamily = "system-ui, -apple-system, sans-serif";
    container.style.fontSize = "13px";

    const shadow = container.attachShadow({ mode: "open" });

    const style = document.createElement("style");
    style.textContent = `
      .hud-pill {
        display: flex;
        align-items: center;
        gap: 8px;
        background: rgba(15, 23, 42, 0.92);
        color: #f8fafc;
        padding: 8px 14px;
        border-radius: 9999px;
        box-shadow: 0 4px 14px rgba(0,0,0,0.35);
        backdrop-filter: blur(8px);
        border: 1px solid rgba(255,255,255,0.1);
        user-select: none;
        transition: transform 0.15s ease, background 0.2s ease;
      }
      .hud-pill:hover {
        transform: translateY(-2px);
        background: rgba(30, 41, 59, 0.98);
      }
      .status-dot {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background-color: #22c55e;
        box-shadow: 0 0 8px #22c55e;
      }
      .hud-btn {
        background: #3b82f6;
        color: white;
        border: none;
        border-radius: 6px;
        padding: 4px 10px;
        font-size: 11px;
        font-weight: 600;
        cursor: pointer;
        transition: background 0.15s ease;
      }
      .hud-btn:hover {
        background: #2563eb;
      }
      .hud-btn-stage {
        background: #8b5cf6;
        animation: pulse 1.8s infinite;
      }
      @keyframes pulse {
        0%, 100% { opacity: 1; }
        50% { opacity: 0.7; }
      }
    `;

    const pill = document.createElement("div");
    pill.className = "hud-pill";

    const dot = document.createElement("div");
    dot.className = "status-dot";

    const label = document.createElement("span");
    label.textContent = "PanelFlow Bridge";

    const stageBtn = document.createElement("button");
    stageBtn.className = "hud-btn hud-btn-stage";
    stageBtn.style.display = "none";
    stageBtn.textContent = "Stage Stored Prompt";
    stageBtn.onclick = () => {
      if (stagedPromptCache && activeAdapter) {
        activeAdapter.stagePrompt(document, stagedPromptCache);
        stageBtn.style.display = "none";
      }
    };

    pill.appendChild(dot);
    pill.appendChild(label);
    pill.appendChild(stageBtn);

    shadow.appendChild(style);
    shadow.appendChild(pill);
    document.body.appendChild(container);

    return { pill, dot, label, stageBtn };
  }

  const hud = mountAssistiveHUD();

  // Dedicated YouTube Studio branch (keeps AI provider code completely untouched)
  if (!activeAdapter && isYouTube) {
    if (hud?.label) {
      hud.label.textContent = currentUrl.includes("studio.youtube.com")
        ? "PanelFlow · YT Studio Ready"
        : "PanelFlow · YouTube";
    }

    chrome.runtime.onMessage.addListener((message: NativeHostMessage, _sender, sendResponse) => {
      if (message.type === "GET_STATUS") {
        const ch = detectYouTubeChannel(document);
        sendResponse({
          providerId: "youtube_studio",
          name: "YouTube Studio",
          isOpen: true,
          authState: ch.isAuthenticated ? "authenticated" : "unauthenticated",
          channelInfo: ch,
        });
        return false;
      }

      if (message.type === "YOUTUBE_DETECT_CHANNEL") {
        sendResponse({ success: true, channel: detectYouTubeChannel(document) });
        return false;
      }

      if (message.type === "INSPECT_PAGE_STATE") {
        const maxControls = Number((message.payload as any)?.maxControls || 120);
        sendResponse({ success: true, snapshot: inspectPageState(document, maxControls) });
        return false;
      }

      if (message.type === "CANCEL_EXECUTION") {
        const cid = (message.payload as any)?.command_id;
        cancelYouTubeUpload(cid);
        if (hud?.label) hud.label.textContent = "YT Upload Cancelled";
        sendResponse({ success: true });
        return false;
      }

      if (message.type === "EXECUTE_YOUTUBE_UPLOAD") {
        const task = message.payload as YouTubeUploadTask;
        executeYouTubeUpload(document, task, (step) => {
          if (hud?.label) hud.label.textContent = step;
          if (task.id) {
            chrome.runtime.sendMessage({
              type: "EXECUTION_STEP",
              payload: { command_id: task.id, step, status: "RUNNING" },
            });
          }
        }).then((result) => {
          if (hud?.label) {
            hud.label.textContent = result.success
              ? "YT Uploaded ✓"
              : result.needsNavigation
              ? "Switching channel..."
              : "YT Upload Failed";
          }
          sendResponse(result);
        });
        return true;
      }
    });
    return;
  }

  if (!activeAdapter) return;

  // Handle Image Import Trigger
  async function handleImageImport(candidate: ImageCandidate) {
    let base64Data: string | undefined = undefined;
    let mimeType = "image/png";

    try {
      // Fetch image bytes within the authenticated page session
      const response = await fetch(candidate.sourceUrl);
      if (response.ok) {
        const blob = await response.blob();
        mimeType = blob.type || "image/png";
        base64Data = await new Promise<string>((resolve, reject) => {
          const reader = new FileReader();
          reader.onloadend = () => {
            const res = reader.result as string;
            // Strip data:image/...;base64,
            const commaIndex = res.indexOf(",");
            resolve(commaIndex >= 0 ? res.slice(commaIndex + 1) : res);
          };
          reader.onerror = reject;
          reader.readAsDataURL(blob);
        });
      }
    } catch {
      // Fallback: URL will be fetched via extension or engine staging
    }

    candidate.dataBase64 = base64Data;
    candidate.mimeType = mimeType;
    if (stagedPromptCache) {
      candidate.prompt = stagedPromptCache.engineeredPrompt || stagedPromptCache.rawPrompt;
      candidate.projectId = stagedPromptCache.projectId;
      candidate.panelId = stagedPromptCache.panelId;
    }

    chrome.runtime.sendMessage({
      type: "IMPORT_IMAGE",
      payload: candidate,
    });
  }

  // Set up debounced/idle DOM observer for candidate images and UI overlays (prevents layout thrashing freeze)
  let overlayTimer: ReturnType<typeof setTimeout> | null = null;
  const scheduleOverlayMount = () => {
    if (overlayTimer) return;
    overlayTimer = setTimeout(() => {
      overlayTimer = null;
      const run = () => activeAdapter.mountOverlayUI(document, handleImageImport);
      if (typeof (window as any).requestIdleCallback === "function") {
        (window as any).requestIdleCallback(run, { timeout: 500 });
      } else {
        run();
      }
    }, 450);
  };

  const observer = new MutationObserver((mutations) => {
    // Ignore mutations triggered solely by PanelFlow's own badges/HUD
    const hasNonOverlayMutation = mutations.some((m) => {
      const target = m.target as HTMLElement | null;
      if (target?.closest?.("#panelflow-bridge-hud, .panelflow-import-badge")) return false;
      for (const node of Array.from(m.addedNodes)) {
        const el = node as HTMLElement | null;
        if (el?.classList?.contains?.("panelflow-import-badge") || el?.id === "panelflow-bridge-hud") {
          return false;
        }
      }
      return true;
    });
    if (hasNonOverlayMutation) {
      scheduleOverlayMount();
    }
  });

  observer.observe(document.body, {
    childList: true,
    subtree: true,
  });

  // Listen for messages from background service worker
  chrome.runtime.onMessage.addListener((message: NativeHostMessage, _sender, sendResponse) => {
    if (message.type === "STAGE_PROMPT") {
      const prompt = message.payload as PreparedPrompt;
      stagedPromptCache = prompt;

      activeAdapter.stagePrompt(document, prompt).then((res) => {
        if (hud && hud.stageBtn) {
          hud.stageBtn.style.display = res.success ? "none" : "inline-block";
        }
        sendResponse(res);
      });
      return true; // Keep message channel open for async response
    }

    if (message.type === "TEST_SELECTORS") {
      const payload = (message.payload || {}) as { customSelectors?: any };
      const testRes = activeAdapter.testSelectors(document, payload.customSelectors);
      sendResponse({ success: true, ...testRes });
      return false;
    }

    if (message.type === "INSPECT_PAGE_STATE") {
      const maxControls = Number((message.payload as any)?.maxControls || 120);
      sendResponse({ success: true, snapshot: inspectPageState(document, maxControls) });
      return false;
    }

    if (message.type === "EXECUTE_AUTOMATED") {
      const prompt = message.payload as PreparedPrompt;
      stagedPromptCache = prompt;
      activeAdapter
        .executeGeneration(document, prompt, (step) => {
          if (hud && hud.label) {
            hud.label.textContent = step;
          }
          // Relay live step to service worker -> native host / engine
          if (prompt.id) {
            chrome.runtime.sendMessage({
              type: "EXECUTION_STEP",
              payload: {
                command_id: prompt.id,
                step,
                status: "RUNNING",
              },
            });
          }
        })
        .then((result) => {
          if (hud && hud.label) {
            hud.label.textContent = result.success ? "Done ✓" : "Failed";
          }
          sendResponse(result);
        });
      return true;
    }

    if (message.type === "EXECUTE_VISION_INSPECT") {
      const prompt = message.payload as PreparedPrompt;
      stagedPromptCache = prompt;
      activeAdapter
        .executeVisionInspection(document, prompt, (step) => {
          if (hud && hud.label) {
            hud.label.textContent = step;
          }
          if (prompt.id) {
            chrome.runtime.sendMessage({
              type: "EXECUTION_STEP",
              payload: {
                command_id: prompt.id,
                step,
                status: "RUNNING",
              },
            });
          }
        })
        .then((result) => {
          if (hud && hud.label) {
            hud.label.textContent = result.success ? `Verdict: ${result.verdict}` : "Inspection Failed";
          }
          sendResponse(result);
        });
      return true;
    }

    if (message.type === "EXECUTE_TEXT_AUTOMATED") {
      const prompt = message.payload as PreparedPrompt;
      stagedPromptCache = prompt;
      activeAdapter
        .executeTextGeneration(document, prompt, (step) => {
          if (hud && hud.label) {
            hud.label.textContent = step;
          }
          if (prompt.id) {
            chrome.runtime.sendMessage({
              type: "EXECUTION_STEP",
              payload: {
                command_id: prompt.id,
                step,
                status: "RUNNING",
              },
            });
          }
        })
        .then((result) => {
          if (hud && hud.label) {
            hud.label.textContent = result.success ? "Text Ready ✓" : "Failed";
          }
          sendResponse(result);
        });
      return true;
    }

    if (message.type === "EXECUTE_VIDEO_AUTOMATED") {
      const prompt = message.payload as PreparedPrompt;
      stagedPromptCache = prompt;
      activeAdapter
        .executeVideoGeneration(document, prompt, (step) => {
          if (hud && hud.label) {
            hud.label.textContent = step;
          }
          if (prompt.id) {
            chrome.runtime.sendMessage({
              type: "EXECUTION_STEP",
              payload: {
                command_id: prompt.id,
                step,
                status: "RUNNING",
              },
            });
          }
        })
        .then((result) => {
          if (hud && hud.label) {
            hud.label.textContent = result.success ? "Video Ready ✓" : "Failed";
          }
          sendResponse(result);
        });
      return true;
    }

    if (message.type === "CANCEL_EXECUTION") {
      const cid = (message.payload as any)?.command_id;
      const stoppedDom = activeAdapter.cancelExecution(document, cid);
      if (hud && hud.label) {
        hud.label.textContent = "Stopped ⏹️";
      }
      sendResponse({ success: true, stoppedDom });
      return false;
    }

    if (message.type === "GET_STATUS") {
      const authState = activeAdapter.checkAuthStatus(document);
      const isGenerating = activeAdapter.isGenerating(document);
      sendResponse({
        providerId: activeAdapter.id,
        name: activeAdapter.name,
        isOpen: true,
        authState,
        isGenerating,
        capabilities: activeAdapter.capabilities,
      });
      return false;
    }
  });

  // Initial check
  activeAdapter.mountOverlayUI(document, handleImageImport);
})();
