/**
 * Background Service Worker for PanelFlow Universal Browser Bridge
 * Manifest V3 - Event-Driven Architecture
 */

import { providerRegistry } from "../providers";
import type {
  ImageCandidate,
  NativeHostMessage,
  PreparedPrompt,
  ProviderCapabilities,
  ProviderId,
  ProviderStatus,
  TextQueryResult,
  VideoCandidate,
  VideoQueryResult,
  VisionCritiqueResult,
} from "../shared/types";

const NATIVE_HOST_NAME = "com.panelflow.studio.bridge";
const ENGINE_BASE_URL = "http://127.0.0.1:8765";

function bytesToBase64(bytes: Uint8Array): string {
  const chunkSize = 0x8000;
  const parts: string[] = [];
  for (let i = 0; i < bytes.length; i += chunkSize) {
    const sub = bytes.subarray(i, i + chunkSize);
    parts.push(String.fromCharCode(...sub));
  }
  return btoa(parts.join(""));
}

/**
 * MV3 Service Worker image fetcher: bypasses page CORS via host_permissions when
 * content-script fetch + tainted canvas couldn't read CDN URLs (e.g. fbcdn.net).
 */
async function enrichImagesWithExtensionFetch(
  images: ImageCandidate[],
  refererUrl?: string
): Promise<ImageCandidate[]> {
  if (!images || images.length === 0) return images;
  const concurrency = 4;
  for (let i = 0; i < images.length; i += concurrency) {
    const batch = images.slice(i, i + concurrency);
    await Promise.all(
      batch.map(async (img) => {
        if (img.dataBase64 || !img.sourceUrl || !img.sourceUrl.startsWith("http")) {
          return;
        }
        try {
          const ctrl = new AbortController();
          const timer = setTimeout(() => ctrl.abort(), 15000);
          const res = await fetch(img.sourceUrl, {
            method: "GET",
            credentials: "include",
            headers: refererUrl ? { Referer: refererUrl } : undefined,
            signal: ctrl.signal,
          });
          clearTimeout(timer);
          if (!res.ok) return;
          const buf = await res.arrayBuffer();
          if (buf.byteLength < 64) return;
          img.mimeType = res.headers.get("content-type")?.split(";")[0]?.trim() || img.mimeType || "image/png";
          img.dataBase64 = bytesToBase64(new Uint8Array(buf));
        } catch {
          // Engine fallback HTTP fetch will handle if reachable
        }
      })
    );
  }
  return images;
}

async function waitForTabComplete(tabId: number, timeoutMs = 12000): Promise<void> {
  const cur = (await chrome.tabs.get(tabId).catch(() => null)) as any;
  if (cur && cur.status === "complete" && !cur.discarded) return;
  await new Promise<void>((resolve) => {
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      chrome.tabs.onUpdated.removeListener(onUpd);
      clearTimeout(tmr);
      resolve();
    };
    const onUpd = (id: number, info: chrome.tabs.TabChangeInfo) => {
      if (id === tabId && info.status === "complete") finish();
    };
    const tmr = setTimeout(finish, timeoutMs);
    chrome.tabs.onUpdated.addListener(onUpd);
  });
}

function resolveFlowProjectUrl(flowProjectId?: string): string | undefined {
  if (!flowProjectId) return undefined;
  const trimmed = flowProjectId.trim();
  if (!trimmed) return undefined;
  const m = trimmed.match(/\/project\/([a-zA-Z0-9_-]+)/);
  const pid = m ? m[1] : trimmed.replace(/^https?:\/\/[^/]+\/?/, "").replace(/^project\//, "").trim();
  if (!pid) return undefined;
  return `https://flow.google.com/project/${encodeURIComponent(pid)}`;
}

async function enrichVideoWithExtensionFetch(
  videoItem: { sourceUrl?: string; dataBase64?: string; mimeType?: string },
  refererUrl?: string
): Promise<void> {
  if (!videoItem || videoItem.dataBase64 || !videoItem.sourceUrl || !videoItem.sourceUrl.startsWith("http")) {
    return;
  }
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 35000);
    const res = await fetch(videoItem.sourceUrl, {
      method: "GET",
      credentials: "include",
      headers: refererUrl ? { Referer: refererUrl } : undefined,
      signal: ctrl.signal,
    });
    clearTimeout(timer);
    if (!res.ok) return;
    const buf = await res.arrayBuffer();
    if (buf.byteLength < 256) return;
    videoItem.mimeType = res.headers.get("content-type")?.split(";")[0]?.trim() || videoItem.mimeType || "video/mp4";
    videoItem.dataBase64 = bytesToBase64(new Uint8Array(buf));
  } catch {}
}

/** Safely send a message to a tab, dynamically injecting/reloading stale or discarded tabs if needed. */
async function sendTabMessageSafe<T = any>(
  tabId: number,
  message: any
): Promise<{ response?: T; error?: string }> {
  const attemptSend = () =>
    new Promise<{ response?: T; error?: string }>((resolve) => {
      chrome.tabs.sendMessage(tabId, message, (res) => {
        const lastError = chrome.runtime.lastError;
        if (lastError) {
          resolve({ error: lastError.message });
        } else {
          resolve({ response: res as T });
        }
      });
    });

  const isConnErr = (err?: string) =>
    Boolean(
      err &&
        (err.includes("Receiving end does not exist") ||
          err.includes("Could not establish connection") ||
          err.includes("The message port closed"))
    );

  const cur = (await chrome.tabs.get(tabId).catch(() => null)) as any;
  const tabsApi = chrome.tabs as any;
  if (cur?.discarded || cur?.status === "unloaded") {
    if (typeof tabsApi.reload === "function") await tabsApi.reload(tabId).catch(() => {});
    await waitForTabComplete(tabId, 12000);
    await new Promise((r) => setTimeout(r, 1200));
  } else if (cur?.status === "loading") {
    await waitForTabComplete(tabId, 8000);
  }

  const first = await attemptSend();
  if (!isConnErr(first.error)) {
    return first;
  }

  try {
    await chrome.scripting
      .executeScript({ target: { tabId }, world: "MAIN", files: ["dist/content/net_interceptor.js"] } as any)
      .catch(() => {});
    await chrome.scripting.executeScript({
      target: { tabId },
      files: ["dist/content/content_script.js"],
    });
    await new Promise((r) => setTimeout(r, 500));
    const retry1 = await attemptSend();
    if (!isConnErr(retry1.error)) {
      return retry1;
    }

    // Last-resort automatic tab reload for detached extension isolated worlds (after extension reload)
    if (typeof tabsApi.reload === "function") {
      await tabsApi.reload(tabId);
      await waitForTabComplete(tabId, 12000);
      await new Promise((r) => setTimeout(r, 1500));
      return await attemptSend();
    }
    return retry1;
  } catch (injectErr: any) {
    return { error: injectErr?.message || first.error };
  }
}

let nativePort: chrome.runtime.Port | null = null;
let stagedPrompt: PreparedPrompt | null = null;

// Connect to Chrome Native Messaging Host
function connectNativeHost(): boolean {
  if (nativePort) {
    return true;
  }

  try {
    nativePort = chrome.runtime.connectNative(NATIVE_HOST_NAME);

    nativePort.onMessage.addListener(handleNativeMessage);

    nativePort.onDisconnect.addListener(() => {
      const error = chrome.runtime.lastError?.message || "Native host disconnected";
      console.warn("[PanelFlow Bridge SW] Native host disconnected:", error);
      nativePort = null;
    });

    console.info("[PanelFlow Bridge SW] Connected to Native Messaging Host:", NATIVE_HOST_NAME);
    return true;
  } catch (err) {
    console.error("[PanelFlow Bridge SW] Failed to connect to Native Messaging Host:", err);
    nativePort = null;
    return false;
  }
}

// Send message to Native Messaging Host
function sendToNativeHost(msg: NativeHostMessage): void {
  if (!nativePort) {
    const connected = connectNativeHost();
    if (!connected || !nativePort) {
      console.warn("[PanelFlow Bridge SW] Native port unavailable; dropping message:", msg.type);
      return;
    }
  }

  try {
    nativePort.postMessage(msg);
  } catch (err) {
    console.error("[PanelFlow Bridge SW] Error posting to native host:", err);
    nativePort = null;
  }
}

const processedCommandMemory = new Set<string>();

/** Session-scoped idempotency lock preventing duplicate dispatch across transport reconnects. */
async function claimCommandId(cmdId?: string): Promise<boolean> {
  if (!cmdId) return true;
  if (processedCommandMemory.has(cmdId)) return false;
  processedCommandMemory.add(cmdId);
  const storageKey = `pf_cmd_${cmdId}`;
  try {
    if (chrome.storage?.session) {
      const existing = await chrome.storage.session.get(storageKey);
      if (existing && existing[storageKey]) return false;
      await chrome.storage.session.set({ [storageKey]: Date.now() });
    }
  } catch {}
  return true;
}

// Handle incoming messages from Native Messaging Host
async function handleNativeMessage(msg: NativeHostMessage): Promise<void> {
  const execTypes = new Set([
    "EXECUTE_AUTOMATED",
    "EXECUTE_TEXT_AUTOMATED",
    "EXECUTE_VISION_INSPECT",
    "EXECUTE_VIDEO_AUTOMATED",
    "TEST_SELECTORS",
  ]);
  if (execTypes.has(msg.type)) {
    const cmdId = (msg.payload as any)?.id || msg.requestId;
    const claimed = await claimCommandId(cmdId);
    if (!claimed) {
      console.info("[PanelFlow Bridge SW] Skipping duplicate command:", cmdId);
      return;
    }
  }

  switch (msg.type) {
    case "PING":
      sendToNativeHost({ type: "PONG", requestId: msg.requestId });
      break;

    case "GET_STATUS": {
      const status = await collectBridgeStatus();
      sendToNativeHost({
        type: "STATUS_UPDATE",
        requestId: msg.requestId,
        payload: status,
      });
      break;
    }

    case "STAGE_PROMPT": {
      const prompt = msg.payload as PreparedPrompt;
      stagedPrompt = prompt;

      const target = await ensureTabForProvider(prompt.providerId, undefined, "meta_ai", prompt.id || msg.requestId);
      if (!target || !target.tab.id) {
        sendToNativeHost({
          type: "PROMPT_STAGED",
          requestId: msg.requestId,
          error: `No open tab found for provider: ${prompt.providerId}`,
        });
        return;
      }

      // Send to content script (auto-injecting if tab was already open before extension load)
      const { response, error } = await sendTabMessageSafe(target.tab.id, { type: "STAGE_PROMPT", payload: prompt });
      if (error) {
        sendToNativeHost({
          type: "PROMPT_STAGED",
          requestId: msg.requestId,
          error,
        });
      } else {
        sendToNativeHost({
          type: "PROMPT_STAGED",
          requestId: msg.requestId,
          payload: response,
        });
      }
      break;
    }

    case "EXECUTE_AUTOMATED": {
      const prompt = msg.payload as PreparedPrompt;
      stagedPrompt = prompt;

      const flowOverrideUrl = prompt.providerId === "google_flow" ? resolveFlowProjectUrl(prompt.flowProjectId) : undefined;
      const dispatched = await sendCommandToProviderTab<{ success: boolean; images: ImageCandidate[]; error?: string }>({
        providerId: prompt.providerId,
        capability: "textToImage",
        defaultFallbackProvider: "meta_ai",
        commandId: prompt.id || msg.requestId,
        targetUrlOverride: flowOverrideUrl,
        missingTabError: "Could not locate or auto-open a supported image provider tab (Meta AI, ChatGPT, Gemini)",
        message: { type: "EXECUTE_AUTOMATED", payload: prompt },
      });
      if (!dispatched.target) {
        const errorMsg = dispatched.error || "Could not locate or auto-open a supported image provider tab (Meta AI, ChatGPT, Gemini)";
        sendToNativeHost({
          type: "EXECUTION_RESULT",
          requestId: msg.requestId,
          error: errorMsg,
        });
        reportCommandResultHttp(prompt.id || msg.requestId || "", false, prompt.providerId, [], errorMsg);
        return;
      }

      const target = dispatched.target;
      prompt.providerId = target.providerId;
      const { response, error } = dispatched;
      if (error || !response || !response.success) {
        const err = error || response?.error || "Generation execution failed";
        sendToNativeHost({
          type: "EXECUTION_RESULT",
          requestId: msg.requestId,
          error: err,
        });
        reportCommandResultHttp(prompt.id || msg.requestId || "", false, prompt.providerId, [], err);
        return;
      }

      // Fetch image bytes directly via MV3 host_permissions if content script hit CORS/tainted canvas
      await enrichImagesWithExtensionFetch(response.images, target.tab.url);

      // Native Messaging pipes enforce a strict 1MB cap; strip oversized inline blobs on native-only copies
      // because reportCommandResultHttp below delivers all full-res images directly over localhost HTTP.
      const nativeSafeImages = response.images.map((img) => ({
        ...img,
        dataBase64: img.dataBase64 && img.dataBase64.length < 180000 ? img.dataBase64 : undefined,
      }));

      // Forward each extracted image metadata to Native Host -> Engine for asset registration
      for (const img of nativeSafeImages) {
        sendToNativeHost({
          type: "IMPORT_IMAGE",
          payload: img,
        });
      }

      sendToNativeHost({
        type: "EXECUTION_RESULT",
        requestId: msg.requestId,
        payload: {
          command_id: prompt.id || msg.requestId,
          success: true,
          providerId: prompt.providerId,
          images: nativeSafeImages,
          imagesCount: response.images.length,
        },
      });

      // Also report full images directly via HTTP to Engine (no 1MB limit)
      await reportCommandResultHttp(
        prompt.id || msg.requestId || "",
        true,
        prompt.providerId,
        response.images
      );
      break;
    }

    case "EXECUTE_TEXT_AUTOMATED": {
      const prompt = msg.payload as PreparedPrompt;
      stagedPrompt = prompt;

      const dispatched = await sendCommandToProviderTab<TextQueryResult>({
        providerId: prompt.providerId,
        capability: "textGeneration",
        defaultFallbackProvider: "chatgpt",
        commandId: prompt.id || msg.requestId,
        missingTabError: "Could not locate or auto-open a supported AI chat tab (ChatGPT, Gemini, Claude, Meta AI)",
        message: { type: "EXECUTE_TEXT_AUTOMATED", payload: prompt },
      });
      if (!dispatched.target) {
        const errorMsg = dispatched.error || "Could not locate or auto-open a supported AI chat tab (ChatGPT, Gemini, Claude, Meta AI)";
        sendToNativeHost({
          type: "EXECUTION_RESULT",
          requestId: msg.requestId,
          error: errorMsg,
        });
        reportCommandResultHttp(prompt.id || msg.requestId || "", false, prompt.providerId, [], errorMsg);
        return;
      }

      const target = dispatched.target;
      prompt.providerId = target.providerId;
      const { response, error } = dispatched;
      if (error || !response || !response.success) {
        const err = error || response?.error || "Text generation execution failed";
        sendToNativeHost({
          type: "EXECUTION_RESULT",
          requestId: msg.requestId,
          error: err,
          payload: {
            command_id: prompt.id || msg.requestId,
            success: false,
            providerId: prompt.providerId,
            rateLimited: Boolean(response?.rateLimited),
            httpStatus: response?.httpStatus,
            retryAfterSeconds: response?.retryAfterSeconds,
            tabUrl: response?.tabUrl || target.tab.url,
          },
        });
        reportCommandResultHttp(
          prompt.id || msg.requestId || "",
          false,
          prompt.providerId,
          [],
          err,
          undefined,
          undefined,
          undefined,
          undefined,
          undefined,
          undefined,
          undefined,
          {
            rateLimited: Boolean(response?.rateLimited),
            httpStatus: response?.httpStatus,
            retryAfterSeconds: response?.retryAfterSeconds,
            tabUrl: response?.tabUrl || target.tab.url,
          }
        );
        return;
      }

      const respImages = response.images || [];
      await enrichImagesWithExtensionFetch(respImages, target.tab.url);
      const nativeSafeTextImages = respImages.map((img) => ({
        ...img,
        dataBase64: img.dataBase64 && img.dataBase64.length < 180000 ? img.dataBase64 : undefined,
      }));
      sendToNativeHost({
        type: "EXECUTION_RESULT",
        requestId: msg.requestId,
        payload: {
          command_id: prompt.id || msg.requestId,
          success: true,
          providerId: prompt.providerId,
          text: response.text,
          markdown: response.markdown,
          images: nativeSafeTextImages,
          dialogueSegments: response.dialogueSegments,
          tabUrl: response.tabUrl || target.tab.url,
        },
      });

      await reportCommandResultHttp(
        prompt.id || msg.requestId || "",
        true,
        prompt.providerId,
        respImages,
        undefined,
        response.text,
        response.markdown,
        response.dialogueSegments,
        undefined,
        undefined,
        undefined,
        undefined,
        {
          tabUrl: response.tabUrl || target.tab.url,
        }
      );
      break;
    }

    case "EXECUTE_VISION_INSPECT": {
      const prompt = msg.payload as PreparedPrompt;
      stagedPrompt = prompt;

      const dispatched = await sendCommandToProviderTab<VisionCritiqueResult>({
        providerId: prompt.providerId,
        capability: "multimodalVision",
        defaultFallbackProvider: "chatgpt",
        commandId: prompt.id || msg.requestId,
        missingTabError: "Could not locate or auto-open a supported Multimodal AI tab (ChatGPT, Gemini, Claude)",
        message: { type: "EXECUTE_VISION_INSPECT", payload: prompt },
      });
      if (!dispatched.target) {
        const errorMsg = dispatched.error || "Could not locate or auto-open a supported Multimodal AI tab (ChatGPT, Gemini, Claude)";
        sendToNativeHost({
          type: "EXECUTION_RESULT",
          requestId: msg.requestId,
          error: errorMsg,
        });
        reportCommandResultHttp(prompt.id || msg.requestId || "", false, prompt.providerId, [], errorMsg);
        return;
      }

      const target = dispatched.target;
      prompt.providerId = target.providerId;
      const { response, error } = dispatched;
      if (error || !response || !response.success) {
        const err = error || response?.error || "Vision inspection execution failed";
        sendToNativeHost({
          type: "EXECUTION_RESULT",
          requestId: msg.requestId,
          error: err,
        });
        reportCommandResultHttp(prompt.id || msg.requestId || "", false, prompt.providerId, [], err);
        return;
      }

      sendToNativeHost({
        type: "EXECUTION_RESULT",
        requestId: msg.requestId,
        payload: {
          command_id: prompt.id || msg.requestId,
          success: true,
          providerId: prompt.providerId,
          assetId: prompt.assetId,
          critiqueText: response.critiqueText,
          markdown: response.markdown,
          verdict: response.verdict,
          defects: response.defects,
        },
      });

      reportCommandResultHttp(
        prompt.id || msg.requestId || "",
        true,
        prompt.providerId,
        [],
        undefined,
        response.critiqueText,
        response.markdown,
        undefined,
        response.verdict,
        response.defects,
        prompt.assetId
      );
      break;
    }

    case "EXECUTE_VIDEO_AUTOMATED": {
      const prompt = msg.payload as PreparedPrompt;
      stagedPrompt = prompt;

      const flowOverrideUrl = resolveFlowProjectUrl(prompt.flowProjectId);
      const dispatched = await sendCommandToProviderTab<VideoQueryResult>({
        providerId: prompt.providerId,
        capability: "videoGeneration",
        defaultFallbackProvider: "google_flow",
        commandId: prompt.id || msg.requestId,
        targetUrlOverride: flowOverrideUrl,
        missingTabError: "Could not locate or auto-open a supported video generation tab (Google Flow / VideoFX)",
        message: { type: "EXECUTE_VIDEO_AUTOMATED", payload: prompt },
      });
      if (!dispatched.target) {
        const errorMsg = dispatched.error || "Could not locate or auto-open a supported video generation tab (Google Flow / VideoFX)";
        sendToNativeHost({
          type: "EXECUTION_RESULT",
          requestId: msg.requestId,
          error: errorMsg,
        });
        reportCommandResultHttp(prompt.id || msg.requestId || "", false, prompt.providerId, [], errorMsg);
        return;
      }

      const target = dispatched.target;
      prompt.providerId = target.providerId;
      const { response, error } = dispatched;
      if (error || !response || !response.success) {
        const err = error || response?.error || "Video generation execution failed";
        sendToNativeHost({
          type: "EXECUTION_RESULT",
          requestId: msg.requestId,
          error: err,
        });
        reportCommandResultHttp(prompt.id || msg.requestId || "", false, prompt.providerId, [], err);
        return;
      }

      const videoItem = {
        sourceUrl: response.videoUrl,
        prompt: response.prompt,
        projectId: prompt.projectId,
        panelId: prompt.panelId,
        dataBase64: response.dataBase64,
        mimeType: response.mimeType || "video/mp4",
        durationSeconds: response.durationSeconds,
        width: response.width,
        height: response.height,
      };

      await enrichVideoWithExtensionFetch(videoItem, target.tab.url);

      sendToNativeHost({
        type: "EXECUTION_RESULT",
        requestId: msg.requestId,
        payload: {
          success: true,
          videos: [{ ...videoItem, dataBase64: undefined }],
        },
      });

      await reportCommandResultHttp(
        prompt.id || msg.requestId || "",
        true,
        prompt.providerId,
        [],
        undefined,
        undefined,
        undefined,
        undefined,
        undefined,
        undefined,
        undefined,
        [videoItem]
      );
      break;
    }

    case "TEST_SELECTORS": {
      const payload = msg.payload as any;
      let tab = await findTabForProvider(payload?.providerId);
      if (!tab) {
        const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
        tab = tabs[0] || null;
      }

      if (!tab || !tab.id) {
        sendToNativeHost({
          type: "TEST_SELECTORS_RESULT",
          requestId: msg.requestId,
          error: "No active tab found to test selectors",
        });
        if (payload?.id) {
          reportCommandResultHttp(payload.id, false, payload?.providerId || "auto", [], "No active tab found to test selectors");
        }
        return;
      }

      const { response: res, error } = await sendTabMessageSafe<any>(tab.id, { type: "TEST_SELECTORS", payload });
      sendToNativeHost({
        type: "TEST_SELECTORS_RESULT",
        requestId: msg.requestId,
        payload: error ? { error } : res,
      });
      if (payload?.id) {
        const stepDetail = error || (res && res.details) || "Selector test finished";
        reportCommandStepHttp(payload.id, `🔍 Selector check: ${stepDetail}`);
        reportCommandResultHttp(
          payload.id,
          !error && Boolean(res?.success),
          payload?.providerId || "auto",
          [],
          error || undefined,
          stepDetail
        );
      }
      break;
    }

    case "OPEN_TAB": {
      const pId = (msg.payload as any)?.providerId;
      const customUrl = (msg.payload as any)?.url;
      if (pId) {
        const adapter = providerRegistry.get(pId);
        const targetUrl = customUrl || adapter?.defaultUrl;
        if (targetUrl) {
          const existing = await findTabForProvider(pId);
          if (existing && existing.id) {
            if (customUrl && existing.url !== customUrl) {
              await chrome.tabs.update(existing.id, { url: customUrl, active: true });
              await waitForTabComplete(existing.id, 12000);
            } else {
              await chrome.tabs.update(existing.id, { active: true });
            }
            if (existing.windowId) {
              await chrome.windows.update(existing.windowId, { focused: true }).catch(() => {});
            }
          } else {
            await chrome.tabs.create({ url: targetUrl, active: true });
          }
          await syncTabsToEngineHttp();
        }
      }
      break;
    }
  }
}

async function reportCommandResultHttp(
  commandId: string,
  success: boolean,
  providerId: string,
  images: ImageCandidate[] = [],
  error?: string,
  text?: string,
  markdown?: string,
  dialogueSegments?: any[],
  verdict?: string,
  defects?: string[],
  assetId?: string,
  videos?: any[],
  extra?: { rateLimited?: boolean; httpStatus?: number; retryAfterSeconds?: number; tabUrl?: string }
): Promise<void> {
  if (!commandId) return;
  try {
    await fetch("http://127.0.0.1:8765/api/browser-bridge/command-result", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        command_id: commandId,
        success,
        provider_id: providerId,
        images,
        videos: videos || [],
        text: text || null,
        markdown: markdown || null,
        dialogue_segments: dialogueSegments || [],
        verdict: verdict || null,
        defects: defects || [],
        asset_id: assetId || null,
        rate_limited: Boolean(extra?.rateLimited),
        http_status: extra?.httpStatus ?? null,
        retry_after_seconds: extra?.retryAfterSeconds ?? null,
        tab_url: extra?.tabUrl ?? null,
        error: error || null,
      }),
    });
  } catch {}
}

async function reportCommandStepHttp(commandId: string, step: string): Promise<void> {
  if (!commandId) return;
  try {
    await fetch("http://127.0.0.1:8765/api/browser-bridge/command-step", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        command_id: commandId,
        step,
        status: "RUNNING",
      }),
    });
  } catch {}
}

// Helper to find open tab matching provider
async function findTabForProvider(providerId: ProviderId): Promise<chrome.tabs.Tab | null> {
  const adapter = providerRegistry.get(providerId);
  if (!adapter) return null;

  const tabs = await chrome.tabs.query({});
  for (const tab of tabs) {
    if (tab.url && adapter.matchesTab(tab.url)) {
      return tab;
    }
  }
  return null;
}

type ResolvedTarget = { tab: chrome.tabs.Tab; providerId: ProviderId; launchedFresh: boolean };

/** Create and hydrate a fresh Chrome tab for a provider portal (creating a window if Chrome has none open). */
async function launchFreshTabForProvider(
  providerId: ProviderId,
  commandId?: string,
  targetUrlOverride?: string
): Promise<ResolvedTarget | null> {
  const adapter = providerRegistry.get(providerId);
  const launchUrl = targetUrlOverride || adapter?.defaultUrl;
  if (!adapter || !launchUrl) return null;

  if (commandId) {
    reportCommandStepHttp(
      commandId,
      `🌐 [Auto-Launch] Opening ${adapter.name} (${launchUrl}) in Chrome...`
    );
  }

  let newTab: chrome.tabs.Tab | null = null;
  try {
    newTab = await chrome.tabs.create({ url: launchUrl, active: true });
  } catch {
    try {
      const winApi = chrome.windows as any;
      if (typeof winApi?.create === "function") {
        const win = await winApi.create({ url: launchUrl, focused: true });
        newTab = (win?.tabs && win.tabs[0]) || null;
      }
    } catch (winErr) {
      console.error("[PanelFlow] Failed to launch tab or window:", winErr);
      return null;
    }
  }
  if (!newTab || !newTab.id) return null;

  const targetTabId = newTab.id;
  if (newTab.windowId) {
    await chrome.windows.update(newTab.windowId, { focused: true }).catch(() => {});
  }

  await waitForTabComplete(targetTabId, 14000);
  // Brief pause for client-side SPA / DOM hydration
  await new Promise((r) => setTimeout(r, 2500));

  const updatedTab = await chrome.tabs.get(targetTabId).catch(() => newTab);
  await syncTabsToEngineHttp();
  return { tab: updatedTab || newTab, providerId, launchedFresh: true };
}

/** Find an existing tab for explicit provider (never hijacking another provider), or auto-launch one. */
async function ensureTabForProvider(
  providerId: ProviderId,
  capability?: keyof ProviderCapabilities,
  defaultFallbackProvider: ProviderId = "meta_ai",
  commandId?: string,
  targetUrlOverride?: string
): Promise<ResolvedTarget | null> {
  const navigateIfOverride = async (tab: chrome.tabs.Tab): Promise<chrome.tabs.Tab> => {
    if (!tab.id) return tab;
    const norm = (s?: string) => (s || "").split("?")[0].replace(/\/+$/, "");
    if (targetUrlOverride && norm(tab.url) !== norm(targetUrlOverride)) {
      if (commandId) {
        reportCommandStepHttp(commandId, `🌐 Navigating tab to ${targetUrlOverride}...`);
      }
      await chrome.tabs.update(tab.id, { url: targetUrlOverride, active: true });
      await waitForTabComplete(tab.id, 14000);
      await new Promise((r) => setTimeout(r, 2000));
      return (await chrome.tabs.get(tab.id).catch(() => tab)) || tab;
    }
    try {
      await chrome.tabs.update(tab.id, { active: true });
      if (tab.windowId) {
        await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
      }
    } catch {}
    return tab;
  };

  // 1. Explicit provider requested -> use ONLY its own open tab if present; otherwise auto-launch it directly.
  if (providerId && providerId !== "auto") {
    const existing = await findTabForProvider(providerId);
    if (existing && existing.id) {
      const readyTab = await navigateIfOverride(existing);
      return { tab: readyTab, providerId, launchedFresh: false };
    }
    return await launchFreshTabForProvider(providerId, commandId, targetUrlOverride);
  }

  // 2. Only when providerId is "auto" / unset: scan open tabs matching capability.
  if (capability) {
    for (const adapter of providerRegistry.getAll()) {
      if (adapter.capabilities && adapter.capabilities[capability]) {
        const candidateTab = await findTabForProvider(adapter.id);
        if (candidateTab && candidateTab.id) {
          const readyTab = await navigateIfOverride(candidateTab);
          return { tab: readyTab, providerId: adapter.id, launchedFresh: false };
        }
      }
    }
  }

  // 3. No capable tab open -> auto-launch the default fallback provider.
  return await launchFreshTabForProvider(defaultFallbackProvider, commandId, targetUrlOverride);
}

/** Dispatch a command to the provider tab, automatically launching a fresh tab and retrying once if the existing tab is down. */
async function sendCommandToProviderTab<T extends { success?: boolean; rateLimited?: boolean; httpStatus?: number; error?: string }>(opts: {
  providerId: ProviderId;
  capability?: keyof ProviderCapabilities;
  defaultFallbackProvider: ProviderId;
  commandId?: string;
  targetUrlOverride?: string;
  missingTabError: string;
  message: any;
}): Promise<{ target: ResolvedTarget | null; response?: T; error?: string }> {
  let target = await ensureTabForProvider(
    opts.providerId,
    opts.capability,
    opts.defaultFallbackProvider,
    opts.commandId,
    opts.targetUrlOverride
  );
  if (!target || !target.tab.id) {
    return { target: null, error: opts.missingTabError };
  }

  let res = await sendTabMessageSafe<T>(target.tab.id, opts.message);
  const failedOnExistingTab =
    !target.launchedFresh &&
    (Boolean(res.error) || !res.response || res.response.success === false) &&
    !res.response?.rateLimited &&
    res.response?.httpStatus !== 429;

  if (failedOnExistingTab) {
    if (opts.commandId) {
      reportCommandStepHttp(
        opts.commandId,
        `🔄 ${target.providerId} tab did not respond — launching a fresh tab and retrying...`
      );
    }
    const freshTarget = await launchFreshTabForProvider(target.providerId, opts.commandId, opts.targetUrlOverride);
    if (freshTarget && freshTarget.tab.id) {
      target = freshTarget;
      res = await sendTabMessageSafe<T>(freshTarget.tab.id, opts.message);
    }
  }

  return { target, response: res.response, error: res.error };
}

// Collect aggregate status across all providers
async function collectBridgeStatus(): Promise<{
  nativeHostConnected: boolean;
  providers: Record<string, Partial<ProviderStatus>>;
}> {
  const result: Record<string, Partial<ProviderStatus>> = {};
  const adapters = providerRegistry.getAll();

  for (const adapter of adapters) {
    const tab = await findTabForProvider(adapter.id);
    result[adapter.id] = {
      providerId: adapter.id,
      name: adapter.name,
      isOpen: tab !== null,
      tabId: tab?.id,
      url: tab?.url,
      capabilities: adapter.capabilities,
    };
  }

  return {
    nativeHostConnected: nativePort !== null,
    providers: result,
  };
}

// Listen for messages from content scripts and popup UI
chrome.runtime.onMessage.addListener((message: NativeHostMessage, sender, sendResponse) => {
  if (message.type === "IMPORT_IMAGE") {
    const candidate = message.payload as ImageCandidate;
    sendToNativeHost({
      type: "IMPORT_IMAGE",
      payload: candidate,
    });
    sendResponse({ success: true, message: "Import forwarded to Native Host" });
    return false;
  }

  if (message.type === "EXECUTION_STEP") {
    const payload = message.payload as any;
    if (nativePort) {
      sendToNativeHost({
        type: "EXECUTION_STEP",
        payload,
      });
    } else if (payload?.command_id && payload?.step) {
      reportCommandStepHttp(payload.command_id, payload.step);
    }
    return false;
  }

  if (message.type === "GET_STATUS") {
    collectBridgeStatus().then((status) => {
      sendResponse(status);
    });
    return true; // async response
  }
});

/** Sync open provider tab states back to the local PanelFlow engine. */
async function syncTabsToEngineHttp(): Promise<void> {
  try {
    const status = await collectBridgeStatus();
    await fetch(`${ENGINE_BASE_URL}/api/browser-bridge/sync-tabs`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ providers: status.providers }),
    });
  } catch {}
}

// Watch tab updates & closures to detect when AI provider tabs open or close
chrome.tabs.onUpdated.addListener((_tabId, changeInfo, tab) => {
  if (changeInfo.status === "complete" && tab.url) {
    const adapter = providerRegistry.findByUrl(tab.url);
    if (adapter) {
      sendToNativeHost({
        type: "STATUS_UPDATE",
        payload: {
          providerId: adapter.id,
          isOpen: true,
          url: tab.url,
        },
      });
      syncTabsToEngineHttp();
    }
  }
});

chrome.tabs.onRemoved.addListener(() => {
  syncTabsToEngineHttp();
});

let pollTick = 0;

let longPollActive = false;

// Event-driven HTTP long-poll fallback (<20ms command wakeup; skipped when Native Host owns stdio pipe)
async function pollEngineCommandsHttpLoop() {
  if (longPollActive) return;
  longPollActive = true;
  while (true) {
    try {
      if (!nativePort) {
        const resp = await fetch(`${ENGINE_BASE_URL}/api/browser-bridge/poll-commands?wait_s=18`);
        if (resp.ok) {
          const data = await resp.json();
          const cancelCmds = data.cancel_commands || [];
          for (const c of cancelCmds) {
            const tab = await findTabForProvider((c.provider_id || "auto") as ProviderId);
            if (tab?.id) {
              sendTabMessageSafe(tab.id, { type: "CANCEL_EXECUTION", payload: { command_id: c.command_id } }).catch(() => {});
            }
          }
          const commands = data.commands || [];
          for (const cmd of commands) {
            handleNativeMessage({
              type: cmd.type || "EXECUTE_AUTOMATED",
              requestId: cmd.id,
              payload: cmd,
            });
          }
        } else {
          await new Promise((r) => setTimeout(r, 1500));
        }
      } else {
        await new Promise((r) => setTimeout(r, 2000));
      }
    } catch {
      await new Promise((r) => setTimeout(r, 1500));
    }
  }
}

pollEngineCommandsHttpLoop();
setInterval(() => {
  syncTabsToEngineHttp();
}, 4000);

// Periodic keep-alive alarm
if (typeof chrome !== "undefined" && chrome.alarms) {
  try {
    chrome.alarms.create("panelflow_keepalive", { periodInMinutes: 1 });
    chrome.alarms.onAlarm.addListener((alarm) => {
      if (alarm.name === "panelflow_keepalive") {
        if (!nativePort) {
          connectNativeHost();
        }
      }
    });
  } catch (err) {
    console.warn("[PanelFlow Bridge SW] Alarms setup error:", err);
  }
}

// Initial connection on startup
try {
  connectNativeHost();
} catch (err) {
  console.warn("[PanelFlow Bridge SW] Initial native host connection error:", err);
}
