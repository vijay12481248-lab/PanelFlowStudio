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
    "button[aria-label='Stop' i]",
    "button[aria-label*='Stop generation' i]",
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
      if (btnCount >= 1 && rect.height > 0 && rect.height <= 900) {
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

    // 0. Exact semantic match for Google Flow 2026 "Start generation" button anywhere visible
    const exactStartBtns = Array.from(
      doc.querySelectorAll<HTMLElement>(
        "button[aria-label='Start generation' i], button[aria-label*='Start generation' i], [role='button'][aria-label*='Start generation' i]"
      )
    ).filter((btn) => {
      if (!this.isVisibleElement(btn)) return false;
      if ((btn as HTMLButtonElement).disabled || btn.getAttribute("aria-disabled") === "true") return false;
      return !GoogleFlowAdapter.EXCLUDE_BTN_RE.test(this.getButtonLabel(btn));
    });
    if (exactStartBtns.length > 0) {
      return exactStartBtns[exactStartBtns.length - 1];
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
        lbl.includes("start generation") ||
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

    // 2. Google Flow 2026 Agent UI exposes the composer directly on /project/{id};
    //    skip legacy /collection/ hunting whenever the composer textbox is already mounted.
    const updatedPath = doc.location?.pathname || "";
    const agentComposer = doc.querySelector<HTMLElement>(
      "div[role='textbox'][aria-label*='What do you want to create' i], div[role='textbox'][aria-label*='Create an ad' i]"
    );
    if (updatedPath.includes("/project/") && !updatedPath.includes("/collection/") && !agentComposer) {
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
    if (existing) {
      // Reposition/unblock even if an older extension version mounted the badge over Start generation
      existing.style.right = "auto";
      existing.style.left = "12px";
      existing.style.bottom = "12px";
      existing.style.pointerEvents = "none";
      existing.style.opacity = "0.85";
      return;
    }

    const badge = doc.createElement("div");
    badge.id = "panelflow-flow-badge";
    badge.style.position = "fixed";
    badge.style.bottom = "12px";
    badge.style.left = "12px";
    badge.style.zIndex = "999999";
    badge.style.pointerEvents = "none";
    badge.style.padding = "5px 10px";
    badge.style.opacity = "0.85";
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

  private readInputText(el: HTMLElement): string {
    if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) return (el.value || "").trim();
    return (el.innerText || el.textContent || "").trim();
  }

  public lastSubmitDiag = "";

  private async sendTrustedClick(
    btn: HTMLElement
  ): Promise<{ success: boolean; error?: string; x?: number; y?: number; hit?: string }> {
    let rect = btn.getBoundingClientRect();
    const vw = window.innerWidth || document.documentElement.clientWidth || 1920;
    const vh = window.innerHeight || document.documentElement.clientHeight || 1080;
    const fullyVisible = rect.left >= 0 && rect.top >= 0 && rect.right <= vw && rect.bottom <= vh;
    if (!fullyVisible) {
      btn.scrollIntoView({ behavior: "instant", block: "nearest", inline: "nearest" });
      await new Promise((r) => setTimeout(r, 120));
      rect = btn.getBoundingClientRect();
    }
    const x = Math.max(1, Math.min(vw - 2, Math.round(rect.left + rect.width / 2)));
    const y = Math.max(1, Math.min(vh - 2, Math.round(rect.top + rect.height / 2)));
    const hitEl = document.elementFromPoint(x, y) as HTMLElement | null;
    const hitDesc = hitEl
      ? `${hitEl.tagName.toLowerCase()}#${hitEl.id || ""}[aria=${hitEl.getAttribute("aria-label") || ""}]`
      : "null";
    return new Promise((resolve) => {
      let settled = false;
      const done = (r: { success: boolean; error?: string; x?: number; y?: number; hit?: string }) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        resolve(r);
      };
      const timer = setTimeout(() => {
        done({ success: false, error: "TRUSTED_CLICK_TIMEOUT_5S", x, y, hit: hitDesc });
      }, 5000);
      try {
        chrome.runtime.sendMessage(
          { type: "TRUSTED_CLICK_VIA_DEBUGGER", payload: { x, y } },
          (res) => {
            if (chrome.runtime.lastError) {
              done({ success: false, error: chrome.runtime.lastError.message, x, y, hit: hitDesc });
              return;
            }
            done({ ...(res || { success: false, error: "empty response" }), x, y, hit: hitDesc });
          }
        );
      } catch (err: any) {
        done({ success: false, error: String(err?.message || err), x, y, hit: hitDesc });
      }
    });
  }

  /**
   * Robust submit for Google Flow 2026: click `button[aria-label="Start generation"]`
   * using real DOM click + CDP `isTrusted: true` click fallback, and VERIFY postcondition
   * (prompt cleared or generation active). Records exact diagnostic string on failure.
   */
  async triggerSubmitWithRetry(
    doc: Document,
    inputEl: HTMLElement,
    customSubmitSelector?: string,
    timeoutMs = 5000
  ): Promise<boolean> {
    this.lastSubmitDiag = "";
    // Guarantee our own floating overlays NEVER cover Google Flow's bottom-right Start generation button
    for (const overlayId of ["panelflow-flow-badge", "panelflow-bridge-hud"]) {
      const ov = doc.getElementById(overlayId);
      if (ov) {
        ov.style.right = "auto";
        ov.style.left = "12px";
        ov.style.bottom = "12px";
        ov.style.pointerEvents = "none";
      }
    }
    const beforeText = this.readInputText(inputEl);
    const baselineCardCount = this.findVideoEditorCards(doc).length;

    const waitPostcondition = async (waitMs: number): Promise<boolean> => {
      const t0 = Date.now();
      while (Date.now() - t0 < waitMs) {
        const curText = this.readInputText(inputEl);
        if (beforeText.length > 0 && curText.length === 0) return true;
        if (beforeText.length > 0 && curText.length < Math.floor(beforeText.length * 0.3)) return true;
        if (this.isGenerating(doc)) return true;
        if (this.findVideoEditorCards(doc).length > baselineCardCount) return true;
        const stopBtn = doc.querySelector("button[aria-label*='Stop' i], button[aria-label*='Cancel' i]");
        if (stopBtn && this.isVisibleElement(stopBtn as HTMLElement)) return true;
        await new Promise((r) => setTimeout(r, 250));
      }
      return false;
    };

    // Wait until Google Flow's full-screen <flow-loading-page> overlay is gone
    const loadWaitStart = Date.now();
    while (Date.now() - loadWaitStart < 15000) {
      const overlay = doc.querySelector("flow-loading-page");
      if (!overlay || !this.isVisibleElement(overlay as HTMLElement)) break;
      await new Promise((r) => setTimeout(r, 300));
    }

    // Wait briefly if Start generation button is still disabled or sliding in
    const findWaitStart = Date.now();
    let btn = this.findSubmitButton(doc, customSubmitSelector);
    while (Date.now() - findWaitStart < 8000) {
      if (btn) {
        const r = btn.getBoundingClientRect();
        const cx = Math.max(1, Math.min((window.innerWidth || 1920) - 2, Math.round(r.left + r.width / 2)));
        const cy = Math.max(1, Math.min((window.innerHeight || 1080) - 2, Math.round(r.top + r.height / 2)));
        const hit = doc.elementFromPoint(cx, cy) as HTMLElement | null;
        if (hit && (hit === btn || btn.contains(hit))) break;
      }
      await new Promise((r) => setTimeout(r, 300));
      btn = this.findSubmitButton(doc, customSubmitSelector);
    }
    if (!btn) {
      this.lastSubmitDiag = `no enabled Start generation button (beforeLen=${beforeText.length}, url=${doc.location?.href})`;
      return false;
    }

    // Attempt 1: real browser trusted mouse click via chrome.debugger (isTrusted: true)
    const cdpRes = await this.sendTrustedClick(btn);
    if (cdpRes.success && (await waitPostcondition(Math.min(4500, timeoutMs)))) {
      return true;
    }

    // Attempt 2: native DOM pointer/mouse/click sequence (never scroll off-screen!)
    const retryBtn = this.findSubmitButton(doc, customSubmitSelector) || btn;
    retryBtn.focus();
    retryBtn.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, cancelable: true }));
    retryBtn.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true }));
    retryBtn.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true }));
    retryBtn.click();
    if (await waitPostcondition(3500)) return true;

    // Attempt 3: Enter key on composer
    inputEl.focus();
    inputEl.dispatchEvent(
      new KeyboardEvent("keydown", {
        bubbles: true,
        cancelable: true,
        key: "Enter",
        code: "Enter",
        keyCode: 13,
        which: 13,
      })
    );
    if (await waitPostcondition(2500)) return true;

    const afterText = this.readInputText(inputEl);
    this.lastSubmitDiag = `cdp_ok=${cdpRes.success} cdp_err=${cdpRes.error || "none"} pos=(${cdpRes.x},${cdpRes.y}) hit=${cdpRes.hit || "?"} vw=${window.innerWidth} vh=${window.innerHeight} beforeLen=${beforeText.length} afterLen=${afterText.length} disabled=${(retryBtn as HTMLButtonElement).disabled} ariaDisabled=${retryBtn.getAttribute("aria-disabled")}`;
    return false;
  }

  private findVideoEditorCards(doc: Document): HTMLElement[] {
    return Array.from(
      doc.querySelectorAll<HTMLElement>(
        "div[role='button'][aria-label*='Open video in editor' i], button[aria-label*='Open video in editor' i], [role='button'][aria-label*='video' i]"
      )
    ).filter((el) => this.isVisibleElement(el) && !el.closest("nav, header"));
  }

  /**
   * Google Flow 2026 Agent UI renders completed videos as clickable
   * `div[role='button'][aria-label='Open video in editor']` cards before mounting `<video>`.
   * Detect new cards, click them to open the editor, and let standard video extraction run.
   */
  async waitForVideoCompletion(
    doc: Document,
    timeoutMs = 180000,
    onProgress?: (msg: string) => void,
    baseline?: { urlKeys: Set<string>; videoEls: WeakSet<HTMLVideoElement> },
    submitTs?: number,
    commandId?: string
  ): Promise<boolean> {
    const start = submitTs || Date.now();
    const baselineCards = new WeakSet<HTMLElement>(this.findVideoEditorCards(doc));
    const baselineCardCount = this.findVideoEditorCards(doc).length;
    let lastReport = 0;
    let openedCard = false;

    while (Date.now() - start < timeoutMs) {
      if (this.isCommandCancelled(commandId)) return false;
      const elapsed = Math.round((Date.now() - start) / 1000);
      if (onProgress && Date.now() - lastReport > 6000) {
        onProgress(`⏳ [5/6] Video rendering in Google Flow... (${elapsed}s elapsed)`);
        lastReport = Date.now();
      }

      // 1. Check standard mounted <video> element not in pre-submit baseline
      const allVideos = Array.from(doc.querySelectorAll<HTMLVideoElement>("video"));
      const readyVideo = allVideos.find((v) => {
        if (baseline?.videoEls?.has(v)) return false;
        const src = v.currentSrc || v.src || v.querySelector("source")?.getAttribute("src") || "";
        return v.readyState >= 1 || (!isNaN(v.duration) && v.duration > 0) || Boolean(src);
      });
      if (readyVideo && !this.isGenerating(doc)) {
        return true;
      }

      // 2. Check for new Flow 2026 Agent "Open video in editor" card
      if (!openedCard) {
        const cards = this.findVideoEditorCards(doc);
        const newCard =
          cards.find((c) => !baselineCards.has(c)) ||
          (cards.length > baselineCardCount ? cards[cards.length - 1] : null);
        if (newCard && !this.isGenerating(doc) && elapsed >= 4) {
          openedCard = true;
          onProgress?.("🎬 [5/6] Flow video card ready — opening video editor to mount MP4...");
          newCard.click();
          await new Promise((r) => setTimeout(r, 2500));
          continue;
        }
      }

      await this.sleepOrNetEvent(800, start);
    }
    return false;
  }
}
