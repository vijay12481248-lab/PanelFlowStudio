/**
 * Meta AI Provider Adapter
 * Targets: https://www.meta.ai/ and https://www.meta.ai/ai-image-generator/
 */

import { BaseProviderAdapter } from "./base_adapter";
import type {
  AuthState,
  ImageCandidate,
  ProviderCapabilities,
  ProviderId,
} from "../shared/types";

export class MetaAIAdapter extends BaseProviderAdapter {
  readonly id: ProviderId = "meta_ai";
  readonly name = "Meta AI / Imagine";
  readonly defaultUrl = "https://www.meta.ai/";
  readonly targetDomains = ["meta.ai"];
  readonly capabilities: ProviderCapabilities = {
    textToImage: true,
    imageToImage: false,
    textGeneration: true,
    multimodalVision: false,
    videoGeneration: false,
    aspectRatios: ["1:1", "16:9", "9:16"],
    negativePromptSupport: false,
    maxPromptLength: 1000,
    supportsImageImport: true,
  };

  readonly inputSelectors = [
    'div[data-testid="composer-input"]',
    'textarea[placeholder*="Describe" i]',
    'textarea[placeholder*="Imagine" i]',
    'textarea[placeholder*="Ask" i]',
    'div[role="textbox"][contenteditable="true"]',
    'div[role="textbox"]',
    'textarea',
  ];

  readonly submitSelectors = [
    'button[data-testid="composer-send-button"]',
    'button[aria-label*="Send" i]',
    'button[aria-label*="Imagine" i]',
    'button[type="submit"]',
    'div[role="button"][aria-label*="Send" i]',
    'svg[aria-label*="Send" i]',
  ];

  readonly progressSelectors = [
    'button[aria-label*="Stop" i]',
    'div[data-testid="loading-indicator"]',
    'main div[role="progressbar"]',
  ];

  readonly imageSelectors = [
    'div[data-testid="image-result"] img',
    'div[role="img"] img',
    'img[src*="fbcdn.net"]',
    'img[src*="cdninstagram.com"]',
    'article img',
    'main img',
  ];

  readonly textResponseSelectors = [
    'div[data-testid="assistant-message"]',
    'div[data-testid*="assistant" i]',
    'div[data-testid*="response" i]',
    'div[role="article"]',
    'main article',
    'main .markdown',
    'main [data-testid*="message" i]',
  ];

  private _isThinkingOnlyStub(text: string): boolean {
    const t = (text || "").trim();
    if (!t || t.includes("{")) return false;
    // Meta AI reasoning headers often concatenate without whitespace (e.g. "Drafting execution promptShow thinking")
    if (t.length < 320 && (/Show thinking$/i.test(t) || /^Show thinking\s*$/i.test(t) || /^(?:Thinking|Generating)\.{0,3}$/i.test(t))) {
      return true;
    }
    return false;
  }

  private _collectMetaFallbackBlocks(doc: Document): HTMLElement[] {
    const root = doc.querySelector("main") || doc.body;
    if (!root) return [];
    const blocks = Array.from(root.querySelectorAll<HTMLElement>("div[dir='auto'], div.markdown, section, p"))
      .filter((el) => {
        if (el.closest("nav, aside, header, footer, form, [contenteditable='true']")) return false;
        const txt = (el.innerText || el.textContent || "").trim();
        if (txt.length < 24 || this._isThinkingOnlyStub(txt)) return false;
        return true;
      });
    // Keep highest-level block per turn cluster (avoid picking individual small paragraphs inside one message)
    return blocks.filter((el) => !blocks.some((other) => other !== el && other.contains(el)));
  }

  isGenerating(doc: Document): boolean {
    if (super.isGenerating(doc)) return true;
    // Only treat "Show thinking" as actively generating when no substantive reply has rendered yet
    const elems = this.getResponseElements(doc);
    if (elems.length > 0) {
      const lastEl = elems[elems.length - 1];
      const txt = (lastEl.innerText || lastEl.textContent || "").trim();
      if (txt.includes("{") || txt.length >= 320) {
        return false;
      }
    }
    const base = super.extractLastResponseText(doc);
    if (this._isThinkingOnlyStub(base.text)) {
      return true;
    }
    return false;
  }

  getResponseElements(doc: Document, customSelector?: string): HTMLElement[] {
    const base = super.getResponseElements(doc, customSelector).filter(
      (el) => !this._isThinkingOnlyStub(el.innerText || el.textContent || "")
    );
    if (base.length > 0) return base;
    return this._collectMetaFallbackBlocks(doc);
  }

  extractLastResponseText(doc: Document, customSelector?: string): { text: string; markdown: string } {
    const elems = this.getResponseElements(doc, customSelector);
    if (elems.length > 0) {
      const lastEl = elems[elems.length - 1];
      const text = (lastEl.innerText || lastEl.textContent || "").trim();
      if (text && !this._isThinkingOnlyStub(text)) {
        return { text, markdown: (lastEl.innerHTML || text).trim() };
      }
    }
    const blocks = this._collectMetaFallbackBlocks(doc);
    if (blocks.length === 0) return { text: "", markdown: "" };
    const lastEl = blocks[blocks.length - 1];
    const text = (lastEl.innerText || lastEl.textContent || "").trim();
    return { text, markdown: (lastEl.innerHTML || text).trim() };
  }

  checkAuthStatus(doc: Document): AuthState {
    const loginIndicators = [
      'a[href*="/login"]',
      'a[href*="facebook.com/login"]',
    ];

    for (const selector of loginIndicators) {
      try {
        const el = doc.querySelector<HTMLElement>(selector);
        if (el && this.isVisibleElement(el)) {
          return "unauthenticated";
        }
      } catch {
        // Continue
      }
    }

    const loginBtn = Array.from(doc.querySelectorAll<HTMLElement>("button, a")).find((el) => {
      if (!this.isVisibleElement(el)) return false;
      const txt = (el.textContent || "").trim().toLowerCase();
      return txt === "log in" || txt === "sign up" || txt === "sign in";
    });
    if (loginBtn) {
      return "unauthenticated";
    }

    const authIndicators = [
      'img[alt*="profile" i]',
      'div[aria-label*="Profile" i]',
      'div[aria-label*="Account" i]',
      'svg[aria-label*="Account" i]',
    ];

    for (const selector of authIndicators) {
      try {
        const el = doc.querySelector(selector);
        if (el) return "authenticated";
      } catch {
        // Continue
      }
    }

    if (this.findInputElement(doc)) {
      return "authenticated";
    }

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
          if (!src || src.startsWith("data:image/svg") || seenUrls.has(src)) {
            return;
          }

          const width = img.naturalWidth || img.clientWidth || 0;
          const height = img.naturalHeight || img.clientHeight || 0;
          if (width < 256 || height < 256) {
            return;
          }
          // Generic `main img` can match web search thumbnails/brand logos instead of Meta Imagine outputs; require high-res or Meta CDN
          const isMetaCdn =
            src.includes("fbcdn.net") ||
            src.includes("cdninstagram.com") ||
            src.startsWith("blob:") ||
            src.startsWith("data:image/png");
          if (selector === "main img" && !isMetaCdn && (width < 768 || height < 432)) {
            return;
          }

          seenUrls.add(src);
          candidates.push({
            providerId: this.id,
            sourceUrl: src,
            width,
            height,
            altText: img.alt || "Generated by Meta AI",
          });
        });
      } catch {}
    }

    return candidates;
  }

  mountOverlayUI(
    doc: Document,
    onImport: (candidate: ImageCandidate) => void
  ): void {
    const candidates = this.findGeneratedImages(doc);
    for (const cand of candidates) {
      const img = Array.from(doc.querySelectorAll<HTMLImageElement>("img")).find(
        (i) => (i.currentSrc || i.src) === cand.sourceUrl
      );
      if (!img || !img.parentElement) continue;

      const parent = img.parentElement;
      if (parent.querySelector(".panelflow-import-badge")) {
        continue;
      }

      const computedPos = window.getComputedStyle(parent).position;
      if (computedPos === "static") {
        parent.style.position = "relative";
      }

      const badge = doc.createElement("button");
      badge.className = "panelflow-import-badge";
      badge.textContent = "📥 Import to PanelFlow";
      badge.style.position = "absolute";
      badge.style.top = "10px";
      badge.style.right = "10px";
      badge.style.zIndex = "9999";
      badge.style.backgroundColor = "#2563eb";
      badge.style.color = "#ffffff";
      badge.style.border = "none";
      badge.style.borderRadius = "6px";
      badge.style.padding = "6px 12px";
      badge.style.fontSize = "12px";
      badge.style.fontWeight = "600";
      badge.style.cursor = "pointer";
      badge.style.boxShadow = "0 2px 8px rgba(0,0,0,0.3)";
      badge.style.opacity = "0.9";
      badge.style.transition = "opacity 0.2s, transform 0.1s";

      badge.onclick = (e) => {
        e.preventDefault();
        e.stopPropagation();
        badge.textContent = "⏳ Importing...";
        badge.style.backgroundColor = "#16a34a";
        onImport(cand);
        setTimeout(() => {
          badge.textContent = "✓ In PanelFlow";
        }, 1200);
      };

      parent.appendChild(badge);
    }
  }
}
