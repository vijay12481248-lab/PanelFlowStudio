/**
 * Main-World Network Interceptor for PanelFlow Universal Browser Bridge
 * Runs in Chrome MV3 "MAIN" world at document_start to passively observe
 * responsible GET/POST generation API calls (fetch & XMLHttpRequest) without CSP issues.
 */

(() => {
  if ((window as any).__PANELFLOW_NET_INTERCEPTOR__) return;
  (window as any).__PANELFLOW_NET_INTERCEPTOR__ = true;

  const API_URL_PATTERNS = [
    "/backend-api/conversation",
    "/backend-api/f/conversation",
    "StreamGenerate",
    "BardFrontendService",
    "batchexecute",
    "processSession",
    "/completion",
    "/api/v0/chat/completion",
    "/rest/sse/perplexity_ask",
    "/rest/app-chat/conversations",
    "/api/chat/completions",
    "/api/v1/chat",
    "/api/v2/chat",
    "/api/graphql",
    "aisandbox",
    "aisandbox-pa.googleapis.com",
    "flow.google.com",
    "video-fx",
    "/project/",
    "/generate",
    "/tasks",
    "/assets",
  ];

  const IGNORE_PATTERNS = [
    "127.0.0.1:8765",
    "localhost:8765",
    "/ces/",
    "/telemetry",
    "/conversation/prepare",
    "/conversation/init",
    "/conversations?",
    "sentry",
    "analytics",
    "log_event",
    "play.google.com/log",
    "googleadservices.com",
    "pagead/",
    "ga-audiences",
    "doubleclick.net",
    "gemini.gstatic.com",
    "youtube.com/api/stats",
    ".woff",
    ".css",
    ".js",
  ];

  const GEMINI_NOISE_RPCIDS = new Set([
    "ESY5D",
    "PCck7e",
    "MyzX6c",
    "VxUbXb",
    "aPya6c",
    "otAQ7b",
    "o30O0e",
    "K4WWud",
    "e9Ptnb",
    "MaZiqc",
  ]);

  function getQueryParam(url: string, key: string): string {
    try {
      const parsed = new URL(url, window.location.origin);
      return parsed.searchParams.get(key) || "";
    } catch {
      const m = new RegExp(`[?&]${key}=([^&#]*)`).exec(url);
      return m ? decodeURIComponent(m[1]) : "";
    }
  }

  function isResponsibleApiUrl(url: string): boolean {
    if (!url) return false;
    for (const bad of IGNORE_PATTERNS) {
      if (url.includes(bad)) return false;
    }
    for (const pat of API_URL_PATTERNS) {
      if (url.includes(pat)) return true;
    }
    return false;
  }

  function extractMediaUrls(raw: string): string[] {
    const urls = new Set<string>();
    const regex = /https:\/\/[^\s"'<>\\]+(?:\.mp4|storage\.googleapis\.com[^\s"'<>\\]*|oaiusercontent\.com[^\s"'<>\\]*|fbcdn\.net[^\s"'<>\\]*|googleusercontent\.com[^\s"'<>\\]*)/gi;
    let m: RegExpExecArray | null;
    while ((m = regex.exec(raw)) !== null) {
      const cleaned = m[0].replace(/\\u0026/g, "&").replace(/\\+/g, "");
      if (!cleaned.endsWith(".js") && !cleaned.endsWith(".css")) {
        urls.add(cleaned);
      }
    }
    return Array.from(urls);
  }

  function tryExtractTextFromSseOrJson(url: string, raw: string): string {
    // 1. ChatGPT / Claude SSE stream reconstruction
    if (url.includes("conversation") || url.includes("/completion")) {
      let assembled = "";
      let latestPartsText = "";
      const lines = raw.split(/\r?\n/);
      for (const line of lines) {
        if (!line.startsWith("data:")) continue;
        const payload = line.slice(5).trim();
        if (!payload || payload === "[DONE]") continue;
        try {
          const obj = JSON.parse(payload);
          // Claude SSE delta
          if (obj?.type === "content_block_delta" && typeof obj?.delta?.text === "string") {
            assembled += obj.delta.text;
          } else if (typeof obj?.completion === "string") {
            assembled += obj.completion;
          }
          // ChatGPT SSE full message snapshot or v1 delta patches (object or array)
          const parts = obj?.message?.content?.parts || obj?.v?.message?.content?.parts;
          const role = obj?.message?.author?.role || obj?.v?.message?.author?.role;
          if (Array.isArray(parts) && (!role || role === "assistant")) {
            const joined = parts.filter((p: any) => typeof p === "string").join("\n").trim();
            if (joined.length >= latestPartsText.length) {
              latestPartsText = joined;
            }
          }
          if (typeof obj?.v === "string" && (!obj?.o || obj?.o === "append")) {
            const patchPath = String(obj?.p || "");
            if (!patchPath || patchPath.includes("/parts")) {
              assembled += obj.v;
            }
          } else if (Array.isArray(obj?.v)) {
            for (const patch of obj.v) {
              if (!patch || typeof patch !== "object") continue;
              const pPath = String(patch.p || "");
              if (pPath && !pPath.includes("/parts")) continue;
              if (typeof patch.v === "string" && (patch.o === "append" || !patch.o)) {
                assembled += patch.v;
              } else if (Array.isArray(patch.v)) {
                const j = patch.v.filter((x: any) => typeof x === "string").join("\n").trim();
                if (j.length >= latestPartsText.length) latestPartsText = j;
              }
            }
          }
        } catch {}
      }
      if (latestPartsText.length >= assembled.trim().length && latestPartsText) return latestPartsText;
      if (assembled.trim()) return assembled.trim();
    }

    // 2. Google Gemini Wiz / StreamGenerate chunked JSON (`)]}'` anti-XSSI prefix + length-prefixed arrays)
    if (url.includes("StreamGenerate") || url.includes("BardFrontendService")) {
      const cleaned = raw.replace(/^\)\]\}['"\s]*/, "");
      const candidateTexts: string[] = [];
      for (const line of cleaned.split(/\r?\n/)) {
        const trimmed = line.trim();
        if (!trimmed || /^\d+$/.test(trimmed)) continue;
        if (!trimmed.startsWith("[")) continue;
        try {
          const parsed = JSON.parse(trimmed);
          const stack: any[] = [parsed];
          while (stack.length > 0) {
            const node = stack.pop();
            if (typeof node === "string") {
              if (
                node.length >= 20 &&
                !node.startsWith("http") &&
                !node.startsWith("rc_") &&
                !node.startsWith("c_") &&
                !node.startsWith("r_") &&
                !node.includes("BardChatUi")
              ) {
                candidateTexts.push(node);
              }
            } else if (Array.isArray(node)) {
              for (const item of node) stack.push(item);
            }
          }
        } catch {}
      }
      if (candidateTexts.length > 0) {
        // Return longest coherent text block from the latest chunks
        candidateTexts.sort((a, b) => b.length - a.length);
        return candidateTexts[0].trim();
      }
    }
    return "";
  }

  function classifyRateLimit(status: number, raw: string, endpoint: string): {
    isRateLimit: boolean;
    rateLimitReason?: string;
    retryAfterSeconds?: number;
  } {
    const low = (raw || "").toLowerCase();
    const quotaMarkers = [
      "usage_limit",
      "rate_limit",
      "rate_limit_error",
      "overloaded_error",
      "too many requests",
      "you've reached your",
      "you have reached your",
      "message limit",
      "start a new chat",
      "try again later",
      "resource_exhausted",
    ];
    const matchedMarker = quotaMarkers.find((m) => low.includes(m));
    const isRateLimit = status === 429 || Boolean(matchedMarker);
    if (!isRateLimit) return { isRateLimit: false };

    let retryAfterSeconds: number | undefined;
    const minMatch = /(\d{1,3})\s*(?:minute|min)/i.exec(low);
    const secMatch = /(\d{1,4})\s*(?:second|sec)/i.exec(low);
    if (minMatch) retryAfterSeconds = parseInt(minMatch[1], 10) * 60;
    else if (secMatch) retryAfterSeconds = parseInt(secMatch[1], 10);

    return {
      isRateLimit: true,
      rateLimitReason: matchedMarker ? `Quota marker '${matchedMarker}' on ${endpoint}` : `HTTP ${status} on ${endpoint}`,
      retryAfterSeconds,
    };
  }

  function emitApiEvent(url: string, method: string, status: number, rawBody: string): void {
    try {
      const endpoint = url.split("?")[0].slice(-120);
      const rpcId = url.includes("batchexecute") ? getQueryParam(url, "rpcids") : "";
      const isSessionTerminate = url.includes("processSession") && getQueryParam(url, "TYPE") === "terminate";
      const isProcessSession = url.includes("processSession");
      const isNoiseRpc =
        Boolean(rpcId && rpcId.split(",").every((id) => GEMINI_NOISE_RPCIDS.has(id.trim()))) ||
        (isProcessSession && !isSessionTerminate);

      const mediaUrls = rawBody ? extractMediaUrls(rawBody) : [];
      const rl = classifyRateLimit(status, rawBody, endpoint);

      // Skip pure Gemini UI telemetry/sidebar/config RPC noise unless it has media, error, or rate limit
      if (isNoiseRpc && !rl.isRateLimit && mediaUrls.length === 0 && status >= 200 && status < 400) {
        return;
      }

      const isPostStream =
        method.toUpperCase() === "POST" &&
        (rawBody.includes("data:") || url.includes("StreamGenerate") || url.includes("BardFrontendService"));
      const text = status >= 200 && status < 400 && isPostStream ? tryExtractTextFromSseOrJson(url, rawBody) : "";

      const isGeneration =
        !isProcessSession &&
        !isNoiseRpc &&
        (url.includes("StreamGenerate") ||
          url.includes("BardFrontendService") ||
          url.includes("/backend-api/conversation") ||
          url.includes("/backend-api/f/conversation") ||
          url.includes("/completion") ||
          url.includes("perplexity_ask") ||
          url.includes("app-chat/conversations") ||
          url.includes("aisandbox") ||
          url.includes("flow.google.com") ||
          url.includes("video-fx") ||
          url.includes("/generate") ||
          Boolean(text) ||
          mediaUrls.length > 0);

      window.postMessage(
        {
          source: "panelflow-net",
          type: "API_RESPONSE",
          endpoint,
          url,
          method,
          status,
          completedAt: Date.now(),
          text,
          mediaUrls,
          isGeneration,
          rpcId: rpcId || undefined,
          sessionTerminated: isSessionTerminate || undefined,
          isRateLimit: rl.isRateLimit,
          rateLimitReason: rl.rateLimitReason,
          retryAfterSeconds: rl.retryAfterSeconds,
        },
        "*"
      );
    } catch {}
  }

  // Wrap window.fetch non-invasively
  const origFetch = window.fetch.bind(window);
  window.fetch = async function (...args: Parameters<typeof fetch>): Promise<Response> {
    const reqInfo = args[0];
    const url = typeof reqInfo === "string" ? reqInfo : reqInfo instanceof Request ? reqInfo.url : String(reqInfo || "");
    const method = (args[1]?.method || (reqInfo instanceof Request ? reqInfo.method : "GET") || "GET").toUpperCase();

    const response = await origFetch(...args);

    if (isResponsibleApiUrl(url)) {
      try {
        const cloned = response.clone();
        const ct = (cloned.headers.get("content-type") || "").toLowerCase();
        if (ct.includes("text/event-stream") && cloned.body) {
          (async () => {
            try {
              const reader = cloned.body!.getReader();
              const decoder = new TextDecoder();
              let full = "";
              while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                full += decoder.decode(value, { stream: true });
                if (full.length > 2 * 1024 * 1024) break;
              }
              emitApiEvent(url, method, cloned.status, full);
            } catch {}
          })();
        } else {
          cloned
            .text()
            .then((txt) => emitApiEvent(url, method, cloned.status, txt.slice(0, 512 * 1024)))
            .catch(() => {});
        }
      } catch {}
    }

    return response;
  };

  // Wrap XMLHttpRequest for Closure/Wiz portals (Google Gemini StreamGenerate / batchexecute)
  const origOpen = XMLHttpRequest.prototype.open;
  const origSend = XMLHttpRequest.prototype.send;

  XMLHttpRequest.prototype.open = function (method: string, url: string | URL, ...rest: any[]) {
    (this as any).__pfUrl = String(url || "");
    (this as any).__pfMethod = String(method || "GET").toUpperCase();
    return origOpen.apply(this, [method, url, ...rest] as any);
  };

  XMLHttpRequest.prototype.send = function (body?: any) {
    const url: string = (this as any).__pfUrl || "";
    const method: string = (this as any).__pfMethod || "GET";
    if (isResponsibleApiUrl(url)) {
      this.addEventListener("loadend", () => {
        try {
          if (this.status > 0) {
            const raw = typeof this.responseText === "string" ? this.responseText.slice(0, 512 * 1024) : "";
            emitApiEvent(url, method, this.status, raw);
          }
        } catch {}
      });
    }
    return origSend.apply(this, [body]);
  };
})();
