/**
 * Anthropic Claude Provider Adapter
 * Targets: https://claude.ai/
 */

import { BaseProviderAdapter } from "./base_adapter";
import type {
  AuthState,
  ImageCandidate,
  ProviderCapabilities,
  ProviderId,
} from "../shared/types";

export class ClaudeAdapter extends BaseProviderAdapter {
  readonly id: ProviderId = "claude";
  readonly name = "Anthropic Claude";
  readonly defaultUrl = "https://claude.ai/";
  readonly targetDomains = ["claude.ai"];
  readonly capabilities: ProviderCapabilities = {
    textToImage: false,
    imageToImage: false,
    textGeneration: true,
    multimodalVision: true,
    videoGeneration: false,
    aspectRatios: [],
    negativePromptSupport: true,
    maxPromptLength: 8000,
    supportsImageImport: false,
  };

  readonly inputSelectors = [
    "div.ProseMirror[contenteditable='true']",
    "div[contenteditable='true'][aria-label*='Claude' i]",
    "fieldset div[contenteditable='true']",
    "div[contenteditable='true']",
    "textarea",
  ];

  readonly submitSelectors = [
    "button[aria-label*='Send message' i]",
    "button[aria-label*='Send Message' i]",
    "button[aria-label*='Send' i]",
    "fieldset button[type='button']:not([aria-label*='Attach' i]):not([aria-label*='Upload' i])",
  ];

  readonly progressSelectors = [
    "button[aria-label*='Stop response' i]",
    "button[aria-label*='Stop' i]",
    "div[data-is-streaming='true']",
  ];

  readonly imageSelectors: string[] = [];

  readonly textResponseSelectors = [
    "div[data-is-streaming] .font-claude-response",
    ".font-claude-response",
    "div[data-testid='assistant-message']",
    ".font-claude-message",
    "div.grid-cols-1 .prose",
  ];

  checkAuthStatus(doc: Document): AuthState {
    const loginBtn = doc.querySelector("a[href*='/login'], button[data-testid='login-button']");
    if (loginBtn && this.isVisibleElement(loginBtn as HTMLElement)) return "unauthenticated";

    if (this.findInputElement(doc)) return "authenticated";
    return "unknown";
  }

  findGeneratedImages(_doc: Document, _customSelector?: string): ImageCandidate[] {
    return [];
  }

  mountOverlayUI(_doc: Document, _onImport: (candidate: ImageCandidate) => void): void {
    // Claude is text/vision focused; no image import badge needed
  }
}
