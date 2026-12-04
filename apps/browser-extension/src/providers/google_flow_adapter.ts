/**
 * Google Flow Provider Adapter
 * Targets: https://flow.google.com/, https://flow.google.com/project/{id},
 * and legacy https://labs.google/fx/tools/video-fx
 */

import { BaseProviderAdapter } from "./base_adapter";
import type {
  AuthState,
  ImageCandidate,
  PreparedPrompt,
  ProviderCapabilities,
  ProviderId,
} from "../shared/types";

export class GoogleFlowAdapter extends BaseProviderAdapter {
  readonly id: ProviderId = "google_flow";
  readonly name = "Google Flow";
  readonly defaultUrl = "https://flow.google.com/";
  readonly targetDomains = [
    "flow.google.com",
    "labs.google",
    "aitestkitchen.withgoogle.com",
    "google.com/flow",
    "fx/tools/video-fx",
  ];

  readonly capabilities: ProviderCapabilities = {
    textToImage: true,
    imageToImage: false,
    textGeneration: false,
    multimodalVision: false,
    videoGeneration: true,
    aspectRatios: ["16:9", "9:16", "1:1"],
    negativePromptSupport: false,
    maxPromptLength: 2000,
    supportsImageImport: true,
  };

  readonly inputSelectors = [
    "textarea[placeholder*='prompt' i]",
    "textarea[placeholder*='video' i]",
    "textarea[placeholder*='Generate' i]",
    "textarea[aria-label*='Prompt' i]",
    "textarea[placeholder*='Describe' i]",
    "div[role='textbox'][contenteditable='true']",
    "div[contenteditable='true']",
    "textarea",
    "input[type='text'][placeholder*='prompt' i]",
    "input[type='text'][placeholder*='Describe' i]",
  ];

  readonly submitSelectors = [
    "button[type='submit']",
    "button[aria-label*='Generate' i]",
    "button[aria-label*='Send' i]",
    "button[aria-label*='Submit' i]",
    "button.generate-btn",
  ];

  readonly progressSelectors = [
    "div[role='progressbar']",
    ".progress",
    ".loading",
    ".spinner",
    "button[disabled][aria-label*='Generating' i]",
  ];

  readonly imageSelectors: string[] = [
    "img[src*='storage.googleapis.com']",
    "img[src*='googleusercontent.com']",
    "main img",
    "article img",
  ];

  readonly videoSelectors = [
    "video",
    "div[data-testid*='video'] video",
    "article video",
    ".video-container video",
    "source[type*='mp4']",
  ];

  readonly textResponseSelectors: string[] = [];

  static parseFlowLocation(raw?: string): { projectId: string; collectionId: string; targetUrl: string } {
    if (!raw) return { projectId: "", collectionId: "", targetUrl: "https://flow.google.com/" };
    const trimmed = raw.trim();

    // Check full URL or path with collection: /project/{p}/collection/{c}
    const fullMatch = trimmed.match(/project\/([a-zA-Z0-9_-]+)\/collection\/([a-zA-Z0-9_-]+)/i);
    if (fullMatch) {
      const p = fullMatch[1];
      const c = fullMatch[2];
      return {
        projectId: p,
        collectionId: c,
        targetUrl: `https://flow.google.com/project/${encodeURIComponent(p)}/collection/${encodeURIComponent(c)}`,
      };
    }

    // Check if /project/{p}
    const projMatch = trimmed.match(/project\/([a-zA-Z0-9_-]+)/i);
    if (projMatch) {
      const p = projMatch[1];
      return {
        projectId: p,
        collectionId: "",
        targetUrl: `https://flow.google.com/project/${encodeURIComponent(p)}`,
      };
    }

    // Check if raw string contains /collection/
    const clean = trimmed.replace(/^https?:\/\/[^/]+\/?/i, "").replace(/^project\//i, "").trim();
    if (clean.includes("/collection/")) {
      const parts = clean.split("/collection/");
      return {
        projectId: parts[0],
        collectionId: parts[1],
        targetUrl: `https://flow.google.com/project/${encodeURIComponent(parts[0])}/collection/${encodeURIComponent(parts[1])}`,
      };
    }

    if (clean) {
      return {
        projectId: clean,
        collectionId: "",
        targetUrl: `https://flow.google.com/project/${encodeURIComponent(clean)}`,
      };
    }

    return { projectId: "", collectionId: "", targetUrl: "https://flow.google.com/" };
  }

  static parseProjectId(raw?: string): string {
    return GoogleFlowAdapter.parseFlowLocation(raw).projectId;
  }

  private static readonly EXCLUDE_BTN_RE =
    /\b(collection|project|folder|settings|tune|help|close|back|attach|upload|frame|menu|delete|remove|clear|undo|redo|more|profile|account|share|download)\b/i;

  private getButtonLabel(el: HTMLElement): string {
    return (
      (el.innerText || el.textContent || "") +
      " " +
      (el.getAttribute("aria-label") || "") +
      " " +
      (el.getAttribute("title") || "")
    ).trim();
  }

  /** Walk upward from the prompt input to find the floating bottom composer box enclosing its action buttons. */
  private getComposerContainer(doc: Document, inputEl?: HTMLElement | null): HTMLElement | null {
    const inp = inputEl || this.findInputElement(doc);
    if (!inp) return null;
    const form = inp.closest("form");
    if (form && form.querySelectorAll("button").length > 0) {
      return form;
    }
    let cur: HTMLElement | null = inp.parentElement;
    for (let depth = 0; depth < 6 && cur && cur !== doc.body; depth++) {
      const rect = cur.getBoundingClientRect();
      const btnCount = cur.querySelectorAll("button, [role='button']").length;
      if (btnCount >= 1 && rect.height > 0 && rect.height <= 420) {
        if (btnCount >= 2 || depth >= 2) {
          return cur;
        }
      }
      cur = cur.parentElement;
    }
    return inp.parentElement;
  }

  /** Strictly scope submit lookup inside the composer box so top/sidebar "Create collection" is never clicked. */
  findSubmitButton(doc: Document, customSelector?: string): HTMLElement | null {
    if (customSelector) {
      try {
        const el = doc.querySelector<HTMLElement>(customSelector);
        if (
          el &&
          this.isVisibleElement(el) &&
          !(el as HTMLButtonElement).disabled &&
          el.getAttribute("aria-disabled") !== "true"
        ) {
          return el;
        }
      } catch {}
    }

    const inputEl = this.findInputElement(doc);
    const scope: ParentNode = this.getComposerContainer(doc, inputEl) || doc;
    const candidates = Array.from(scope.querySelectorAll<HTMLElement>("button, [role='button']")).filter((btn) => {
      if (!this.isVisibleElement(btn)) return false;
      if ((btn as HTMLButtonElement).disabled || btn.getAttribute("aria-disabled") === "true") return false;
      const lbl = this.getButtonLabel(btn);
      if (GoogleFlowAdapter.EXCLUDE_BTN_RE.test(lbl)) return false;
      return true;
    });

    // 1. Explicit Generate / Create / Send / Submit inside the composer container
    for (const btn of candidates) {
      const lbl = this.getButtonLabel(btn).toLowerCase();
      if (
        lbl.includes("generate") ||
        lbl.includes("create") ||
        lbl.includes("send") ||
        lbl.includes("submit") ||
        lbl.includes("arrow_forward") ||
        btn.getAttribute("type") === "submit"
      ) {
        return btn;
      }
    }

    // 2. Rightmost icon submit button inside the composer container (Google Flow's arrow submit button)
    if (scope !== doc && candidates.length > 0) {
      const iconBtns = candidates.filter((b) => Boolean(b.querySelector("svg")) || /arrow|spark/i.test(this.getButtonLabel(b)));
      const pool = iconBtns.length > 0 ? iconBtns : candidates;
      let rightmost = pool[pool.length - 1];
      let maxRight = -1;
      for (const b of pool) {
        const r = b.getBoundingClientRect().right;
        if (r >= maxRight) {
          maxRight = r;
          rightmost = b;
        }
      }
      return rightmost;
    }

    return null;
  }

  private clickComposerOption(scope: HTMLElement | null, patterns: RegExp[]): boolean {
    if (!scope) return false;
    const els = Array.from(scope.querySelectorAll<HTMLElement>("button, [role='button'], [role='tab'], [role='menuitemradio'], [role='option']"));
    for (const pat of patterns) {
      const match = els.find((el) => {
        if (!this.isVisibleElement(el)) return false;
        const lbl = this.getButtonLabel(el);
        if (!lbl || GoogleFlowAdapter.EXCLUDE_BTN_RE.test(lbl)) return false;
        return pat.test(lbl);
      });
      if (match) {
        match.click();
        return true;
      }
    }
    return false;
  }

  /**
   * Ensures Flow is inside an active `/project/{id}/collection/{collection-id}` editor
   * and configures Video/Image + Aspect Ratio strictly inside the composer widget.
   */
  async prepareWorkspace(
    doc: Document,
    prompt: PreparedPrompt,
    onProgress: (step: string) => void
  ): Promise<void> {
    const loc = GoogleFlowAdapter.parseFlowLocation(prompt.flowProjectId);
    const currentPath = doc.location?.pathname || "";

    // 1. If target has a collection URL, ensure we navigate into the collection
    if (loc.projectId && loc.collectionId) {
      const targetSubpath = `/project/${loc.projectId}/collection/${loc.collectionId}`;
      if (!currentPath.includes(targetSubpath)) {
        onProgress(`🎬 Navigating directly into collection: ${loc.collectionId.slice(0, 8)}...`);
        window.location.href = loc.targetUrl;
        await new Promise((r) => setTimeout(r, 4500));
        return;
      }
    } else if (loc.projectId) {
      if (!currentPath.includes(`/project/${loc.projectId}`)) {
        onProgress(`🎬 Opening Google Flow project ${loc.projectId.slice(0, 8)}...`);
        window.location.href = loc.targetUrl;
        await new Promise((r) => setTimeout(r, 4500));
        return;
      }
    } else if (!currentPath.includes("/project/")) {
      onProgress("✨ Clicking '+ New project' on Google Flow dashboard...");
      const dashBtns = Array.from(doc.querySelectorAll<HTMLElement>("button, [role='button']"));
      const newProjBtn = dashBtns.find((el) => this.isVisibleElement(el) && /\+?\s*new\s*project/i.test(this.getButtonLabel(el)));
      if (newProjBtn) {
        newProjBtn.click();
        const waitStart = Date.now();
        while (Date.now() - waitStart < 10000) {
          if ((doc.location?.pathname || "").includes("/project/")) break;
          await new Promise((r) => setTimeout(r, 400));
        }
        await new Promise((r) => setTimeout(r, 1000));
      }
    }

    // 2. Ensure we are inside an active collection (/collection/...) where video prompt input actually lives
    const updatedPath = doc.location?.pathname || "";
    if (updatedPath.includes("/project/") && !updatedPath.includes("/collection/")) {
      onProgress("📂 Entering active collection for video generation...");

      // Find an existing collection card to enter (never click create if cards exist!)
      const allEls = Array.from(doc.querySelectorAll<HTMLElement>("div, a, button, [role='button']"));
      const existingCollection = allEls.find((el) => {
        if (!this.isVisibleElement(el)) return false;
        const href = el.getAttribute("href") || "";
        if (href.includes("/collection/")) return true;
        const txt = (el.innerText || "").trim().toLowerCase();
        return (txt.includes("collection") && !txt.includes("new collection") && !txt.includes("create")) || txt.includes("untitled collection");
      });

      if (existingCollection) {
        onProgress("📂 Opening collection...");
        existingCollection.click();
        const waitStart = Date.now();
        while (Date.now() - waitStart < 8000) {
          if ((doc.location?.pathname || "").includes("/collection/")) break;
          await new Promise((r) => setTimeout(r, 400));
        }
      } else {
        // Only if zero collections exist on the project page, click "+ New collection"
        const newCollBtn = allEls.find((el) => {
          if (!this.isVisibleElement(el)) return false;
          const txt = this.getButtonLabel(el).toLowerCase();
          return txt.includes("new collection") || txt.includes("create collection");
        });
        if (newCollBtn) {
          newCollBtn.click();
          const waitStart = Date.now();
          while (Date.now() - waitStart < 8000) {
            if ((doc.location?.pathname || "").includes("/collection/")) break;
            await new Promise((r) => setTimeout(r, 400));
          }
        }
      }
      await new Promise((r) => setTimeout(r, 800));
    }

    const composerRoot = this.getComposerContainer(doc, this.findInputElement(doc, prompt.customSelectors?.input));
    if (!composerRoot) return;

    const isImageModality = prompt.modality === "image";
    if (isImageModality) {
      this.clickComposerOption(composerRoot, [/^image$/i, /^create\s*image$/i]);
    } else {
      const flowModeMap: Record<string, RegExp[]> = {
        text_to_video: [/^text\s*to\s*video$/i, /^video$/i],
        frames_to_video: [/^frames\s*to\s*video$/i],
        ingredients_to_video: [/^ingredients\s*to\s*video$/i],
      };
      const modePats = (prompt.flowMode && flowModeMap[prompt.flowMode]) || [/^text\s*to\s*video$/i, /^video$/i];
      this.clickComposerOption(composerRoot, modePats);
    }

    if (prompt.aspectRatio === "9:16") {
      this.clickComposerOption(composerRoot, [/9\s*:\s*16/i, /^portrait$/i]);
    } else if (prompt.aspectRatio === "16:9") {
      this.clickComposerOption(composerRoot, [/16\s*:\s*9/i, /^landscape$/i]);
    } else if (prompt.aspectRatio === "1:1") {
      this.clickComposerOption(composerRoot, [/1\s*:\s*1/i, /^square$/i]);
    }

    await new Promise((r) => setTimeout(r, 200));
  }

  checkAuthStatus(doc: Document): AuthState {
    const signInBtn = doc.querySelector(
      "a[href*='accounts.google.com'], button[aria-label*='Sign in' i], a:has(span:contains('Sign in'))"
    );
    if (signInBtn) return "unauthenticated";

    const userProfile = doc.querySelector(
      "img[src*='googleusercontent.com'], button[aria-label*='Google Account' i], [aria-label*='Account Information' i]"
    );
    if (userProfile) return "authenticated";

    return "unknown";
  }

  mountOverlayUI(
    doc: Document,
    _onImport: (candidate: ImageCandidate) => void
  ): void {
    const existing = doc.getElementById("panelflow-flow-badge");
    if (existing) return;

    const badge = doc.createElement("div");
    badge.id = "panelflow-flow-badge";
    badge.style.position = "fixed";
    badge.style.bottom = "16px";
    badge.style.right = "16px";
    badge.style.zIndex = "999999";
    badge.style.padding = "6px 12px";
    badge.style.background = "linear-gradient(135deg, #1e3a8a, #3b82f6)";
    badge.style.color = "#fff";
    badge.style.borderRadius = "20px";
    badge.style.fontSize = "12px";
    badge.style.fontWeight = "bold";
    badge.style.boxShadow = "0 4px 12px rgba(0,0,0,0.3)";
    badge.style.display = "flex";
    badge.style.alignItems = "center";
    badge.style.gap = "6px";
    badge.style.fontFamily = "system-ui, sans-serif";
    badge.innerHTML = `<span>🎥</span><span>PanelFlow Video Bridge Active</span>`;

    doc.body.appendChild(badge);
  }

  findGeneratedImages(doc: Document, customSelector?: string): ImageCandidate[] {
    const candidates: ImageCandidate[] = [];
    const seenUrls = new Set<string>();
    const selectors = customSelector ? [customSelector, ...this.imageSelectors] : this.imageSelectors;

    for (const selector of selectors) {
      try {
        doc.querySelectorAll<HTMLImageElement>(selector).forEach((img) => {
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
            altText: img.alt || "Generated by Google Flow",
          });
        });
      } catch {}
    }
    return candidates;
  }

  /** Prefer the main bottom prompt composer input; never type into header/collection/search boxes. */
  findInputElement(doc: Document, customSelector?: string): HTMLElement | null {
    if (customSelector) {
      const customEl = doc.querySelector<HTMLElement>(customSelector);
      if (customEl && this.isVisibleElement(customEl)) return customEl;
    }
    const candidates: HTMLElement[] = [];
    for (const sel of this.inputSelectors) {
      try {
        doc.querySelectorAll<HTMLElement>(sel).forEach((el) => {
          if (!this.isVisibleElement(el)) return;
          if (el.closest("nav, header")) return;
          const hint = (
            (el.getAttribute("placeholder") || "") +
            " " +
            (el.getAttribute("aria-label") || "")
          ).toLowerCase();
          if (/\b(search|collection|title|rename|filter)\b/.test(hint)) return;
          if (!candidates.includes(el)) candidates.push(el);
        });
      } catch {}
    }
    if (candidates.length === 0) {
      return super.findInputElement(doc, customSelector);
    }
    // Flow's prompt box sits near the bottom-center and is wider than sidebar inputs
    let best = candidates[candidates.length - 1];
    let bestScore = -1;
    for (const el of candidates) {
      const r = el.getBoundingClientRect();
      const score = r.top * 0.5 + r.width;
      if (score >= bestScore) {
        bestScore = score;
        best = el;
      }
    }
    return best;
  }
}
