/**
 * Popup Script for PanelFlow Universal Browser Bridge
 */

const PROVIDER_LINKS: Array<{ id: string; label: string; url: string }> = [
  { id: "chatgpt", label: "ChatGPT / DALL-E", url: "https://chatgpt.com/" },
  { id: "claude", label: "Anthropic Claude", url: "https://claude.ai/" },
  { id: "gemini", label: "Google Gemini / Imagen", url: "https://gemini.google.com/" },
  { id: "perplexity", label: "Perplexity AI", url: "https://www.perplexity.ai/" },
  { id: "deepseek", label: "DeepSeek Chat", url: "https://chat.deepseek.com/" },
  { id: "grok", label: "xAI Grok", url: "https://grok.com/" },
  { id: "qwen", label: "Qwen Chat", url: "https://chat.qwen.ai/" },
  { id: "meta_ai", label: "Meta AI / Imagine", url: "https://www.meta.ai/" },
  { id: "google_flow", label: "Google Flow / VideoFX", url: "https://flow.google.com/" },
];

document.addEventListener("DOMContentLoaded", () => {
  const hostDot = document.getElementById("host-dot");
  const hostText = document.getElementById("host-text");
  const currentTabLabel = document.getElementById("current-tab-label");
  const providersList = document.getElementById("providers-list");
  const openStudioBtn = document.getElementById("open-studio-btn");
  const refreshBtn = document.getElementById("refresh-btn");

  async function refresh() {
    let activeTabUrl = "";
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      activeTabUrl = tabs[0]?.url || "";
    } catch {}

    let engineOnline = false;
    try {
      const resp = await fetch("http://127.0.0.1:8765/api/browser-bridge/status");
      engineOnline = resp.ok;
    } catch {}

    chrome.runtime.sendMessage({ type: "GET_STATUS" }, (response) => {
      if (hostDot && hostText) {
        if (response?.nativeHostConnected) {
          hostDot.className = "dot connected";
          hostText.textContent = "Native Host + Engine";
        } else if (engineOnline) {
          hostDot.className = "dot connected";
          hostText.textContent = "Engine Online (HTTP)";
        } else {
          hostDot.className = "dot warn";
          hostText.textContent = "Engine Offline";
        }
      }

      const providers = response?.providers || {};
      const matchedActive = PROVIDER_LINKS.find((p) => {
        const info = providers[p.id];
        return info?.isOpen && activeTabUrl && (
          activeTabUrl.includes(p.url.replace("https://", "").replace("www.", "").split("/")[0]) ||
          (p.id === "chatgpt" && activeTabUrl.includes("openai.com")) ||
          (p.id === "grok" && activeTabUrl.includes("x.com/i/grok")) ||
          (p.id === "google_flow" && activeTabUrl.includes("aitestkitchen.withgoogle.com"))
        );
      });

      if (currentTabLabel) {
        currentTabLabel.textContent = matchedActive
          ? `Active: ${matchedActive.label.split(" /")[0]}`
          : "Other Tab";
      }

      if (providersList) {
        providersList.innerHTML = "";
        for (const item of PROVIDER_LINKS) {
          const info = providers[item.id];
          const isOpen = Boolean(info?.isOpen);
          const isCurrent = matchedActive?.id === item.id;

          const row = document.createElement("div");
          row.className = "provider-row";

          const left = document.createElement("div");
          left.className = "prov-name";
          const dot = document.createElement("span");
          dot.className = `dot ${isOpen ? "connected" : ""}`;
          const nameSpan = document.createElement("span");
          nameSpan.textContent = item.label;
          left.appendChild(dot);
          left.appendChild(nameSpan);

          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = `prov-status ${isCurrent ? "current" : isOpen ? "open" : ""}`;
          btn.textContent = isCurrent ? "Current Tab ✓" : isOpen ? "Open (Switch)" : "Launch ↗";
          btn.onclick = () => {
            if (isOpen && info?.tabId) {
              chrome.tabs.update(info.tabId, { active: true });
            } else {
              chrome.tabs.create({ url: item.url, active: true });
            }
          };

          row.appendChild(left);
          row.appendChild(btn);
          providersList.appendChild(row);
        }
      }
    });
  }

  if (openStudioBtn) {
    openStudioBtn.addEventListener("click", () => {
      chrome.tabs.create({ url: "http://127.0.0.1:8765/chronoflow/ui?tab=web-bridge", active: true });
    });
  }

  if (refreshBtn) {
    refreshBtn.addEventListener("click", () => {
      void refresh();
    });
  }

  void refresh();
});
