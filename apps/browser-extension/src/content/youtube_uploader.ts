/**
 * YouTube Studio Automated Uploader for PanelFlow Studio Browser Extension.
 *
 * Drives the authenticated YouTube Studio tab end-to-end:
 *   1. Detects and verifies the active YouTube channel (navigates or switches account if needed)
 *   2. Clicks Create -> Upload videos and attaches local MP4 via Chrome debugger DOM.setFileInputFiles
 *      (handles multi-GB files with zero memory limit and triggers YouTube's native uploader)
 *   3. Fills Title, Description, optional Thumbnail, Playlist, Audience (COPPA Made for Kids),
 *      Altered Content declaration, and Tags
 *   4. Advances through Video elements -> Checks -> Visibility while streaming upload progress
 *   5. Enforces safety gate for public/schedule (requires confirmPublic=true), waits for upload
 *      completion, clicks Save/Publish/Schedule, and extracts the uploaded video URL & ID
 */

import type {
  YouTubeChannelInfo,
  YouTubeUploadResult,
  YouTubeUploadTask,
} from "../shared/types";

const cancelledUploadIds = new Set<string>();

export function cancelYouTubeUpload(commandId?: string): boolean {
  if (commandId) {
    cancelledUploadIds.add(commandId);
  } else {
    cancelledUploadIds.add("__ALL__");
  }
  return true;
}

function isCancelled(commandId?: string): boolean {
  return cancelledUploadIds.has("__ALL__") || Boolean(commandId && cancelledUploadIds.has(commandId));
}

function clearCancelled(commandId?: string): void {
  if (commandId) cancelledUploadIds.delete(commandId);
  cancelledUploadIds.delete("__ALL__");
}

function sleep(ms: number): Promise<void> {
  return new Promise((r) => setTimeout(r, ms));
}

/** Deeply query matching elements across regular DOM and open Shadow DOM roots. */
export function queryAllDeep<T extends Element = HTMLElement>(
  root: Document | ShadowRoot | Element,
  selector: string
): T[] {
  const results: T[] = [];
  const visited = new Set<Node>();

  const walk = (node: Document | ShadowRoot | Element) => {
    if (visited.has(node)) return;
    visited.add(node);
    try {
      const direct = node.querySelectorAll<T>(selector);
      for (const el of Array.from(direct)) {
        if (!results.includes(el)) results.push(el);
      }
    } catch {}
    const children = node.querySelectorAll ? Array.from(node.querySelectorAll("*")) : [];
    for (const child of children) {
      if ((child as HTMLElement).shadowRoot) {
        walk((child as HTMLElement).shadowRoot as ShadowRoot);
      }
    }
  };

  walk(root);
  return results;
}

export function queryDeep<T extends HTMLElement = HTMLElement>(
  root: Document | ShadowRoot | Element,
  selector: string
): T | null {
  try {
    const direct = root.querySelector<T>(selector);
    if (direct) return direct;
  } catch {}
  const all = queryAllDeep<T>(root, selector);
  return all[0] || null;
}

function isVisible(el: HTMLElement | null): boolean {
  if (!el) return false;
  try {
    const style = window.getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") {
      return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  } catch {
    return el.offsetParent !== null;
  }
}

function findFirstVisible(
  doc: Document,
  selectors: string[],
  root: Document | Element = doc
): HTMLElement | null {
  for (const sel of selectors) {
    const matches = queryAllDeep<HTMLElement>(root, sel);
    const vis = matches.find((el) => isVisible(el));
    if (vis) return vis;
  }
  return null;
}

async function waitFor<T>(
  fn: () => T | null | undefined | false,
  timeoutMs: number,
  pollMs = 350,
  commandId?: string
): Promise<T | null> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (isCancelled(commandId)) return null;
    const val = fn();
    if (val) return val as T;
    await sleep(pollMs);
  }
  return null;
}

function clickElement(el: HTMLElement): void {
  el.scrollIntoView({ behavior: "instant", block: "center" });
  el.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, composed: true }));
  el.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, composed: true }));
  el.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, composed: true }));
  el.click();
}

/** Detect active YouTube Studio / YouTube channel details from URL and DOM. */
export function detectYouTubeChannel(doc: Document): YouTubeChannelInfo {
  const url = doc.location?.href || window.location.href;
  const isStudio = url.includes("studio.youtube.com");

  let channelId: string | undefined;
  const m = url.match(/\/channel\/(UC[a-zA-Z0-9_-]{16,})/);
  if (m) {
    channelId = m[1];
  }

  // Fallback: inspect canonical links or ytcfg-like attributes inside script tags / DOM
  if (!channelId) {
    const canonical = doc.querySelector<HTMLLinkElement>('link[rel="canonical"]');
    const cm = canonical?.href?.match(/\/channel\/(UC[a-zA-Z0-9_-]{16,})/);
    if (cm) channelId = cm[1];
  }

  if (!channelId) {
    const channelLinks = queryAllDeep<HTMLAnchorElement>(doc, 'a[href*="/channel/UC"]');
    for (const a of channelLinks) {
      const lm = (a.getAttribute("href") || "").match(/\/channel\/(UC[a-zA-Z0-9_-]{16,})/);
      if (lm) {
        channelId = lm[1];
        break;
      }
    }
  }

  const nameSelectors = [
    "#entity-name",
    "ytcp-navigation-drawer #entity-name",
    ".entity-name",
    "#channel-title",
    "#account-name",
  ];
  let channelName: string | undefined;
  for (const sel of nameSelectors) {
    const el = queryDeep<HTMLElement>(doc, sel);
    const txt = (el?.innerText || el?.textContent || "").trim();
    if (txt) {
      channelName = txt;
      break;
    }
  }

  const handleSelectors = [
    "#channel-handle",
    ".channel-handle",
    "yt-formatted-string#channel-handle",
  ];
  let channelHandle: string | undefined;
  for (const sel of handleSelectors) {
    const el = queryDeep<HTMLElement>(doc, sel);
    const txt = (el?.innerText || el?.textContent || "").trim();
    if (txt && txt.startsWith("@")) {
      channelHandle = txt;
      break;
    }
  }

  const signInLink = queryDeep<HTMLElement>(
    doc,
    'a[href*="accounts.google.com/ServiceLogin"], ytd-button-renderer a[aria-label*="Sign in" i]'
  );
  const isAuthenticated =
    !url.includes("accounts.google.com") &&
    !isVisible(signInLink) &&
    Boolean(channelId || channelName || isStudio);

  return {
    channelId,
    channelHandle,
    channelName,
    url,
    isStudio,
    isAuthenticated,
  };
}

function normalizeMatch(s?: string): string {
  return (s || "").trim().toLowerCase().replace(/^@/, "").replace(/\s+/g, " ");
}

function channelMatches(info: YouTubeChannelInfo, task: YouTubeUploadTask): boolean {
  if (task.channelId) {
    if (info.channelId && info.channelId === task.channelId) return true;
    return false;
  }
  if (task.channelHandle) {
    const want = normalizeMatch(task.channelHandle);
    const got = normalizeMatch(info.channelHandle);
    if (got && got === want) return true;
    if (info.channelName && normalizeMatch(info.channelName).includes(want)) return true;
    return false;
  }
  if (task.channelName) {
    const want = normalizeMatch(task.channelName);
    const got = normalizeMatch(info.channelName);
    if (got && (got === want || got.includes(want) || want.includes(got))) return true;
    return false;
  }
  return true;
}

/** Attempt to switch YouTube Studio account via Avatar -> Switch account menu. */
async function trySwitchAccountByMenu(
  doc: Document,
  task: YouTubeUploadTask,
  onProgress: (step: string) => void
): Promise<boolean> {
  const want = normalizeMatch(task.channelHandle || task.channelName);
  if (!want) return false;

  onProgress(`🔀 Opening YouTube account switcher to find "${task.channelHandle || task.channelName}"...`);
  const avatarBtn = findFirstVisible(doc, [
    "#avatar-btn",
    "button#avatar-btn",
    "ytcp-header #avatar-btn",
    "img#img[alt*='Avatar' i]",
    "button[aria-label*='Account' i]",
  ]);
  if (!avatarBtn) return false;
  clickElement(avatarBtn);
  await sleep(700);

  // Click "Switch account"
  const switchItem = await waitFor(() => {
    const items = queryAllDeep<HTMLElement>(
      doc,
      "tp-yt-paper-item, ytd-compact-link-renderer, ytcp-text-menu tp-yt-paper-item, [role='menuitem']"
    );
    return items.find((el) => isVisible(el) && /switch account/i.test(el.innerText || el.textContent || "")) || null;
  }, 4500, 250, task.id);

  if (!switchItem) return false;
  clickElement(switchItem);
  await sleep(900);

  const accountRow = await waitFor(() => {
    const rows = queryAllDeep<HTMLElement>(
      doc,
      "ytd-account-item-renderer, ytcp-account-item, tp-yt-paper-icon-item, [role='option']"
    );
    return (
      rows.find((el) => {
        if (!isVisible(el)) return false;
        const txt = normalizeMatch(el.innerText || el.textContent || "");
        return txt.includes(want);
      }) || null
    );
  }, 5500, 250, task.id);

  if (!accountRow) {
    // Dismiss menu cleanly
    doc.body.click();
    return false;
  }

  onProgress(`✓ Switching to matching YouTube channel "${task.channelHandle || task.channelName}"...`);
  clickElement(accountRow);
  await sleep(2500);
  return true;
}

/** Properly populate Polymer / contenteditable / input fields so YouTube persists values. */
function injectStudioField(el: HTMLElement, text: string): void {
  el.scrollIntoView({ behavior: "instant", block: "center" });
  el.focus();
  el.click();

  if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
    const proto =
      el instanceof HTMLTextAreaElement
        ? window.HTMLTextAreaElement.prototype
        : window.HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    if (setter) setter.call(el, text);
    else el.value = text;
    el.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
    el.dispatchEvent(new Event("change", { bubbles: true, composed: true }));
    el.dispatchEvent(new Event("blur", { bubbles: true, composed: true }));
    return;
  }

  // Contenteditable (#textbox inside ytcp-social-suggestions-textbox)
  try {
    const sel = window.getSelection();
    if (sel) {
      const range = document.createRange();
      range.selectNodeContents(el);
      sel.removeAllRanges();
      sel.addRange(range);
    }
    document.execCommand("selectAll", false);
    document.execCommand("delete", false);
    if (text) {
      document.execCommand("insertText", false, text);
    }
  } catch {}

  const current = (el.innerText || el.textContent || "").trim();
  if (text && !current.includes(text.slice(0, Math.min(20, text.length)))) {
    el.textContent = text;
    el.dispatchEvent(
      new InputEvent("beforeinput", {
        bubbles: true,
        composed: true,
        cancelable: true,
        inputType: "insertText",
        data: text,
      })
    );
  }
  el.dispatchEvent(new InputEvent("input", { bubbles: true, composed: true, inputType: "insertText", data: text }));
  el.dispatchEvent(new Event("change", { bubbles: true, composed: true }));
  el.dispatchEvent(new Event("blur", { bubbles: true, composed: true }));
}

/** Ask background service worker to attach real local file path via chrome.debugger DOM.setFileInputFiles. */
async function attachLocalFileToInput(
  inputEl: HTMLInputElement,
  tag: "video" | "thumbnail",
  filePath: string
): Promise<{ success: boolean; error?: string }> {
  // Remove any stale marker
  for (const prev of queryAllDeep<HTMLElement>(document, `[data-panelflow-upload-target="${tag}"]`)) {
    prev.removeAttribute("data-panelflow-upload-target");
  }
  inputEl.setAttribute("data-panelflow-upload-target", tag);

  return new Promise((resolve) => {
    chrome.runtime.sendMessage(
      {
        type: "SET_FILE_INPUT_VIA_DEBUGGER",
        payload: {
          tag,
          selector: `[data-panelflow-upload-target="${tag}"]`,
          filePath,
        },
      },
      (res) => {
        const err = chrome.runtime.lastError?.message;
        inputEl.removeAttribute("data-panelflow-upload-target");
        if (err) {
          resolve({ success: false, error: err });
        } else if (res?.success) {
          // Ensure Polymer sees the change event
          inputEl.dispatchEvent(new Event("change", { bubbles: true, composed: true }));
          resolve({ success: true });
        } else {
          resolve({ success: false, error: res?.error || "Failed to attach file via debugger" });
        }
      }
    );
  });
}

function getUploadProgressText(doc: Document): string {
  const progressEls = queryAllDeep<HTMLElement>(
    doc,
    "ytcp-video-upload-progress, .progress-label, span.progress-label"
  );
  const parts: string[] = [];
  for (const el of progressEls) {
    const t = (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
    if (t && !parts.includes(t)) parts.push(t);
  }
  return parts.join(" | ").slice(0, 200);
}

function isUploadTransferDone(progressText: string): boolean {
  const low = progressText.toLowerCase();
  if (!low) return false;
  if (/uploading\s+\d+%/.test(low) && !low.includes("100%")) return false;
  return (
    low.includes("upload complete") ||
    low.includes("uploaded") ||
    low.includes("processing") ||
    low.includes("checks complete") ||
    low.includes("no issues found") ||
    low.includes("hd complete") ||
    low.includes("sd complete") ||
    low.includes("finished processing") ||
    low.includes("100%")
  );
}

function extractVideoLink(doc: Document): { videoUrl?: string; videoId?: string } {
  // Always scope inside the active upload dialog first so dashboard cards never return a stale video ID
  const dialog = doc.querySelector("ytcp-uploads-dialog, ytcp-uploads-still-processing-dialog, tp-yt-paper-dialog[opened]");
  const scope: Document | Element = dialog || doc;
  const linkEls = queryAllDeep<HTMLAnchorElement>(
    scope,
    'a[href*="youtu.be/"], a[href*="youtube.com/watch?v="], a[href*="youtube.com/shorts/"]'
  );
  for (const a of linkEls) {
    const href = a.href || a.getAttribute("href") || "";
    const mShort = href.match(/youtu\.be\/([a-zA-Z0-9_-]{11})/);
    if (mShort) {
      return { videoUrl: `https://youtu.be/${mShort[1]}`, videoId: mShort[1] };
    }
    const mWatch = href.match(/[?&]v=([a-zA-Z0-9_-]{11})/);
    if (mWatch) {
      return { videoUrl: `https://youtu.be/${mWatch[1]}`, videoId: mWatch[1] };
    }
    const mShorts = href.match(/\/shorts\/([a-zA-Z0-9_-]{11})/);
    if (mShorts) {
      return { videoUrl: `https://youtube.com/shorts/${mShorts[1]}`, videoId: mShorts[1] };
    }
  }
  const scopeText = (dialog as HTMLElement | null)?.innerText || "";
  const textMatch = scopeText.match(/https?:\/\/youtu\.be\/([a-zA-Z0-9_-]{11})/);
  if (textMatch) {
    return { videoUrl: `https://youtu.be/${textMatch[1]}`, videoId: textMatch[1] };
  }
  return {};
}

function detectBlockerPrompt(doc: Document): string | null {
  const body = (doc.body?.innerText || "").toLowerCase();
  if (body.includes("verify it's you") || body.includes("confirm it's you")) {
    return "YouTube requested account verification ('Verify it's you'). Complete it in Chrome and retry.";
  }
  if (body.includes("daily upload limit reached")) {
    return "YouTube daily upload limit reached for this channel.";
  }
  return null;
}

/** Main end-to-end automated YouTube Studio upload workflow. */
export async function executeYouTubeUpload(
  doc: Document,
  task: YouTubeUploadTask,
  onProgress: (step: string) => void
): Promise<YouTubeUploadResult> {
  clearCancelled(task.id);
  const timeoutMs = Math.max(60, task.timeoutSeconds || 1800) * 1000;

  try {
    // Safety gate: never auto-publish public/scheduled without explicit confirmation
    if ((task.visibility === "public" || task.visibility === "schedule") && !task.confirmPublic) {
      return {
        commandId: task.id,
        success: false,
        error: `CONFIRM_PUBLIC_REQUIRED: visibility="${task.visibility}" requires confirm_public=true. Use "private" or "unlisted", or pass confirm_public=true after owner confirmation.`,
      };
    }

    onProgress("🔍 [1/7] Detecting active YouTube Studio channel...");
    let channelInfo = detectYouTubeChannel(doc);

    if (!channelInfo.isAuthenticated) {
      return {
        commandId: task.id,
        success: false,
        error: "NOT_AUTHENTICATED: Please sign in to YouTube Studio in this Chrome profile and retry.",
      };
    }

    if (!channelInfo.isStudio) {
      const targetUrl = task.channelId
        ? `https://studio.youtube.com/channel/${encodeURIComponent(task.channelId)}`
        : "https://studio.youtube.com/";
      return {
        commandId: task.id,
        success: false,
        needsNavigation: targetUrl,
      };
    }

    if (!channelMatches(channelInfo, task)) {
      const currentHref = window.location.href || "";
      const targetChannelPath = task.channelId ? `/channel/${encodeURIComponent(task.channelId)}` : "";
      if (task.channelId && !currentHref.includes(targetChannelPath)) {
        onProgress(`🔀 Navigating to target channel ${task.channelId}...`);
        return {
          commandId: task.id,
          success: false,
          needsNavigation: `https://studio.youtube.com/channel/${encodeURIComponent(task.channelId)}`,
        };
      }
      // If direct channel URL still landed on another Brand Account, try Avatar -> Switch account menu
      const switched = await trySwitchAccountByMenu(doc, task, onProgress);
      if (switched) {
        channelInfo = detectYouTubeChannel(doc);
      }
      if (!channelMatches(channelInfo, task)) {
        return {
          commandId: task.id,
          success: false,
          channelId: channelInfo.channelId,
          channelHandle: channelInfo.channelHandle,
          channelName: channelInfo.channelName,
          error: `CHANNEL_MISMATCH: Active channel is "${channelInfo.channelName || channelInfo.channelId || "unknown"}" (${channelInfo.channelHandle || "no handle"}), expected "${task.channelId || task.channelHandle || task.channelName}".`,
        };
      }
    }

    onProgress(
      `✓ Channel verified: ${channelInfo.channelName || channelInfo.channelHandle || channelInfo.channelId || "YouTube Studio"}`
    );

    if (isCancelled(task.id)) return { commandId: task.id, success: false, error: "Cancelled by user" };

    // Step 2: Open Create -> Upload videos dialog
    onProgress("🖱️ [2/7] Clicking Create → Upload videos...");
    let uploadDialog = findFirstVisible(doc, ["ytcp-uploads-dialog"]);

    if (!uploadDialog) {
      const createBtn = await waitFor(
        () =>
          findFirstVisible(doc, [
            ...(task.customSelectors?.createButton ? [task.customSelectors.createButton] : []),
            "#create-icon",
            "ytcp-button#create-icon",
            "ytcp-icon-button#upload-icon",
            'button[aria-label="Create" i]',
            'ytcp-button[aria-label="Create" i]',
          ]),
        12000,
        350,
        task.id
      );

      if (!createBtn) {
        return {
          commandId: task.id,
          success: false,
          channelId: channelInfo.channelId,
          channelName: channelInfo.channelName,
          error: "Could not find YouTube Studio Create/Upload button.",
        };
      }

      clickElement(createBtn);
      await sleep(600);

      // If we clicked Create (not direct upload icon), click "Upload videos" menu item
      const isDirectUpload = (createBtn.id || "").includes("upload-icon");
      if (!isDirectUpload) {
        const uploadMenuItem = await waitFor(() => {
          const items = queryAllDeep<HTMLElement>(
            doc,
            "#text-item-0, tp-yt-paper-item, ytcp-text-menu tp-yt-paper-item, [role='menuitem']"
          );
          return (
            items.find(
              (el) => isVisible(el) && /upload video/i.test(el.innerText || el.textContent || "")
            ) || null
          );
        }, 6000, 250, task.id);

        if (uploadMenuItem) {
          clickElement(uploadMenuItem);
          await sleep(600);
        }
      }

      uploadDialog = await waitFor(
        () => findFirstVisible(doc, ["ytcp-uploads-dialog"]),
        12000,
        300,
        task.id
      );
    }

    // Locate the video <input type="file">
    const videoFileInput = await waitFor(() => {
      const root = uploadDialog || doc;
      const inputs = queryAllDeep<HTMLInputElement>(root, 'input[type="file"]');
      return (
        inputs.find((inp) => inp.name === "Filedata") ||
        inputs.find((inp) => !(inp.accept || "").includes("image")) ||
        null
      );
    }, 10000, 250, task.id);

    if (!videoFileInput) {
      return {
        commandId: task.id,
        success: false,
        error: "Could not find YouTube Studio video file input (<input type='file'>).",
      };
    }

    // Step 3: Attach real local MP4 file via chrome.debugger DOM.setFileInputFiles
    onProgress(`📤 [3/7] Attaching video file: ${task.videoPath}...`);
    const attachRes = await attachLocalFileToInput(videoFileInput, "video", task.videoPath);
    if (!attachRes.success) {
      return {
        commandId: task.id,
        success: false,
        error: `VIDEO_ATTACH_FAILED: ${attachRes.error}`,
      };
    }

    // Wait for Details form to mount
    onProgress("⏳ Waiting for upload details form...");
    const titleBox = await waitFor(
      () =>
        findFirstVisible(doc, [
          "#title-textarea #textbox",
          'ytcp-social-suggestions-textbox[id="title-textarea"] #textbox',
          'div[aria-label*="Add a title" i][contenteditable="true"]',
        ]),
      30000,
      400,
      task.id
    );

    if (!titleBox) {
      const blocker = detectBlockerPrompt(doc);
      return {
        commandId: task.id,
        success: false,
        error: blocker || "Timed out waiting for YouTube Studio Details form (title input) to appear.",
      };
    }

    await sleep(600);

    // Step 4: Fill Title, Description, Thumbnail, Playlist, Audience, Altered Content, Tags
    onProgress("✍️ [4/7] Filling title, description, tags & checkboxes...");

    const safeTitle = task.title.slice(0, 100);
    injectStudioField(titleBox, safeTitle);
    await sleep(250);

    const descBox = findFirstVisible(doc, [
      "#description-textarea #textbox",
      'ytcp-social-suggestions-textbox[id="description-textarea"] #textbox',
      'div[aria-label*="Tell viewers about your video" i][contenteditable="true"]',
    ]);
    if (descBox && task.description) {
      const safeDesc = task.description.slice(0, 5000);
      injectStudioField(descBox, safeDesc);
      await sleep(250);
    }

    // Thumbnail upload (optional)
    if (task.thumbnailPath) {
      onProgress("🖼️ Attaching custom thumbnail...");
      const thumbInput = queryAllDeep<HTMLInputElement>(doc, 'input[type="file"]').find((inp) =>
        (inp.accept || "").includes("image") || inp.id === "file-loader"
      );
      if (thumbInput) {
        const tRes = await attachLocalFileToInput(thumbInput, "thumbnail", task.thumbnailPath);
        if (!tRes.success) {
          onProgress(`⚠️ Thumbnail attach warning (continuing): ${tRes.error}`);
        } else {
          await sleep(600);
        }
      }
    }

    // Playlist selection (optional)
    if (task.playlist) {
      const playlistTrigger = findFirstVisible(doc, [
        "ytcp-video-metadata-playlists ytcp-text-dropdown-trigger",
        "ytcp-video-metadata-playlists #trigger",
      ]);
      if (playlistTrigger) {
        clickElement(playlistTrigger);
        await sleep(500);
        const wantPlaylist = normalizeMatch(task.playlist);
        const plOption = await waitFor(() => {
          const items = queryAllDeep<HTMLElement>(
            doc,
            "ytcp-playlist-dialog label, ytcp-playlist-dialog ytcp-checkbox-lit, ytcp-playlist-dialog tp-yt-paper-checkbox"
          );
          return items.find((el) => normalizeMatch(el.innerText || el.textContent).includes(wantPlaylist)) || null;
        }, 4000, 250, task.id);
        if (plOption) {
          clickElement(plOption);
          await sleep(250);
        }
        const plDone = findFirstVisible(doc, [
          "ytcp-playlist-dialog ytcp-button.done-button",
          'ytcp-playlist-dialog button[aria-label="Done" i]',
        ]);
        if (plDone) clickElement(plDone);
        await sleep(300);
      }
    }

    // Mandatory COPPA Audience declaration
    const kidsRadioName = task.madeForKids
      ? "VIDEO_MADE_FOR_KIDS_MFK"
      : "VIDEO_MADE_FOR_KIDS_NOT_MFK";
    const kidsRadio = await waitFor(
      () =>
        queryDeep<HTMLElement>(doc, `tp-yt-paper-radio-button[name="${kidsRadioName}"]`) ||
        queryDeep<HTMLElement>(doc, `[name="${kidsRadioName}"]`),
      6000,
      250,
      task.id
    );
    if (kidsRadio) {
      clickElement(kidsRadio);
      await sleep(250);
    } else {
      return {
        commandId: task.id,
        success: false,
        error: `Could not locate Audience radio button (${kidsRadioName}).`,
      };
    }

    // Expand "Show more" if tags or altered content declaration are provided
    if ((task.tags && task.tags.length > 0) || task.alteredContent !== undefined) {
      const showMoreBtn = findFirstVisible(doc, [
        "#toggle-button",
        'ytcp-button#toggle-button',
        'button[aria-label*="Show more" i]',
      ]);
      if (showMoreBtn && /show more/i.test(showMoreBtn.innerText || showMoreBtn.textContent || "")) {
        clickElement(showMoreBtn);
        await sleep(450);
      }

      if (task.alteredContent !== undefined) {
        const alteredName = task.alteredContent
          ? "VIDEO_HAS_ALTERED_CONTENT_YES"
          : "VIDEO_HAS_ALTERED_CONTENT_NO";
        const alteredRadio = queryDeep<HTMLElement>(
          doc,
          `tp-yt-paper-radio-button[name="${alteredName}"], [name="${alteredName}"]`
        );
        if (alteredRadio) {
          clickElement(alteredRadio);
          await sleep(200);
        }
      }

      if (task.tags && task.tags.length > 0) {
        const tagInput = findFirstVisible(doc, [
          "#tags-container input#text-input",
          "ytcp-free-text-chip-bar input#text-input",
          'input[aria-label="Tags" i]',
        ]);
        if (tagInput) {
          let totalLen = 0;
          const fittedTags: string[] = [];
          for (const raw of task.tags) {
            const t = raw.trim().replace(/,/g, "");
            if (!t) continue;
            if (totalLen + t.length + 1 > 495) break;
            fittedTags.push(t);
            totalLen += t.length + 1;
          }
          if (fittedTags.length > 0) {
            injectStudioField(tagInput, fittedTags.join(",") + ",");
            tagInput.dispatchEvent(
              new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, bubbles: true })
            );
            await sleep(250);
          }
        }
      }
    }

    // Step 5: Advance wizard (Details -> Video elements -> Checks -> Visibility)
    onProgress("⏭️ [5/7] Advancing through Video elements & Checks...");
    for (let stepIdx = 0; stepIdx < 3; stepIdx++) {
      if (isCancelled(task.id)) return { commandId: task.id, success: false, error: "Cancelled by user" };
      // Stop early if Visibility radio buttons are already visible
      if (findFirstVisible(doc, ['tp-yt-paper-radio-button[name="PRIVATE"]', 'tp-yt-paper-radio-button[name="PUBLIC"]'])) {
        break;
      }
      const nextBtn = findFirstVisible(doc, ["#next-button", "ytcp-button#next-button"]);
      if (!nextBtn) break;
      clickElement(nextBtn);
      await sleep(900);
    }

    // Step 6: Set Visibility
    onProgress(`🔒 [6/7] Setting visibility to ${task.visibility.toUpperCase()}...`);
    const visRadioMap: Record<string, string> = {
      private: "PRIVATE",
      unlisted: "UNLISTED",
      public: "PUBLIC",
      schedule: "SCHEDULE",
    };

    if (task.visibility === "schedule") {
      const scheduleExpand = findFirstVisible(doc, [
        "#second-container-expand-button",
        'tp-yt-paper-radio-button[name="SCHEDULE"]',
        "#schedule-radio-button",
      ]);
      if (scheduleExpand) {
        clickElement(scheduleExpand);
        await sleep(500);
      }
      if (task.scheduleDate) {
        const dateTrigger = findFirstVisible(doc, ["#datepicker-trigger", "ytcp-text-dropdown-trigger#datepicker-trigger"]);
        if (dateTrigger) {
          clickElement(dateTrigger);
          await sleep(400);
          const dateInput = findFirstVisible(doc, ['ytcp-date-picker input', 'input[aria-label*="date" i]']);
          if (dateInput) {
            injectStudioField(dateInput, task.scheduleDate);
            dateInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", keyCode: 13, bubbles: true }));
            await sleep(300);
          }
        }
      }
      if (task.scheduleTime) {
        const timeInput = findFirstVisible(doc, [
          "ytcp-form-input-container#time-of-day-container input",
          'input[aria-label*="time" i]',
        ]);
        if (timeInput) {
          injectStudioField(timeInput, task.scheduleTime);
          timeInput.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", keyCode: 13, bubbles: true }));
          await sleep(300);
        }
      }
    } else {
      const radioName = visRadioMap[task.visibility] || "PRIVATE";
      const visRadio = await waitFor(
        () =>
          findFirstVisible(doc, [
            `tp-yt-paper-radio-button[name="${radioName}"]`,
            `[name="${radioName}"]`,
          ]),
        8000,
        300,
        task.id
      );
      if (visRadio) {
        clickElement(visRadio);
        await sleep(350);
      }
    }

    // Grab video link early (YouTube assigns it as soon as upload begins!)
    let linkInfo = extractVideoLink(doc);

    // Wait for upload transfer completion so closing/navigating never aborts the upload
    onProgress("⏳ Waiting for YouTube file upload to finish transferring...");
    const startWait = Date.now();
    let lastProgress = "";
    while (Date.now() - startWait < timeoutMs) {
      if (isCancelled(task.id)) return { commandId: task.id, success: false, error: "Cancelled by user" };
      const blocker = detectBlockerPrompt(doc);
      if (blocker) {
        return {
          commandId: task.id,
          success: false,
          videoUrl: linkInfo.videoUrl,
          videoId: linkInfo.videoId,
          error: blocker,
        };
      }

      const progressText = getUploadProgressText(doc);
      if (progressText && progressText !== lastProgress) {
        lastProgress = progressText;
        onProgress(`⏳ Upload status: ${progressText}`);
      }
      if (!linkInfo.videoUrl) {
        linkInfo = extractVideoLink(doc);
      }

      const doneBtn = findFirstVisible(doc, ["#done-button", "ytcp-button#done-button"]);
      const doneDisabled =
        !doneBtn ||
        (doneBtn as HTMLButtonElement).disabled ||
        doneBtn.getAttribute("aria-disabled") === "true" ||
        doneBtn.hasAttribute("disabled");

      if (isUploadTransferDone(progressText) && !doneDisabled) {
        break;
      }
      // If progress text is empty after 15s and Save/Publish button is enabled, YouTube likely finished a small video fast
      if (!progressText && !doneDisabled && Date.now() - startWait > 12000) {
        break;
      }
      await sleep(1500);
    }

    if (task.autoPublish === false) {
      onProgress(`✓ Ready for review on Visibility step (${task.visibility.toUpperCase()})`);
      return {
        commandId: task.id,
        success: true,
        videoUrl: linkInfo.videoUrl,
        videoId: linkInfo.videoId,
        channelId: channelInfo.channelId,
        channelHandle: channelInfo.channelHandle,
        channelName: channelInfo.channelName,
        visibility: task.visibility,
        uploadStatus: lastProgress || "READY_FOR_REVIEW",
      };
    }

    // Step 7: Click Save / Publish / Schedule
    onProgress(`🚀 [7/7] Submitting video (${task.visibility.toUpperCase()})...`);
    const doneBtn = await waitFor(() => {
      const btn = findFirstVisible(doc, ["#done-button", "ytcp-button#done-button"]);
      if (!btn) return null;
      const disabled =
        (btn as HTMLButtonElement).disabled ||
        btn.getAttribute("aria-disabled") === "true" ||
        btn.hasAttribute("disabled");
      return disabled ? null : btn;
    }, 30000, 500, task.id);

    if (!doneBtn) {
      return {
        commandId: task.id,
        success: false,
        videoUrl: linkInfo.videoUrl,
        videoId: linkInfo.videoId,
        error: "Save/Publish button (#done-button) did not become enabled in time.",
      };
    }

    clickElement(doneBtn);
    await sleep(1500);

    // Handle confirmation dialog (e.g. "We're still checking your video — Publish anyway")
    const publishAnyway = findFirstVisible(doc, [
      'ytcp-button#secondary-action-button',
      'button[aria-label*="Publish anyway" i]',
    ]);
    if (publishAnyway && /publish anyway|save anyway/i.test(publishAnyway.innerText || publishAnyway.textContent || "")) {
      clickElement(publishAnyway);
      await sleep(1200);
    }

    // Wait briefly for confirmation share dialog and extract final URL
    await waitFor(
      () => findFirstVisible(doc, ["ytcp-video-share-dialog", "#share-url", "ytcp-uploads-still-processing-dialog"]),
      12000,
      400,
      task.id
    );
    if (!linkInfo.videoUrl) {
      linkInfo = extractVideoLink(doc);
    }

    onProgress(
      `✅ Uploaded to YouTube (${task.visibility.toUpperCase()})! ${linkInfo.videoUrl || ""}`.trim()
    );

    return {
      commandId: task.id,
      success: true,
      videoUrl: linkInfo.videoUrl,
      videoId: linkInfo.videoId,
      channelId: channelInfo.channelId,
      channelHandle: channelInfo.channelHandle,
      channelName: channelInfo.channelName,
      visibility: task.visibility,
      uploadStatus: lastProgress || "SUBMITTED",
    };
  } catch (err: any) {
    return {
      commandId: task.id,
      success: false,
      error: err?.message || String(err),
    };
  } finally {
    clearCancelled(task.id);
  }
}
