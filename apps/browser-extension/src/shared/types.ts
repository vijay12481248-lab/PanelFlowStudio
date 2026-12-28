/**
 * Shared Type Definitions for PanelFlow Universal Browser Bridge
 */

export type ProviderId =
  | "meta_ai"
  | "chatgpt"
  | "gemini"
  | "google_flow"
  | "claude"
  | "perplexity"
  | "deepseek"
  | "grok"
  | "qwen"
  | "custom"
  | "auto";

export type AuthState = "authenticated" | "unauthenticated" | "unknown";

export type BridgeConnectionState = "connected" | "disconnected" | "connecting";

export type TaskModality = "image" | "text" | "video" | "vision";

export interface CustomSelectors {
  input?: string;
  submit?: string;
  image?: string;
  video?: string;
  responseContainer?: string;
}

export interface ProviderCapabilities {
  textToImage: boolean;
  imageToImage: boolean;
  textGeneration: boolean;
  multimodalVision: boolean;
  videoGeneration: boolean;
  aspectRatios: string[];
  negativePromptSupport: boolean;
  maxPromptLength: number;
  supportsImageImport: boolean;
}

export interface ProviderStatus {
  providerId: ProviderId;
  name: string;
  tabId?: number;
  url?: string;
  isOpen: boolean;
  authState: AuthState;
  isGenerating: boolean;
  capabilities: ProviderCapabilities;
}

export interface PreparedPrompt {
  id?: string;
  providerId: ProviderId;
  rawPrompt: string;
  engineeredPrompt: string;
  modality?: TaskModality;
  aspectRatio?: string;
  stylePreset?: string;
  projectId: string;
  panelId?: string;
  sceneRunId?: string;
  assetId?: string;
  referenceImageBase64?: string;
  referenceImageMimeType?: string;
  customSelectors?: CustomSelectors;
  resetSession?: boolean;
  sessionThreadId?: string;
  flowProjectId?: string;
  flowMode?: string;
  cameraMotion?: string;
  outputsCount?: number;
  timestamp?: string;
}

export interface DialogueSegment {
  speaker?: string;
  text: string;
  emotion?: string;
}

export interface TextQueryResult {
  commandId?: string;
  providerId: ProviderId;
  prompt: string;
  text: string;
  markdown?: string;
  images?: ImageCandidate[];
  dialogueSegments?: DialogueSegment[];
  success: boolean;
  rateLimited?: boolean;
  httpStatus?: number;
  retryAfterSeconds?: number;
  tabUrl?: string;
  error?: string;
}

export interface NetApiEvent {
  endpoint: string;
  url?: string;
  method: string;
  status: number;
  completedAt: number;
  text?: string;
  mediaUrls?: string[];
  isGeneration?: boolean;
  rpcId?: string;
  sessionTerminated?: boolean;
  isRateLimit?: boolean;
  rateLimitReason?: string;
  retryAfterSeconds?: number;
}

export interface VisionCritiqueResult {
  commandId?: string;
  providerId: ProviderId;
  assetId?: string;
  critiqueText: string;
  markdown?: string;
  verdict: "PASS" | "DEFECTS" | "UNCERTAIN";
  defects: string[];
  success: boolean;
  error?: string;
}

export interface ImageCandidate {
  providerId: ProviderId;
  sourceUrl: string;
  width: number;
  height: number;
  altText?: string;
  prompt?: string;
  projectId?: string;
  panelId?: string;
  dataBase64?: string;
  mimeType?: string;
}

export interface VideoCandidate {
  providerId: ProviderId;
  sourceUrl: string;
  width?: number;
  height?: number;
  durationSeconds?: number;
  prompt?: string;
  projectId?: string;
  panelId?: string;
  dataBase64?: string;
  mimeType?: string;
}

export interface VideoQueryResult {
  commandId?: string;
  providerId: ProviderId;
  prompt: string;
  videoUrl?: string;
  dataBase64?: string;
  durationSeconds?: number;
  width?: number;
  height?: number;
  mimeType?: string;
  success: boolean;
  error?: string;
}

export type YouTubeVisibility = "private" | "unlisted" | "public" | "schedule";

export interface YouTubeChannelInfo {
  channelId?: string;
  channelHandle?: string;
  channelName?: string;
  targetProfileId?: string;
  url: string;
  isStudio: boolean;
  isAuthenticated: boolean;
}

export interface YouTubeUploadTask {
  id: string;
  videoPath: string;
  thumbnailPath?: string;
  channelId?: string;
  channelHandle?: string;
  channelName?: string;
  targetProfileId?: string;
  title: string;
  description: string;
  tags?: string[];
  madeForKids: boolean;
  alteredContent?: boolean;
  visibility: YouTubeVisibility;
  scheduleDate?: string;
  scheduleTime?: string;
  playlist?: string;
  confirmPublic?: boolean;
  autoPublish?: boolean;
  timeoutSeconds?: number;
  customSelectors?: Record<string, string>;
}

export interface YouTubeUploadResult {
  commandId?: string;
  success: boolean;
  videoUrl?: string;
  videoId?: string;
  channelId?: string;
  channelHandle?: string;
  channelName?: string;
  targetProfileId?: string;
  visibility?: YouTubeVisibility;
  uploadStatus?: string;
  needsNavigation?: string;
  needsAccountSwitch?: boolean;
  error?: string;
}

export interface NativeHostMessage<T = unknown> {
  type:
    | "PING"
    | "PONG"
    | "GET_STATUS"
    | "STATUS_UPDATE"
    | "STAGE_PROMPT"
    | "PROMPT_STAGED"
    | "EXECUTE_AUTOMATED"
    | "EXECUTE_TEXT_AUTOMATED"
    | "EXECUTE_VISION_INSPECT"
    | "EXECUTE_VIDEO_AUTOMATED"
    | "EXECUTE_YOUTUBE_UPLOAD"
    | "YOUTUBE_DETECT_CHANNEL"
    | "INSPECT_PAGE_STATE"
    | "RELOAD_EXTENSION"
    | "SET_PROFILE_ID"
    | "GET_PROFILE_ID"
    | "SET_FILE_INPUT_VIA_DEBUGGER"
    | "TRUSTED_CLICK_VIA_DEBUGGER"
    | "CANCEL_EXECUTION"
    | "EXECUTION_STEP"
    | "EXECUTION_RESULT"
    | "TEST_SELECTORS"
    | "TEST_SELECTORS_RESULT"
    | "GENERATION_STARTED"
    | "GENERATION_COMPLETED"
    | "IMPORT_IMAGE"
    | "IMAGE_IMPORTED"
    | "IMPORT_VIDEO"
    | "VIDEO_IMPORTED"
    | "OPEN_TAB"
    | "ERROR";
  requestId?: string;
  payload?: T;
  error?: string;
}

export interface BridgeState {
  engineConnected: boolean;
  nativeHostConnected: boolean;
  profileId?: string;
  activeProvider?: ProviderId;
  providers: Record<ProviderId, ProviderStatus>;
  stagedPrompt?: PreparedPrompt;
  lastImportedAssetId?: string;
}
