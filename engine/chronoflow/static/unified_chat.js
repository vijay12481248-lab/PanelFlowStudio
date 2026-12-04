/**
 * PanelFlow Unified Multimodal Chat UI — Pro Studio Edition
 * Supports synced cross-provider chat, inline images & videos,
 * drag/drop/paste uploads, Image Vision Analysis, and Video Frame+Signal Analysis.
 */
(() => {
  const PROVIDERS = [
    { id: "zimage_turbo", label: "Z-Image Turbo", color: "#22c55e" },
    { id: "chatgpt", label: "ChatGPT", color: "#10a37f" },
    { id: "claude", label: "Claude", color: "#d97757" },
    { id: "gemini", label: "Gemini", color: "#4285f4" },
    { id: "perplexity", label: "Perplexity", color: "#20b2aa" },
    { id: "deepseek", label: "DeepSeek", color: "#4d6bfe" },
    { id: "grok", label: "Grok", color: "#cbd5e1" },
    { id: "qwen", label: "Qwen Chat", color: "#7c3aed" },
    { id: "meta_ai", label: "Meta AI", color: "#0082fb" },
    { id: "google_flow", label: "Google Flow", color: "#06b6d4" },
    { id: "ollama", label: "Ollama Local", color: "#a855f7" },
  ];

  const state = {
    initialized: false,
    threads: [],
    activeThreadId: null,
    activeDetail: null,
    bridgeProviders: {},
    sending: false,
    abortCtrl: null,
    userCancelled: false,
    liveStatus: "",
    liveTone: "info",
    drawerOpen: false,
    broadcastOpen: false,
    mode: "text", // text | image | video
    attachment: null, // { kind: 'image'|'video', media_id?, asset_id?, url, filename }
  };

  function setSendingState(isSending) {
    state.sending = Boolean(isSending);
    const btn = el("ucSendBtn");
    if (!btn) return;
    btn.disabled = false;
    btn.classList.toggle("is-stop", state.sending);
    if (state.sending) {
      btn.title = "Stop generating (Esc)";
      btn.setAttribute("aria-label", "Stop generating");
      btn.innerHTML = `<span style="font-size:0.72rem;line-height:1;">■</span><span>Stop</span>`;
    } else {
      btn.title = "Send (Enter)";
      btn.setAttribute("aria-label", "Send message");
      btn.innerHTML = `<span>Send</span><span>↑</span>`;
    }
  }

  function getToken() {
    try {
      const p = new URLSearchParams(window.location.search);
      return (
        p.get("token") ||
        p.get("pf-token") ||
        window.__PANELFLOW_ENGINE_TOKEN__ ||
        sessionStorage.getItem("panelflow_engine_token") ||
        localStorage.getItem("panelflow_engine_token") ||
        ""
      );
    } catch {
      return "";
    }
  }

  function withToken(url) {
    if (!url) return "";
    const tok = getToken();
    if (!tok || url.includes("token=")) return url;
    return url + (url.includes("?") ? "&" : "?") + "token=" + encodeURIComponent(tok);
  }

  function injectStyles() {
    const existing = document.getElementById("ucStyles");
    if (existing) existing.remove();
    const style = document.createElement("style");
    style.id = "ucStyles";
    style.textContent = `
      /* Reset global index.html form-element rules strictly inside #ucShell */
      #ucShell select,
      #ucShell input,
      #ucShell textarea,
      #ucShell button {
        box-sizing: border-box;
      }
      #ucShell .uc-composer-bar select,
      #ucShell .uc-composer-bar button {
        width: auto !important;
        min-height: 0 !important;
        margin: 0 !important;
        white-space: nowrap;
        flex-shrink: 0;
      }
      #ucShell .uc-textarea {
        width: 100% !important;
        min-height: 26px !important;
        padding: 4px 4px !important;
        border: none !important;
        box-shadow: none !important;
        background: transparent !important;
      }
      #ucShell .uc-broadcast-bar input[type="checkbox"] {
        width: auto !important;
        margin-right: 4px;
      }
      #ucShell .uc-broadcast-bar label {
        display: inline-flex !important;
        align-items: center;
        margin: 0 !important;
        font-size: 0.74rem;
        color: #cbd5e1;
        cursor: pointer;
      }

      .uc-shell {
        display: flex;
        height: calc(100vh - 68px);
        min-height: 500px;
        background: #0a0f1e;
        border: 1px solid rgba(148,163,184,0.14);
        border-radius: 12px;
        overflow: hidden;
        font-family: Inter, system-ui, -apple-system, sans-serif;
        color: #e2e8f0;
      }
      .uc-sidebar {
        width: 256px;
        flex-shrink: 0;
        background: #0e1528;
        border-right: 1px solid rgba(148,163,184,0.12);
        display: flex;
        flex-direction: column;
        padding: 12px 10px;
        gap: 10px;
      }
      .uc-sidebar-top { display: flex; flex-direction: column; gap: 8px; }
      .uc-new-btn {
        width: 100% !important;
        padding: 9px 12px;
        border-radius: 9px;
        border: 1px solid rgba(148,163,184,0.22);
        background: rgba(255,255,255,0.04);
        color: #f8fafc;
        font-size: 0.8rem;
        font-weight: 600;
        cursor: pointer;
        display: flex;
        align-items: center;
        gap: 8px;
        transition: background 0.15s ease, border-color 0.15s ease;
      }
      .uc-new-btn:hover { background: rgba(59,130,246,0.16); border-color: rgba(59,130,246,0.5); }
      .uc-new-popover {
        display: flex;
        flex-direction: column;
        gap: 7px;
        padding: 10px;
        border-radius: 10px;
        background: #131c33;
        border: 1px solid rgba(59,130,246,0.35);
      }
      .uc-search-wrap { position: relative; display: flex; align-items: center; }
      .uc-search-ico { position: absolute; left: 9px; font-size: 0.72rem; opacity: 0.65; pointer-events: none; }
      .uc-search-input {
        width: 100% !important;
        background: rgba(255,255,255,0.03);
        border: 1px solid rgba(148,163,184,0.16);
        border-radius: 8px;
        padding: 6px 8px 6px 26px;
        color: #e2e8f0;
        font-size: 0.75rem;
        outline: none;
      }
      .uc-search-input:focus { border-color: rgba(59,130,246,0.55); }
      .uc-search-results { display: flex; flex-direction: column; gap: 4px; max-height: 110px; overflow-y: auto; }
      .uc-section-lbl { font-size: 0.67rem; font-weight: 700; color: #64748b; letter-spacing: 0.05em; text-transform: uppercase; padding: 2px 6px 0; }
      .uc-thread-list { flex: 1; min-height: 80px; overflow-y: auto; display: flex; flex-direction: column; gap: 3px; }
      .uc-thread-item {
        width: 100% !important;
        text-align: left;
        padding: 8px 10px;
        border-radius: 8px;
        border: 1px solid transparent;
        background: transparent;
        color: #cbd5e1;
        cursor: pointer;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        transition: background 0.12s ease;
      }
      .uc-thread-item:hover { background: rgba(255,255,255,0.05); color: #f8fafc; }
      .uc-thread-item.active { background: rgba(59,130,246,0.18); border-color: rgba(59,130,246,0.38); color: #f8fafc; }
      .uc-thread-name { font-size: 0.78rem; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; flex: 1; }
      .uc-thread-acts { display: none; align-items: center; gap: 3px; }
      .uc-thread-item:hover .uc-thread-acts { display: inline-flex; }
      .uc-mini-ico { background: transparent !important; border: none !important; color: #94a3b8; cursor: pointer; font-size: 0.7rem; padding: 2px 3px !important; border-radius: 4px; }
      .uc-mini-ico:hover { color: #f8fafc; background: rgba(255,255,255,0.1) !important; }
      .uc-sidebar-foot { border-top: 1px solid rgba(148,163,184,0.12); padding-top: 8px; display: flex; flex-direction: column; gap: 6px; }
      .uc-provider-list { display: flex; flex-wrap: wrap; gap: 4px; }
      .uc-prov-pill { display: inline-flex; align-items: center; gap: 5px; padding: 3px 7px; border-radius: 999px; background: rgba(255,255,255,0.04); border: 1px solid rgba(148,163,184,0.12); font-size: 0.66rem; color: #cbd5e1; }
      .uc-dot { width: 6px; height: 6px; border-radius: 50%; display: inline-block; }
      .uc-git-row { display: flex; gap: 6px; margin-top: 2px; }

      .uc-main { flex: 1; min-width: 0; display: flex; flex-direction: column; background: #0a0f1e; position: relative; }
      .uc-topbar { height: 48px; flex-shrink: 0; display: flex; align-items: center; justify-content: space-between; padding: 0 18px; border-bottom: 1px solid rgba(148,163,184,0.1); gap: 10px; }
      .uc-topbar-left { display: flex; align-items: baseline; gap: 10px; min-width: 0; }
      .uc-thread-title { font-size: 0.9rem; font-weight: 700; color: #f8fafc; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
      .uc-thread-meta { font-size: 0.72rem; color: #64748b; white-space: nowrap; }
      .uc-topbar-right { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
      .uc-toast { font-size: 0.72rem; padding: 3px 9px; border-radius: 999px; background: rgba(16,185,129,0.16); color: #6ee7b7; border: 1px solid rgba(16,185,129,0.35); }

      .uc-preview-wrap { margin: 10px auto 0; width: min(820px, calc(100% - 32px)); background: #0f172a; border: 1px solid rgba(59,130,246,0.3); border-radius: 10px; padding: 10px 12px; }
      .uc-preview-pre { margin: 0; max-height: 150px; overflow-y: auto; font-size: 0.72rem; color: #cbd5e1; white-space: pre-wrap; word-break: break-word; }

      .uc-timeline { flex: 1; overflow-y: auto; padding: 20px 18px 12px; display: flex; flex-direction: column; gap: 16px; }
      .uc-msg-col { width: min(820px, 100%); margin: 0 auto; display: flex; flex-direction: column; gap: 18px; }
      .uc-empty { margin: auto; text-align: center; max-width: 500px; padding: 24px 16px; }
      .uc-empty h3 { margin: 0 0 8px; font-size: 1.18rem; font-weight: 700; color: #f1f5f9; }
      .uc-empty p { margin: 0 0 14px; font-size: 0.83rem; line-height: 1.55; color: #94a3b8; }
      .uc-starter-grid { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; }
      .uc-starter-chip { padding: 7px 12px; border-radius: 999px; border: 1px solid rgba(148,163,184,0.2); background: rgba(255,255,255,0.03); color: #cbd5e1; font-size: 0.75rem; cursor: pointer; }
      .uc-starter-chip:hover { border-color: rgba(59,130,246,0.55); background: rgba(59,130,246,0.14); color: #fff; }

      .uc-row-user { display: flex; flex-direction: column; align-items: flex-end; gap: 6px; }
      .uc-bubble-user {
        max-width: 78%;
        background: #1b2744;
        border: 1px solid rgba(59,130,246,0.22);
        color: #f8fafc;
        border-radius: 16px 16px 4px 16px;
        padding: 10px 15px;
        font-size: 0.86rem;
        line-height: 1.52;
        white-space: pre-wrap;
        word-break: break-word;
      }
      .uc-row-assistant { display: flex; flex-direction: column; gap: 7px; padding: 4px 2px; }
      .uc-row-assistant.sys-err { background: rgba(127,29,29,0.22); border: 1px solid rgba(239,68,68,0.35); border-radius: 10px; padding: 10px 12px; }
      .uc-asst-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
      .uc-asst-id { display: flex; align-items: center; gap: 7px; font-size: 0.76rem; font-weight: 700; color: #f1f5f9; }
      .uc-asst-meta { font-size: 0.69rem; font-weight: 400; color: #64748b; }
      .uc-asst-actions { opacity: 0; transition: opacity 0.15s ease; display: flex; gap: 4px; }
      .uc-row-assistant:hover .uc-asst-actions { opacity: 1; }
      .uc-asst-body { font-size: 0.87rem; line-height: 1.62; color: #e2e8f0; padding-left: 15px; word-break: break-word; }
      .uc-asst-body h3, .uc-asst-body h4 { margin: 8px 0 4px; font-size: 0.92rem; color: #f8fafc; }
      .uc-asst-body pre.uc-code { background: #060914; border: 1px solid rgba(148,163,184,0.18); border-radius: 8px; padding: 10px 12px; overflow-x: auto; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.78rem; line-height: 1.45; margin: 8px 0; }
      .uc-asst-body code.uc-inline { background: rgba(148,163,184,0.16); padding: 1px 5px; border-radius: 4px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.8rem; }

      /* Inline Media Cards (Images & Videos in Chat) */
      .uc-media-grid { display: flex; flex-wrap: wrap; gap: 10px; padding-left: 15px; margin-top: 4px; }
      .uc-row-user .uc-media-grid { padding-left: 0; justify-content: flex-end; }
      .uc-media-card {
        max-width: 340px;
        border-radius: 12px;
        overflow: hidden;
        background: #111932;
        border: 1px solid rgba(148,163,184,0.2);
        display: flex;
        flex-direction: column;
      }
      .uc-media-img { display: block; width: 100%; max-height: 280px; object-fit: cover; cursor: zoom-in; background: #060914; }
      .uc-media-video { display: block; width: 100%; max-height: 280px; background: #000; }
      .uc-media-foot {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        padding: 6px 9px;
        font-size: 0.7rem;
        color: #94a3b8;
        border-top: 1px solid rgba(148,163,184,0.12);
      }

      /* ChatGPT-style Split Gallery for Multiple Generated Images */
      .uc-gallery-split {
        padding-left: 15px;
        margin-top: 6px;
        display: grid;
        grid-template-columns: minmax(0, 1fr) auto;
        gap: 10px;
        align-items: start;
        max-width: 680px;
      }
      .uc-row-user .uc-gallery-split { padding-left: 0; margin-left: auto; }
      .uc-gallery-main {
        position: relative;
        border-radius: 14px;
        overflow: hidden;
        background: #0b1122;
        border: 1px solid rgba(148,163,184,0.22);
        display: flex;
        flex-direction: column;
        box-shadow: 0 10px 28px rgba(2, 6, 23, 0.45);
      }
      .uc-gallery-main-stage {
        position: relative;
        background: #060914;
        display: flex;
        align-items: center;
        justify-content: center;
        min-height: 260px;
        max-height: 364px;
        overflow: hidden;
      }
      .uc-gallery-main-img {
        display: block;
        width: 100%;
        max-height: 364px;
        object-fit: contain;
        cursor: zoom-in;
      }
      .uc-gallery-counter {
        position: absolute;
        top: 10px;
        left: 10px;
        padding: 3px 9px;
        border-radius: 999px;
        background: rgba(15, 23, 42, 0.82);
        border: 1px solid rgba(148, 163, 184, 0.28);
        color: #f8fafc;
        font-size: 0.7rem;
        font-weight: 600;
        backdrop-filter: blur(6px);
        pointer-events: none;
      }
      .uc-gallery-thumbs {
        display: grid;
        grid-template-columns: 84px;
        grid-auto-rows: 84px;
        gap: 8px;
        max-height: 364px;
        overflow-y: auto;
        overflow-x: hidden;
        padding: 2px 4px 2px 2px;
        scrollbar-width: thin;
        scrollbar-color: rgba(148, 163, 184, 0.35) transparent;
      }
      .uc-gallery-thumbs::-webkit-scrollbar { width: 5px; }
      .uc-gallery-thumbs::-webkit-scrollbar-thumb { background: rgba(148, 163, 184, 0.35); border-radius: 999px; }
      .uc-gallery-thumb {
        position: relative;
        width: 100%;
        aspect-ratio: 1 / 1;
        padding: 0 !important;
        border-radius: 10px;
        overflow: hidden;
        border: 2px solid rgba(148, 163, 184, 0.2) !important;
        background: #060914 !important;
        cursor: pointer;
        opacity: 0.72;
        transition: opacity 0.14s ease, border-color 0.14s ease, transform 0.12s ease;
      }
      .uc-gallery-thumb:hover { opacity: 0.96; border-color: rgba(96, 165, 250, 0.65) !important; transform: translateY(-1px); }
      .uc-gallery-thumb.active {
        opacity: 1;
        border-color: #3b82f6 !important;
        box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.32);
      }
      .uc-gallery-thumb img { display: block; width: 100%; height: 100%; object-fit: cover; }
      .uc-gallery-thumb-idx {
        position: absolute;
        bottom: 3px;
        right: 4px;
        padding: 1px 5px;
        border-radius: 999px;
        background: rgba(2, 6, 23, 0.78);
        color: #e2e8f0;
        font-size: 0.62rem;
        font-weight: 700;
      }
      @media (max-width: 720px) {
        .uc-gallery-split { grid-template-columns: 1fr; }
        .uc-gallery-thumbs {
          grid-template-columns: none;
          grid-auto-flow: column;
          grid-auto-columns: 72px;
          max-height: none;
          overflow-x: auto;
          overflow-y: hidden;
        }
      }

      .uc-live-row { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-radius: 10px; background: rgba(59,130,246,0.1); border: 1px solid rgba(59,130,246,0.28); font-size: 0.79rem; color: #bfdbfe; }
      .uc-live-row.warn { background: rgba(245,158,11,0.14); border-color: rgba(245,158,11,0.4); color: #fde68a; }
      .uc-live-row.err { background: rgba(239,68,68,0.14); border-color: rgba(239,68,68,0.4); color: #fecaca; }
      .uc-pulse { width: 8px; height: 8px; border-radius: 50%; background: currentColor; animation: ucPulse 1.1s infinite ease-in-out; }
      @keyframes ucPulse { 0%,100% { opacity: 0.35; transform: scale(0.85); } 50% { opacity: 1; transform: scale(1.15); } }

      .uc-gen-shimmer {
        margin-top: 8px;
        margin-left: 15px;
        width: 320px;
        height: 190px;
        border-radius: 12px;
        border: 1px solid rgba(59,130,246,0.38);
        background: linear-gradient(110deg, #101935 22%, #1d2e5c 45%, #101935 68%);
        background-size: 220% 100%;
        animation: ucShimmer 1.5s linear infinite;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        gap: 8px;
        color: #bfdbfe;
        font-size: 0.78rem;
        font-weight: 600;
        box-shadow: 0 8px 26px rgba(15, 23, 42, 0.45);
      }
      @keyframes ucShimmer { 0% { background-position: 110% 0; } 100% { background-position: -110% 0; } }
      .uc-typing-dots { display: inline-flex; align-items: center; gap: 4px; padding: 4px 0 4px 15px; }
      .uc-typing-dots span {
        width: 7px; height: 7px; border-radius: 50%; background: #60a5fa;
        animation: ucBounce 1.2s infinite ease-in-out;
      }
      .uc-typing-dots span:nth-child(2) { animation-delay: 0.16s; }
      .uc-typing-dots span:nth-child(3) { animation-delay: 0.32s; }
      @keyframes ucBounce { 0%,80%,100% { transform: translateY(0); opacity: 0.4; } 40% { transform: translateY(-5px); opacity: 1; } }

      .uc-composer-outer { flex-shrink: 0; padding: 8px 18px 14px; background: linear-gradient(180deg, rgba(10,15,30,0) 0%, #0a0f1e 28%); }
      .uc-broadcast-bar {
        width: min(820px, 100%);
        margin: 0 auto 8px;
        padding: 7px 12px;
        border-radius: 10px;
        background: #131c33;
        border: 1px solid rgba(59,130,246,0.35);
        display: flex;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
        font-size: 0.74rem;
      }
      .uc-composer-box {
        width: min(820px, 100%);
        margin: 0 auto;
        background: #131c33;
        border: 1px solid rgba(148,163,184,0.22);
        border-radius: 16px;
        padding: 10px 12px 9px;
        display: flex;
        flex-direction: column;
        gap: 8px;
        box-shadow: 0 8px 28px rgba(0,0,0,0.34);
        transition: border-color 0.15s ease;
      }
      .uc-composer-box:focus-within, .uc-composer-box.dragover { border-color: rgba(59,130,246,0.75); }
      .uc-attach-preview {
        display: flex;
        align-items: center;
        gap: 10px;
        padding: 6px 10px;
        border-radius: 10px;
        background: rgba(59,130,246,0.12);
        border: 1px solid rgba(59,130,246,0.32);
        font-size: 0.74rem;
        color: #dbeafe;
      }
      .uc-attach-thumb { width: 38px; height: 38px; border-radius: 6px; object-fit: cover; background: #000; }
      .uc-textarea {
        color: #f8fafc;
        font-size: 0.87rem;
        line-height: 1.48;
        resize: none;
        outline: none;
        max-height: 160px;
        overflow-y: auto;
        font-family: inherit;
      }
      .uc-composer-bar { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
      .uc-composer-left { display: flex; align-items: center; gap: 6px; flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; }
      .uc-composer-left::-webkit-scrollbar { display: none; }

      .uc-model-pill {
        background: rgba(255,255,255,0.07);
        border: 1px solid rgba(148,163,184,0.22);
        color: #f1f5f9;
        border-radius: 999px;
        padding: 4px 10px;
        font-size: 0.74rem;
        font-weight: 600;
        cursor: pointer;
        outline: none;
      }
      .uc-mode-pills {
        display: inline-flex;
        align-items: center;
        background: rgba(255,255,255,0.04);
        border: 1px solid rgba(148,163,184,0.16);
        border-radius: 999px;
        padding: 2px;
        gap: 2px;
      }
      .uc-mode-pill {
        border: none;
        background: transparent;
        color: #94a3b8;
        font-size: 0.72rem;
        font-weight: 600;
        padding: 3px 9px;
        border-radius: 999px;
        cursor: pointer;
      }
      .uc-mode-pill.active { background: #3b82f6; color: #fff; }

      .uc-opinion-group {
        display: inline-flex;
        align-items: center;
        border: 1px solid rgba(148,163,184,0.18);
        border-radius: 999px;
        overflow: hidden;
        background: rgba(255,255,255,0.03);
        flex-shrink: 0;
      }
      .uc-select-clean { background: transparent !important; border: none !important; color: #cbd5e1; font-size: 0.72rem; padding: 4px 6px 4px 9px !important; outline: none; cursor: pointer; }
      .uc-select-clean option, .uc-model-pill option, .uc-select option { background: #0f172a; color: #f1f5f9; }
      .uc-bar-btn { background: rgba(255,255,255,0.04); border: 1px solid rgba(148,163,184,0.16); color: #cbd5e1; border-radius: 999px; padding: 4px 10px; font-size: 0.72rem; cursor: pointer; }
      .uc-opinion-group .uc-bar-btn { border: none; border-left: 1px solid rgba(148,163,184,0.16); border-radius: 0; padding: 4px 10px; }
      .uc-bar-btn:hover, .uc-chip-btn:hover { background: rgba(59,130,246,0.16); color: #fff; border-color: rgba(59,130,246,0.4); }
      #ucShell .uc-composer-bar button.uc-send-btn {
        width: auto !important;
        min-width: 82px !important;
        height: 32px !important;
        padding: 0 14px !important;
        border-radius: 999px;
        border: none;
        background: #3b82f6;
        color: #fff;
        font-size: 0.78rem;
        font-weight: 700;
        cursor: pointer;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 5px;
        flex-shrink: 0;
        transition: transform 0.12s ease, background 0.15s ease;
      }
      #ucShell .uc-composer-bar button.uc-send-btn:hover { background: #2563eb; transform: translateY(-1px); }
      #ucShell .uc-composer-bar button.uc-send-btn:disabled { opacity: 0.5; cursor: not-allowed; transform: none; }
      #ucShell .uc-composer-bar button.uc-send-btn.is-stop {
        background: #ef4444;
        color: #fff;
        box-shadow: 0 0 0 2px rgba(239, 68, 68, 0.25);
      }
      #ucShell .uc-composer-bar button.uc-send-btn.is-stop:hover { background: #dc2626; transform: translateY(-1px); }
      .uc-flow-bar {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
        padding: 6px 8px;
        border-radius: 10px;
        background: rgba(6, 182, 212, 0.08);
        border: 1px solid rgba(6, 182, 212, 0.28);
      }
      .uc-flow-tag { font-size: 0.7rem; font-weight: 700; color: #67e8f9; white-space: nowrap; }
      #ucShell .uc-flow-input {
        flex: 1 1 200px;
        min-width: 170px;
        background: rgba(15, 23, 42, 0.75) !important;
        border: 1px solid rgba(148, 163, 184, 0.24) !important;
        border-radius: 7px;
        padding: 4px 8px !important;
        color: #f8fafc !important;
        font-size: 0.72rem;
        outline: none;
      }
      #ucShell .uc-flow-input:focus { border-color: #22d3ee !important; }
      #ucShell .uc-flow-sel {
        width: auto !important;
        background: rgba(15, 23, 42, 0.75) !important;
        border: 1px solid rgba(148, 163, 184, 0.22) !important;
        border-radius: 7px;
        padding: 4px 7px !important;
        color: #e2e8f0 !important;
        font-size: 0.71rem;
        outline: none;
        cursor: pointer;
      }

      /* Side-by-Side Video (Left) + Thumbnail(s) (Right) Viewer */
      .uc-vt-split {
        padding-left: 15px;
        margin-top: 8px;
        display: grid;
        grid-template-columns: minmax(220px, 0.95fr) minmax(260px, 1.25fr);
        gap: 12px;
        align-items: start;
        max-width: 780px;
      }
      .uc-vt-video-card {
        border-radius: 14px;
        overflow: hidden;
        background: #0b1122;
        border: 1px solid rgba(148,163,184,0.22);
        display: flex;
        flex-direction: column;
      }
      .uc-vt-video-card video {
        display: block;
        width: 100%;
        max-height: 364px;
        background: #000;
      }
      .uc-vt-thumb-col { min-width: 0; }
      .uc-vt-thumb-col .uc-gallery-split { padding-left: 0; margin-top: 0; max-width: none; }
      @media (max-width: 780px) {
        .uc-vt-split { grid-template-columns: 1fr; }
      }

      /* Video Thumbnail Generator Form Modal */
      .uc-modal-backdrop {
        position: fixed;
        inset: 0;
        background: rgba(2, 6, 23, 0.74);
        backdrop-filter: blur(4px);
        z-index: 9999;
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 16px;
      }
      .uc-thumb-modal {
        width: min(540px, 100%);
        max-height: 90vh;
        overflow-y: auto;
        background: #0f172a;
        border: 1px solid rgba(59, 130, 246, 0.35);
        border-radius: 14px;
        box-shadow: 0 22px 48px rgba(0,0,0,0.65);
        display: flex;
        flex-direction: column;
      }
      .uc-btn-enhance {
        background: rgba(139, 92, 246, 0.16);
        border: 1px solid rgba(139, 92, 246, 0.48);
        color: #ddd6fe;
        border-radius: 999px;
        padding: 3px 10px;
        font-size: 0.7rem;
        font-weight: 700;
        cursor: pointer;
        transition: background 0.15s ease, border-color 0.15s ease;
      }
      .uc-btn-enhance:hover { background: rgba(139, 92, 246, 0.3); border-color: #a78bfa; color: #fff; }
      .uc-btn-enhance:disabled { opacity: 0.55; cursor: wait; }
      .uc-thumb-enh-box {
        display: flex;
        flex-direction: column;
        gap: 7px;
        padding: 9px 10px;
        border-radius: 10px;
        background: rgba(30, 41, 59, 0.65);
        border: 1px solid rgba(96, 165, 250, 0.28);
      }
      .uc-thumb-var-card {
        display: flex;
        flex-direction: column;
        gap: 4px;
      }
      .uc-thumb-var-tag {
        font-size: 0.66rem;
        font-weight: 700;
        color: #93c5fd;
        letter-spacing: 0.03em;
      }
      .uc-thumb-video {
        width: 100%;
        max-height: 170px;
        border-radius: 9px;
        background: #000;
        border: 1px solid rgba(148,163,184,0.18);
      }

      .uc-drawer { width: 330px; flex-shrink: 0; background: #0e1528; border-left: 1px solid rgba(148,163,184,0.14); display: flex; flex-direction: column; }
      .uc-drawer-head { display: flex; align-items: center; justify-content: space-between; padding: 12px 14px; border-bottom: 1px solid rgba(148,163,184,0.12); }
      .uc-drawer-body { flex: 1; overflow-y: auto; padding: 12px 14px; display: flex; flex-direction: column; gap: 10px; }
      .uc-field-lbl { display: flex; flex-direction: column; gap: 4px; font-size: 0.72rem; font-weight: 600; color: #94a3b8; }
      .uc-input, .uc-select { width: 100%; background: #0a0f1e; border: 1px solid rgba(148,163,184,0.2); border-radius: 7px; padding: 6px 8px; color: #f1f5f9; font-size: 0.75rem; font-family: inherit; outline: none; }
      .uc-input:focus { border-color: rgba(59,130,246,0.55); }
      .uc-chip-btn { background: rgba(255,255,255,0.04); border: 1px solid rgba(148,163,184,0.18); color: #cbd5e1; border-radius: 7px; padding: 4px 9px; font-size: 0.72rem; cursor: pointer; }
      .uc-primary-sm { background: #3b82f6; border: none; color: #fff; border-radius: 7px; padding: 5px 11px; font-size: 0.73rem; font-weight: 600; cursor: pointer; }
      .uc-primary-sm:hover { background: #2563eb; }
      .uc-memory-btn.active { background: rgba(59,130,246,0.22); border-color: rgba(59,130,246,0.55); color: #bfdbfe; }
      .uc-dec-item { padding: 6px 8px; border-radius: 7px; background: rgba(255,255,255,0.03); border: 1px solid rgba(148,163,184,0.12); font-size: 0.72rem; line-height: 1.4; }

      .uc-lightbox {
        position: fixed; inset: 0; z-index: 99999;
        background: rgba(2,6,23,0.88); backdrop-filter: blur(6px);
        display: flex; align-items: center; justify-content: center; padding: 24px;
      }
      .uc-lightbox img { max-width: 92vw; max-height: 90vh; border-radius: 10px; box-shadow: 0 20px 60px rgba(0,0,0,0.6); }
    `;
    document.head.appendChild(style);
  }

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatMarkdown(raw) {
    const codeBlocks = [];
    const withPlaceholders = String(raw ?? "").replace(/```([\w-]*)\n?([\s\S]*?)```/g, (_m, _lang, code) => {
      const idx = codeBlocks.length;
      codeBlocks.push(`<pre class="uc-code">${esc(code.trimEnd())}</pre>`);
      return `@@UCCODE_${idx}@@`;
    });
    let safe = esc(withPlaceholders);
    safe = safe.replace(/^### (.+)$/gm, "<h3>$1</h3>");
    safe = safe.replace(/`([^`\n]+)`/g, '<code class="uc-inline">$1</code>');
    safe = safe.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
    safe = safe.replace(/\n/g, "<br/>");
    for (let i = 0; i < codeBlocks.length; i++) {
      safe = safe.replace(`@@UCCODE_${i}@@`, codeBlocks[i]);
    }
    return safe;
  }

  function el(id) {
    return document.getElementById(id);
  }

  function providerMeta(pid) {
    return PROVIDERS.find((p) => p.id === pid) || { id: pid || "system", label: (pid || "system").toUpperCase(), color: "#94a3b8" };
  }

  function showToast(msg) {
    const t = el("ucToast");
    if (!t) return;
    t.textContent = msg;
    t.style.display = "inline-block";
    clearTimeout(t._timer);
    t._timer = setTimeout(() => { t.style.display = "none"; }, 3500);
  }

  function setLiveStatus(msg, tone = "info", opts = {}) {
    state.liveStatus = msg || "";
    state.liveTone = tone;
    state.liveKind = opts.kind || state.liveKind || "text";
    state.liveProvider = opts.provider || state.liveProvider || el("ucTargetProvider")?.value || "chatgpt";

    if (!msg || tone === "err") {
      if (tone === "err" && state.liveStartedAt && !state.liveFrozenElapsed) {
        state.liveFrozenElapsed = `${((Date.now() - state.liveStartedAt) / 1000).toFixed(1)}s`;
      }
      clearInterval(state._liveTimer);
      state._liveTimer = null;
      if (!msg) {
        state.liveStartedAt = 0;
        state.liveFrozenElapsed = "";
        state.liveKind = "text";
      }
    } else if (!state.liveStartedAt) {
      state.liveFrozenElapsed = "";
      state.liveStartedAt = Date.now();
      clearInterval(state._liveTimer);
      state._liveTimer = setInterval(() => {
        const tm = el("ucLiveElapsed");
        if (tm && state.liveStartedAt) {
          tm.textContent = `${((Date.now() - state.liveStartedAt) / 1000).toFixed(1)}s`;
        }
      }, 200);
    }
    renderLiveIndicator();
  }

  function renderLiveIndicator() {
    const existing = el("ucLiveStatusBubble");
    if (existing) existing.remove();
    if (!state.liveStatus) return;
    const col = el("ucMsgCol");
    const tl = el("ucTimeline");
    if (!col || !tl) return;

    const div = document.createElement("div");
    div.id = "ucLiveStatusBubble";
    const pm = providerMeta(state.liveProvider);
    const elapsedText = state.liveFrozenElapsed || (state.liveStartedAt ? `${((Date.now() - state.liveStartedAt) / 1000).toFixed(1)}s` : "0.0s");

    if (state.liveTone === "err" || state.liveTone === "warn") {
      const isErr = state.liveTone === "err";
      div.className = `uc-live-row ${state.liveTone}`;
      div.innerHTML = `
        ${isErr ? `<span style="font-weight:700;">⚠️</span>` : `<span class="uc-pulse"></span>`}
        <span>${esc(state.liveStatus)}</span>
        <span id="ucLiveElapsed" style="margin-left:auto;opacity:0.8;">${elapsedText}</span>
        <button type="button" class="uc-chip-btn" onclick="window.ucStopProcessing()" title="${isErr ? "Dismiss" : "Stop"}" style="padding:2px 8px;">${isErr ? "✕ Dismiss" : "■ Stop"}</button>`;
    } else {
      const isImg = state.liveKind === "image";
      const isVid = state.liveKind === "video";
      const visual = (isImg || isVid)
        ? `<div class="uc-gen-shimmer">
             <span style="font-size:1.35rem;">${isVid ? "🎬" : "🎨"}</span>
             <span>${isVid ? "Rendering video..." : "Generating artwork..."}</span>
             <span style="font-size:0.7rem;color:#94a3b8;">${esc(state.liveStatus)}</span>
           </div>`
        : `<div class="uc-typing-dots"><span></span><span></span><span></span></div>
           <div class="uc-asst-body" style="color:#94a3b8;font-size:0.8rem;">${esc(state.liveStatus)}</div>`;
      div.className = "uc-row-assistant";
      div.innerHTML = `
        <div class="uc-asst-head">
          <div class="uc-asst-id">
            <span class="uc-dot" style="background:${pm.color};width:8px;height:8px;"></span>
            <span>${esc(pm.label)}</span>
            <span id="ucLiveElapsed" class="uc-asst-meta">${elapsedText}</span>
          </div>
          <button type="button" class="uc-chip-btn" onclick="window.ucStopProcessing()" style="border-color:rgba(239,68,68,0.45);color:#fca5a5;">■ Stop</button>
        </div>
        ${visual}`;
    }
    col.appendChild(div);
    tl.scrollTop = tl.scrollHeight;
  }

  function formatApiError(data, status) {
    const det = data?.detail;
    if (Array.isArray(det)) {
      return det
        .map((d) => `${Array.isArray(d.loc) ? d.loc.slice(1).join(".") : "field"}: ${d.msg || JSON.stringify(d)}`)
        .join("; ");
    }
    if (typeof det === "string" && det.trim()) return det;
    if (data?.error) return String(data.error);
    return `HTTP ${status}`;
  }

  async function apiJson(url, opts = {}) {
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(formatApiError(data, res.status));
    return data;
  }

  window.ucAutoResize = function (ta) {
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = `${Math.min(160, Math.max(26, ta.scrollHeight))}px`;
  };

  function extractFlowProjectId(raw) {
    const t = String(raw || "").trim();
    if (!t) return "";
    // Check if full collection URL: https://flow.google.com/project/{p}/collection/{c}
    const fullMatch = t.match(/project\/([a-zA-Z0-9_-]+)\/collection\/([a-zA-Z0-9_-]+)/i);
    if (fullMatch) {
      return `project/${fullMatch[1]}/collection/${fullMatch[2]}`;
    }
    const projMatch = t.match(/project\/([a-zA-Z0-9_-]+)/i);
    if (projMatch) {
      return projMatch[1];
    }
    return t.replace(/^https?:\/\/[^/]+\/?/i, "").replace(/^project\//i, "").trim();
  }

  function syncFlowOptionsVisibility() {
    const bar = el("ucFlowOptionsBar");
    const sel = el("ucTargetProvider");
    const isFlow = state.mode === "video" || (sel && sel.value === "google_flow");
    if (bar) bar.style.display = isFlow ? "flex" : "none";
    const flowInp = el("ucFlowProjectId");
    if (flowInp && !flowInp.value) {
      try { flowInp.value = localStorage.getItem("panelflow_flow_project_id") || ""; } catch {}
    }
    const modeSel = el("ucFlowMode");
    if (modeSel) {
      if (state.mode === "image" && sel?.value === "google_flow") modeSel.value = "text_to_image";
      else if (state.mode === "video" && modeSel.value === "text_to_image") modeSel.value = "text_to_video";
    }
  }

  window.ucSaveFlowProjectId = function (val) {
    const clean = extractFlowProjectId(val);
    try {
      if (clean) localStorage.setItem("panelflow_flow_project_id", clean);
      else localStorage.removeItem("panelflow_flow_project_id");
    } catch {}
  };

  window.ucOpenFlowProject = async function () {
    const raw = el("ucFlowProjectId")?.value || "";
    const clean = extractFlowProjectId(raw);
    let targetUrl = "https://flow.google.com/";
    if (clean) {
      if (clean.startsWith("project/")) {
        targetUrl = `https://flow.google.com/${clean}`;
      } else {
        targetUrl = `https://flow.google.com/project/${encodeURIComponent(clean)}`;
      }
    }
    try {
      await apiJson("/api/browser-bridge/open-tab", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider_id: "google_flow", url: targetUrl }),
      });
      showToast(`Opening Google Flow: ${targetUrl.replace("https://flow.google.com/", "")}`);
    } catch (err) { showToast(err.message); }
  };

  window.ucSetMode = function (mode) {
    state.mode = mode;
    document.querySelectorAll("#ucModePills .uc-mode-pill").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === mode);
    });
    const sel = el("ucTargetProvider");
    const inp = el("ucPromptInput");
    if (mode === "image" && sel) {
      sel.value = "zimage_turbo";
    } else if (mode === "video" && sel) {
      sel.value = "google_flow";
    } else if (mode === "text" && sel && (sel.value === "google_flow" || sel.value === "zimage_turbo")) {
      sel.value = "chatgpt";
    }
    syncFlowOptionsVisibility();
    if (inp) {
      inp.placeholder =
        mode === "image"
          ? "Describe an image to generate locally with Z-Image Turbo..."
          : mode === "video"
          ? "Describe a video scene to render via Google Flow..."
          : "Message AI, paste an image, or drop a video... (Enter to send)";
    }
  };

  window.ucClearAttachment = function () {
    state.attachment = null;
    renderAttachmentPreview();
  };

  function renderAttachmentPreview() {
    const box = el("ucAttachmentPreview");
    if (!box) return;
    if (!state.attachment) {
      box.style.display = "none";
      box.innerHTML = "";
      return;
    }
    const a = state.attachment;
    const isVid = a.kind === "video";
    const previewEl = isVid
      ? `<video src="${esc(withToken(a.url))}" class="uc-attach-thumb" muted></video>`
      : `<img src="${esc(withToken(a.url))}" class="uc-attach-thumb" alt="attachment" />`;
    box.style.display = "flex";
    box.innerHTML = `
      ${previewEl}
      <div style="flex:1;min-width:0;">
        <div style="font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(a.filename || (isVid ? "Video clip" : "Image"))}</div>
        <div style="font-size:0.68rem;color:#93c5fd;">${isVid ? "Ready for Video Analysis (4-frame grid + OpenCV telemetry)" : "Ready for Vision Image Analysis"}</div>
      </div>
      <button type="button" class="uc-chip-btn" onclick="window.ucClearAttachment()">✕</button>
    `;
  }

  async function uploadBrowserFile(file) {
    if (!file) return;
    showToast(`Uploading ${file.name}...`);
    const fd = new FormData();
    fd.append("file", file, file.name || "pasted.png");
    const res = await fetch("/api/chat/media/upload", { method: "POST", body: fd });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `Upload failed (${res.status})`);
    state.attachment = {
      kind: data.kind,
      media_id: data.media_id,
      url: data.url,
      filename: data.filename,
    };
    renderAttachmentPreview();
    const inp = el("ucPromptInput");
    if (inp && !inp.value.trim()) {
      inp.value = data.kind === "video"
        ? "Analyze this video for motion continuity, framing, lighting, and any defects."
        : "Analyze this image in detail: subject, composition, lighting, text/anatomy issues.";
      window.ucAutoResize(inp);
    }
    showToast(`Attached ${data.kind} (${data.filename})`);
  }

  window.ucHandleFileSelect = async function (input) {
    const file = input?.files?.[0];
    if (!file) return;
    try {
      await uploadBrowserFile(file);
    } catch (err) {
      showToast(err.message);
    } finally {
      input.value = "";
    }
  };

  window.ucAnalyzeExisting = function (kind, url, assetId, label) {
    state.attachment = {
      kind,
      asset_id: assetId || undefined,
      media_id: !assetId && url.includes("/api/chat/media/") ? url.split("/api/chat/media/")[1].split("?")[0] : undefined,
      url,
      filename: label || (kind === "video" ? "Generated video" : "Generated image"),
    };
    renderAttachmentPreview();
    const sel = el("ucTargetProvider");
    if (sel && sel.value === "google_flow") sel.value = "chatgpt";
    const inp = el("ucPromptInput");
    if (inp) {
      inp.value = kind === "video"
        ? "Analyze this video clip for visual continuity, camera motion, lighting, and artifacts."
        : "Inspect this image closely for defects, anatomy/text issues, composition, and quality.";
      window.ucAutoResize(inp);
      inp.focus();
    }
  };

  window.ucOpenLightbox = function (url) {
    const lb = document.createElement("div");
    lb.className = "uc-lightbox";
    lb.onclick = () => lb.remove();
    lb.innerHTML = `<img src="${esc(withToken(url))}" alt="Preview" />`;
    document.body.appendChild(lb);
  };

  window.ucToggleNewPopover = function (force) {
    const pop = el("ucNewPopover");
    if (!pop) return;
    const next = typeof force === "boolean" ? force : pop.style.display === "none";
    pop.style.display = next ? "flex" : "none";
    if (next && el("ucNewTitle")) el("ucNewTitle").focus();
  };

  window.ucToggleMemoryDrawer = function (force) {
    state.drawerOpen = typeof force === "boolean" ? force : !state.drawerOpen;
    const dr = el("ucMemoryDrawer");
    const btn = el("ucDrawerToggleBtn");
    if (dr) dr.style.display = state.drawerOpen ? "flex" : "none";
    if (btn) btn.classList.toggle("active", state.drawerOpen);
  };

  async function refreshBridgeHealth() {
    try {
      const data = await apiJson("/api/browser-bridge/status");
      state.bridgeProviders = data.providers || {};
    } catch {}
    renderProviderHealth();
  }

  function renderProviderHealth() {
    const host = el("ucProviderHealth");
    if (!host) return;
    const cursors = {};
    for (const c of state.activeDetail?.cursors || []) cursors[c.provider_id] = c;
    const nowSec = Date.now() / 1000;
    host.innerHTML = PROVIDERS.map((p) => {
      const bp = state.bridgeProviders[p.id];
      const cur = cursors[p.id];
      let dot = "#475569";
      let tip = "Click to open tab";
      let cooled = false;
      if (p.id === "ollama") {
        dot = "#a855f7";
        tip = "Local fallback + Vision ready";
      } else if ((bp?.cooldownUntil && bp.cooldownUntil > nowSec) || (cur?.cooldown_until && Date.parse(cur.cooldown_until) > Date.now())) {
        dot = "#f59e0b";
        tip = "In cooldown — click to reset";
        cooled = true;
      } else if (bp?.isOpen) {
        dot = "#22c55e";
        tip = cur?.last_synced_seq ? `Tab open · synced #${cur.last_synced_seq}` : "Browser tab open";
      }
      return `<button type="button" class="uc-prov-pill" style="cursor:pointer;" onclick="window.ucClickProviderPill('${esc(p.id)}', ${cooled ? "true" : "false"})" title="${esc(tip)}"><span class="uc-dot" style="background:${dot};"></span>${esc(p.label)}</button>`;
    }).join("");
  }

  function renderThreads() {
    const list = el("ucThreadList");
    if (!list) return;
    if (!state.threads.length) {
      list.innerHTML = `<div style="font-size:0.74rem;color:#64748b;padding:12px 6px;">No chats yet. Click <b>+ New chat</b>.</div>`;
      return;
    }
    list.innerHTML = state.threads
      .map((t) => {
        const active = t.id === state.activeThreadId;
        const pm = providerMeta(t.active_provider);
        return `
          <div class="uc-thread-item ${active ? "active" : ""}" onclick="window.ucSelectThread('${esc(t.id)}')">
            <span class="uc-thread-name">${esc(t.title)}</span>
            <span class="uc-thread-acts" onclick="event.stopPropagation()">
              <button type="button" class="uc-mini-ico" title="Rename" onclick="window.ucRenameThread('${esc(t.id)}')">✏️</button>
              <button type="button" class="uc-mini-ico" title="Delete" onclick="window.ucDeleteThread('${esc(t.id)}')">🗑️</button>
            </span>
            <span class="uc-dot" style="background:${pm.color};flex-shrink:0;" title="${esc(pm.label)}"></span>
          </div>`;
      })
      .join("");
  }

  const galleryRegistry = new Map();

  window.ucSelectGalleryImage = function (galleryId, idx) {
    const items = galleryRegistry.get(galleryId);
    const root = document.querySelector(`[data-gallery-id="${galleryId}"]`);
    if (!items || !root) return;
    const clamped = Math.max(0, Math.min(idx, items.length - 1));
    const item = items[clamped];
    if (!item) return;

    const src = withToken(item.url);
    const label = item.caption || item.filename || `Image ${clamped + 1}`;
    const mainImg = root.querySelector(".uc-gallery-main-img");
    const counter = root.querySelector(".uc-gallery-counter");
    const capEl = root.querySelector(".uc-gallery-caption");
    const dlLink = root.querySelector(".uc-gallery-dl");
    const analyzeBtn = root.querySelector(".uc-gallery-analyze");

    if (mainImg) {
      mainImg.src = src;
      mainImg.alt = label;
      mainImg.setAttribute("onclick", `window.ucOpenLightbox('${esc(item.url)}')`);
    }
    if (counter) counter.textContent = `${clamped + 1} / ${items.length}`;
    if (capEl) capEl.textContent = label;
    if (dlLink) dlLink.setAttribute("href", src);
    if (analyzeBtn) {
      analyzeBtn.setAttribute(
        "onclick",
        `window.ucAnalyzeExisting('image','${esc(item.url)}','${esc(item.asset_id || "")}','${esc(label)}')`
      );
    }
    root.querySelectorAll(".uc-gallery-thumb").forEach((btn, bIdx) => {
      const isAct = bIdx === clamped;
      btn.classList.toggle("active", isAct);
      if (isAct && typeof btn.scrollIntoView === "function") {
        btn.scrollIntoView({ block: "nearest", behavior: "smooth" });
      }
    });
  };

  function renderVideoThumbnailSplit(turn, videoItem, thumbItems) {
    const vidSrc = withToken(videoItem.url);
    const vidLbl = esc(videoItem.caption || videoItem.filename || "Video clip");
    const vidActions = turn.role === "assistant"
      ? `<div style="display:flex;gap:4px;align-items:center;">
           <a href="${esc(vidSrc)}" download class="uc-chip-btn" style="text-decoration:none;" title="Download video">⬇️</a>
           <button type="button" class="uc-chip-btn" onclick="window.ucAnalyzeExisting('video','${esc(videoItem.url)}','${esc(videoItem.asset_id || "")}','${vidLbl}')">🔍 Analyze</button>
           <button type="button" class="uc-chip-btn" onclick="window.ucOpenThumbnailForm('${esc(videoItem.url)}','${esc(videoItem.asset_id || "")}','${esc(videoItem.media_id || "")}','${vidLbl}')">🎨 Thumbnails</button>
         </div>`
      : "";

    let rightHtml = "";
    const validImgs = (thumbItems || []).filter((m) => m && m.url);
    if (validImgs.length > 1) {
      const galleryId = `ucgal-${String(turn.id || "t").replace(/[^a-zA-Z0-9_-]/g, "")}`;
      galleryRegistry.set(galleryId, validImgs);
      const first = validImgs[0];
      const firstSrc = withToken(first.url);
      const firstLabel = esc(first.caption || first.filename || "Thumbnail 1");
      rightHtml = `
        <div class="uc-gallery-split" data-gallery-id="${esc(galleryId)}">
          <div class="uc-gallery-main">
            <div class="uc-gallery-main-stage">
              <img src="${esc(firstSrc)}" class="uc-gallery-main-img" alt="${firstLabel}" onclick="window.ucOpenLightbox('${esc(first.url)}')" />
              <span class="uc-gallery-counter">1 / ${validImgs.length}</span>
            </div>
            <div class="uc-media-foot">
              <span class="uc-gallery-caption" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${firstLabel}</span>
              <div style="display:flex;gap:4px;align-items:center;">
                <a href="${esc(firstSrc)}" download class="uc-chip-btn uc-gallery-dl" style="text-decoration:none;" title="Download thumbnail">⬇️</a>
                <button type="button" class="uc-chip-btn uc-gallery-analyze" onclick="window.ucAnalyzeExisting('image','${esc(first.url)}','${esc(first.asset_id || "")}','${firstLabel}')">🔍 Analyze</button>
              </div>
            </div>
          </div>
          <div class="uc-gallery-thumbs">
            ${validImgs.map((m, idx) => {
              const tSrc = withToken(m.url);
              const tLbl = esc(m.caption || m.filename || `Thumbnail ${idx + 1}`);
              return `
                <button type="button" class="uc-gallery-thumb ${idx === 0 ? "active" : ""}" onclick="window.ucSelectGalleryImage('${esc(galleryId)}', ${idx})" title="${tLbl}">
                  <img src="${esc(tSrc)}" alt="${tLbl}" loading="lazy" />
                  <span class="uc-gallery-thumb-idx">${idx + 1}</span>
                </button>`;
            }).join("")}
          </div>
        </div>`;
    } else if (validImgs.length === 1) {
      const one = validImgs[0];
      const oneSrc = withToken(one.url);
      const oneLbl = esc(one.caption || one.filename || "Thumbnail");
      rightHtml = `
        <div class="uc-gallery-main">
          <div class="uc-gallery-main-stage">
            <img src="${esc(oneSrc)}" class="uc-gallery-main-img" alt="${oneLbl}" onclick="window.ucOpenLightbox('${esc(one.url)}')" />
            <span class="uc-gallery-counter">Thumbnail</span>
          </div>
          <div class="uc-media-foot">
            <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${oneLbl}</span>
            <div style="display:flex;gap:4px;align-items:center;">
              <a href="${esc(oneSrc)}" download class="uc-chip-btn" style="text-decoration:none;" title="Download thumbnail">⬇️</a>
              <button type="button" class="uc-chip-btn" onclick="window.ucAnalyzeExisting('image','${esc(one.url)}','${esc(one.asset_id || "")}','${oneLbl}')">🔍 Analyze</button>
            </div>
          </div>
        </div>`;
    }

    return `
      <div class="uc-vt-split">
        <div class="uc-vt-video-card">
          <video src="${esc(vidSrc)}" controls playsinline preload="metadata"></video>
          <div class="uc-media-foot">
            <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">🎬 ${vidLbl}</span>
            ${vidActions}
          </div>
        </div>
        <div class="uc-vt-thumb-col">${rightHtml}</div>
      </div>`;
  }

  function renderMediaCards(turn, items, isVideo) {
    const valid = (items || []).filter((m) => m && m.url);
    if (!valid.length) return "";

    if (!isVideo && valid.length > 1) {
      const galleryId = `ucgal-${String(turn.id || "t").replace(/[^a-zA-Z0-9_-]/g, "")}`;
      galleryRegistry.set(galleryId, valid);
      const first = valid[0];
      const firstSrc = withToken(first.url);
      const firstLabel = esc(first.caption || first.filename || "Image 1");
      const actionBtn = turn.role === "assistant"
        ? `<div style="display:flex;gap:4px;align-items:center;">
             <a href="${esc(firstSrc)}" download class="uc-chip-btn uc-gallery-dl" style="text-decoration:none;" title="Download file">⬇️</a>
             <button type="button" class="uc-chip-btn uc-gallery-analyze" onclick="window.ucAnalyzeExisting('image','${esc(first.url)}','${esc(first.asset_id || "")}','${firstLabel}')">🔍 Analyze</button>
           </div>`
        : "";
      const thumbsHtml = valid
        .map((m, idx) => {
          const thumbSrc = withToken(m.url);
          const thumbLbl = esc(m.caption || m.filename || `Image ${idx + 1}`);
          return `
            <button type="button" class="uc-gallery-thumb ${idx === 0 ? "active" : ""}" onclick="window.ucSelectGalleryImage('${esc(galleryId)}', ${idx})" title="${thumbLbl}">
              <img src="${esc(thumbSrc)}" alt="${thumbLbl}" loading="lazy" />
              <span class="uc-gallery-thumb-idx">${idx + 1}</span>
            </button>`;
        })
        .join("");

      return `
        <div class="uc-gallery-split" data-gallery-id="${esc(galleryId)}">
          <div class="uc-gallery-main">
            <div class="uc-gallery-main-stage">
              <img src="${esc(firstSrc)}" class="uc-gallery-main-img" alt="${firstLabel}" onclick="window.ucOpenLightbox('${esc(first.url)}')" />
              <span class="uc-gallery-counter">1 / ${valid.length}</span>
            </div>
            <div class="uc-media-foot">
              <span class="uc-gallery-caption" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${firstLabel}</span>
              ${actionBtn}
            </div>
          </div>
          <div class="uc-gallery-thumbs">
            ${thumbsHtml}
          </div>
        </div>`;
    }

    const cards = valid
      .map((m) => {
        const src = withToken(m.url);
        const safeLabel = esc(m.caption || m.filename || (isVideo ? "Video clip" : "Image"));
        const mediaTag = isVideo
          ? `<video src="${esc(src)}" class="uc-media-video" controls playsinline preload="metadata"></video>`
          : `<img src="${esc(src)}" class="uc-media-img" alt="${safeLabel}" onclick="window.ucOpenLightbox('${esc(m.url)}')" />`;
        const thumbBtn = isVideo
          ? `<button type="button" class="uc-chip-btn" onclick="window.ucOpenThumbnailForm('${esc(m.url)}','${esc(m.asset_id || "")}','${esc(m.media_id || "")}','${safeLabel}')" title="Analyze video &amp; generate thumbnail(s)">🎨 Thumbnails</button>`
          : "";
        const actionBtn = turn.role === "assistant"
          ? `<div style="display:flex;gap:4px;align-items:center;">
               <a href="${esc(src)}" download class="uc-chip-btn" style="text-decoration:none;" title="Download file">⬇️</a>
               <button type="button" class="uc-chip-btn" onclick="window.ucAnalyzeExisting('${isVideo ? "video" : "image"}','${esc(m.url)}','${esc(m.asset_id || "")}','${safeLabel}')">🔍 Analyze</button>
               ${thumbBtn}
             </div>`
          : "";
        return `
          <div class="uc-media-card">
            ${mediaTag}
            <div class="uc-media-foot">
              <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${safeLabel}</span>
              ${actionBtn}
            </div>
          </div>`;
      })
      .join("");
    return cards ? `<div class="uc-media-grid">${cards}</div>` : "";
  }

  function renderThreadDetail() {
    const detail = state.activeDetail;
    const timeline = el("ucTimeline");
    if (!timeline) return;

    if (!detail || !detail.thread) {
      if (el("ucActiveTitle")) el("ucActiveTitle").textContent = "Unified AI Chat";
      if (el("ucActiveMeta")) el("ucActiveMeta").textContent = "";
      timeline.innerHTML = `
        <div id="ucMsgCol" class="uc-msg-col">
          <div class="uc-empty">
            <h3>Multimodal Chat &amp; Synced Context Memory</h3>
            <p>Chat seamlessly across ChatGPT, Claude, Gemini, Meta AI, and local Ollama, generate images or VideoFX clips inline, and attach any image or video for AI inspection.</p>
            <div class="uc-starter-grid">
              <button type="button" class="uc-starter-chip" onclick="window.ucUseStarter('Review our current system architecture and highlight bottlenecks.')">Review architecture</button>
              <button type="button" class="uc-starter-chip" onclick="window.ucSetMode('image'); window.ucUseStarter('Cinematic rainy neon Tokyo alley, anime film still')">Generate image</button>
              <button type="button" class="uc-starter-chip" onclick="document.getElementById('ucFileInput').click()">Analyze image / video</button>
            </div>
          </div>
        </div>`;
      renderCapsuleDrawer();
      renderProviderHealth();
      return;
    }

    const t = detail.thread;
    if (el("ucActiveTitle")) el("ucActiveTitle").textContent = t.title;
    if (el("ucActiveMeta")) el("ucActiveMeta").textContent = `${t.project_id} · auto-failover ${t.auto_failover ? "on" : "off"}`;
    const targetSel = el("ucTargetProvider");
    if (targetSel && !targetSel.dataset.userLocked && state.mode === "text") targetSel.value = t.active_provider || "chatgpt";

    const turns = detail.turns || [];
    if (!turns.length) {
      timeline.innerHTML = `
        <div id="ucMsgCol" class="uc-msg-col">
          <div class="uc-empty">
            <h3>${esc(t.title)}</h3>
            <p>Ask anything, switch to Image/Video mode, or drop an image/video below for analysis.</p>
          </div>
        </div>`;
    } else {
      const itemsHtml = turns
        .map((turn) => {
          const meta = turn.metadata || {};
          const attachedImgs = (meta.attachments || []).filter((a) => a.kind !== "video");
          const attachedVids = (meta.attachments || []).filter((a) => a.kind === "video");
          const outImgs = meta.images || [];
          const outVids = meta.videos || [];

          if (turn.role === "user") {
            return `
              <div class="uc-row-user">
                ${renderMediaCards(turn, attachedImgs, false)}
                ${renderMediaCards(turn, attachedVids, true)}
                <div class="uc-bubble-user">${esc(turn.content)}</div>
              </div>`;
          }
          const isSys = turn.role === "system";
          const pm = providerMeta(turn.provider_id);
          const mode = meta.compile_mode ? ` · ${meta.compile_mode}` : "";
          const lat = turn.latency_ms ? ` · ${(turn.latency_ms / 1000).toFixed(1)}s` : "";
          return `
            <div class="uc-row-assistant ${isSys ? "sys-err" : ""}">
              <div class="uc-asst-head">
                <div class="uc-asst-id">
                  <span class="uc-dot" style="background:${pm.color};width:8px;height:8px;"></span>
                  <span>${esc(pm.label)}</span>
                  <span class="uc-asst-meta">#${turn.seq}${esc(mode)}${esc(lat)}</span>
                </div>
                ${!isSys ? `
                  <div class="uc-asst-actions">
                    <button type="button" class="uc-chip-btn" onclick="window.ucSpeakTurn('${esc(turn.id)}')" title="Read aloud">🔊</button>
                    <button type="button" class="uc-chip-btn" onclick="window.ucRetryLatest()" title="Regenerate with selected provider">🔄</button>
                    <button type="button" class="uc-chip-btn" onclick="window.ucCopyTurn('${esc(turn.id)}')">Copy</button>
                    <button type="button" class="uc-chip-btn" onclick="window.ucPinTurn('${esc(turn.id)}','decision')">📌 Decision</button>
                    <button type="button" class="uc-chip-btn" onclick="window.ucPinTurn('${esc(turn.id)}','constraint')">🚫 Rule</button>
                  </div>` : ""}
              </div>
              <div class="uc-asst-body">${formatMarkdown(turn.content)}</div>
              ${(outVids.length > 0 && outImgs.length > 0 && meta.compile_mode !== "video_analysis")
                ? renderVideoThumbnailSplit(turn, outVids[0], outImgs)
                : `${renderMediaCards(turn, outImgs, false)}${renderMediaCards(turn, outVids, true)}`}
            </div>`;
        })
        .join("");
      timeline.innerHTML = `<div id="ucMsgCol" class="uc-msg-col">${itemsHtml}</div>`;
    }

    renderLiveIndicator();
    renderCapsuleDrawer();
    renderProviderHealth();
    timeline.scrollTop = timeline.scrollHeight;
  }

  function renderCapsuleDrawer() {
    const cap = state.activeDetail?.capsule;
    const decs = state.activeDetail?.decisions || [];
    const btn = el("ucDrawerToggleBtn");
    if (btn) btn.textContent = decs.length ? `🧠 Memory (${decs.length})` : "🧠 Memory Capsule";
    if (el("ucCapObjective")) el("ucCapObjective").value = cap?.objective || "";
    if (el("ucCapSummary")) el("ucCapSummary").value = cap?.summary_md || "";
    if (el("ucCapDecisions")) el("ucCapDecisions").value = (cap?.decisions || []).join("\n");
    if (el("ucCapConstraints")) el("ucCapConstraints").value = (cap?.constraints || []).join("\n");
    if (el("ucCapQuestions")) el("ucCapQuestions").value = (cap?.open_questions || []).join("\n");
    if (el("ucCapMeta")) el("ucCapMeta").textContent = cap ? `v${cap.version} · synced #${cap.last_turn_seq}` : "No capsule loaded";

    const decHost = el("ucProjectDecisions");
    if (decHost) {
      decHost.innerHTML = decs.length
        ? decs.map((d) => `<div class="uc-dec-item"><b style="color:${d.kind === "constraint" ? "#fca5a5" : "#93c5fd"};">[${esc(d.kind)}]</b> ${esc(d.title)}</div>`).join("")
        : `<div style="font-size:0.72rem;color:#64748b;">No pinned project decisions yet.</div>`;
    }
  }

  window.ucUseStarter = function (text) {
    const p = el("ucPromptInput");
    if (!p) return;
    p.value = text;
    window.ucAutoResize(p);
    p.focus();
  };

  window.ucCopyTurn = async function (turnId) {
    const turn = (state.activeDetail?.turns || []).find((t) => t.id === turnId);
    if (!turn) return;
    try { await navigator.clipboard.writeText(turn.content || ""); showToast("Copied"); } catch {}
  };

  async function loadThreads(selectId = null) {
    const data = await apiJson("/api/chat/threads");
    state.threads = data.threads || [];
    if (selectId) state.activeThreadId = selectId;
    else if (!state.activeThreadId && state.threads.length) state.activeThreadId = state.threads[0].id;
    renderThreads();
    if (state.activeThreadId) await loadThreadDetail(state.activeThreadId);
    else renderThreadDetail();
  }

  async function loadThreadDetail(threadId) {
    const data = await apiJson(`/api/chat/threads/${encodeURIComponent(threadId)}`);
    state.activeThreadId = threadId;
    state.activeDetail = data;
    renderThreads();
    renderThreadDetail();
  }

  window.ucSelectThread = async function (threadId) {
    try {
      if (el("ucTargetProvider")) delete el("ucTargetProvider").dataset.userLocked;
      setLiveStatus("");
      await loadThreadDetail(threadId);
    } catch (err) { showToast(err.message); }
  };

  window.ucCreateThread = async function () {
    const title = (el("ucNewTitle")?.value || "").trim() || "New Conversation";
    const project_id = (el("ucNewProject")?.value || "").trim() || "default";
    const active_provider = el("ucNewProvider")?.value || "chatgpt";
    try {
      const data = await apiJson("/api/chat/threads", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, project_id, active_provider, auto_failover: true }),
      });
      if (el("ucNewTitle")) el("ucNewTitle").value = "";
      window.ucToggleNewPopover(false);
      await loadThreads(data.thread.id);
    } catch (err) { showToast(err.message); }
  };

  window.ucStopProcessing = async function () {
    const hadActive = Boolean(state.sending || state.abortCtrl || state.liveStatus || state._liveTimer);
    if (!hadActive) return;
    const wasSending = Boolean(state.sending || state.abortCtrl);
    state.userCancelled = true;
    if (state.abortCtrl) {
      try { state.abortCtrl.abort(); } catch {}
      state.abortCtrl = null;
    }
    clearInterval(state._liveTimer);
    state._liveTimer = null;
    state.liveStartedAt = 0;
    state.liveFrozenElapsed = "";
    const tid = state.activeThreadId;
    setSendingState(false);
    setLiveStatus("");
    if (wasSending) {
      showToast("Stopped generation");
      if (tid) {
        try {
          await fetch(`/api/chat/threads/${encodeURIComponent(tid)}/cancel`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            keepalive: true,
          });
        } catch {}
        try { await loadThreadDetail(tid); } catch {}
      }
    }
  };

  async function _consumeChatSseStream(url, bodyObj, { clearInput = false } = {}) {
    const promptEl = el("ucPromptInput");
    const ctrl = new AbortController();
    state.abortCtrl = ctrl;
    state.userCancelled = false;
    setSendingState(true);
    try {
      const res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(bodyObj),
        signal: ctrl.signal,
      });
      if (!res.ok || !res.body) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(formatApiError(errData, res.status));
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop() || "";
        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (!line.startsWith("data:")) continue;
          const evt = JSON.parse(line.slice(5).trim());
          if (evt.event === "user_turn_saved") {
            if (clearInput && promptEl) { promptEl.value = ""; window.ucAutoResize(promptEl); }
            window.ucClearAttachment();
            await loadThreadDetail(state.activeThreadId);
          } else if (evt.event === "dispatching") {
            setLiveStatus(`Running ${evt.compile_mode} on ${providerMeta(evt.provider_id).label}...`, "info", { kind: state.liveKind, provider: evt.provider_id });
          } else if (evt.event === "failover") {
            setLiveStatus(
              `${providerMeta(evt.from_provider).label} ${evt.rate_limited ? "hit rate limit" : "unavailable"} — handing off Capsule to ${providerMeta(evt.to_provider).label}...`,
              "warn",
              { provider: evt.to_provider }
            );
          } else if (evt.event === "completed") {
            setLiveStatus("");
            showToast(`Replied via ${providerMeta(evt.provider_used).label}`);
          } else if (evt.event === "cancelled") {
            setLiveStatus("");
            showToast("Stopped generation");
          } else if (evt.event === "failed" || evt.event === "error") {
            setLiveStatus(evt.error || "Dispatch failed", "err");
          }
        }
      }
      await Promise.all([loadThreadDetail(state.activeThreadId), refreshBridgeHealth()]);
    } catch (err) {
      if (state.userCancelled || err?.name === "AbortError") {
        setLiveStatus("");
      } else {
        setLiveStatus(`Error: ${err.message}`, "err");
      }
    } finally {
      if (state.abortCtrl === ctrl) state.abortCtrl = null;
      state.userCancelled = false;
      setSendingState(false);
    }
  }

  function findLatestThreadVideo() {
    const turns = state.activeDetail?.turns || [];
    for (let i = turns.length - 1; i >= 0; i--) {
      const m = turns[i].metadata || {};
      if (Array.isArray(m.videos) && m.videos.length && m.videos[0].url) {
        return { ...m.videos[0], label: m.videos[0].caption || "Recent Video" };
      }
      const att = (m.attachments || []).find((a) => a && a.kind === "video" && a.url);
      if (att) return { ...att, label: att.filename || "Attached Video" };
    }
    return null;
  }

  window.ucOpenThumbnailForm = function (videoUrl, assetId, mediaId, label, prefillNote = "") {
    const modal = el("ucThumbModal");
    if (!modal) return;
    state.thumbTarget = {
      url: videoUrl,
      asset_id: assetId || null,
      media_id: mediaId || null,
      label: label || "Video",
    };
    const preview = el("ucThumbVideoPreview");
    if (preview) {
      preview.src = withToken(videoUrl);
    }
    const aspectSel = el("ucThumbFormAspect");
    const flowAspect = el("ucFlowAspect")?.value;
    if (aspectSel && flowAspect) aspectSel.value = flowAspect;
    const noteEl = el("ucThumbFormNote");
    if (noteEl) noteEl.value = prefillNote || "";
    const enhWrap = el("ucThumbEnhancedWrap");
    const enhList = el("ucThumbEnhancedList");
    const subBtn = el("ucThumbSubmitBtn");
    if (enhWrap) enhWrap.style.display = "none";
    if (enhList) enhList.innerHTML = "";
    if (subBtn) subBtn.innerHTML = "&#10024; Analyze &amp; Generate";
    modal.style.display = "flex";
  };

  window.ucCloseThumbnailForm = function () {
    const modal = el("ucThumbModal");
    if (modal) modal.style.display = "none";
    const preview = el("ucThumbVideoPreview");
    if (preview) { try { preview.pause(); preview.removeAttribute("src"); } catch {} }
  };

  window.ucEnhanceThumbnailPrompts = async function () {
    if (!state.activeThreadId) return;
    const tgt = state.thumbTarget || findLatestThreadVideo();
    const btn = el("ucThumbEnhanceBtn");
    const enhWrap = el("ucThumbEnhancedWrap");
    const enhList = el("ucThumbEnhancedList");
    const enhMeta = el("ucThumbEnhanceMeta");
    const subBtn = el("ucThumbSubmitBtn");
    const abstract_prompt = (el("ucThumbFormNote")?.value || "").trim();
    const thumb_count = parseInt(el("ucThumbFormCount")?.value || "3", 10) || 3;
    const thumb_style = el("ucThumbFormStyle")?.value || "high_contrast";
    const aspect_ratio = el("ucThumbFormAspect")?.value || "16:9";

    if (btn) {
      btn.disabled = true;
      btn.textContent = "Enhancing...";
    }
    try {
      const data = await apiJson(`/api/chat/threads/${encodeURIComponent(state.activeThreadId)}/enhance-thumbnail-prompts`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          abstract_prompt,
          thumb_count,
          thumb_style,
          aspect_ratio,
          asset_id: tgt?.asset_id || null,
          media_id: tgt?.media_id || null,
        }),
      });
      const prompts = Array.isArray(data.variation_prompts) ? data.variation_prompts : [];
      if (enhList) {
        enhList.innerHTML = prompts
          .map((p, idx) => `
            <div class="uc-thumb-var-card">
              <span class="uc-thumb-var-tag">Variation ${idx + 1} (Editable)</span>
              <textarea class="uc-input uc-thumb-var-prompt" rows="2">${esc(p)}</textarea>
            </div>
          `)
          .join("");
      }
      if (enhMeta) {
        const modeTag = data.used_video ? "Video + Prompt Enhancer" : "Prompt Enhancer";
        enhMeta.textContent = `${modeTag} · ${prompts.length} variation(s)`;
      }
      if (enhWrap) enhWrap.style.display = "flex";
      if (subBtn) subBtn.innerHTML = "&#128640; Generate with Elaborated Prompts";
      showToast(`Generated ${prompts.length} elaborated variation prompt(s)`);
    } catch (err) {
      showToast(`Prompt enhance failed: ${err.message}`);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "✨ Enhance Prompts";
      }
    }
  };

  window.ucSubmitThumbnailForm = async function () {
    if (state.sending || !state.activeThreadId) return;
    const tgt = state.thumbTarget || findLatestThreadVideo();
    if (!tgt) { showToast("No video found to generate thumbnails from"); return; }

    const thumb_count = parseInt(el("ucThumbFormCount")?.value || "3", 10) || 3;
    const thumb_style = el("ucThumbFormStyle")?.value || "high_contrast";
    const thumb_provider = el("ucThumbFormProvider")?.value || "zimage_turbo";
    const aspect_ratio = el("ucThumbFormAspect")?.value || "16:9";
    const note = (el("ucThumbFormNote")?.value || "").trim();
    const variation_prompts = Array.from(document.querySelectorAll("#ucThumbEnhancedList .uc-thumb-var-prompt"))
      .map((ta) => (ta.value || "").trim())
      .filter(Boolean);

    window.ucCloseThumbnailForm();
    const prompt = note || `Analyze video and generate ${thumb_count} attractive thumbnail variation(s) (${thumb_style.replace(/_/g, " ")})`;
    setLiveStatus(`Elaborating prompts & generating ${thumb_count} thumbnail(s) via ${providerMeta(thumb_provider).label}...`, "info", { kind: "image", provider: thumb_provider });
    await _consumeChatSseStream(
      `/api/chat/threads/${encodeURIComponent(state.activeThreadId)}/send-stream`,
      {
        prompt,
        provider_id: thumb_provider,
        modality: "video_thumbnail",
        asset_id: tgt.asset_id || null,
        media_id: tgt.media_id || null,
        aspect_ratio,
        thumb_count,
        thumb_provider,
        thumb_style,
        variation_prompts: variation_prompts.length ? variation_prompts : null,
      },
      { clearInput: true }
    );
  };

  window.ucSendStream = async function () {
    if (state.sending) {
      return window.ucStopProcessing();
    }
    if (!state.activeThreadId) {
      await window.ucCreateThread();
      if (!state.activeThreadId) return;
    }
    const promptEl = el("ucPromptInput");
    const prompt = (promptEl?.value || "").trim();
    if (!prompt) return;

    const provider_id = el("ucTargetProvider")?.value || null;
    const effModality = state.attachment
      ? state.attachment.kind === "video" ? "video_analysis" : "image_analysis"
      : state.mode;
    const media_id = state.attachment?.media_id || null;
    const asset_id = state.attachment?.asset_id || null;

    // When user asks for a thumbnail referencing an above/recent video, open the interactive Thumbnail Form pre-filled with that video
    if (!state.attachment && effModality !== "video" && /\bthumbnail(s)?\b/i.test(prompt)) {
      const latestVid = findLatestThreadVideo();
      if (latestVid) {
        window.ucOpenThumbnailForm(latestVid.url, latestVid.asset_id, latestVid.media_id, latestVid.label, prompt);
        showToast("Choose single or multiple thumbnail variations & click Generate");
        return;
      }
    }

    const usesFlow = effModality === "video" || (effModality === "image" && provider_id === "google_flow");
    let flow_project_id = null;
    let flow_mode = null;
    let aspect_ratio = "16:9";
    let camera_motion = null;
    let outputs_count = 1;
    let thumb_count = 0;

    if (usesFlow) {
      let rawProj = (el("ucFlowProjectId")?.value || "").trim();
      if (!rawProj) {
        try { rawProj = (localStorage.getItem("panelflow_flow_project_id") || "").trim(); } catch {}
      }
      if (!rawProj) {
        const entered = window.prompt(
          "Enter your Google Flow Project ID or URL (e.g. d44ae64d-5fb3-4e0b-8dd0-71e6e65ca448 from https://flow.google.com/project/<id>).\nLeave empty and click OK to auto-create '+ New project':",
          ""
        );
        if (entered === null) return;
        rawProj = entered.trim();
      }
      flow_project_id = extractFlowProjectId(rawProj) || null;
      if (flow_project_id) {
        if (el("ucFlowProjectId")) el("ucFlowProjectId").value = flow_project_id;
        window.ucSaveFlowProjectId(flow_project_id);
      }
      flow_mode = el("ucFlowMode")?.value || (effModality === "image" ? "text_to_image" : "text_to_video");
      aspect_ratio = el("ucFlowAspect")?.value || "16:9";
      camera_motion = el("ucFlowMotion")?.value || null;
      outputs_count = parseInt(el("ucFlowOutputs")?.value || "1", 10) || 1;
      if (effModality === "video") {
        thumb_count = parseInt(el("ucFlowThumbCount")?.value || "0", 10) || 0;
      }
    }

    const looksLikeImg = effModality === "image" || /\b(generate|create|draw|make)\b.{0,24}\b(image|picture|photo|art|illustration)\b/i.test(prompt);
    const liveKind = effModality === "video" ? "video" : looksLikeImg ? "image" : "text";
    setLiveStatus(`Sending (${effModality}) to ${providerMeta(provider_id).label}...`, "info", { kind: liveKind, provider: provider_id });
    await _consumeChatSseStream(
      `/api/chat/threads/${encodeURIComponent(state.activeThreadId)}/send-stream`,
      {
        prompt,
        provider_id,
        modality: effModality,
        media_id,
        asset_id,
        aspect_ratio,
        flow_project_id,
        flow_mode,
        camera_motion,
        outputs_count,
        thumb_count,
      },
      { clearInput: true }
    );
  };

  window.ucRetryLatest = async function () {
    if (state.sending || !state.activeThreadId) return;
    const provider_id = el("ucTargetProvider")?.value || null;
    setLiveStatus(`Regenerating via ${providerMeta(provider_id).label}...`, "info", { kind: state.mode, provider: provider_id });
    await _consumeChatSseStream(
      `/api/chat/threads/${encodeURIComponent(state.activeThreadId)}/retry-stream`,
      { provider_id, modality: state.mode },
      { clearInput: false }
    );
  };

  window.ucRenameThread = async function (threadId) {
    const t = state.threads.find((x) => x.id === threadId);
    const nextTitle = window.prompt("Rename thread:", t?.title || "");
    if (!nextTitle || !nextTitle.trim()) return;
    try {
      await apiJson(`/api/chat/threads/${encodeURIComponent(threadId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: nextTitle.trim() }),
      });
      await loadThreads(state.activeThreadId);
    } catch (err) { showToast(err.message); }
  };

  window.ucDeleteThread = async function (threadId) {
    if (!window.confirm("Delete this thread and its memory history?")) return;
    try {
      await apiJson(`/api/chat/threads/${encodeURIComponent(threadId)}`, { method: "DELETE" });
      if (state.activeThreadId === threadId) {
        state.activeThreadId = null;
        state.activeDetail = null;
      }
      showToast("Thread deleted");
      await loadThreads();
    } catch (err) { showToast(err.message); }
  };

  window.ucExportMarkdown = async function () {
    if (!state.activeThreadId) return;
    try {
      const data = await apiJson(`/api/chat/threads/${encodeURIComponent(state.activeThreadId)}/export-md`);
      const blob = new Blob([data.markdown || ""], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = data.filename || "chat.md";
      a.click();
      URL.revokeObjectURL(url);
      showToast("Exported Markdown");
    } catch (err) { showToast(err.message); }
  };

  window.ucSpeakTurn = function (turnId) {
    if (!("speechSynthesis" in window)) { showToast("Speech unavailable"); return; }
    if (window.speechSynthesis.speaking) {
      window.speechSynthesis.cancel();
      showToast("Stopped speech");
      return;
    }
    const turn = (state.activeDetail?.turns || []).find((t) => t.id === turnId);
    if (!turn || !turn.content) return;
    const utt = new SpeechSynthesisUtterance(turn.content.slice(0, 4000));
    window.speechSynthesis.speak(utt);
    showToast("Speaking...");
  };

  window.ucClickProviderPill = async function (pid, isCooled) {
    if (pid === "ollama") return;
    if (isCooled) {
      try {
        await apiJson(`/api/chat/providers/${encodeURIComponent(pid)}/reset-cooldown`, { method: "POST" });
        showToast(`Cleared ${providerMeta(pid).label} cooldown`);
        await Promise.all([refreshBridgeHealth(), state.activeThreadId ? loadThreadDetail(state.activeThreadId) : Promise.resolve()]);
      } catch (err) { showToast(err.message); }
      return;
    }
    try {
      await apiJson("/api/browser-bridge/open-tab", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider_id: pid }),
      });
      showToast(`Opened ${providerMeta(pid).label} tab`);
    } catch (err) { showToast(err.message); }
  };

  window.ucAskSecondOpinion = async function () {
    if (state.sending || !state.activeThreadId) return;
    const target_provider = el("ucOpinionProvider")?.value || "claude";
    const question = (el("ucPromptInput")?.value || "").trim();
    const ctrl = new AbortController();
    state.abortCtrl = ctrl;
    state.userCancelled = false;
    setSendingState(true);
    setLiveStatus(`Asking ${providerMeta(target_provider).label} for 2nd opinion (auto-synced)...`, "info", { provider: target_provider });
    try {
      const data = await apiJson(`/api/chat/threads/${encodeURIComponent(state.activeThreadId)}/second-opinion`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target_provider, question, switch_active: false }),
        signal: ctrl.signal,
      });
      if (question && el("ucPromptInput")) { el("ucPromptInput").value = ""; window.ucAutoResize(el("ucPromptInput")); }
      setLiveStatus(data.success ? "" : data.error || "2nd opinion failed", data.success ? "info" : "err");
      if (data.success) showToast(`2nd opinion saved from ${providerMeta(target_provider).label}`);
      await loadThreadDetail(state.activeThreadId);
    } catch (err) {
      if (state.userCancelled || err?.name === "AbortError") setLiveStatus("");
      else setLiveStatus(`2nd opinion error: ${err.message}`, "err");
    } finally {
      if (state.abortCtrl === ctrl) state.abortCtrl = null;
      state.userCancelled = false;
      setSendingState(false);
    }
  };

  window.ucToggleBroadcast = function () {
    state.broadcastOpen = !state.broadcastOpen;
    const panel = el("ucBroadcastBar");
    const btn = el("ucBroadcastBtn");
    if (panel) panel.style.display = state.broadcastOpen ? "flex" : "none";
    if (btn) btn.classList.toggle("active", state.broadcastOpen);
  };

  window.ucSendBroadcast = async function () {
    if (state.sending || !state.activeThreadId) return;
    const promptEl = el("ucPromptInput");
    const prompt = (promptEl?.value || "").trim();
    if (!prompt) { showToast("Type a question below first"); return; }
    const providers = Array.from(document.querySelectorAll(".uc-bc-cb:checked")).map((c) => c.value);
    if (!providers.length) return;
    const ctrl = new AbortController();
    state.abortCtrl = ctrl;
    state.userCancelled = false;
    setSendingState(true);
    setLiveStatus(`Comparing across ${providers.join(", ")}...`, "info");
    try {
      const data = await apiJson(`/api/chat/threads/${encodeURIComponent(state.activeThreadId)}/broadcast`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt, providers }),
        signal: ctrl.signal,
      });
      if (promptEl) { promptEl.value = ""; window.ucAutoResize(promptEl); }
      setLiveStatus("");
      const ok = (data.responses || []).filter((r) => r.success).length;
      showToast(`${ok}/${providers.length} replied`);
      await loadThreadDetail(state.activeThreadId);
    } catch (err) {
      if (state.userCancelled || err?.name === "AbortError") setLiveStatus("");
      else setLiveStatus(`Compare error: ${err.message}`, "err");
    } finally {
      if (state.abortCtrl === ctrl) state.abortCtrl = null;
      state.userCancelled = false;
      setSendingState(false);
    }
  };

  window.ucPreviewCompile = async function () {
    if (!state.activeThreadId) return;
    const wrap = el("ucPreviewWrap");
    const box = el("ucPreviewBox");
    const meta = el("ucPreviewMeta");
    if (!wrap || !box) return;
    if (wrap.style.display === "block" && !el("ucPromptInput")?.value.trim()) { wrap.style.display = "none"; return; }
    const prompt = (el("ucPromptInput")?.value || "").trim() || "(Next follow-up question)";
    const provider_id = el("ucTargetProvider")?.value || null;
    try {
      const data = await apiJson(`/api/chat/threads/${encodeURIComponent(state.activeThreadId)}/preview-compile`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt, provider_id }),
      });
      wrap.style.display = "block";
      if (meta) meta.textContent = `Next payload for ${providerMeta(data.target_provider).label}: ${data.mode} (${data.used_fts_turn_ids.length} FTS hits)`;
      box.textContent = data.compiled_text;
    } catch (err) { showToast(err.message); }
  };

  window.ucDistillCapsule = async function () {
    if (!state.activeThreadId) return;
    setLiveStatus("Compacting context into Handoff Capsule...", "info");
    try {
      const data = await apiJson(`/api/chat/threads/${encodeURIComponent(state.activeThreadId)}/distill`, { method: "POST", headers: { "Content-Type": "application/json" } });
      setLiveStatus("");
      showToast(data.distilled ? `Compacted ${data.turns_compacted} turns` : `Skipped (${data.reason})`);
      await loadThreadDetail(state.activeThreadId);
    } catch (err) { setLiveStatus(""); showToast(err.message); }
  };

  window.ucSaveCapsule = async function () {
    if (!state.activeThreadId) return;
    const lines = (id) => (el(id)?.value || "").split("\n").map((s) => s.trim()).filter(Boolean);
    try {
      await apiJson(`/api/chat/threads/${encodeURIComponent(state.activeThreadId)}/capsule`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          objective: el("ucCapObjective")?.value || "",
          summary_md: el("ucCapSummary")?.value || "",
          decisions: lines("ucCapDecisions"),
          constraints: lines("ucCapConstraints"),
          open_questions: lines("ucCapQuestions"),
        }),
      });
      showToast("Capsule saved");
      await loadThreadDetail(state.activeThreadId);
    } catch (err) { showToast(err.message); }
  };

  window.ucPinTurn = async function (turnId, kind) {
    if (!state.activeThreadId) return;
    const turn = (state.activeDetail?.turns || []).find((t) => t.id === turnId);
    if (!turn) return;
    const title = window.prompt(`Pin ${kind}:`, turn.content.split("\n")[0].slice(0, 120));
    if (!title) return;
    try {
      await apiJson(`/api/chat/threads/${encodeURIComponent(state.activeThreadId)}/decisions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, detail: turn.content.slice(0, 500), kind, provider_id: turn.provider_id || "", source_turn_id: turnId }),
      });
      showToast(`Pinned ${kind}`);
      await loadThreadDetail(state.activeThreadId);
    } catch (err) { showToast(err.message); }
  };

  window.ucSearchFts = async function () {
    const q = (el("ucSearchInput")?.value || "").trim();
    const out = el("ucSearchResults");
    if (!out) return;
    if (!q) { out.innerHTML = ""; return; }
    try {
      const proj = state.activeDetail?.thread?.project_id || "";
      const params = new URLSearchParams({ q, limit: "6" });
      if (proj) params.set("project_id", proj);
      const data = await apiJson(`/api/chat/search?${params.toString()}`);
      const hits = data.results || [];
      out.innerHTML = hits.length
        ? hits.map((h) => `<button type="button" class="uc-thread-item" onclick="window.ucSelectThread('${esc(h.thread_id)}')"><span class="uc-thread-name">#${h.seq} ${esc(h.content.slice(0, 70))}</span></button>`).join("")
        : `<div style="font-size:0.71rem;color:#64748b;padding:4px 6px;">No matches</div>`;
    } catch {}
  };

  window.ucExportPortable = async function () {
    try {
      const data = await apiJson("/api/chat/portable/export", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const m = data.manifest || {};
      showToast(`Backed up ${m.threads || 0} threads, ${m.turns || 0} turns`);
    } catch (err) { showToast(err.message); }
  };

  window.ucImportPortable = async function () {
    try {
      const data = await apiJson("/api/chat/portable/import", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ only_if_empty: false }) });
      const r = data.result || {};
      showToast(`Restored +${r.threads || 0} threads, +${r.turns || 0} turns`);
      await loadThreads();
    } catch (err) { showToast(err.message); }
  };

  function bindDropAndPaste() {
    const drop = el("ucComposerDrop");
    const inp = el("ucPromptInput");
    if (drop && !drop.dataset.bound) {
      drop.dataset.bound = "1";
      drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("dragover"); });
      drop.addEventListener("dragleave", () => drop.classList.remove("dragover"));
      drop.addEventListener("drop", async (e) => {
        e.preventDefault();
        drop.classList.remove("dragover");
        const f = e.dataTransfer?.files?.[0];
        if (f) {
          try { await uploadBrowserFile(f); } catch (err) { showToast(err.message); }
        }
      });
    }
    if (inp && !inp.dataset.pasteBound) {
      inp.dataset.pasteBound = "1";
      inp.addEventListener("paste", async (e) => {
        const items = e.clipboardData?.items || [];
        for (const it of items) {
          if (it.kind === "file" && (it.type.startsWith("image/") || it.type.startsWith("video/"))) {
            const f = it.getAsFile();
            if (f) {
              try { await uploadBrowserFile(f); } catch (err) { showToast(err.message); }
              break;
            }
          }
        }
      });
    }
  }

  window.initUnifiedChat = async function () {
    injectStyles();
    bindDropAndPaste();
    if (!state.initialized) {
      state.initialized = true;
      const sel = el("ucTargetProvider");
      if (sel) {
        sel.addEventListener("change", () => {
          sel.dataset.userLocked = "1";
          syncFlowOptionsVisibility();
        });
      }
      syncFlowOptionsVisibility();
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && (state.sending || state.liveStatus || state._liveTimer) && document.body.dataset.tab === "unified-chat") {
          e.preventDefault();
          window.ucStopProcessing();
        }
      });
      setInterval(() => {
        if (document.body.dataset.tab === "unified-chat") refreshBridgeHealth();
      }, 4000);
    }
    await Promise.all([loadThreads(), refreshBridgeHealth()]);
  };
})();
