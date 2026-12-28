/**
 * Abstract Base Provider Adapter for Browser Bridge
 */

import type {
  AuthState,
  CustomSelectors,
  DialogueSegment,
  ImageCandidate,
  NetApiEvent,
  PreparedPrompt,
  ProviderCapabilities,
  ProviderId,
  TextQueryResult,
  VideoCandidate,
  VideoQueryResult,
  VisionCritiqueResult,
} from "../shared/types";

export abstract class BaseProviderAdapter {
  abstract readonly id: ProviderId;
  abstract readonly name: string;
  abstract readonly defaultUrl: string;
  abstract readonly targetDomains: string[];
  abstract readonly capabilities: ProviderCapabilities;

  /** Input element selectors */
  abstract readonly inputSelectors: string[];
  /** Submit / send button selectors */
  abstract readonly submitSelectors: string[];
  /** Progress / stop / spinner selectors */
  abstract readonly progressSelectors: string[];
  /** Image output selectors */
  abstract readonly imageSelectors: string[];
  /** Text & markdown output selectors */
  readonly textResponseSelectors: string[] = [];
  /** Video output selectors */
  readonly videoSelectors: string[] = ["video", "source[type*='mp4']"];

  private cancelledCommands = new Set<string>();
  /** Persistent canonical image URLs already seen in this tab session so SPA history re-renders never get re-scraped as new output. */
  private tabSeenImageKeys = new Set<string>();

  cancelExecution(doc: Document, commandId?: string): boolean {
    if (commandId) {
      this.cancelledCommands.add(commandId);
    }
    const stopSelectors = [
      'button[data-testid="stop-button"]',
      'button[aria-label*="Stop" i]',
      'button[aria-label*="Cancel" i]',
      'div[aria-label*="Stop" i][role="button"]',
      'button[title*="Stop" i]',
    ];
    for (const sel of stopSelectors) {
      try {
        const el = doc.querySelector<HTMLElement>(sel);
        if (el && el.offsetParent !== null) {
          el.click();
          return true;
        }
      } catch {}
    }
    try {
      const candidates = Array.from(doc.querySelectorAll<HTMLElement>('button, [role="button"]'));
      for (const btn of candidates) {
        if (btn.offsetParent === null) continue;
        const txt = `${btn.getAttribute("aria-label") || ""} ${btn.innerText || ""}`.trim();
        if (/^(stop|stop generating|stop responding|cancel)$/i.test(txt)) {
          btn.click();
          return true;
        }
      }
    } catch {}
    return false;
  }

  protected isCommandCancelled(commandId?: string): boolean {
    return Boolean(commandId && this.cancelledCommands.has(commandId));
  }

  matchesTab(url: string): boolean {
    return this.targetDomains.some((domain) => url.includes(domain));
  }

  abstract checkAuthStatus(doc: Document): AuthState;

  isVisibleElement(el: HTMLElement | null): boolean {
    if (!el) return false;
    try {
      const style = window.getComputedStyle(el);
      if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
        return false;
      }
      const rect = el.getBoundingClientRect();
      return el.offsetParent !== null || (rect.width > 0 && rect.height > 0);
    } catch {
      return el.offsetParent !== null;
    }
  }

  findInputElement(doc: Document, customSelector?: string): HTMLElement | null {
    if (customSelector) {
      try {
        const el = doc.querySelector<HTMLElement>(customSelector);
        if (this.isVisibleElement(el)) return el;
      } catch {}
    }
    for (const selector of this.inputSelectors) {
      try {
        const matches = Array.from(doc.querySelectorAll<HTMLElement>(selector));
        const visible = matches.find((el) => this.isVisibleElement(el));
        if (visible) {
          return visible;
        }
      } catch {}
    }
    // Generic fallback for any visible textarea or contenteditable
    try {
      const generics = Array.from(doc.querySelectorAll<HTMLElement>("textarea, [contenteditable='true'], input[type='text']"));
      const visible = generics.find((el) => this.isVisibleElement(el));
      if (visible) return visible;
    } catch {}
    return null;
  }

  findSubmitButton(doc: Document, customSelector?: string): HTMLElement | null {
    if (customSelector) {
      try {
        const el = doc.querySelector<HTMLElement>(customSelector);
        if (this.isVisibleElement(el) && !(el as HTMLButtonElement).disabled && el!.getAttribute("aria-disabled") !== "true") {
          return el;
        }
      } catch {}
    }
    for (const selector of this.submitSelectors) {
      try {
        const matches = Array.from(doc.querySelectorAll<HTMLElement>(selector));
        const valid = matches.find(
          (el) => this.isVisibleElement(el) && !(el as HTMLButtonElement).disabled && el.getAttribute("aria-disabled") !== "true"
        );
        if (valid) {
          return valid;
        }
      } catch {}
    }
    // Generic fallback: button with send/submit/imagine/generate icon or text
    const buttons = Array.from(doc.querySelectorAll<HTMLElement>("button, [role='button']"));
    for (const btn of buttons) {
      const aria = (btn.getAttribute("aria-label") || "").toLowerCase();
      const txt = (btn.textContent || "").toLowerCase();
      if (
        (aria.includes("send") || aria.includes("submit") || aria.includes("imagine") || aria.includes("generate") ||
         txt.includes("send") || txt.includes("submit") || txt.includes("imagine") || txt.includes("generate")) &&
        !aria.includes("feedback") &&
        !aria.includes("stop") &&
        !txt.includes("feedback") &&
        this.isVisibleElement(btn) &&
        !(btn as HTMLButtonElement).disabled &&
        btn.getAttribute("aria-disabled") !== "true"
      ) {
        return btn;
      }
    }
    return null;
  }

  injectPromptText(inputEl: HTMLElement, text: string): void {
    inputEl.focus();
    if (inputEl instanceof HTMLTextAreaElement || inputEl instanceof HTMLInputElement) {
      const proto = inputEl instanceof HTMLTextAreaElement ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
      const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
      if (setter) {
        setter.call(inputEl, text);
      } else {
        inputEl.value = text;
      }
      inputEl.dispatchEvent(new Event("input", { bubbles: true }));
      inputEl.dispatchEvent(new Event("change", { bubbles: true }));
    } else if (inputEl.isContentEditable) {
      const doc = inputEl.ownerDocument || document;
      inputEl.click();
      inputEl.focus();

      // Ensure an active Selection range sits inside inputEl (critical for ProseMirror/Lexical/Quill)
      try {
        const sel = window.getSelection();
        if (sel) {
          const range = doc.createRange();
          range.selectNodeContents(inputEl);
          sel.removeAllRanges();
          sel.addRange(range);
        }
      } catch {}

      try {
        doc.execCommand("selectAll", false);
        doc.execCommand("insertText", false, text);
      } catch {}

      const normalizeWs = (s: string) => s.replace(/\s+/g, " ").trim();
      const currentText = inputEl.innerText || inputEl.textContent || "";
      if (normalizeWs(currentText) !== normalizeWs(text)) {
        // Re-select inside inputEl and dispatch simulated ClipboardEvent paste (ProseMirror handlePaste)
        try {
          const sel = window.getSelection();
          if (sel) {
            const range = doc.createRange();
            range.selectNodeContents(inputEl);
            sel.removeAllRanges();
            sel.addRange(range);
          }
          const dt = new DataTransfer();
          dt.setData("text/plain", text);
          inputEl.dispatchEvent(
            new ClipboardEvent("paste", {
              bubbles: true,
              cancelable: true,
              clipboardData: dt,
            })
          );
        } catch {}

        const afterPaste = (inputEl.innerText || inputEl.textContent || "").trim();
        if (!afterPaste) {
          // Update inner <p> cleanly without destroying ProseMirror paragraph wrapper
          const p = inputEl.querySelector("p");
          if (p) {
            p.textContent = text;
          } else {
            inputEl.textContent = text;
          }
        }
        inputEl.dispatchEvent(new InputEvent("beforeinput", { bubbles: true, cancelable: true, inputType: "insertText", data: text }));
        inputEl.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: text }));
      } else {
        // Text already populated via execCommand; notify framework observers without double-pasting
        inputEl.dispatchEvent(new Event("input", { bubbles: true }));
      }
      inputEl.dispatchEvent(new Event("change", { bubbles: true }));
    }
    inputEl.focus();
  }

  triggerSubmit(doc: Document, inputEl: HTMLElement, customSubmitSelector?: string): boolean {
    const btn = this.findSubmitButton(doc, customSubmitSelector);
    if (btn) {
      btn.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
      btn.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
      btn.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
      btn.click();
      return true;
    }

    // Fallback: Dispatch Enter key events on input
    const enterDown = new KeyboardEvent("keydown", {
      bubbles: true,
      cancelable: true,
      key: "Enter",
      code: "Enter",
      keyCode: 13,
      which: 13,
    });
    inputEl.dispatchEvent(enterDown);

    const enterUp = new KeyboardEvent("keyup", {
      bubbles: true,
      cancelable: true,
      key: "Enter",
      code: "Enter",
      keyCode: 13,
      which: 13,
    });
    inputEl.dispatchEvent(enterUp);
    return true;
  }

  /** Wait via MutationObserver for dynamic composers (e.g. ChatGPT/Claude swapping mic->send) before submitting. */
  async triggerSubmitWithRetry(doc: Document, inputEl: HTMLElement, customSubmitSelector?: string, timeoutMs = 3500): Promise<boolean> {
    const immediate = this.findSubmitButton(doc, customSubmitSelector);
    if (immediate && immediate.isConnected) {
      return this.triggerSubmit(doc, inputEl, customSubmitSelector);
    }

    const appearedBtn = await new Promise<HTMLElement | null>((resolve) => {
      let resolved = false;
      const done = (btn: HTMLElement | null) => {
        if (resolved) return;
        resolved = true;
        observer.disconnect();
        clearTimeout(timer);
        resolve(btn);
      };

      const observer = new MutationObserver(() => {
        const btn = this.findSubmitButton(doc, customSubmitSelector);
        if (btn && btn.isConnected) {
          done(btn);
        }
      });

      const timer = setTimeout(() => done(this.findSubmitButton(doc, customSubmitSelector)), timeoutMs);
      const observeRoot = inputEl.closest("form") || doc.body;
      if (observeRoot) {
        observer.observe(observeRoot, { childList: true, subtree: true, attributes: true });
      } else {
        done(null);
      }
    });

    if (appearedBtn) {
      return this.triggerSubmit(doc, inputEl, customSubmitSelector);
    }
    return this.triggerSubmit(doc, inputEl, customSubmitSelector);
  }

  isGenerating(doc: Document): boolean {
    for (const selector of this.progressSelectors) {
      try {
        const els = Array.from(doc.querySelectorAll<HTMLElement>(selector));
        const active = els.some(
          (el) => this.isVisibleElement(el) && el.getAttribute("aria-hidden") !== "true"
        );
        if (active) {
          return true;
        }
      } catch {}
    }
    return false;
  }

  async waitForGenerationCompletion(doc: Document, timeoutMs = 90000): Promise<boolean> {
    const startTime = Date.now();
    let hasStarted = false;

    while (Date.now() - startTime < timeoutMs) {
      const generating = this.isGenerating(doc);
      if (generating) {
        hasStarted = true;
      } else if (hasStarted && !generating) {
        // Settle time for images to mount into DOM
        await new Promise((r) => setTimeout(r, 2500));
        return true;
      }
      await new Promise((r) => setTimeout(r, 700));
    }
    return false;
  }

  async stagePrompt(
    doc: Document,
    prompt: PreparedPrompt
  ): Promise<{ success: boolean; error?: string }> {
    const inputEl = this.findInputElement(doc, prompt.customSelectors?.input);
    if (!inputEl) {
      return { success: false, error: "Prompt input element not found" };
    }
    const textToInsert = prompt.engineeredPrompt || prompt.rawPrompt;
    this.injectPromptText(inputEl, textToInsert);
    return { success: true };
  }

  abstract findGeneratedImages(doc: Document, customSelector?: string): ImageCandidate[];

  async extractImagesWithBlobs(doc: Document, customImageSelector?: string): Promise<ImageCandidate[]> {
    const candidates = this.findGeneratedImages(doc, customImageSelector);
    return this.extractSpecificImagesWithBlobs(doc, candidates);
  }

  async extractSpecificImagesWithBlobs(doc: Document, candidates: ImageCandidate[]): Promise<ImageCandidate[]> {
    for (const cand of candidates) {
      if (cand.sourceUrl.startsWith("data:")) {
        const idx = cand.sourceUrl.indexOf(",");
        if (idx >= 0) {
          cand.dataBase64 = cand.sourceUrl.slice(idx + 1);
          const mimeMatch = cand.sourceUrl.match(/^data:([^;]+);/i);
          cand.mimeType = mimeMatch ? mimeMatch[1] : "image/png";
          continue;
        }
      }

      try {
        const ctrl = new AbortController();
        const tid = setTimeout(() => ctrl.abort(), 10000);
        const resp = await fetch(cand.sourceUrl, { credentials: "include", signal: ctrl.signal });
        clearTimeout(tid);
        if (resp.ok) {
          const blob = await resp.blob();
          cand.mimeType = blob.type || "image/png";
          cand.dataBase64 = await new Promise<string>((resolve, reject) => {
            const reader = new FileReader();
            reader.onloadend = () => {
              const res = reader.result as string;
              const idx = res.indexOf(",");
              resolve(idx >= 0 ? res.slice(idx + 1) : res);
            };
            reader.onerror = reject;
            reader.readAsDataURL(blob);
          });
        }
      } catch {}

      // Fallback 1: render existing DOM <img> element to <canvas>
      if (!cand.dataBase64 && cand.sourceUrl) {
        try {
          const imgEl = Array.from(doc.querySelectorAll<HTMLImageElement>("img")).find(
            (el) => el.src === cand.sourceUrl || el.currentSrc === cand.sourceUrl
          );
          if (imgEl && imgEl.naturalWidth > 0 && imgEl.naturalHeight > 0) {
            const canvas = doc.createElement("canvas");
            canvas.width = imgEl.naturalWidth;
            canvas.height = imgEl.naturalHeight;
            const ctx = canvas.getContext("2d");
            if (ctx) {
              ctx.drawImage(imgEl, 0, 0);
              const dataUrl = canvas.toDataURL("image/png");
              const idx = dataUrl.indexOf(",");
              cand.dataBase64 = idx >= 0 ? dataUrl.slice(idx + 1) : dataUrl;
              cand.mimeType = "image/png";
            }
          }
        } catch {}
      }

      // Fallback 2: CORS-enabled Image loader for tainted <img> elements when CDN allows anonymous CORS
      if (!cand.dataBase64 && cand.sourceUrl && cand.sourceUrl.startsWith("http")) {
        try {
          const dataUrl = await new Promise<string | null>((resolve) => {
            const tmp = new Image();
            tmp.crossOrigin = "anonymous";
            const timer = setTimeout(() => resolve(null), 6000);
            tmp.onload = () => {
              clearTimeout(timer);
              try {
                const canvas = doc.createElement("canvas");
                canvas.width = tmp.naturalWidth || cand.width || 1024;
                canvas.height = tmp.naturalHeight || cand.height || 1024;
                const ctx = canvas.getContext("2d");
                if (!ctx) return resolve(null);
                ctx.drawImage(tmp, 0, 0);
                resolve(canvas.toDataURL("image/png"));
              } catch {
                resolve(null);
              }
            };
            tmp.onerror = () => {
              clearTimeout(timer);
              resolve(null);
            };
            tmp.src = cand.sourceUrl;
          });
          if (dataUrl) {
            const idx = dataUrl.indexOf(",");
            cand.dataBase64 = idx >= 0 ? dataUrl.slice(idx + 1) : dataUrl;
            cand.mimeType = "image/png";
          }
        } catch {}
      }
    }
    return candidates;
  }

  /**
   * Tests element selectors and briefly highlights matched elements on the active page.
   */
  testSelectors(doc: Document, custom?: CustomSelectors): {
    inputFound: boolean;
    buttonFound: boolean;
    imagesCount: number;
    responsesCount: number;
    videosCount: number;
    details: string;
  } {
    const input = this.findInputElement(doc, custom?.input);
    const button = this.findSubmitButton(doc, custom?.submit);
    const images = this.findGeneratedImages(doc, custom?.image);
    const responses = this.getResponseElements(doc, custom?.responseContainer);
    const videos = Array.from(doc.querySelectorAll<HTMLVideoElement>(custom?.video || "video"));

    const flashElement = (el: HTMLElement | null, color: string) => {
      if (!el) return;
      const prev = el.style.outline;
      el.style.outline = `3px dashed ${color}`;
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      setTimeout(() => {
        el.style.outline = prev;
      }, 3500);
    };

    flashElement(input, "#06b6d4"); // cyan for input
    flashElement(button, "#10b981"); // green for submit button
    if (responses.length > 0) flashElement(responses[responses.length - 1], "#a855f7");
    if (videos.length > 0) flashElement(videos[videos.length - 1], "#f59e0b");

    let formBtns = "";
    try {
      const form = input?.closest("form");
      if (form) {
        formBtns = Array.from(form.querySelectorAll("button"))
          .map((b) => b.getAttribute("data-testid") || b.id || b.getAttribute("aria-label") || "btn")
          .slice(0, 6)
          .join(",");
      }
    } catch {}

    const latestApi = this.getRecentNetEvents().slice(-3).map((e) => `${e.method}:${e.endpoint}(${e.status})`).join(", ");
    const isGen = this.isGenerating(doc);
    const auth = this.checkAuthStatus(doc);
    const alertMsg = this.detectRateLimitInDom(doc);
    const mainEl = doc.querySelector("main") || doc.body;
    const mainLen = (mainEl?.textContent || "").trim().length;
    let mainHint = "";
    if (responses.length === 0 && mainEl && mainLen > 80) {
      const nodes = Array.from(mainEl.querySelectorAll<HTMLElement>("[data-message-author-role], [data-testid], article, section, div.markdown, div.prose"))
        .filter((el) => !el.closest("form, nav, aside") && ((el.textContent || "").trim().length >= 40))
        .slice(0, 4)
        .map((el) => `${el.tagName.toLowerCase()}[role=${el.getAttribute("data-message-author-role") || ""},tid=${el.getAttribute("data-testid") || ""},cls=${String(el.className || "").slice(0, 24)}]`);
      if (nodes.length > 0) mainHint = ` | MainNodes: [${nodes.join(", ")}]`;
    }

    return {
      inputFound: input !== null,
      buttonFound: button !== null,
      imagesCount: images.length,
      responsesCount: responses.length,
      videosCount: videos.length,
      details: `URL: ${doc.location?.hostname || "?"} | Auth: ${auth} | Gen: ${isGen} | MainChars: ${mainLen}${mainHint}${alertMsg ? " | Alert: " + alertMsg.slice(0, 60) : ""} | Input: ${input ? "Found (" + input.tagName.toLowerCase() + "#" + (input.id || "") + ")" : "Not found"} | Submit: ${button ? "Found" : "Not found"} | FormBtns: [${formBtns}] | Images: ${images.length} | TextTurns: ${responses.length} | Videos: ${videos.length}${latestApi ? " | RecentAPI: [" + latestApi + "]" : ""}`,
    };
  }

  getRecentNetEvents(): NetApiEvent[] {
    const buf = (window as any).__PANELFLOW_NET_EVENTS__;
    return Array.isArray(buf) ? buf : [];
  }

  getLatestNetEventAfter(sinceMs: number): NetApiEvent | null {
    const events = this.getRecentNetEvents();
    let fallback: NetApiEvent | null = null;
    for (let i = events.length - 1; i >= 0; i--) {
      const ev = events[i];
      if (ev.completedAt < sinceMs) continue;
      if (ev.isRateLimit || ev.isGeneration === true || ev.text || (ev.mediaUrls && ev.mediaUrls.length > 0)) {
        return ev;
      }
      if (!fallback && ev.isGeneration !== false && !ev.sessionTerminated) {
        fallback = ev;
      }
    }
    return fallback;
  }

  getPostSubmitMediaUrls(sinceMs: number): string[] {
    const urls = new Set<string>();
    for (const ev of this.getRecentNetEvents()) {
      if (ev.completedAt < sinceMs || !ev.mediaUrls) continue;
      for (const u of ev.mediaUrls) urls.add(u);
    }
    return Array.from(urls);
  }

  detectRateLimitInDom(doc: Document): string | null {
    const selectors = [
      "[role='alert']",
      ".text-token-text-danger",
      "[data-testid*='limit' i]",
      "[class*='toast' i]",
      "[class*='banner' i]",
      "[class*='error' i]",
    ];
    const markers = [
      "reached your limit",
      "you've reached",
      "you have reached",
      "usage limit",
      "message limit",
      "too many requests",
      "rate limit",
      "start a new chat",
      "try again later",
    ];
    for (const sel of selectors) {
      try {
        const els = Array.from(doc.querySelectorAll<HTMLElement>(sel));
        for (const el of els) {
          if (!this.isVisibleElement(el)) continue;
          const txt = (el.innerText || el.textContent || "").trim();
          const low = txt.toLowerCase();
          if (markers.some((m) => low.includes(m))) {
            return txt.slice(0, 240);
          }
        }
      } catch {}
    }
    return null;
  }

  private lastWokenNetTs = 0;

  /** Wait up to `ms` via macrotask timer, waking at most once per newly arrived net event (never microtask-spinning). */
  sleepOrNetEvent(ms: number, sinceMs: number): Promise<void> {
    const latest = this.getLatestNetEventAfter(sinceMs);
    if (latest && latest.completedAt > this.lastWokenNetTs) {
      this.lastWokenNetTs = latest.completedAt;
      return new Promise<void>((resolve) => setTimeout(resolve, 120));
    }
    return new Promise<void>((resolve) => {
      const onNet = (ev: Event) => {
        const ts = (ev as CustomEvent)?.detail?.completedAt || Date.now();
        this.lastWokenNetTs = Math.max(this.lastWokenNetTs, ts);
        clearTimeout(t);
        window.removeEventListener("panelflow-api-response", onNet);
        setTimeout(resolve, 120);
      };
      const t = setTimeout(() => {
        window.removeEventListener("panelflow-api-response", onNet);
        resolve();
      }, ms);
      window.addEventListener("panelflow-api-response", onNet, { once: true });
    });
  }

  private getCanonicalImageKey(src: string): string {
    if (!src) return "";
    if (src.startsWith("http://") || src.startsWith("https://")) {
      try {
        const u = new URL(src);
        return `${u.origin}${u.pathname}`;
      } catch {
        return src;
      }
    }
    return src;
  }

  private filterNewlyGeneratedImages(
    doc: Document,
    candidates: ImageCandidate[],
    initialUrlKeys: Set<string>,
    initialImgEls: WeakSet<HTMLImageElement>,
    anchorImgEl: HTMLImageElement | null
  ): ImageCandidate[] {
    const domImgs = Array.from(doc.querySelectorAll<HTMLImageElement>("img"));
    return candidates.filter((cand) => {
      const key = this.getCanonicalImageKey(cand.sourceUrl);
      if (
        initialUrlKeys.has(cand.sourceUrl) ||
        (key && initialUrlKeys.has(key)) ||
        this.tabSeenImageKeys.has(cand.sourceUrl) ||
        (key && this.tabSeenImageKeys.has(key))
      ) {
        return false;
      }
      const imgEl = domImgs.find((el) => (el.currentSrc || el.src) === cand.sourceUrl);
      if (imgEl) {
        if (initialImgEls.has(imgEl)) return false;
        if (anchorImgEl && anchorImgEl.isConnected && imgEl !== anchorImgEl) {
          const pos = anchorImgEl.compareDocumentPosition(imgEl);
          // Exclude any re-mounted/scrolled image that sits ABOVE the last pre-submit image in the chat history
          if ((pos & Node.DOCUMENT_POSITION_PRECEDING) !== 0 && (pos & Node.DOCUMENT_POSITION_FOLLOWING) === 0) {
            return false;
          }
        }
      }
      return true;
    });
  }

  private captureImageBaseline(doc: Document, customSelector?: string): {
    urlKeys: Set<string>;
    imgEls: WeakSet<HTMLImageElement>;
    anchorImgEl: HTMLImageElement | null;
  } {
    const existing = this.findGeneratedImages(doc, customSelector);
    const urlKeys = new Set<string>();
    const imgEls = new WeakSet<HTMLImageElement>();
    const allDomImgs = Array.from(doc.querySelectorAll<HTMLImageElement>("img"));
    let anchorImgEl: HTMLImageElement | null = null;

    for (const c of existing) {
      urlKeys.add(c.sourceUrl);
      this.tabSeenImageKeys.add(c.sourceUrl);
      const ck = this.getCanonicalImageKey(c.sourceUrl);
      if (ck) {
        urlKeys.add(ck);
        this.tabSeenImageKeys.add(ck);
      }
      const match = allDomImgs.find((el) => (el.currentSrc || el.src) === c.sourceUrl);
      if (match) {
        imgEls.add(match);
        anchorImgEl = match;
      }
    }
    return { urlKeys, imgEls, anchorImgEl };
  }

  /** Optional workspace preparation hook (e.g., opening Google Flow /project/{id} & setting aspect ratio/mode). */
  async prepareWorkspace(
    _doc: Document,
    _prompt: PreparedPrompt,
    _onProgress: (step: string) => void
  ): Promise<void> {}

  /**
   * Complete end-to-end automated execution:
   * 1. Optionally resets thread and records pre-existing image baseline (URLs + DOM nodes + anchor)
   * 2. Injects prompt
   * 3. Triggers submit
   * 4. Waits non-blockingly for generation
   * 5. Scrapes ONLY newly generated images with blobs
   */
  async executeGeneration(
    doc: Document,
    prompt: PreparedPrompt,
    onProgress: (step: string) => void
  ): Promise<{ success: boolean; images: ImageCandidate[]; error?: string }> {
    const custom = prompt.customSelectors;

    await this.prepareWorkspace(doc, prompt, onProgress);

    if (prompt.resetSession) {
      onProgress("🔄 Resetting chat session for clean thread...");
      await this.startNewSession(doc);
      await new Promise((r) => setTimeout(r, 800));
    }

    const baseline = this.captureImageBaseline(doc, custom?.image);

    onProgress("🔍 [3/6] Locating prompt input element on webpage...");
    const inputEl = this.findInputElement(doc, custom?.input);
    if (!inputEl) {
      return { success: false, images: [], error: `Could not find input element for ${this.name}. Try teaching selectors!` };
    }

    onProgress("✍️ [4/6] Typing engineered prompt into webpage...");
    const text = prompt.engineeredPrompt || prompt.rawPrompt;
    this.injectPromptText(inputEl, text);
    await new Promise((r) => setTimeout(r, 150));

    const submitTs = Date.now();
    onProgress("🖱️ [5/6] Automatically clicking generate / send button...");
    const triggered = await this.triggerSubmitWithRetry(doc, inputEl, custom?.submit);
    if (!triggered) {
      return { success: false, images: [], error: "Failed to trigger generate/submit button" };
    }

    onProgress("⏳ [6/6] Waiting for AI generation completion...");
    // Non-blocking macrotask poll + DOM image stabilization (handles 1-10+ images without freezing page)
    const startWait = Date.now();
    let hasStarted = false;
    let lastNewCount = 0;
    let lastNewChangeTs = startWait;
    while (Date.now() - startWait < 90000) {
      if (this.isCommandCancelled(prompt.id)) {
        return { success: false, images: [], error: "Stopped by user" };
      }
      const elapsed = Date.now() - startWait;
      const netEvt = this.getLatestNetEventAfter(submitTs);
      const generating = this.isGenerating(doc);
      const currentImgs = this.findGeneratedImages(doc, custom?.image);
      const newImgs = this.filterNewlyGeneratedImages(doc, currentImgs, baseline.urlKeys, baseline.imgEls, baseline.anchorImgEl);
      const hasNewImage = newImgs.length > 0;

      if (newImgs.length > lastNewCount) {
        lastNewCount = newImgs.length;
        lastNewChangeTs = Date.now();
      }
      if (generating || hasNewImage) {
        hasStarted = true;
      }

      const settledTime = Date.now() - lastNewChangeTs;
      if (netEvt && !generating && hasNewImage && settledTime >= 900) {
        await new Promise((r) => setTimeout(r, 200));
        break;
      }
      if (hasNewImage && !generating && settledTime >= 1500 && elapsed > 3500 && (hasStarted || Boolean(netEvt))) {
        await new Promise((r) => setTimeout(r, 250));
        break;
      }
      // Escape hatch if portal keeps a persistent progress/skeleton selector alive after images already rendered
      if (hasNewImage && generating && settledTime >= 4000 && elapsed > 7000) {
        await new Promise((r) => setTimeout(r, 250));
        break;
      }
      if (hasStarted && !generating && !hasNewImage && elapsed > 5000 && netEvt?.mediaUrls?.length) {
        await new Promise((r) => setTimeout(r, 300));
        break;
      }
      await this.sleepOrNetEvent(350, submitTs);
    }

    onProgress("🖼️ Scraping high-resolution artwork...");
    const postImgs = this.findGeneratedImages(doc, custom?.image);
    const scopedCandidates = this.filterNewlyGeneratedImages(doc, postImgs, baseline.urlKeys, baseline.imgEls, baseline.anchorImgEl);
    let images = await this.extractSpecificImagesWithBlobs(doc, scopedCandidates);

    // Fallback ONLY from network URLs intercepted AFTER this prompt was submitted (never re-scrape old turns)
    if (images.length === 0) {
      const netEvt = this.getLatestNetEventAfter(submitTs);
      if (netEvt?.mediaUrls && netEvt.mediaUrls.length > 0) {
        for (const mUrl of netEvt.mediaUrls.slice(0, 12)) {
          const key = this.getCanonicalImageKey(mUrl);
          if (!baseline.urlKeys.has(mUrl) && !(key && baseline.urlKeys.has(key))) {
            images.push({ providerId: this.id, sourceUrl: mUrl, width: 1024, height: 1024, prompt: text });
          }
        }
      }
    }

    for (const img of images) {
      img.prompt = text;
      img.projectId = prompt.projectId;
      img.panelId = prompt.panelId;
      if (img.sourceUrl) {
        this.tabSeenImageKeys.add(img.sourceUrl);
        const ck = this.getCanonicalImageKey(img.sourceUrl);
        if (ck) this.tabSeenImageKeys.add(ck);
      }
    }

    onProgress(`✓ Successfully scraped ${images.length} image(s)! Ingesting into PanelFlow...`);
    return { success: true, images };
  }

  extractLastResponseText(doc: Document, customSelector?: string): { text: string; markdown: string } {
    const selectors = customSelector ? [customSelector, ...this.textResponseSelectors] : this.textResponseSelectors;
    for (const selector of selectors) {
      try {
        const matches = Array.from(doc.querySelectorAll<HTMLElement>(selector));
        if (matches.length > 0) {
          const lastEl = matches[matches.length - 1];
          const clone = lastEl.cloneNode(true) as HTMLElement;
          clone.querySelectorAll(".panelflow-import-badge, #panelflow-bridge-hud, #panelflow-flow-badge").forEach((b) => b.remove());
          const rawText = (lastEl.innerText || lastEl.textContent || "").replace(/📥?\s*Import to PanelFlow/gi, "").trim();
          const cleanedText = (clone.textContent || "").replace(/📥?\s*Import to PanelFlow/gi, "").trim();
          const text = rawText.length > 0 ? rawText : cleanedText;
          const markdown = (clone.innerHTML || text).trim();
          if (text.length > 0) {
            return { text, markdown };
          }
        }
      } catch {}
    }
    return { text: "", markdown: "" };
  }

  parseDialogueSegments(text: string): DialogueSegment[] {
    const segments: DialogueSegment[] = [];
    const lines = text.split("\n");
    // Matches patterns like "Speaker: dialogue", "Speaker (Emotion): dialogue", or "[Speaker]: dialogue"
    const regex = /^(?:\[|\b)([A-Z0-9_\-\s]{2,24})(?:\s*\(([^)]+)\))?(?:\])?\s*:\s*(.+)$/i;
    for (const line of lines) {
      const trimmed = line.trim();
      const match = regex.exec(trimmed);
      if (match) {
        segments.push({
          speaker: match[1].trim(),
          emotion: match[2]?.trim(),
          text: match[3].trim(),
        });
      }
    }
    return segments;
  }

  getResponseElements(doc: Document, customSelector?: string): HTMLElement[] {
    const selectors = customSelector ? [customSelector, ...this.textResponseSelectors] : this.textResponseSelectors;
    for (const selector of selectors) {
      try {
        const matches = Array.from(doc.querySelectorAll<HTMLElement>(selector));
        if (matches.length > 0) {
          return matches;
        }
      } catch {}
    }
    return [];
  }

  async startNewSession(doc: Document): Promise<boolean> {
    const newChatSelectors = [
      "a[href='/']",
      "button[data-testid='create-new-chat-button']",
      "button[aria-label*='New chat' i]",
      "button[data-test-id='new-chat-button']",
      "a[href='/app']",
      "nav a[href='/']",
    ];
    for (const sel of newChatSelectors) {
      try {
        const btn = doc.querySelector<HTMLElement>(sel);
        if (btn && btn.offsetParent !== null) {
          btn.click();
          await new Promise((r) => setTimeout(r, 1200));
          return true;
        }
      } catch {}
    }
    return false;
  }

  /**
   * Automated text, screenplay, and narration generation:
   * Supports multi-turn chat continuity and optional thread reset.
   * 1. Resets session if requested
   * 2. Injects prompt into chat input
   * 3. Triggers submit
   * 4. Waits for streaming response to finish
   * 5. Scrapes and parses text, markdown, and dialogue
   */
  async executeTextGeneration(
    doc: Document,
    prompt: PreparedPrompt,
    onProgress: (step: string) => void
  ): Promise<TextQueryResult> {
    const custom = prompt.customSelectors;

    if (prompt.resetSession) {
      onProgress("🔄 Resetting chat session for clean thread...");
      await this.startNewSession(doc);
      await new Promise((r) => setTimeout(r, 800));
    }

    const initialResponses = this.getResponseElements(doc, custom?.responseContainer);
    const initialCount = initialResponses.length;
    const initialLastText = initialResponses.length > 0 ? (initialResponses[initialResponses.length - 1].innerText || "").trim() : "";
    const imageBaseline = this.captureImageBaseline(doc, custom?.image);

    onProgress("🔍 [3/6] Locating prompt input element on webpage...");
    const inputEl = this.findInputElement(doc, custom?.input);
    if (!inputEl) {
      return {
        commandId: prompt.id,
        providerId: this.id,
        prompt: prompt.rawPrompt,
        text: "",
        success: false,
        error: `Could not find input element for ${this.name}. Try teaching selectors!`,
      };
    }

    onProgress("✍️ [4/6] Typing prompt into webpage...");
    const textToSend = prompt.engineeredPrompt || prompt.rawPrompt;
    this.injectPromptText(inputEl, textToSend);
    await new Promise((r) => setTimeout(r, 250));
    const typedLen = (inputEl.innerText || (inputEl as HTMLTextAreaElement).value || inputEl.textContent || "").trim().length;
    const preSubmitBtns = Array.from(inputEl.closest("form")?.querySelectorAll("button") || [])
      .map((b) => (b.getAttribute("data-testid") || b.id || b.getAttribute("aria-label") || "btn") + ((b as HTMLButtonElement).disabled ? ":DIS" : ""))
      .slice(0, 6)
      .join(",");

    const submitTs = Date.now();
    onProgress("🖱️ [5/6] Sending prompt to AI model...");
    const matchedSubmitBtn = this.findSubmitButton(doc, custom?.submit);
    const submitLabel = matchedSubmitBtn
      ? (matchedSubmitBtn.getAttribute("data-testid") || matchedSubmitBtn.id || matchedSubmitBtn.getAttribute("aria-label") || "btn")
      : "enter_fallback";
    const triggered = await this.triggerSubmitWithRetry(doc, inputEl, custom?.submit);
    if (!triggered) {
      return {
        commandId: prompt.id,
        providerId: this.id,
        prompt: prompt.rawPrompt,
        text: "",
        success: false,
        error: "Failed to trigger send/submit button",
      };
    }

    onProgress("⏳ [6/6] Waiting for AI response streaming...");
    const startWait = Date.now();
    let streamStarted = false;
    let retriedSubmit = false;
    let apiCapturedText = "";
    let lastObservedText = "";
    let lastTextChangeTs = startWait;
    let genApiCompletedTs = 0;
    let stableTicks = 0;
    let rateLimitEvent: { reason?: string; status?: number; retryAfterSeconds?: number } | null = null;
    while (Date.now() - startWait < 240000) {
      if (this.isCommandCancelled(prompt.id)) {
        return {
          commandId: prompt.id,
          providerId: this.id,
          prompt: prompt.rawPrompt,
          text: "",
          success: false,
          error: "Stopped by user",
        };
      }
      const now = Date.now();
      const elapsed = now - startWait;
      const netEvt = this.getLatestNetEventAfter(submitTs);
      const currentResponses = this.getResponseElements(doc, custom?.responseContainer);
      const isGen = this.isGenerating(doc);
      const lastRespEl = currentResponses.length > 0 ? currentResponses[currentResponses.length - 1] : null;
      const currentLastText = lastRespEl ? (lastRespEl.innerText || lastRespEl.textContent || "").trim() : "";

      if (netEvt) {
        if (netEvt.isRateLimit || netEvt.status === 429) {
          rateLimitEvent = {
            reason: netEvt.rateLimitReason || `HTTP ${netEvt.status}`,
            status: netEvt.status,
            retryAfterSeconds: netEvt.retryAfterSeconds,
          };
          break;
        }
        if (netEvt.text && netEvt.text.length > apiCapturedText.length) {
          apiCapturedText = netEvt.text;
          streamStarted = true;
        }
        if (netEvt.isGeneration && netEvt.status >= 200 && netEvt.status < 400 && !genApiCompletedTs) {
          genApiCompletedTs = netEvt.completedAt || now;
          streamStarted = true;
        }
        // Exit promptly once generation API completed cleanly with payload and UI is no longer generating
        if ((netEvt.text && netEvt.text.length > 0 || (netEvt.mediaUrls && netEvt.mediaUrls.length > 0)) && !isGen) {
          await new Promise((r) => setTimeout(r, 220));
          if (!this.isGenerating(doc)) {
            break;
          }
        }
      }

      if (isGen || currentResponses.length > initialCount || (currentResponses.length > 0 && currentLastText !== initialLastText && currentLastText !== textToSend.trim())) {
        streamStarted = true;
      }
      const liveNewImgs = this.filterNewlyGeneratedImages(
        doc,
        this.findGeneratedImages(doc, custom?.image),
        imageBaseline.urlKeys,
        imageBaseline.imgEls,
        imageBaseline.anchorImgEl
      );
      if (liveNewImgs.length > 0) {
        streamStarted = true;
      }

      if (currentLastText !== lastObservedText) {
        lastObservedText = currentLastText;
        lastTextChangeTs = now;
        stableTicks = 0;
      }

      if (!streamStarted && !retriedSubmit && elapsed > 3500) {
        retriedSubmit = true;
        await this.triggerSubmitWithRetry(doc, inputEl, custom?.submit);
      }

      if (!streamStarted && elapsed > 20000) {
        break;
      }

      const hasSubstantiveNewText = currentLastText.length > 0 && currentLastText !== initialLastText && currentLastText !== textToSend.trim();
      const textQuietMs = now - lastTextChangeTs;

      if (streamStarted && !isGen) {
        if (hasSubstantiveNewText || liveNewImgs.length > 0) {
          stableTicks += 1;
          // Wait for streaming pauses to genuinely settle (~1.2-1.4s quiet) so long multi-file outputs are not truncated
          if ((genApiCompletedTs && textQuietMs >= 1200) || (stableTicks >= 4 && textQuietMs >= 1200) || liveNewImgs.length > 0) {
            break;
          }
        }
      } else if (streamStarted && isGen) {
        // Escape hatch: portal keeps a persistent progress/spinner selector alive after generation finished.
        // Use generous quiet thresholds so long multi-file code/think pauses do not cut off mid-stream.
        const minElapsedMs = genApiCompletedTs ? 4000 : 10000;
        const spinnerStuckThresholdMs = genApiCompletedTs ? 10000 : 15000;
        if (
          elapsed >= minElapsedMs &&
          ((hasSubstantiveNewText && currentLastText.length >= 2 && textQuietMs >= spinnerStuckThresholdMs) ||
            (liveNewImgs.length > 0 && textQuietMs >= spinnerStuckThresholdMs))
        ) {
          break;
        }
      }

      await this.sleepOrNetEvent(350, submitTs);
    }

    onProgress("📄 Scraping AI response & any generated media...");
    const currentTabUrl = doc.location?.href || "";
    const domRateLimitMsg = this.detectRateLimitInDom(doc);
    if (rateLimitEvent || domRateLimitMsg) {
      const rlErr = rateLimitEvent?.reason || domRateLimitMsg || "Provider rate limit detected";
      onProgress(`⚠️ Rate limit detected: ${rlErr}`);
      return {
        commandId: prompt.id,
        providerId: this.id,
        prompt: prompt.rawPrompt,
        text: "",
        success: false,
        rateLimited: true,
        httpStatus: rateLimitEvent?.status,
        retryAfterSeconds: rateLimitEvent?.retryAfterSeconds,
        tabUrl: currentTabUrl,
        error: rlErr,
      };
    }

    const domExtracted = this.extractLastResponseText(doc, custom?.responseContainer);
    let scrapedImages: ImageCandidate[] = [];
    const newDomImgs = this.filterNewlyGeneratedImages(
      doc,
      this.findGeneratedImages(doc, custom?.image),
      imageBaseline.urlKeys,
      imageBaseline.imgEls,
      imageBaseline.anchorImgEl
    );
    if (newDomImgs.length > 0) {
      scrapedImages = await this.extractSpecificImagesWithBlobs(doc, newDomImgs);
    }
    if (scrapedImages.length === 0) {
      const postMediaUrls = this.getPostSubmitMediaUrls(submitTs);
      if (postMediaUrls.length > 0) {
        scrapedImages = postMediaUrls
          .filter((mUrl) => {
            const key = this.getCanonicalImageKey(mUrl);
            return !imageBaseline.urlKeys.has(mUrl) && !(key && imageBaseline.urlKeys.has(key));
          })
          .slice(0, 12)
          .map((mUrl) => ({
            providerId: this.id,
            sourceUrl: mUrl,
            width: 1024,
            height: 1024,
            prompt: textToSend,
            projectId: prompt.projectId,
          }));
      }
    }
    for (const img of scrapedImages) {
      img.prompt = textToSend;
      img.projectId = prompt.projectId;
      img.panelId = prompt.panelId;
    }

    let extractedText = domExtracted.text || apiCapturedText;
    let extractedMarkdown = domExtracted.markdown || apiCapturedText;
    if (apiCapturedText && apiCapturedText.length > (extractedText.length + 120) && extractedText.length < 180) {
      extractedText = apiCapturedText;
      extractedMarkdown = apiCapturedText;
    }
    if (!extractedText && scrapedImages.length > 0) {
      extractedText = `Generated ${scrapedImages.length} image(s).`;
      extractedMarkdown = extractedText;
    }
    if (!extractedText) {
      const postLen = (inputEl.innerText || (inputEl as HTMLTextAreaElement).value || "").trim().length;
      const postApi = this.getRecentNetEvents()
        .filter((e) => e.completedAt >= submitTs)
        .slice(-3)
        .map((e) => `${e.method}:${e.endpoint}(${e.status})`)
        .join(",");
      const diag = `input=${inputEl.tagName.toLowerCase()}#${inputEl.id || ""}.${String(inputEl.className || "").slice(0, 24)} typedLen=${typedLen} preBtns=[${preSubmitBtns}] submit=${submitLabel} postInputLen=${postLen} gen=${this.isGenerating(doc)} api=[${postApi}] url=${currentTabUrl.slice(0, 60)}`;
      return {
        commandId: prompt.id,
        providerId: this.id,
        prompt: prompt.rawPrompt,
        text: "",
        success: false,
        tabUrl: currentTabUrl,
        error: `Could not extract generated text or images from response element | ${diag}`,
      };
    }

    const dialogueSegments = this.parseDialogueSegments(extractedText);
    onProgress(`✓ Scraped ${extractedText.length} chars${scrapedImages.length ? ` + ${scrapedImages.length} image(s)` : ""}!`);

    return {
      commandId: prompt.id,
      providerId: this.id,
      prompt: prompt.rawPrompt,
      text: extractedText,
      markdown: extractedMarkdown,
      images: scrapedImages,
      dialogueSegments,
      tabUrl: currentTabUrl,
      success: true,
    };
  }

  base64ToFile(base64Data: string, mimeType = "image/png", filename = "panel_reference.png"): File {
    let cleanB64 = base64Data.trim();
    if (cleanB64.includes(",")) {
      cleanB64 = cleanB64.split(",")[1];
    }
    const binary = atob(cleanB64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) {
      bytes[i] = binary.charCodeAt(i);
    }
    const blob = new Blob([bytes], { type: mimeType });
    return new File([blob], filename, { type: mimeType });
  }

  async attachImageToInput(
    doc: Document,
    inputEl: HTMLElement,
    base64Data: string,
    mimeType = "image/png"
  ): Promise<boolean> {
    try {
      const file = this.base64ToFile(base64Data, mimeType);
      const dt = new DataTransfer();
      dt.items.add(file);

      // Method 1: Focus input and dispatch simulated Clipboard paste event
      inputEl.focus();
      const pasteEvt = new ClipboardEvent("paste", {
        bubbles: true,
        cancelable: true,
        clipboardData: dt,
      });
      inputEl.dispatchEvent(pasteEvt);

      // Method 2: Check for file inputs in DOM and assign DataTransfer files
      const fileInputs = Array.from(doc.querySelectorAll<HTMLInputElement>("input[type='file']"));
      const imgInput = fileInputs.find((el) => !el.accept || el.accept.includes("image")) || fileInputs[0];
      if (imgInput) {
        try {
          imgInput.files = dt.files;
          imgInput.dispatchEvent(new Event("change", { bubbles: true }));
        } catch {}
      }

      // Settle time for image thumbnail to upload and appear in web chat DOM
      await new Promise((r) => setTimeout(r, 2200));
      return true;
    } catch (e) {
      console.warn("Failed to attach image to input:", e);
      return false;
    }
  }

  parseVisionVerdict(critiqueText: string): { verdict: "PASS" | "DEFECTS" | "UNCERTAIN"; defects: string[] } {
    const upper = critiqueText.toUpperCase();
    const defects: string[] = [];

    // Extract itemized defects (lines starting with -, *, or 1.)
    const lines = critiqueText.split("\n");
    for (const line of lines) {
      const trimmed = line.trim();
      if (/^[-*•]\s+/.test(trimmed) || /^\d+[\.\)]\s+/.test(trimmed)) {
        if (/defect|error|extra|missing|distort|stray|artifact|asymmetric/i.test(trimmed)) {
          defects.push(trimmed.replace(/^[-*•\d\.\)]+\s*/, ""));
        }
      }
    }

    let verdict: "PASS" | "DEFECTS" | "UNCERTAIN" = "UNCERTAIN";
    if (upper.includes("VERDICT: DEFECTS") || upper.includes("VERDICT: DEFECT") || defects.length > 0 || (upper.includes("DEFECTS FOUND") && !upper.includes("NO DEFECTS"))) {
      verdict = "DEFECTS";
    } else if (upper.includes("VERDICT: PASS") || upper.includes("VERDICT: CLEAN") || upper.includes("NO DEFECTS FOUND") || upper.includes("ANATOMY: OK")) {
      verdict = "PASS";
    }

    return { verdict, defects };
  }

  /**
   * Multimodal Vision Inspection:
   * 1. Attaches reference image to chat input via simulated clipboard paste
   * 2. Injects critique prompt
   * 3. Triggers send
   * 4. Waits for AI vision review
   * 5. Scrapes critique text and parses quality verdict (PASS / DEFECTS)
   */
  async executeVisionInspection(
    doc: Document,
    prompt: PreparedPrompt,
    onProgress: (step: string) => void
  ): Promise<VisionCritiqueResult> {
    const custom = prompt.customSelectors;

    onProgress("🔍 [1/6] Locating chat input and file attachment controls...");
    const inputEl = this.findInputElement(doc, custom?.input);
    if (!inputEl) {
      return {
        commandId: prompt.id,
        providerId: this.id,
        assetId: prompt.assetId,
        critiqueText: "",
        verdict: "UNCERTAIN",
        defects: [],
        success: false,
        error: `Could not find input element for ${this.name}`,
      };
    }

    if (prompt.referenceImageBase64) {
      onProgress("📎 [2/6] Attaching comic panel to browser chat session...");
      await this.attachImageToInput(
        doc,
        inputEl,
        prompt.referenceImageBase64,
        prompt.referenceImageMimeType || "image/png"
      );
    }

    onProgress("✍️ [3/6] Typing multimodal inspection prompt...");
    const critiquePrompt =
      prompt.engineeredPrompt ||
      prompt.rawPrompt ||
      "Inspect this comic panel closely. Check for: 1. Anatomy defects (extra/missing arms, hands, distorted fingers/face). 2. Doubled objects or artifacts. 3. Stray text or watermarks. 4. Lighting & composition. Conclude with a clear verdict: PASS or DEFECTS, followed by an itemized list of any issues.";
    this.injectPromptText(inputEl, critiquePrompt);
    await new Promise((r) => setTimeout(r, 600));

    onProgress("🖱️ [4/6] Sending frame and critique prompt to frontier model...");
    const triggered = await this.triggerSubmitWithRetry(doc, inputEl, custom?.submit);
    if (!triggered) {
      return {
        commandId: prompt.id,
        providerId: this.id,
        assetId: prompt.assetId,
        critiqueText: "",
        verdict: "UNCERTAIN",
        defects: [],
        success: false,
        error: "Failed to trigger send/submit button",
      };
    }

    onProgress("⏳ [5/6] Waiting for frontier vision model analysis...");
    await this.waitForGenerationCompletion(doc, 120000);

    onProgress("📄 [6/6] Scraping vision critique and quality verdict...");
    const extracted = this.extractLastResponseText(doc, custom?.responseContainer);
    if (!extracted.text) {
      return {
        commandId: prompt.id,
        providerId: this.id,
        assetId: prompt.assetId,
        critiqueText: "",
        verdict: "UNCERTAIN",
        defects: [],
        success: false,
        error: "Could not extract vision critique from response element",
      };
    }

    const { verdict, defects } = this.parseVisionVerdict(extracted.text);
    onProgress(`✓ Critique complete: Verdict = ${verdict} (${defects.length} defects detected)`);

    return {
      commandId: prompt.id,
      providerId: this.id,
      assetId: prompt.assetId,
      critiqueText: extracted.text,
      markdown: extracted.markdown,
      verdict,
      defects,
      success: true,
    };
  }

  /**
   * Helper to fetch in-page blob: or http: video URL as base64 string
   */
  async fetchBlobAsBase64(blobUrl: string): Promise<string> {
    const res = await fetch(blobUrl);
    const blob = await res.blob();
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onloadend = () => {
        const result = reader.result as string;
        const commaIdx = result.indexOf(",");
        resolve(commaIdx !== -1 ? result.slice(commaIdx + 1) : result);
      };
      reader.onerror = reject;
      reader.readAsDataURL(blob);
    });
  }

  private getVideoElementSrc(v: HTMLVideoElement | null): string {
    if (!v) return "";
    return (v.currentSrc || v.src || v.querySelector("source")?.src || "").trim();
  }

  private captureVideoBaseline(doc: Document): {
    urlKeys: Set<string>;
    videoEls: WeakSet<HTMLVideoElement>;
  } {
    const urlKeys = new Set<string>();
    const videoEls = new WeakSet<HTMLVideoElement>();
    doc.querySelectorAll<HTMLVideoElement>("video").forEach((v) => {
      videoEls.add(v);
      const src = this.getVideoElementSrc(v);
      if (src) {
        urlKeys.add(src);
        const ck = this.getCanonicalImageKey(src);
        if (ck) urlKeys.add(ck);
      }
      v.querySelectorAll("source").forEach((s) => {
        if (s.src) {
          urlKeys.add(s.src);
          const ck = this.getCanonicalImageKey(s.src);
          if (ck) urlKeys.add(ck);
        }
      });
    });
    // Include any pre-existing mediaUrls already buffered before this submit
    try {
      const evts: NetApiEvent[] = (window as any).__PANELFLOW_NET_EVENTS__ || [];
      for (const ev of evts) {
        for (const u of ev.mediaUrls || []) {
          urlKeys.add(u);
          const ck = this.getCanonicalImageKey(u);
          if (ck) urlKeys.add(ck);
        }
      }
    } catch {}
    return { urlKeys, videoEls };
  }

  private isNewVideoUrl(src: string, urlKeys: Set<string>): boolean {
    if (!src || src.startsWith("data:image")) return false;
    if (urlKeys.has(src)) return false;
    const ck = this.getCanonicalImageKey(src);
    if (ck && urlKeys.has(ck)) return false;
    return true;
  }

  private isLikelyVideoUrl(src: string): boolean {
    if (!src || src.startsWith("data:image")) return false;
    const low = src.split("?")[0].toLowerCase();
    if (/\.(png|jpe?g|webp|gif|svg|ico|woff2?|css|js)$/.test(low)) return false;
    if (src.startsWith("blob:") || low.endsWith(".mp4") || low.endsWith(".webm") || low.endsWith(".mov")) return true;
    return /\/video\/|mime=video|video%2fmp4|\.mp4/i.test(src);
  }

  private findNewVideoCandidates(
    doc: Document,
    customSelector?: string,
    baseline?: { urlKeys: Set<string>; videoEls: WeakSet<HTMLVideoElement> }
  ): HTMLVideoElement[] {
    const selectors = customSelector ? [customSelector, ...this.videoSelectors] : [...this.videoSelectors, "video"];
    const seen = new Set<HTMLVideoElement>();
    const matches: HTMLVideoElement[] = [];

    for (const sel of selectors) {
      try {
        doc.querySelectorAll<HTMLElement>(sel).forEach((el) => {
          const v = (el instanceof HTMLVideoElement ? el : el.closest("video")) as HTMLVideoElement | null;
          if (!v || seen.has(v)) return;
          seen.add(v);
          const src = this.getVideoElementSrc(v);
          if (!src || src.startsWith("data:image")) return;
          // Allow React-reused <video> nodes whenever their URL is genuinely new after submit
          if (baseline && !this.isNewVideoUrl(src, baseline.urlKeys)) return;
          matches.push(v);
        });
      } catch {}
    }
    return matches;
  }

  /**
   * Extracts ONLY the newly generated HTML5 video from the webpage (never returning pre-existing project videos).
   */
  async extractLatestVideo(
    doc: Document,
    customSelector?: string,
    baseline?: { urlKeys: Set<string>; videoEls: WeakSet<HTMLVideoElement> },
    preferredNetUrls?: string[]
  ): Promise<VideoCandidate | null> {
    const candidates = this.findNewVideoCandidates(doc, customSelector, baseline);
    let targetVideo: HTMLVideoElement | null = null;

    if (candidates.length > 0) {
      if (preferredNetUrls && preferredNetUrls.length > 0) {
        const prefKeys = new Set(preferredNetUrls.map((u) => this.getCanonicalImageKey(u)));
        targetVideo =
          candidates.find((v) => {
            const s = this.getVideoElementSrc(v);
            return preferredNetUrls.includes(s) || prefKeys.has(this.getCanonicalImageKey(s));
          }) || null;
      }
      if (!targetVideo && baseline) {
        const brandNewNodes = candidates.filter((v) => !baseline.videoEls.has(v));
        targetVideo = brandNewNodes[0] || candidates[0];
      }
      if (!targetVideo) {
        targetVideo = candidates[0];
      }
    }

    if (!targetVideo) return null;

    const src = this.getVideoElementSrc(targetVideo);
    let dataBase64: string | undefined;

    // Fetch blob:/same-origin directly in content script; cross-origin https:// is fetched by service worker without CORS blockage
    if (src && (src.startsWith("blob:") || src.startsWith("data:") || src.startsWith(doc.location?.origin || ""))) {
      try {
        dataBase64 = await this.fetchBlobAsBase64(src);
      } catch (e) {
        console.warn("Could not fetch video blob as base64:", e);
      }
    }

    const duration = (!isNaN(targetVideo.duration) && targetVideo.duration > 0) ? targetVideo.duration : undefined;

    return {
      providerId: this.id,
      sourceUrl: src,
      width: targetVideo.videoWidth || 1280,
      height: targetVideo.videoHeight || 720,
      durationSeconds: duration,
      dataBase64,
      mimeType: "video/mp4",
    };
  }

  /**
   * Waits for newly submitted video generation completion (ignoring thumbnails and pre-existing videos).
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
    let lastReport = 0;
    let firstNewSeenTs = 0;

    while (Date.now() - start < timeoutMs) {
      if (this.isCommandCancelled(commandId)) {
        return false;
      }
      const elapsed = Math.round((Date.now() - start) / 1000);
      if (onProgress && Date.now() - lastReport > 6000) {
        onProgress(`⏳ [5/6] Video rendering in browser... (${elapsed}s elapsed)`);
        lastReport = Date.now();
      }

      const netEvt = submitTs ? this.getLatestNetEventAfter(submitTs) : null;
      const newNetVideoUrls = (netEvt?.mediaUrls || []).filter(
        (u) => this.isLikelyVideoUrl(u) && (!baseline || this.isNewVideoUrl(u, baseline.urlKeys))
      );
      const hasNewNetVideo = newNetVideoUrls.length > 0;

      const newVideos = this.findNewVideoCandidates(doc, undefined, baseline);
      const readyVideo = newVideos.find(
        (v) => v.readyState >= 1 || (!isNaN(v.duration) && v.duration > 0) || Boolean(this.getVideoElementSrc(v))
      );
      if ((newVideos.length > 0 || hasNewNetVideo) && !firstNewSeenTs) {
        firstNewSeenTs = Date.now();
      }

      const isStillGenerating = this.isGenerating(doc);
      if (readyVideo && !isStillGenerating && firstNewSeenTs && Date.now() - firstNewSeenTs >= 1000) {
        return true;
      }
      if (hasNewNetVideo && (readyVideo || (firstNewSeenTs && Date.now() - firstNewSeenTs >= 3500)) && !isStillGenerating) {
        return true;
      }
      if (readyVideo && isStillGenerating && firstNewSeenTs && Date.now() - firstNewSeenTs >= 5000 && elapsed >= 10) {
        return true;
      }

      await this.sleepOrNetEvent(800, start);
    }
    return false;
  }

  /**
   * Executes 100% automated video generation (Google Flow, VideoFX, etc.):
   * 1. Prepares workspace & snapshots pre-existing video baseline (URLs + DOM nodes)
   * 2. Types engineered prompt (with optional start frame)
   * 3. Triggers generate button
   * 4. Waits for genuinely NEW video rendering to finish
   * 5. Extracts ONLY the newly generated video blob as base64
   */
  async executeVideoGeneration(
    doc: Document,
    prompt: PreparedPrompt,
    onProgress: (step: string) => void
  ): Promise<VideoQueryResult> {
    const custom = prompt.customSelectors;

    await this.prepareWorkspace(doc, prompt, onProgress);

    const baseline = this.captureVideoBaseline(doc);

    onProgress("🔍 [1/6] Locating video prompt input element...");
    const inputEl = this.findInputElement(doc, custom?.input);
    if (!inputEl) {
      return {
        commandId: prompt.id,
        providerId: this.id,
        prompt: prompt.rawPrompt,
        success: false,
        error: `Could not find video input element for ${this.name}`,
      };
    }

    if (prompt.referenceImageBase64) {
      onProgress("📎 [2/6] Attaching start frame for image-to-video generation...");
      await this.attachImageToInput(
        doc,
        inputEl,
        prompt.referenceImageBase64,
        prompt.referenceImageMimeType || "image/png"
      );
    }

    onProgress("✍️ [3/6] Typing video generation prompt...");
    this.injectPromptText(inputEl, prompt.engineeredPrompt || prompt.rawPrompt);
    await new Promise((r) => setTimeout(r, 150));

    const submitTs = Date.now();
    onProgress("🖱️ [4/6] Automatically clicking generate / render button...");
    const triggered = await this.triggerSubmitWithRetry(doc, inputEl, custom?.submit);
    if (!triggered) {
      const diag = String((this as any).lastSubmitDiag || "");
      return {
        commandId: prompt.id,
        providerId: this.id,
        prompt: prompt.rawPrompt,
        success: false,
        error: diag
          ? `Failed to trigger video generate button [${diag}]`
          : "Failed to trigger video generate button",
      };
    }

    onProgress("⏳ [5/6] Waiting for AI video generation completion (30-120s)...");
    await this.waitForVideoCompletion(doc, 180000, onProgress, baseline, submitTs, prompt.id);
    if (this.isCommandCancelled(prompt.id)) {
      return {
        commandId: prompt.id,
        providerId: this.id,
        prompt: prompt.rawPrompt,
        success: false,
        error: "Stopped by user",
      };
    }

    onProgress("🎥 [6/6] Scraping newly generated high-resolution video...");
    const postEvts: NetApiEvent[] = ((window as any).__PANELFLOW_NET_EVENTS__ || []).filter((e: NetApiEvent) => e.completedAt >= submitTs);
    const freshNetVideoUrls: string[] = [];
    for (const ev of postEvts) {
      for (const u of ev.mediaUrls || []) {
        if (this.isLikelyVideoUrl(u) && this.isNewVideoUrl(u, baseline.urlKeys)) {
          freshNetVideoUrls.push(u);
        }
      }
    }

    let video = await this.extractLatestVideo(doc, custom?.video, baseline, freshNetVideoUrls);
    if (!video && freshNetVideoUrls.length > 0) {
      const freshUrl = freshNetVideoUrls[freshNetVideoUrls.length - 1];
      video = {
        providerId: this.id,
        sourceUrl: freshUrl,
        width: 1280,
        height: 720,
        mimeType: "video/mp4",
      };
    }
    if (!video) {
      return {
        commandId: prompt.id,
        providerId: this.id,
        prompt: prompt.rawPrompt,
        success: false,
        error: "No completed video element found on webpage",
      };
    }

    const durText = video.durationSeconds ? `${Math.round(video.durationSeconds)}s` : "rendered";
    onProgress(`✓ Successfully scraped video (${durText})! Ingesting into ChronoFlow...`);

    return {
      commandId: prompt.id,
      providerId: this.id,
      prompt: prompt.rawPrompt,
      videoUrl: video.sourceUrl,
      dataBase64: video.dataBase64,
      durationSeconds: video.durationSeconds,
      width: video.width,
      height: video.height,
      mimeType: video.mimeType || "video/mp4",
      success: true,
    };
  }

  abstract mountOverlayUI(
    doc: Document,
    onImport: (candidate: ImageCandidate) => void
  ): void;
}
