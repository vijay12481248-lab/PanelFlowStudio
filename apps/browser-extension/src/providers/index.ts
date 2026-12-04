/**
 * Provider Registry
 */

import { BaseProviderAdapter } from "./base_adapter";
import { MetaAIAdapter } from "./meta_adapter";
import { ChatGPTAdapter } from "./chatgpt_adapter";
import { GeminiAdapter } from "./gemini_adapter";
import { ClaudeAdapter } from "./claude_adapter";
import { GoogleFlowAdapter } from "./google_flow_adapter";
import {
  DeepSeekAdapter,
  GrokAdapter,
  PerplexityAdapter,
  QwenAdapter,
} from "./portal_adapters";
import type { ProviderId } from "../shared/types";

export class ProviderRegistry {
  private static instance: ProviderRegistry;
  private adapters: Map<ProviderId, BaseProviderAdapter> = new Map();

  private constructor() {
    this.register(new MetaAIAdapter());
    this.register(new ChatGPTAdapter());
    this.register(new GeminiAdapter());
    this.register(new ClaudeAdapter());
    this.register(new PerplexityAdapter());
    this.register(new DeepSeekAdapter());
    this.register(new GrokAdapter());
    this.register(new QwenAdapter());
    this.register(new GoogleFlowAdapter());
  }

  static getInstance(): ProviderRegistry {
    if (!ProviderRegistry.instance) {
      ProviderRegistry.instance = new ProviderRegistry();
    }
    return ProviderRegistry.instance;
  }

  register(adapter: BaseProviderAdapter): void {
    this.adapters.set(adapter.id, adapter);
  }

  get(id: ProviderId): BaseProviderAdapter | undefined {
    return this.adapters.get(id);
  }

  getAll(): BaseProviderAdapter[] {
    return Array.from(this.adapters.values());
  }

  findByUrl(url: string): BaseProviderAdapter | undefined {
    for (const adapter of this.adapters.values()) {
      if (adapter.matchesTab(url)) {
        return adapter;
      }
    }
    return undefined;
  }
}

export const providerRegistry = ProviderRegistry.getInstance();
