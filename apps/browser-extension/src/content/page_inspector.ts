/**
 * Adaptive DOM & Accessibility Page Inspector for PanelFlow Browser Bridge.
 * Captures semantic UI structure (roles, aria-labels, visible controls, dialogs,
 * progress indicators, quota/error/auth banners, media counts) and produces a
 * deterministic structural fingerprint to detect UI redesigns before clicking.
 */

export interface InspectedControl {
  tag: string;
  role: string;
  text: string;
  ariaLabel: string;
  placeholder: string;
  dataTestId: string;
  href: string;
  disabled: boolean;
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface PageStateSnapshot {
  url: string;
  pathname: string;
  title: string;
  pageState: string;
  authState: "authenticated" | "unauthenticated" | "unknown";
  isLoading: boolean;
  alerts: string[];
  rateLimitDetected: boolean;
  captchaDetected: boolean;
  mediaCounts: {
    images: number;
    videos: number;
    dialogs: number;
  };
  agentTextSample: string[];
  controls: InspectedControl[];
  fingerprint: string;
  capturedAt: string;
}

function isElementVisible(el: HTMLElement): boolean {
  const style = window.getComputedStyle(el);
  if (style.display === "none" || style.visibility === "hidden" || parseFloat(style.opacity || "1") === 0) {
    return false;
  }
  const rect = el.getBoundingClientRect();
  return rect.width >= 4 && rect.height >= 4;
}

function hashFingerprint(parts: string[]): string {
  // Fast deterministic 32-bit FNV-1a hex fingerprint
  const input = parts.join("|");
  let hash = 0x811c9dc5;
  for (let i = 0; i < input.length; i++) {
    hash ^= input.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

function classifyPageState(doc: Document, url: string, controls: InspectedControl[]): string {
  const low = url.toLowerCase();
  if (low.includes("accounts.google.com") || low.includes("/signin")) return "auth_login";
  if (low.includes("studio.youtube.com")) {
    if (doc.querySelector("ytcp-uploads-dialog")) return "youtube_upload_dialog";
    return "youtube_studio";
  }
  if (low.includes("flow.google.com") || low.includes("labs.google/fx/tools/flow") || low.includes("video-fx")) {
    const p = (doc.location?.pathname || "").toLowerCase();
    if (p.includes("/collection/")) return "flow_collection_editor";
    if (p.includes("/project/")) return "flow_project_overview";
    const hasNewProj = controls.some((c) => /\+?\s*new\s*project/i.test(c.text + " " + c.ariaLabel));
    if (hasNewProj) return "flow_dashboard";
    return "flow_workspace";
  }
  return "generic_page";
}

function detectAuth(doc: Document): "authenticated" | "unauthenticated" | "unknown" {
  const hasSignIn = Array.from(doc.querySelectorAll("a, button")).some((el) => {
    const txt = (el.textContent || "").trim();
    const href = (el.getAttribute("href") || "").toLowerCase();
    return /^sign in$/i.test(txt) || href.includes("accounts.google.com/servicelogin");
  });
  if (hasSignIn) return "unauthenticated";
  const hasAvatar = Boolean(
    doc.querySelector(
      "img[src*='googleusercontent.com'], button[aria-label*='Google Account' i], a[aria-label*='Google Account' i], #avatar-btn, [aria-label*='Account Information' i], [aria-label*='Account details' i]"
    )
  );
  if (hasAvatar) return "authenticated";
  return "unknown";
}

export function inspectPageState(doc: Document, maxControls = 120): PageStateSnapshot {
  const url = doc.location?.href || window.location.href || "";
  const pathname = doc.location?.pathname || "";
  const title = doc.title || "";

  const selector = [
    "button",
    "a[href]",
    "input",
    "textarea",
    "select",
    "[role='button']",
    "[role='tab']",
    "[role='menuitem']",
    "[role='option']",
    "[role='textbox']",
    "[contenteditable='true']",
  ].join(",");

  const controls: InspectedControl[] = [];
  const seen = new Set<HTMLElement>();
  const nodes = Array.from(doc.querySelectorAll<HTMLElement>(selector));

  for (const el of nodes) {
    if (controls.length >= maxControls) break;
    if (seen.has(el)) continue;
    if (el.closest("#panelflow-flow-badge, #panelflow-bridge-hud")) continue;
    if (!isElementVisible(el)) continue;
    seen.add(el);

    const rect = el.getBoundingClientRect();
    const text = (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim().slice(0, 80);
    const ariaLabel = (el.getAttribute("aria-label") || "").trim().slice(0, 80);
    const placeholder = (el.getAttribute("placeholder") || "").trim().slice(0, 80);
    const dataTestId = (el.getAttribute("data-testid") || "").trim().slice(0, 60);
    const role = (el.getAttribute("role") || "").trim().toLowerCase();
    const href = (el.getAttribute("href") || "").trim().slice(0, 120);
    const disabled = Boolean(
      (el as HTMLButtonElement).disabled || el.getAttribute("aria-disabled") === "true"
    );

    if (!text && !ariaLabel && !placeholder && !dataTestId && el.tagName.toLowerCase() !== "textarea") {
      continue;
    }
    controls.push({
      tag: el.tagName.toLowerCase(),
      role,
      text,
      ariaLabel,
      placeholder,
      dataTestId,
      href,
      disabled,
      x: Math.round(rect.left),
      y: Math.round(rect.top),
      w: Math.round(rect.width),
      h: Math.round(rect.height),
    });
  }

  const alertNodes = Array.from(
    doc.querySelectorAll<HTMLElement>("[role='alert'], [role='status'], .error, .toast, [aria-live='assertive']")
  );
  const alerts: string[] = [];
  for (const a of alertNodes) {
    if (!isElementVisible(a)) continue;
    const t = (a.innerText || a.textContent || "").replace(/\s+/g, " ").trim().slice(0, 160);
    if (t && !alerts.includes(t)) alerts.push(t);
    if (alerts.length >= 10) break;
  }

  const bodyTextLow = (doc.body?.innerText || "").slice(0, 6000).toLowerCase();
  const rateLimitDetected =
    /rate limit|quota exceeded|too many requests|out of credits|daily limit reached|try again later/.test(
      alerts.join(" ").toLowerCase()
    ) || /out of credits|limit reached|too many requests/.test(bodyTextLow);
  const captchaIframes = Array.from(
    doc.querySelectorAll<HTMLElement>("iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='turnstile']")
  );
  // Ignore passive invisible reCAPTCHA Enterprise badges; only flag visible interactive challenges
  const captchaDetected = captchaIframes.some((frame) => {
    const style = window.getComputedStyle(frame);
    if (style.display === "none" || style.visibility === "hidden" || parseFloat(style.opacity || "1") === 0) {
      return false;
    }
    const r = frame.getBoundingClientRect();
    return r.width > 120 && r.height > 120;
  });

  const isLoading = Boolean(
    doc.querySelector("[role='progressbar'], [aria-busy='true'], .spinner, .loading")
  );
  const mediaCounts = {
    images: doc.querySelectorAll("img").length,
    videos: doc.querySelectorAll("video").length,
    dialogs: doc.querySelectorAll("[role='dialog'], dialog[open]").length,
  };

  const pageState = classifyPageState(doc, url, controls);
  const authState = detectAuth(doc);

  // Build structural fingerprint from pageState + normalized control tokens (resilient to minor text churn)
  const fpParts = [
    pageState,
    ...controls
      .slice(0, 40)
      .map((c) => `${c.tag}:${c.role}:${c.ariaLabel || c.dataTestId || c.placeholder || c.text.slice(0, 24)}`)
      .sort(),
  ];

  const agentTextSample: string[] = [];
  const textEls = Array.from(doc.querySelectorAll<HTMLElement>("p, [role='article'], [data-message-author-role]"));
  for (const el of textEls) {
    if (!isElementVisible(el)) continue;
    const t = (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim().slice(0, 260);
    if (t.length >= 12 && !agentTextSample.includes(t)) {
      agentTextSample.push(t);
    }
    if (agentTextSample.length >= 12) break;
  }

  return {
    url,
    pathname,
    title,
    pageState,
    authState,
    isLoading,
    alerts,
    rateLimitDetected,
    captchaDetected,
    mediaCounts,
    agentTextSample,
    controls,
    fingerprint: hashFingerprint(fpParts),
    capturedAt: new Date().toISOString(),
  };
}
