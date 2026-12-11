/**
 * Google Gemini / Imagen Provider Adapter
 * Targets: https://gemini.google.com/
 */

import { BaseProviderAdapter } from "./base_adapter";
import type {
  AuthState,
  ImageCandidate,
  ProviderCapabilities,
  ProviderId,
} from "../shared/types";

export class GeminiAdapter extends BaseProviderAdapter {
  readonly id: ProviderId = "gemini";
  readonly name = "Google Gemini / Imagen";
  readonly defaultUrl = "https://gemini.google.com/";
  readonly targetDomains = ["gemini.google.com"];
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
    "rich-textarea .ql-editor",
    "div[contenteditable='true'][role='textbox']",
    "rich-textarea textarea",
    "textarea.textarea",
    "textarea",
  ];

  readonly submitSelectors = [
    "button[aria-label='Send message' i]",
    "button[aria-label='Send prompt' i]",
    "button[data-test-id='send-button']",
    "button.send-button:not([aria-label*='Stop' i]):not([aria-label*='feedback' i])",
    "button[mattooltip*='Send' i]",
    "button[mattooltip*='Submit' i]",
  ];

  readonly progressSelectors = [
    "button[aria-label*='Stop generating' i]",
    "button[aria-label*='Stop response' i]",
    "button[aria-label='Stop' i]",
    "button.send-button.stop",
    "model-response:last-of-type [aria-busy='true']",
    "model-response:last-of-type message-content[aria-busy='true']",
    "model-response:last-of-type mat-progress-spinner",
    "model-response:last-of-type .mat-mdc-progress-spinner",
    "pending-request",
  ];

  readonly imageSelectors = [
    "generated-image img",
    "model-response img",
    "img[src*='lh3.googleusercontent.com']",
    "img[src*='googleusercontent.com']",
    "img[src*='ggpht.com']",
    "img[src*='blob:']",
    "main img",
  ];

  readonly textResponseSelectors = [
    "model-response:last-of-type message-content .markdown",
    "model-response:last-of-type message-content",
    "message-content .markdown",
    ".model-response-text .markdown",
    ".model-response-text",
    "message-content",
    "model-response",
    ".response-content",
  ];

  findSubmitButton(doc: Document, customSelector?: string): HTMLElement | null {
    const isValidGeminiSend = (el: HTMLElement | null): el is HTMLElement => {
      if (!el || !this.isVisibleElement(el)) return false;
      if ((el as HTMLButtonElement).disabled || el.getAttribute("aria-disabled") === "true") return false;
      const aria = (el.getAttribute("aria-label") || el.getAttribute("mattooltip") || "").toLowerCase();
      if (aria.includes("feedback") || aria.includes("stop") || aria.includes("microphone") || aria.includes("voice")) {
        return false;
      }
      return true;
    };
    if (customSelector) {
      try {
        const el = doc.querySelector<HTMLElement>(customSelector);
        if (isValidGeminiSend(el)) return el;
      } catch {}
    }
    for (const sel of this.submitSelectors) {
      try {
        const matches = Array.from(doc.querySelectorAll<HTMLElement>(sel));
        const match = matches.find((el) => isValidGeminiSend(el));
        if (match) return match;
      } catch {}
    }
    return super.findSubmitButton(doc, customSelector);
  }

  getResponseElements(doc: Document, customSelector?: string): HTMLElement[] {
    return super.getResponseElements(doc, customSelector).filter(
      (el) => !el.closest("user-query, form, nav, aside, [contenteditable='true']")
    );
  }

  checkAuthStatus(doc: Document): AuthState {
    const signInAnchor = doc.querySelector<HTMLElement>("a[href*='accounts.google.com']");
    if (signInAnchor && this.isVisibleElement(signInAnchor)) return "unauthenticated";

    const signInBtn = Array.from(doc.querySelectorAll<HTMLElement>("a, button")).find((el) => {
      if (!this.isVisibleElement(el)) return false;
      const txt = (el.textContent || "").trim().toLowerCase();
      return txt === "sign in" || txt === "log in";
    });
    if (signInBtn) return "unauthenticated";

    const avatar = doc.querySelector("img[alt*='Google Account' i], a[aria-label*='Google Account' i]");
    if (avatar) return "authenticated";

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
          if (img.closest("nav, aside, header")) return;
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
            altText: img.alt || "Generated by Google Gemini",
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
      badge.style.backgroundColor = "#4285f4";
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
