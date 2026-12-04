/**
 * ChatGPT / DALL-E Provider Adapter
 * Targets: https://chatgpt.com/ and https://chat.openai.com/
 */

import { BaseProviderAdapter } from "./base_adapter";
import type {
  AuthState,
  ImageCandidate,
  ProviderCapabilities,
  ProviderId,
} from "../shared/types";

export class ChatGPTAdapter extends BaseProviderAdapter {
  readonly id: ProviderId = "chatgpt";
  readonly name = "ChatGPT / DALL-E";
  readonly defaultUrl = "https://chatgpt.com/";
  readonly targetDomains = ["chatgpt.com", "chat.openai.com"];
  readonly capabilities: ProviderCapabilities = {
    textToImage: true,
    imageToImage: false,
    textGeneration: true,
    multimodalVision: true,
    videoGeneration: false,
    aspectRatios: ["1:1", "16:9"],
    negativePromptSupport: true,
    maxPromptLength: 4000,
    supportsImageImport: true,
  };

  readonly inputSelectors = [
    "div#prompt-textarea[contenteditable='true']",
    "#prompt-textarea",
    "div.ProseMirror[contenteditable='true']",
    "div[contenteditable='true'][data-placeholder]",
    "textarea[data-id='root']",
    "textarea",
  ];

  readonly submitSelectors = [
    "button[data-testid='send-button']",
    "button#composer-submit-button",
    "button[aria-label*='Send prompt' i]",
    "button[aria-label*='Send message' i]",
    "button[aria-label='Send']",
    "form button[type='submit']",
    "button.send-button",
  ];

  readonly progressSelectors = [
    "button[data-testid='stop-button']",
    "button[aria-label='Stop streaming']",
    "button[aria-label*='Stop generating' i]",
    "button[aria-label*='Stop response' i]",
  ];

  readonly imageSelectors = [
    "div[data-message-author-role='assistant'] img",
    "article img",
    "img[alt*='Generated' i]",
    "img[src*='oaiusercontent.com']",
  ];

  readonly textResponseSelectors = [
    "[data-message-author-role='assistant'] .markdown",
    "[data-message-author-role='assistant']",
    "[data-turn='assistant'] .markdown",
    "[data-turn='assistant']",
    "[data-testid^='conversation-turn'] .markdown",
    "[data-testid^='conversation-turn']",
    "main .markdown.prose",
    "main .markdown",
    "main [data-message-id]",
    ".agent-turn",
  ];

  private _collectChatGPTFallbackBlocks(doc: Document): HTMLElement[] {
    const root = doc.querySelector("main") || doc.body;
    if (!root) return [];
    const blocks = Array.from(
      root.querySelectorAll<HTMLElement>(
        "article, [data-testid*='turn' i], [data-message-id], div.markdown, div.prose"
      )
    ).filter((el) => {
      if (el.closest("nav, aside, header, footer, form, [contenteditable='true'], [data-message-author-role='user']")) {
        return false;
      }
      if (el.querySelector("[data-message-author-role='user']") && !el.querySelector("[data-message-author-role='assistant'], .markdown")) {
        return false;
      }
      const txt = (el.innerText || el.textContent || "").trim();
      return txt.length >= 20;
    });
    return blocks.filter((el) => !blocks.some((other) => other !== el && other.contains(el)));
  }

  getResponseElements(doc: Document, customSelector?: string): HTMLElement[] {
    const base = super.getResponseElements(doc, customSelector).filter(
      (el) => !el.closest("[data-message-author-role='user']")
    );
    if (base.length > 0) return base;
    return this._collectChatGPTFallbackBlocks(doc);
  }

  extractLastResponseText(doc: Document, customSelector?: string): { text: string; markdown: string } {
    const elems = this.getResponseElements(doc, customSelector);
    if (elems.length > 0) {
      const lastEl = elems[elems.length - 1];
      const text = (lastEl.innerText || lastEl.textContent || "").trim();
      if (text) {
        return { text, markdown: (lastEl.innerHTML || text).trim() };
      }
    }
    return { text: "", markdown: "" };
  }

  findSubmitButton(doc: Document, customSelector?: string): HTMLElement | null {
    const isSendCandidate = (el: HTMLElement | null): el is HTMLElement => {
      if (!this.isVisibleElement(el)) return false;
      if ((el as HTMLButtonElement).disabled || el!.getAttribute("aria-disabled") === "true") return false;
      const aria = (el!.getAttribute("aria-label") || "").toLowerCase();
      // Never mistake ChatGPT's Start Voice / Dictate / Add Files buttons for Send
      if (aria.includes("voice") || aria.includes("dictate") || aria.includes("stop") || aria.includes("add files") || aria.includes("attach")) {
        return false;
      }
      return true;
    };

    if (customSelector) {
      try {
        const el = doc.querySelector<HTMLElement>(customSelector);
        if (isSendCandidate(el)) return el;
      } catch {}
    }
    for (const selector of this.submitSelectors) {
      try {
        const matches = Array.from(doc.querySelectorAll<HTMLElement>(selector));
        const valid = matches.find((el) => isSendCandidate(el));
        if (valid) return valid;
      } catch {}
    }
    return null;
  }

  injectPromptText(inputEl: HTMLElement, text: string): void {
    super.injectPromptText(inputEl, text);
    // ProseMirror/React composers sometimes need a synthetic paste event if textContent stayed blank
    if (inputEl.isContentEditable) {
      const cur = (inputEl.innerText || inputEl.textContent || "").trim();
      if (!cur) {
        try {
          const dt = new DataTransfer();
          dt.setData("text/plain", text);
          inputEl.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: dt }));
          inputEl.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertFromPaste", data: text }));
        } catch {}
      }
    }
  }

  async triggerSubmitWithRetry(doc: Document, inputEl: HTMLElement, customSubmitSelector?: string, timeoutMs = 4800): Promise<boolean> {
    const sent = await super.triggerSubmitWithRetry(doc, inputEl, customSubmitSelector, timeoutMs);
    // Give ChatGPT 350ms to clear input or mount Stop button; if prompt text sits unsent, dispatch Enter on ProseMirror
    await new Promise((r) => setTimeout(r, 350));
    const remaining = (inputEl.innerText || (inputEl as HTMLTextAreaElement).value || "").trim();
    if (remaining.length > 0 && !this.isGenerating(doc)) {
      const retryBtn = this.findSubmitButton(doc, customSubmitSelector);
      if (retryBtn) {
        retryBtn.click();
      } else {
        inputEl.focus();
        inputEl.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, cancelable: true, key: "Enter", code: "Enter", keyCode: 13, which: 13 }));
        inputEl.dispatchEvent(new KeyboardEvent("keyup", { bubbles: true, cancelable: true, key: "Enter", code: "Enter", keyCode: 13, which: 13 }));
      }
    }
    return sent;
  }

  checkAuthStatus(doc: Document): AuthState {
    const loginBtn = doc.querySelector("button[data-testid='login-button'], a[href*='/auth/login']");
    if (loginBtn) return "unauthenticated";

    const userMenu = doc.querySelector("button[data-testid='user-menu-button'], button[aria-label*='User profile' i], button[aria-label*='Open profile' i]");
    if (userMenu) return "authenticated";

    if (this.findInputElement(doc)) return "authenticated";
    return "unknown";
  }

  findGeneratedImages(doc: Document, customSelector?: string): ImageCandidate[] {
    const candidates: ImageCandidate[] = [];
    const seenUrls = new Set<string>();
    const selectors = customSelector ? [customSelector, ...this.imageSelectors] : this.imageSelectors;

    for (const selector of selectors) {
      try {
        const images = doc.querySelectorAll<HTMLImageElement>(selector);
        images.forEach((img) => {
          const src = img.currentSrc || img.src;
          if (!src || src.startsWith("data:image/svg") || seenUrls.has(src)) return;

          const width = img.naturalWidth || img.clientWidth || 0;
          const height = img.naturalHeight || img.clientHeight || 0;
          if (width < 256 || height < 256) return;

          seenUrls.add(src);
          candidates.push({
            providerId: this.id,
            sourceUrl: src,
            width,
            height,
            altText: img.alt || "Generated by DALL-E / ChatGPT",
          });
        });
      } catch {}
    }

    return candidates;
  }

  mountOverlayUI(doc: Document, onImport: (candidate: ImageCandidate) => void): void {
    const candidates = this.findGeneratedImages(doc);
    for (const cand of candidates) {
      const img = Array.from(doc.querySelectorAll<HTMLImageElement>("img")).find(
        (i) => (i.currentSrc || i.src) === cand.sourceUrl
      );
      if (!img || !img.parentElement) continue;

      const parent = img.parentElement;
      if (parent.querySelector(".panelflow-import-badge")) continue;

      const computedPos = window.getComputedStyle(parent).position;
      if (computedPos === "static") parent.style.position = "relative";

      const badge = doc.createElement("button");
      badge.className = "panelflow-import-badge";
      badge.textContent = "📥 Import to PanelFlow";
      badge.style.position = "absolute";
      badge.style.top = "10px";
      badge.style.right = "10px";
      badge.style.zIndex = "9999";
      badge.style.backgroundColor = "#10a37f";
      badge.style.color = "#ffffff";
      badge.style.border = "none";
      badge.style.borderRadius = "6px";
      badge.style.padding = "6px 12px";
      badge.style.fontSize = "12px";
      badge.style.fontWeight = "600";
      badge.style.cursor = "pointer";
      badge.style.boxShadow = "0 2px 8px rgba(0,0,0,0.3)";

      badge.onclick = (e) => {
        e.preventDefault();
        e.stopPropagation();
        badge.textContent = "⏳ Importing...";
        badge.style.backgroundColor = "#16a34a";
        onImport(cand);
        setTimeout(() => { badge.textContent = "✓ In PanelFlow"; }, 1200);
      };

      parent.appendChild(badge);
    }
  }
}
