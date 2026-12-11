import type {
  Project,
  Page,
  Panel,
  Job,
  SourceInspection,
  AcquisitionManifest,
  RightsStatus,
  SourceType,
  OCRRecord,
  OCREngineInfo,
  OCRRegion,
  TextRegion,
  CanonicalExportContract,
  NarrativeDocument,
  CharacterEntity,
  SceneEntity,
  StoryBeatEntity,
  VideoScript,
  ScriptSegment,
  ScriptValidationReport,
  LLMProviderInfo,
  AdaptationProfile,
  AudioTimelineResponse,
  MasterAudioTimeline,
  MotionTimelineResponse,
  VisualTimeline,
  RenderJob,
  RenderValidationReport,
  SystemProvidersResponse,
  HardwareDiagnostics,
  SanitizedDiagnostics,
  OllamaConfig,
  OllamaModelsResponse,
  SystemResourcesResponse,
  StoryboardDocument,
  StoryboardSegment,
  StoryboardSegmentUpdate,
  MusicTakeRecord,
  MusicCuePlan,
  MusicDirectionPlan,
  MusicGenerationRequest,
  SFXCapabilityReport,
  CloudLLMConfig,
  CloudLLMTestRequest,
  CloudLLMTestResponse,
  CloudLLMChatRequest,
  CloudLLMChatResponse,
  AvailableLLMProvidersResponse,
  GlobalLLMSettings,
  SaveGlobalLLMSettingsRequest,
  YouTubePackagingData,
  YouTubePackagingGenerateRequest,
  AutoPilotStatusResponse,
  AutoPilotStartRequest,
  AutoPilotStageItem,
  SeriesInspectResponse,
  SeriesChapterInfo,
  BatchGenerateParams,
  BatchJobStatusInfo,
  AnimeInspectResponse,
  AnimeReviewConfigParams,
  AnimeJobStatusInfo,
  MotionPresetInfo,
  MotionPreviewRequest,
  MotionPreviewResponse,
  MotionRenderRequest,
  MotionRenderResponse,
  NarrationReviewItem,
  NarrationRunSummary,
  NarrationRunDetail,
  NarrationLine,
  NarrationLineActionRequest,
  NarrationApproveResponse,
  NarrationCast,
  NarrationCastAssignment,
  NarrationVoiceProfile,
  NarrationProjectCast,
  NarrationQa,
  NarrationQaCheck,
  NarrationReadiness,
  NarrationOpenIssue,
  NarrationStopPoint,
} from "@panelflow/shared-types";

export type {
  SeriesInspectResponse,
  SeriesChapterInfo,
  BatchGenerateParams,
  BatchJobStatusInfo,
  AnimeInspectResponse,
  AnimeReviewConfigParams,
  AnimeJobStatusInfo,
};


export interface ComfyWorkflowInfo {
  id: string;
  purpose: string;
  filename: string;
  sha256: string;
  verified_sha256?: string;
  available: boolean;
  error?: string;
  node_count?: number;
  model_files: string[];
}

export interface ComfyImageRequest {
  workflow_id?: string;
  prompt: string;
  negative_prompt?: string;
  width?: number;
  height?: number;
  seed?: number;
  timeout_s?: number;
}

export interface ComfyInpaintRequest {
  asset_id?: string;
  image_data?: string;
  mask_data: string;
  prompt: string;
  negative_prompt?: string;
  seed?: number;
  timeout_s?: number;
}

/** Edit a picture from a written instruction (MiniMax-H3-Image). */
export interface ComfyEditRequest {
  asset_id: string; // the picture to edit (pose transfer: the artwork whose characters and style are kept)
  prompt?: string; // what the picture should become (pose transfer: optional note on who plays whom)
  reference_asset_ids?: string[]; // other assets the instruction may refer to
  pose_asset_id?: string; // pose and camera transfer: a project picture to take poses, camera angle and framing from
  pose_image_data?: string; // pose and camera transfer: the pose picture uploaded as a data URL (stored as a project asset)
  seed?: number;
  timeout_s?: number;
}

export interface GeneratedAsset {
  id: string;
  asset_type: string;
  filename: string;
  relative_path: string;
  content_type: string;
  width: number;
  height: number;
  byte_size: number;
  sha256: string;
  status: string;
  provenance: Record<string, any>;
  created_at: string | null;
}

export interface BrowserBridgePreset {
  id: string;
  name: string;
  default_url: string;
}

export interface BrowserBridgeStatus {
  playwright_installed?: boolean;
  chrome_detected?: boolean;
  edge_detected?: boolean;
  preferred_channel?: string;
  profile_dir?: string;
  presets?: BrowserBridgePreset[];
  native_host_registered?: boolean;
  extension_supported?: boolean;
  active_provider?: string;
  providers?: Record<string, any>;
  staged_prompt?: any;
}

export interface BrowserBridgeStageRequest {
  provider_id?: string;
  prompt: string;
  project_id: string;
  panel_id?: string;
  aspect_ratio?: string;
  style_preset?: string;
}

export interface BrowserBridgeImportRequest {
  provider_id?: string;
  source_url?: string;
  prompt: string;
  project_id: string;
  panel_id?: string;
  data_base64?: string;
  mime_type?: string;
  file_path?: string;
}

export interface BrowserBridgeExtractedImage {
  asset_id: string;
  filename: string;
  file_path: string;
  url: string;
  width: number;
  height: number;
  byte_size: number;
  mime_type: string;
  sha256: string;
}

export interface BrowserBridgeResult {
  success: boolean;
  platform: string;
  url: string;
  prompt: string;
  text_response: string;
  images: BrowserBridgeExtractedImage[];
  execution_time_sec: number;
  error?: string;
  metadata?: Record<string, any>;
}

export interface BrowserBridgeExecuteRequest {
  url: string;
  prompt: string;
  extract_type?: "images" | "text" | "all";
  project_id?: string;
  headless?: boolean;
  timeout_sec?: number;
}

export interface CreateProjectParams {
  title: string;
  source_type: SourceType;
  source_url?: string;
  rights_status: RightsStatus;
  license_info?: string;
  source_metadata?: Record<string, any>;
  settings?: Record<string, any>;
}

export class ApiRequestError extends Error {
  constructor(message: string, readonly status: number, readonly code?: string) { super(message); this.name = "ApiRequestError"; }
}

export interface AnimeChannelPreset {
  id: string;
  name: string;
  voice: string;
  voice_rate: number;
  tone: string;
  language: string;
  target_video_sec: number;
  music_path: string | null;
  watermark_path: string | null;
  extra_tags: string[];
  description_footer: string;
  burn_captions: boolean;
}

export interface AnimeQueueItem {
  source: string;
  title: string;
  rights: { status: string; permission_notes?: string | null };
  channel_id: string;
}

export interface OriginalEpisode {
  number: number;
  title: string;
  summary: string;
  publish_at: string | null;
  status: string;
  video: string | null;
  pdf: string | null;
  warnings: string[];
  upload_status: string;
  upload_error: string;
  youtube_url: string | null;
  youtube_privacy: string | null;
}

export interface YouTubeChannelProfile {
  id: string;
  name: string;
  is_active: boolean;
  connected: boolean;
  configured: boolean;
  created_at?: string;
}

export interface YouTubeAgentSettings {
  enabled: boolean;
  default_privacy: "private" | "unlisted" | "public";
  publish_time?: string;
  lead_time_min?: number;
}

export interface ToolLocation {
  key: string;
  label: string;
  kind: "dir" | "file" | "url";
  note: string;
  value: string;
  source: "saved" | "env" | "default";
  default: string;
  found: boolean;
  restart: boolean;
}

export interface YouTubeStatus {
  configured: boolean;
  connected: boolean;
  pending: boolean;
  error: string | null;
  active_channel_id?: string;
  channels?: YouTubeChannelProfile[];
  agent_settings?: YouTubeAgentSettings;
  masked_client_id?: string;
}

export interface OriginalStorySummary {
  slug: string;
  title: string;
  genre: string;
  panels: number;
  has_video: boolean;
  video: string | null;
  updated_at: number;
}

export interface ChronoFlowJobSummary {
  id: string;
  status: string;
  prompt?: string;
  chunks?: string[];
  master_video?: string | null;
  created_at?: number;
}

// ---- Scene Director: pictures waiting for the owner's review, the two-judge analysis and the owner's feedback (docs/SCENE_DIRECTOR.md) ----
export type SceneItemStatus = "agreed" | "resolved" | "disputed" | "single" | "unjudged";

export interface SceneJudgeItem {
  key: string; // "camera" | "people" | "action:<i>"
  status: SceneItemStatus;
  value: string | null;
  confidence: number;
  answers: Record<string, { round1: string | null; round2: string | null; evidence: string }>;
  suspect_flips: string[];
}

export interface SceneCrossCheck {
  judges: string[];
  items: SceneJudgeItem[];
  single_judge: boolean;
  seconds: number;
}

export interface SceneAnalysis {
  id: string;
  crosscheck: SceneCrossCheck | Record<string, never>;
  judges: string[];
  single_judge: boolean;
  seconds: number;
  error: string | null;
  created_at: string | null;
}

export interface SceneFeedback {
  liked: number;
  agrees_with_ai: boolean;
  good_tags: string[];
  wrong_tags: string[];
  item_verdicts?: Record<string, string>;
  note: string;
  created_at: string | null;
}

export type ScenePlanData = Record<string, any>;

export interface SceneRun {
  id: string;
  project_id: string;
  job_id: string | null;
  brief: string;
  scene_type: string;
  plan: ScenePlanData;
  image_path: string;
  status: string;
  system_review: { unmet?: string[]; unverified?: boolean; review?: unknown };
  attempts: number;
  seconds: number;
  review_state: "pending" | "reviewed" | "dismissed";
  created_at: string | null;
  analysis?: SceneAnalysis | null;
  feedback?: SceneFeedback | null;
}

export interface SceneRunList {
  items: SceneRun[];
  total_unreviewed: number;
}

export interface SceneProposal {
  plan: ScenePlanData;
  summary: string;
  questions: { field: string; text: string; default: string }[];
}

export interface SceneFeedbackInput {
  liked: number;
  agrees_with_ai: boolean;
  good_tags: string[];
  wrong_tags: string[];
  item_verdicts?: Record<string, string>; // the owner's own answer for items the judges disputed
  note: string;
}

export interface ScriptDirectorPackage {
  package_id: string;
  created_at: number;
  raw_user_input: {
    raw_copy: string;
    target_format: string;
    genre?: string;
    visual_style?: string;
    target_duration_s: number;
  };
  directorial_brief: {
    brief_id: string;
    title: string;
    high_concept: string;
    dramatic_question: string;
    theme: string;
    target_format: string;
    genre: string;
    tone_and_mood: string;
    visual_style: string;
    color_palette: string;
    aspect_ratio: string;
    target_duration_s: number;
    directorial_vision_statement: string;
  };
  treatment: {
    title: string;
    logline: string;
    dramatic_premise: string;
    theme_statement: string;
    characters: Array<{
      id: string;
      name: string;
      archetype: string;
      dramatic_want: string;
      internal_need: string;
      fatal_flaw: string;
      visual_signature: string;
      voice_profile: string;
      body_language_profile: string;
    }>;
  };
  directorial_notes: {
    overall_verdict: string;
    strengths: string[];
    pacing_critique: string;
    visual_storytelling_critique: string;
    model_performance_critique: string;
    actionable_revision_requests: string[];
  };
  screenplay: {
    title: string;
    author: string;
    logline: string;
    theme: string;
    draft_version: string;
    formatted_courier_text: string;
    fountain_text: string;
    revision_log: string[];
    scenes: Array<{
      scene_number: number;
      slugline: string;
      setting_description: string;
      elements: Array<{
        type: string;
        content: string;
        character_name?: string;
        subtext?: string;
        model_reaction?: {
          facial_micro_expression: string;
          breath_and_chest: string;
          body_posture_dynamics: string;
          emotional_subtext: string;
        };
      }>;
    }>;
  };
  shot_blueprint: Array<{
    shot_id: string;
    scene_number: number;
    shot_number: number;
    framing: string;
    camera_angle: string;
    camera_movement: string;
    lens_choice: string;
    lighting_and_atmosphere: string;
    subject_blocking: string;
    dialogue_or_voiceover: string;
    sound_effects: string[];
    music_accent: string;
    image_prompt: string;
    video_motion_prompt: string;
    duration_seconds: number;
    actor_model_reaction: {
      facial_micro_expression: string;
      breath_and_chest: string;
      body_posture_dynamics: string;
      emotional_subtext: string;
    };
  }>;
  collaboration_transcript: {
    session_id: string;
    turns: Array<{
      turn_number: number;
      sender: string;
      recipient: string;
      stage: string;
      summary: string;
      content_payload: Record<string, any>;
    }>;
  };
  executive_presentation_markdown: string;
  reel_spec?: Record<string, any>;
  original_story?: Record<string, any>;
  compiled_bundle?: {
    bundle_id: string;
    audit_report: Record<string, any>;
    shots: Array<{
      shot_id: string;
      duration_seconds: number;
      image: {
        workflow_id: string;
        positive_prompt: string;
        resolution: [number, number];
      };
      video: {
        engine_id: string;
        motion_prompt: string;
      };
      audio: {
        engine_id: string;
        voice_id?: string;
        spoken_line: string;
        word_count: number;
        wps_pace: number;
        is_pace_compliant: boolean;
        duration_budget_s?: number;
        estimated_audio_duration_s?: number;
        phonetic_markup?: string;
      };
      music: {
        engine_id: string;
        prompt: string;
        bpm: number;
        musical_key: string;
      };
      sfx: Array<{
        cue_name: string;
        prompt: string;
      }>;
    }>;
  };
}

export type ProducerGate =
  | "initial"
  | "constraints"
  | "brief"
  | "treatment"
  | "directorial_notes"
  | "screenplay"
  | "blueprint"
  | "greenlit";

export interface InteractiveSessionState {
  session_id: string;
  created_at: number;
  updated_at: number;
  current_gate: ProducerGate;
  next_expected_action: string;
  raw_input: {
    raw_copy: string;
    target_format: string;
    genre?: string;
    visual_style?: string;
    target_duration_s: number;
  };
  constraints?: Record<string, any>;
  brief?: {
    brief_id: string;
    title: string;
    high_concept: string;
    dramatic_question: string;
    theme: string;
    target_format: string;
    genre: string;
    tone_and_mood: string;
    visual_style: string;
    color_palette: string;
    aspect_ratio: string;
    target_duration_s: number;
    directorial_vision_statement: string;
  };
  treatment?: Record<string, any>;
  directorial_notes?: Record<string, any>;
  screenplay?: Record<string, any>;
  blueprint?: Array<Record<string, any>>;
  compiled_bundle?: Record<string, any>;
  turns: Array<{
    turn_number: number;
    sender: string;
    recipient: string;
    stage: string;
    summary: string;
    content_payload: Record<string, any>;
  }>;
  producer_history: Array<Record<string, any>>;
  is_complete: boolean;
  production_package?: ScriptDirectorPackage;
}

export interface TurnaroundView {
  view_name: string;
  relative_angle_deg: number;
  image_path: string;
  image_url: string;
  width: number;
  height: number;
}

export interface CharacterTurnaroundPackage {
  character_id: string;
  character_name: string;
  archetype: string;
  full_sheet_path: string;
  full_sheet_url: string;
  views: Record<string, TurnaroundView>;
  positive_prompt: string;
  negative_prompt: string;
  seed: number;
  workflow_id: string;
  consistency_tags: string[];
  color_palette_swatches: string[];
  created_at: number;
}

export interface MultiCharacterTurnaroundManifest {
  manifest_id: string;
  package_id?: string;
  created_at: number;
  workflow_id: string;
  characters: CharacterTurnaroundPackage[];
  total_characters: number;
}

export interface OriginalSeries {
  id: string;
  name: string;
  genre: string;
  channel_id: string;
  bible: { premise: { title: string; logline: string }; characters: { name: string; role: string }[] };
  episodes: OriginalEpisode[];
}

export interface OriginalPanelInpaintRequest {
  mask_png_base64?: string;
  mask?: string;
  prompt?: string;
  negative_prompt?: string;
  seed?: number;
  episode?: string;
}

export interface OriginalPanelInpaintResponse {
  panel_id: string;
  candidate_file: string;
  candidate_n: number;
  seed: number;
  sha256: string;
  image?: string;
  candidate?: Record<string, any>;
  selected?: number;
  prompt?: string;
  iterations?: Array<Record<string, any>>;
}

export interface CandidateIteration {
  n: number;
  file: string;
  sha256?: string;
  kind?: "generate" | "repair" | "inpaint" | "imported" | "scale_2x" | string;
  seed?: number;
  score?: number | null;
  match_score?: number | null;
  prompt?: string;
  negative?: string;
  mask?: string;
  bbox?: number[];
  parent?: number | null;
  created_at?: string;
}

export interface StoryboardBeatCard {
  panel_id: string;
  order: number;
  shot: string;
  angle: string;
  action: string;
  caption: string;
  status: "accept" | "accept_low" | "needs_review" | "repaired" | "unverified" | string;
  score: number | null;
  audio_duration: number;
  image_url: string;
  candidate_count: number;
  selected_candidate: number;
  iterations: CandidateIteration[];
  defects?: string[];
  reasons?: string[];
}

export interface StoryboardWorkbenchData {
  slug: string;
  episode?: string;
  title: string;
  genre: string;
  total_panels: number;
  beats: StoryboardBeatCard[];
}

export interface OriginalPanelApproveRequest {
  episode?: string;
  reason?: string;
}

export interface OriginalPanelApproveResponse {
  panel_id: string;
  status: string;
  message: string;
}

export interface OriginalPanelRerollRequest {
  episode?: string;
  seed?: number;
  prompt?: string;
}

export interface OriginalPanelRerollResponse {
  panel_id: string;
  status: string;
  seed: number;
  candidate_file: string;
  candidate_n: number;
  iterations: CandidateIteration[];
}

export interface OriginalPanelScaleRequest {
  episode?: string;
  sigma?: number;
  steps?: number;
}

export interface OriginalPanelScaleResponse {
  panel_id: string;
  status: string;
  width: number;
  height: number;
  scale_info: Record<string, any>;
}

export interface OriginalStoryScaleRequest {
  episode?: string;
  sigma?: number;
  steps?: number;
}

export interface OriginalStoryScaleResponse {
  slug: string;
  episode?: string;
  scaled_panels: number;
  results: OriginalPanelScaleResponse[];
}

export class PanelFlowApiClient {
  private baseUrl: string;
  private engineToken?: string;
  private projectHistory = new Map<string, import("@panelflow/shared-types").ProjectHistoryState>();
  private projectWriters = new Map<string, Promise<unknown>>();
  private pendingProjectWrites = new Map<string, { path: string; body: string; signature: string }>();

  constructor(baseUrl: string = "http://127.0.0.1:8765", engineToken?: string) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.engineToken = engineToken;
  }

  setEngineToken(engineToken: string): void {
    this.engineToken = engineToken;
  }

  resourceUrl(endpoint: string): string {
    if (!this.engineToken) return `${this.baseUrl}${endpoint}`;
    if (endpoint.includes("?")) {
      return `${this.baseUrl}${endpoint}&pf-token=${encodeURIComponent(this.engineToken)}`;
    }
    return `${this.baseUrl}${endpoint};pf-token=${encodeURIComponent(this.engineToken)}`;
  }

  private async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
    const url = `${this.baseUrl}${endpoint}`;
    const headers: Record<string, string> = {
      Accept: "application/json",
      ...(options.headers as Record<string, string> || {}),
    };

    if (this.engineToken && endpoint !== "/api/system/health") {
      headers["X-PanelFlow-Token"] = this.engineToken;
    }

    if (options.body && typeof options.body === "string" && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }

    const response = await fetch(url, {
      ...options,
      headers,
    });

    if (!response.ok) {
      if (response.status === 401 && typeof window !== "undefined") {
        try { localStorage.removeItem("panelflow_engine_token"); } catch {}
        window.dispatchEvent(new CustomEvent("panelflow:token-invalid"));
      }
      let errorMsg = `HTTP Error ${response.status}: ${response.statusText}`;
      let errorCode: string | undefined;
      try {
        const errJson = await response.json();
        if (errJson.detail) {
          errorMsg = typeof errJson.detail === "string" ? errJson.detail : typeof errJson.detail.message === "string" ? errJson.detail.message : JSON.stringify(errJson.detail);
          errorCode = typeof errJson.detail.code === "string" ? errJson.detail.code : undefined;
        }
      } catch {
        // use fallback
      }
      throw new ApiRequestError(errorMsg, response.status, errorCode);
    }

    if (response.status === 204) {
      return null as T;
    }

    const data = await response.json();
    if (options.method?.toUpperCase() === "POST" && data?.job_id && !endpoint.endsWith("/cancel") && typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("panelflow:job-submitted", { detail: { jobId: data.job_id } }));
    }
    return data;
  }

  // Projects
  async listProjects(): Promise<Project[]> {
    return this.request<Project[]>("/api/projects");
  }

  async createProject(params: CreateProjectParams): Promise<Project> {
    return this.request<Project>("/api/projects", {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async getProject(projectId: string): Promise<Project> {
    return this.request<Project>(`/api/projects/${projectId}`);
  }

  async uploadBackgroundImage(projectId: string, file: Blob): Promise<{ image_url: string; width: number; height: number }> {
    const result = await this.request<{ image_url: string; width: number; height: number }>(`/api/projects/${encodeURIComponent(projectId)}/backgrounds`, {
      method: "POST", body: file, headers: { "Content-Type": file.type || "application/octet-stream" },
    });
    return { ...result, image_url: this.resourceUrl(result.image_url) };
  }

  /** Restore only recognized project source references with this session's capability. */
  hydrateStoryEditorState<T>(projectId: string, state: T): T {
    return this.storyEditorStateImages(state, projectId, true);
  }

  /** Durable editor snapshots must not retain per-launch engine capabilities. */
  sanitizeStoryEditorState<T>(projectId: string, state: T): T {
    return this.storyEditorStateImages(state, projectId, false);
  }

  private storyEditorStateImages(state: any, projectId: string, authenticated: boolean): any {
    if (!state || typeof state !== "object") return state;
    const imageReference = (imageUrl: unknown, pageId: unknown, panelId?: unknown) => {
      if (typeof imageUrl !== "string") return imageUrl;
      const projectPath = `/api/projects/${encodeURIComponent(projectId)}`;
      const allowed = new Set<string>();
      if (typeof pageId === "string") {
        const pagePath = `${projectPath}/pages/${encodeURIComponent(pageId)}`;
        allowed.add(`${pagePath}/file`); allowed.add(`${pagePath}/normalized-file`);
      }
      if (typeof panelId === "string") allowed.add(`${projectPath}/panels/${encodeURIComponent(panelId)}/file`);
      else if (Array.isArray(panelId)) {
        for (const pid of panelId) {
          if (typeof pid === "string") allowed.add(`${projectPath}/panels/${encodeURIComponent(pid)}/file`);
        }
      }
      try {
        const base = new URL(this.baseUrl);
        const url = new URL(imageUrl, base);
        const loopback = new Set(["127.0.0.1", "localhost", "[::1]"]);
        const sameEngine = url.origin === base.origin || (
          loopback.has(base.hostname) && loopback.has(url.hostname) &&
          url.protocol === base.protocol && url.port === base.port
        );
        const endpoint = url.pathname.replace(/;pf-token=[^/]*$/, "");
        if (endpoint.startsWith(`${projectPath}/backgrounds/`) &&
            /^[a-f\d]{32}\.png\/file$/.test(endpoint.slice(`${projectPath}/backgrounds/`.length))) allowed.add(endpoint);
        if (!sameEngine || url.username || url.password ||
            !allowed.has(endpoint)) return imageUrl;
        const credentialKeys = new Set(["token", "pf-token", "engine_token", "engine-token", "x-panelflow-token"]);
        for (const key of Array.from(url.searchParams.keys())) {
          if (credentialKeys.has(key.toLowerCase())) url.searchParams.delete(key);
        }
        const query = url.searchParams.toString();
        const resource = authenticated ? this.resourceUrl(endpoint) : endpoint;
        return `${resource}${query ? `?${query}` : ""}`;
      } catch { return imageUrl; }
    };
    const backgroundReference = (background: any) => background && typeof background === "object"
      ? { ...background, ...(typeof background.custom_image_url === "string" ? { custom_image_url: imageReference(background.custom_image_url, null) } : {}) } : background;
    return {
      ...state,
      ...(state.background_default ? { background_default: backgroundReference(state.background_default) } : {}),
      ...(Array.isArray(state.scenes) ? { scenes: state.scenes.map((scene: any) => {
        if (!scene || !Array.isArray(scene.layers)) return scene;
        return { ...scene, ...(scene.background ? { background: backgroundReference(scene.background) } : {}), layers: scene.layers.map((layer: any) => {
          if (!layer || typeof layer.image_url !== "string") return layer;
          return { ...layer, image_url: imageReference(layer.image_url, layer.source_page_id, layer.source_panel_id) };
        }) };
      }) } : {}),
      ...(Array.isArray(state.narration_chapter?.segments) ? { narration_chapter: {
        ...state.narration_chapter,
        segments: state.narration_chapter.segments.map((segment: any) => {
          const context = segment?.source_context;
          if (!context || typeof context.panel_preview_url !== "string") return segment;
          return { ...segment, source_context: { ...context,
            panel_preview_url: imageReference(context.panel_preview_url, context.page_id, context.panel_id || context.panel_ids),
          } };
        }),
      } } : {}),
    };
  }

  async getStoryEditorState(projectId: string): Promise<{ state: any | null; history?: import("@panelflow/shared-types").ProjectHistoryState }> {
    const response = await this.request<{ state: any | null; history?: import("@panelflow/shared-types").ProjectHistoryState }>(`/api/projects/${projectId}/story-editor`);
    this.observeProjectHistory(projectId, response.history);
    return { ...response, state: this.hydrateStoryEditorState(projectId, response.state) };
  }

  async saveStoryEditorState(projectId: string, state: any, alignPanels = false): Promise<{ state: any; updated_at: string; history?: import("@panelflow/shared-types").ProjectHistoryState }> {
    const input = { state: this.sanitizeStoryEditorState(projectId, state), align_panels: alignPanels };
    const response = await this.projectWrite(projectId, `/api/projects/${projectId}/story-editor`, input, "PUT");
    return { ...response, state: this.hydrateStoryEditorState(projectId, response.state) };
  }

  getCachedProjectHistory(projectId: string): import("@panelflow/shared-types").ProjectHistoryState | null {
    const cached = this.projectHistory.get(projectId);
    return cached ? structuredClone(cached) : null;
  }

  private observeProjectHistory(projectId: string, history?: import("@panelflow/shared-types").ProjectHistoryState): void {
    if (history && Number.isSafeInteger(history.revision) && history.revision >= (this.projectHistory.get(projectId)?.revision ?? 0))
      this.projectHistory.set(projectId, structuredClone(history));
  }

  async getProjectHistory(projectId: string): Promise<import("@panelflow/shared-types").ProjectHistoryReply> {
    const reply = await this.request<import("@panelflow/shared-types").ProjectHistoryReply>(`/api/projects/${projectId}/history`);
    this.observeProjectHistory(projectId, reply.history);
    return { ...reply, state: this.hydrateStoryEditorState(projectId, reply.state) };
  }

  async moveProjectHistory(projectId: string, direction: "undo" | "redo"): Promise<import("@panelflow/shared-types").ProjectHistoryReply> {
    if (!this.projectHistory.has(projectId)) await this.getProjectHistory(projectId);
    const reply = await this.projectWrite(projectId, `/api/projects/${projectId}/history/${direction}`, {});
    return { ...reply, state: this.hydrateStoryEditorState(projectId, reply.state) };
  }

  async undo(projectId: string): Promise<import("@panelflow/shared-types").ProjectHistoryReply> {
    return this.moveProjectHistory(projectId, "undo");
  }

  async redo(projectId: string): Promise<import("@panelflow/shared-types").ProjectHistoryReply> {
    return this.moveProjectHistory(projectId, "redo");
  }

  async resetProjectHistory(projectId: string, fingerprint: string): Promise<import("@panelflow/shared-types").ProjectHistoryReply> {
    const reply = await this.projectWrite(projectId, `/api/projects/${projectId}/history/reset`, { fingerprint });
    return { ...reply, state: this.hydrateStoryEditorState(projectId, reply.state) };
  }

  async executeProjectHistoryCommand(projectId: string, command: { type: string; version: number; label: string; input: object }): Promise<import("@panelflow/shared-types").ProjectHistoryReply> {
    if (!this.projectHistory.has(projectId)) await this.getProjectHistory(projectId);
    const reply = await this.projectWrite(projectId, `/api/projects/${projectId}/history/commands`, command);
    return { ...reply, state: this.hydrateStoryEditorState(projectId, reply.state) };
  }

  /** One writer per project. Ambiguous failures keep the same receipt ID for retry. */
  private projectWrite(projectId: string, path: string, input: object, method = "POST"): Promise<any> {
    const signature = JSON.stringify({ path, method, input });
    const run = async () => {
      const send = async (pending: { path: string; body: string }) => {
        try {
          const response = await this.request<any>(pending.path, { method: pending.path.endsWith("/story-editor") ? "PUT" : "POST", body: pending.body });
          this.observeProjectHistory(projectId, response.history);
          this.pendingProjectWrites.delete(projectId);
          return response;
        } catch (error) {
          if (error instanceof ApiRequestError && error.status < 500) {
            this.pendingProjectWrites.delete(projectId);
            if (error.code === "CONFLICT") {
              const previous = this.projectHistory.get(projectId);
              if (previous) this.projectHistory.set(projectId, { ...previous, conflicted: true, canUndo: false, canRedo: false, error: { code: error.code, message: error.message } });
            }
          }
          throw error;
        }
      };
      const pending = this.pendingProjectWrites.get(projectId);
      if (pending?.signature === signature) return send(pending);
      // Resolve a possibly committed earlier operation before issuing a different edit.
      if (pending) await send(pending);
      const body = JSON.stringify({ ...input, expected_revision: this.projectHistory.get(projectId)?.revision ?? 0, operation_id: globalThis.crypto.randomUUID() });
      const next = { path, body, signature };
      this.pendingProjectWrites.set(projectId, next);
      return send(next);
    };
    const result = (this.projectWriters.get(projectId) ?? Promise.resolve()).then(run);
    this.projectWriters.set(projectId, result.catch(() => undefined));
    return result;
  }

  async deleteProject(projectId: string): Promise<void> {
    return this.request<void>(`/api/projects/${projectId}`, {
      method: "DELETE",
    });
  }

  async startAcquisition(projectId: string): Promise<{ job_id: string; message: string }> {
    return this.request<{ job_id: string; message: string }>(`/api/projects/${projectId}/acquire`, {
      method: "POST",
    });
  }

  async retryFailedPages(projectId: string): Promise<{ job_id: string; message: string }> {
    return this.request<{ job_id: string; message: string }>(`/api/projects/${projectId}/retry`, {
      method: "POST",
    });
  }

  async confirmAcquisition(projectId: string): Promise<Project> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "project.confirm",
      version: 1,
      label: "Confirm acquisition",
      input: {},
    });
    return this.getProject(projectId);
  }

  async getManifest(projectId: string): Promise<AcquisitionManifest> {
    return this.request<AcquisitionManifest>(`/api/projects/${projectId}/manifest`);
  }

  // Pages
  async listPages(projectId: string): Promise<Page[]> {
    return this.request<Page[]>(`/api/projects/${projectId}/pages`);
  }

  async reorderPages(projectId: string, pageIds: string[]): Promise<Page[]> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "page.reorder",
      version: 1,
      label: "Reorder pages",
      input: { page_ids: pageIds },
    });
    return this.listPages(projectId);
  }

  async deletePage(projectId: string, pageId: string): Promise<void> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "page.delete",
      version: 1,
      label: "Delete page",
      input: { page_id: pageId },
    });
  }

  async rotatePage(projectId: string, pageId: string, degrees: number = 90): Promise<Page> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "page.rotate",
      version: 1,
      label: "Rotate page",
      input: { page_id: pageId, degrees },
    });
    const pages = await this.listPages(projectId);
    const page = pages.find((p) => p.id === pageId);
    if (!page) throw new Error("Rotated page not found");
    return page;
  }

  getPageImageUrl(projectId: string, pageId: string): string {
    return this.resourceUrl(`/api/projects/${projectId}/pages/${pageId}/file`);
  }

  getProjectCoverUrl(projectId: string): string {
    return this.resourceUrl(`/api/projects/${projectId}/cover`);
  }

  getNormalizedPageImageUrl(projectId: string, pageId: string): string {
    return this.resourceUrl(`/api/projects/${projectId}/pages/${pageId}/normalized-file`);
  }

  // Normalization & Panels
  async normalizeProject(projectId: string, targetWidth: number = 1920): Promise<{ job_id: string; message: string }> {
    return this.request<{ job_id: string; message: string }>(`/api/projects/${projectId}/normalize`, {
      method: "POST",
      body: JSON.stringify({ target_width: targetWidth }),
    });
  }

  async detectPanels(
    projectId: string,
    readingDirection: "ltr" | "rtl" | "vertical" = "ltr",
    minAreaRatio: number = 0.02,
    options?: { engine?: "legacy" | "cie"; detector?: "auto" | "classical" | "rtdetr"; replace?: boolean }
  ): Promise<{ job_id: string; message: string }> {
    return this.request<{ job_id: string; message: string }>(`/api/projects/${projectId}/detect-panels`, {
      method: "POST",
      body: JSON.stringify({ reading_direction: readingDirection, min_area_ratio: minAreaRatio, ...options }),
    });
  }

  // --- Comic Intelligence Engine -------------------------------------------------
  async detectCiePage(
    projectId: string,
    pageId: string,
    options?: { detector?: "auto" | "classical" | "rtdetr"; reading_mode?: "vertical" | "ltr" | "rtl"; replace?: boolean }
  ): Promise<{ job_id: string; page_id: string }> {
    return this.request(`/api/comic-intelligence/${projectId}/pages/${pageId}/detect`, {
      method: "POST", body: JSON.stringify(options ?? {}),
    });
  }

  async getCiePage(projectId: string, pageId: string): Promise<import("@panelflow/shared-types").CiePageAnalysis> {
    return this.request(`/api/comic-intelligence/${projectId}/pages/${pageId}`);
  }

  async getCieQa(projectId: string, pageId: string): Promise<NonNullable<import("@panelflow/shared-types").CiePageAnalysis["qa"]>> {
    return this.request(`/api/comic-intelligence/${projectId}/pages/${pageId}/qa`);
  }

  async validateCiePage(projectId: string, pageId: string, detector: "auto" | "classical" | "rtdetr" = "classical") {
    return this.request(`/api/comic-intelligence/${projectId}/pages/${pageId}/validate?detector=${detector}`, { method: "POST" });
  }

  async extractCiePanels(
    projectId: string,
    pageId: string,
    options?: { panel_ids?: string[]; padding?: number; include_canvas?: boolean; canvas_width?: number; canvas_height?: number }
  ): Promise<{ page_id: string; panels: Array<{ panel_id: string; extracts: Record<string, any> }> }> {
    return this.request(`/api/comic-intelligence/${projectId}/pages/${pageId}/extract`, {
      method: "POST", body: JSON.stringify(options ?? {}),
    });
  }

  getCieExtractUrl(projectId: string, pageId: string, panelId: string, mode: "rect" | "polygon" | "canvas"): string {
    return this.resourceUrl(`/api/comic-intelligence/${encodeURIComponent(projectId)}/pages/${encodeURIComponent(pageId)}/extracts/${encodeURIComponent(panelId)}/${mode}`);
  }

  async approveCiePanel(projectId: string, panelId: string, state: "APPROVED" | "REJECTED" | "NEEDS_REVIEW" | "DETECTED" = "APPROVED") {
    return this.request(`/api/comic-intelligence/${projectId}/panels/${panelId}/approval`, {
      method: "POST", body: JSON.stringify({ state }),
    });
  }

  async getCieAnnotations(projectId: string, pageId: string): Promise<{ page_id: string; events: any[] }> {
    return this.request(`/api/comic-intelligence/${projectId}/pages/${pageId}/annotations`);
  }

  async exportCieAnnotations(projectId: string): Promise<{ project_id: string; records: any[]; count: number }> {
    return this.request(`/api/comic-intelligence/${projectId}/annotations/export`, { method: "POST" });
  }

  async detectCieRegion(
    projectId: string, pageId: string,
    region: { x: number; y: number; width: number; height: number; detector?: "auto" | "classical" | "rtdetr"; create?: boolean }
  ): Promise<{ page_id: string; candidates: any[]; created?: string[] }> {
    return this.request(`/api/comic-intelligence/${projectId}/pages/${pageId}/detect-region`, {
      method: "POST", body: JSON.stringify(region),
    });
  }

  async listCieAssets(projectId: string, approvedOnly = true): Promise<{ assets: import("@panelflow/shared-types").CieAsset[]; count: number }> {
    return this.request(`/api/comic-intelligence/${projectId}/assets?approved_only=${approvedOnly}`);
  }

  getCieAssetUrl(projectId: string, panelId: string): string {
    return this.resourceUrl(`/api/comic-intelligence/${encodeURIComponent(projectId)}/panels/${encodeURIComponent(panelId)}/asset`);
  }

  /** Boundary + polygon edit, journaled by the engine's history (undo/redo safe). */
  async updatePanelShape(
    projectId: string,
    panelId: string,
    shape: { x: number; y: number; width: number; height: number; polygon_json?: string | null; status?: string; panel_type?: string }
  ): Promise<Panel> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.shape", version: 1, label: "Edit panel boundary",
      input: { panel_id: panelId, ...shape },
    });
    const panel = (await this.listPanels(projectId)).find((candidate) => candidate.id === panelId);
    if (!panel) throw new Error("Panel was not returned after its boundary was updated");
    return panel;
  }

  async listPanels(projectId: string, pageId?: string): Promise<Panel[]> {
    const query = pageId ? `?page_id=${encodeURIComponent(pageId)}` : "";
    return this.request<Panel[]>(`/api/projects/${projectId}/panels${query}`);
  }

  async addPanel(
    projectId: string,
    pageId: string,
    x: number,
    y: number,
    width: number,
    height: number,
    panelType: string = "STANDARD"
  ): Promise<Panel> {
    const panelId = globalThis.crypto.randomUUID();
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.create", version: 1, label: "Add panel", input: { panel_id: panelId, page_id: pageId, x, y, width, height, panel_type: panelType },
    });
    const panel = (await this.listPanels(projectId)).find((candidate) => candidate.id === panelId);
    if (!panel) throw new Error("Panel was not returned after it was created");
    return panel;
  }

  async updatePanel(
    projectId: string,
    panelId: string,
    x: number,
    y: number,
    width: number,
    height: number,
    status?: string,
    panelType?: string
  ): Promise<Panel> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.geometry",
      version: 1,
      label: "Edit panel",
      input: { panel_id: panelId, x, y, width, height, status, panel_type: panelType },
    });
    const panel = (await this.listPanels(projectId)).find((candidate) => candidate.id === panelId);
    if (!panel) throw new Error("Panel was not returned after its geometry was updated");
    return panel;
  }

  async savePanelSelections(projectId: string, panelId: string, selections: Array<{
    x: number; y: number; width: number; height: number; points?: Array<[number, number]>;
  }>, pageBounds = false): Promise<Panel[]> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.selections", version: 1, label: "Save panel selectors",
      input: { panel_id: panelId, selections, page_bounds: pageBounds },
    });
    return this.listPanels(projectId);
  }

  async addPageSelections(projectId: string, pageId: string, selections: Array<{
    x: number; y: number; width: number; height: number; points?: Array<[number, number]>;
  }>): Promise<Panel[]> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.selections", version: 1, label: "Save page selectors",
      input: { page_id: pageId, selections, page_bounds: true },
    });
    return this.listPanels(projectId);
  }

  async splitPanel(
    projectId: string,
    panelId: string,
    splitType: "horizontal" | "vertical" = "horizontal",
    ratio: number = 0.5
  ): Promise<Panel[]> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.split", version: 1, label: "Split panel", input: { panel_id: panelId, split_type: splitType, ratio },
    });
    return this.listPanels(projectId);
  }

  async mergePanels(projectId: string, panelIds: string[]): Promise<Panel> {
    const before = await this.listPanels(projectId);
    const primaryId = before.find((panel) => panelIds.includes(panel.id))?.id;
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.merge", version: 1, label: "Merge panels", input: { panel_ids: panelIds },
    });
    const panels = await this.listPanels(projectId);
    const panel = panels.find((candidate) => candidate.id === primaryId);
    if (!panel) throw new Error("Merged panel was not returned");
    return panel;
  }

  async detectPagePanels(
    projectId: string,
    pageId: string,
    readingDirection: string = "ltr",
    profile: string = "AUTO"
  ): Promise<Panel[]> {
    return this.request<Panel[]>(`/api/projects/${projectId}/pages/${pageId}/detect-panels`, {
      method: "POST",
      body: JSON.stringify({ reading_direction: readingDirection, profile }),
    });
  }

  async deletePanel(projectId: string, panelId: string): Promise<void> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.delete", version: 1, label: "Delete panel", input: { panel_id: panelId },
    });
  }

  async reorderPanels(projectId: string, panelIds: string[]): Promise<Panel[]> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.reorder", version: 1, label: "Reorder panels", input: { panel_ids: panelIds },
    });
    return this.listPanels(projectId);
  }

  async confirmPanels(projectId: string): Promise<{ current_stage: string; message: string }> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.confirm", version: 1, label: "Confirm panels", input: {},
    });
    return { current_stage: "PANELS_DETECTED", message: "Panels confirmed" };
  }

  getPanelImageUrl(projectId: string, panelId: string): string {
    return this.resourceUrl(`/api/projects/${encodeURIComponent(projectId)}/panels/${encodeURIComponent(panelId)}/file`);
  }

  getNarrationTakeAudioUrl(projectId: string, runId: string, lineId: string): string {
    return this.resourceUrl(
      `/api/narration/runs/${encodeURIComponent(projectId)}/${encodeURIComponent(runId)}/takes/${encodeURIComponent(lineId)}/audio`
    );
  }

  async getContentCleanupRules(projectId: string): Promise<{ enabled: boolean; labels: string[] }> {
    return this.request(`/api/projects/${projectId}/content-cleanup-rules`);
  }

  async saveContentCleanupRules(projectId: string, rules: { enabled: boolean; labels: string[] }): Promise<{ enabled: boolean; labels: string[] }> {
    return this.request(`/api/projects/${projectId}/content-cleanup-rules`, { method: "PUT", body: JSON.stringify(rules) });
  }

  async getContentCleanupReport(projectId: string): Promise<{ panels: Record<string, { panel_id: string; sequence: number; action: string; reason: string }> }> {
    return this.request(`/api/projects/${projectId}/content-cleanup-report`);
  }

  async savePanelContentLabels(projectId: string, labels: string[]): Promise<{ labels: string[] }> {
    return this.request(`/api/projects/${projectId}/panel-content-labels`, { method: "PUT", body: JSON.stringify({ labels }) });
  }

  async getPanelContentSuggestions(projectId: string): Promise<{
    suggestions: Array<{ region_id: string; panel_id: string; page_id: string; text: string; bbox: number[]; reason: string }>;
    labels: string[];
    regions_checked: number;
    ocr_required: boolean;
  }> {
    return this.request(`/api/projects/${projectId}/panel-content-suggestions`);
  }

  getTextBlurPreviewUrl(projectId: string, panelId: string, regionId: string): string {
    return this.resourceUrl(`/api/projects/${projectId}/panels/${panelId}/text-blur-preview?region_id=${encodeURIComponent(regionId)}`);
  }

  async blurPanelRegion(
    projectId: string,
    panelId: string,
    box: { x: number; y: number; width: number; height: number; blur_radius?: number; feather?: number }
  ): Promise<{ success: boolean; panel_id: string; has_backup: boolean }> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.image.blur_region",
      version: 1,
      label: "Blur panel region",
      input: { panel_id: panelId, ...box },
    });
    return { success: true, panel_id: panelId, has_backup: true };
  }

  async blurPanelText(
    projectId: string,
    panelId: string,
    params?: { region_ids?: string[]; blur_radius?: number; feather?: number }
  ): Promise<{ success: boolean; panel_id: string; blurred_count: number }> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.image.blur_text",
      version: 1,
      label: "Blur panel text",
      input: { panel_id: panelId, ...(params || {}) },
    });
    const status = await this.getPanelBlurStatus(projectId, panelId);
    return { success: true, panel_id: panelId, blurred_count: status.blurred_regions_count };
  }

  async blurEntirePanel(
    projectId: string,
    panelId: string,
    blurRadius: number = 32
  ): Promise<{ success: boolean; panel_id: string }> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.image.blur_panel",
      version: 1,
      label: "Blur entire panel",
      input: { panel_id: panelId, blur_radius: blurRadius },
    });
    return { success: true, panel_id: panelId };
  }

  async resetPanelImage(
    projectId: string,
    panelId: string
  ): Promise<{ success: boolean; panel_id: string }> {
    const status = await this.getPanelBlurStatus(projectId, panelId);
    if (!status.is_blurred) return { success: false, panel_id: panelId };
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.image.reset", version: 1, label: "Reset panel image", input: { panel_id: panelId },
    });
    return { success: true, panel_id: panelId };
  }

  async getPanelBlurStatus(
    projectId: string,
    panelId: string
  ): Promise<{ is_blurred: boolean; has_backup: boolean; blurred_regions_count: number }> {
    return this.request<{ is_blurred: boolean; has_backup: boolean; blurred_regions_count: number }>(
      `/api/projects/${projectId}/panels/${panelId}/blur-status`
    );
  }

  async batchBlurPanels(
    projectId: string,
    params?: {
      preset?: "TOP_WATERMARK" | "BOTTOM_SUBSCRIBE" | "ENTIRE_PANEL" | "ALL_TEXT_REGIONS";
      height_px?: number;
      blur_radius?: number;
      feather?: number;
      panel_ids?: string[];
    }
  ): Promise<{ success: boolean; project_id: string; preset: string; blurred_panels_count: number; total_panels: number }> {
    const panels = await this.listPanels(projectId);
    const targetCount = params?.panel_ids?.length ?? panels.length;
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.image.batch_blur",
      version: 1,
      label: "Batch blur panels",
      input: params || {},
    });
    return {
      success: true,
      project_id: projectId,
      preset: params?.preset || "TOP_WATERMARK",
      blurred_panels_count: targetCount,
      total_panels: panels.length,
    };
  }

  async batchResetPanels(
    projectId: string,
    panelIds?: string[]
  ): Promise<{ success: boolean; project_id: string; restored_panels_count: number; total_panels: number }> {
    const panels = await this.listPanels(projectId);
    const targetCount = panelIds?.length ?? panels.length;
    await this.executeProjectHistoryCommand(projectId, {
      type: "panel.image.batch_reset",
      version: 1,
      label: "Batch reset panels",
      input: { panel_ids: panelIds },
    });
    return {
      success: true,
      project_id: projectId,
      restored_panels_count: targetCount,
      total_panels: panels.length,
    };
  }

  // OCR
  async listOCREngines(): Promise<OCREngineInfo[]> {
    return this.request<OCREngineInfo[]>("/api/ocr/engines");
  }

  async extractOCR(
    projectId: string,
    engineId?: string,
    language: string = "en"
  ): Promise<{ job_id: string; message: string }> {
    return this.request<{ job_id: string; message: string }>(
      `/api/projects/${projectId}/ocr/extract`,
      {
        method: "POST",
        body: JSON.stringify({ engine_id: engineId, language }),
      }
    );
  }

  async listProjectOCR(projectId: string): Promise<OCRRecord[]> {
    return this.request<OCRRecord[]>(`/api/projects/${projectId}/ocr`);
  }

  async getPanelOCR(projectId: string, panelId: string): Promise<OCRRecord> {
    return this.request<OCRRecord>(
      `/api/projects/${projectId}/panels/${panelId}/ocr`
    );
  }

  async updateAdaptedBlock(
    projectId: string,
    panelId: string,
    blockId: string,
    data: {
      speaker?: string | null;
      text: string;
      classification?: string;
      notes?: string;
    }
  ): Promise<OCRRecord> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "ocr.block.update",
      version: 1,
      label: "Update OCR block",
      input: {
        panel_id: panelId,
        block_id: blockId,
        ...data,
      },
    });
    return this.getPanelOCR(projectId, panelId);
  }

  async confirmOCR(
    projectId: string
  ): Promise<{ project_id: string; current_stage: string; message: string }> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "ocr.confirm",
      version: 1,
      label: "Confirm OCR",
      input: {},
    });
    return {
      project_id: projectId,
      current_stage: "OCR_APPROVED",
      message: "OCR approved successfully.",
    };
  }

  // Text Regions (Parts 5-9, 13)
  async detectTextRegions(projectId: string, pageId?: string): Promise<TextRegion[]> {
    const query = pageId ? `?page_id=${encodeURIComponent(pageId)}` : "";
    return this.request<TextRegion[]>(`/api/projects/${projectId}/detect-text-regions${query}`, {
      method: "POST",
    });
  }

  async listTextRegions(projectId: string, pageId?: string, panelId?: string): Promise<TextRegion[]> {
    const params = new URLSearchParams();
    if (pageId) params.append("page_id", pageId);
    if (panelId) params.append("panel_id", panelId);
    const query = params.toString() ? `?${params.toString()}` : "";
    return this.request<TextRegion[]>(`/api/projects/${projectId}/text-regions${query}`);
  }

  async createManualTextRegion(
    projectId: string,
    panelId: string,
    x: number,
    y: number,
    width: number,
    height: number,
    regionType: string = "SPEECH"
  ): Promise<TextRegion> {
    const regionId = globalThis.crypto.randomUUID();
    await this.executeProjectHistoryCommand(projectId, {
      type: "ocr.region.create",
      version: 1,
      label: "Create text region",
      input: {
        region_id: regionId,
        panel_id: panelId,
        x,
        y,
        width,
        height,
        region_type: regionType,
      },
    });
    const regions = await this.listTextRegions(projectId, undefined, panelId);
    const region = regions.find((candidate) => candidate.id === regionId);
    if (!region) throw new Error("Text region was not returned after creation");
    return region;
  }

  async updateTextRegion(
    projectId: string,
    regionId: string,
    updates: {
      x?: number;
      y?: number;
      width?: number;
      height?: number;
      region_type?: string;
      status?: string;
      corrected_text?: string;
      corrected_by?: string;
      correction_status?: string;
      speaker_character_id?: string;
      speaker_confidence?: number;
      speaker_assignment_method?: string;
    }
  ): Promise<TextRegion> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "ocr.region.update",
      version: 1,
      label: "Update text region",
      input: {
        region_id: regionId,
        ...updates,
      },
    });
    const regions = await this.listTextRegions(projectId);
    const region = regions.find((candidate) => candidate.id === regionId);
    if (!region) throw new Error("Text region was not returned after update");
    return region;
  }

  async deleteTextRegion(projectId: string, regionId: string): Promise<void> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "ocr.region.delete",
      version: 1,
      label: "Delete text region",
      input: { region_id: regionId },
    });
  }

  async ocrSingleRegion(
    projectId: string,
    regionId: string,
    engineId?: string,
    language: string = "en"
  ): Promise<TextRegion> {
    return this.request<TextRegion>(`/api/projects/${projectId}/text-regions/${regionId}/ocr`, {
      method: "POST",
      body: JSON.stringify({ engine_id: engineId, language }),
    });
  }

  async blurTextRegion(
    projectId: string,
    regionId: string,
    params?: { blur_radius?: number; feather?: number }
  ): Promise<TextRegion> {
    const query = new URLSearchParams();
    if (params?.blur_radius) query.append("blur_radius", String(params.blur_radius));
    if (params?.feather != null) query.append("feather", String(params.feather));
    const qs = query.toString() ? `?${query.toString()}` : "";
    return this.request<TextRegion>(`/api/projects/${projectId}/text-regions/${regionId}/blur${qs}`, {
      method: "POST",
    });
  }

  getTextRegionImageUrl(projectId: string, regionId: string): string {
    return this.resourceUrl(`/api/projects/${projectId}/text-regions/${regionId}/file`);
  }

  // Canonical M4 Export Contract (Part 12)
  async getCanonicalExportContract(projectId: string): Promise<CanonicalExportContract> {
    return this.request<CanonicalExportContract>(`/api/projects/${projectId}/export/contract`);
  }

  // Jobs
  async getJob(jobId: string): Promise<Job> {
    return this.request<Job>(`/api/jobs/${jobId}`);
  }

  async cancelJob(jobId: string): Promise<{ status: string; message: string }> {
    return this.request<{ status: string; message: string }>(`/api/jobs/${jobId}/cancel`, {
      method: "POST",
    });
  }

  async listProjectJobs(projectId: string): Promise<Job[]> {
    return this.request<Job[]>(`/api/jobs/project/${projectId}`);
  }

  // Adapters
  async inspectSource(source: string): Promise<SourceInspection> {
    return this.request<SourceInspection>("/api/adapters/inspect", {
      method: "POST",
      body: JSON.stringify({ source }),
    });
  }

  async listAdapters(): Promise<Array<{ id: string; name: string }>> {
    return this.request<Array<{ id: string; name: string }>>("/api/adapters");
  }

  // System
  async checkHealth(): Promise<{ status: string; app: string; version: string; instance_id?: string }> {
    return this.request<{ status: string; app: string; version: string; instance_id?: string }>("/api/system/health", { signal: AbortSignal.timeout(3000) });
  }

  async restartEngine(): Promise<{ status: string; instance_id: string }> {
    return this.request("/api/system/restart", {
      method: "POST",
      headers: { "X-PanelFlow-Control": "restart" },
    });
  }

  async browseFilesystem(path?: string, showFiles: boolean = true, extensions?: string[]): Promise<{
    current_path: string;
    parent_path: string | null;
    entries: Array<{ name: string; path: string; is_dir: boolean; size: number }>;
  }> {
    return this.request<{
      current_path: string;
      parent_path: string | null;
      entries: Array<{ name: string; path: string; is_dir: boolean; size: number }>;
    }>("/api/system/browse", {
      method: "POST",
      body: JSON.stringify({ path, show_files: showFiles, extensions }),
    });
  }

  async openProjectFolder(projectId: string): Promise<{ opened: boolean; path: string }> {
    return this.request<{ opened: boolean; path: string }>(`/api/system/projects/${projectId}/open-folder`, {
      method: "POST",
    });
  }

  // Story & Narrative IR (Milestone 4)
  async listLLMProviders(): Promise<LLMProviderInfo[]> {
    return this.request<LLMProviderInfo[]>("/api/llm/providers");
  }

  async analyzeStory(projectId: string, providerId?: string): Promise<{ job_id: string; message: string }> {
    return this.request<{ job_id: string; message: string }>(`/api/projects/${projectId}/story/analyze`, {
      method: "POST",
      body: JSON.stringify({ provider_id: providerId }),
    });
  }

  async getNarrative(projectId: string): Promise<NarrativeDocument> {
    return this.request<NarrativeDocument>(`/api/projects/${projectId}/narrative`);
  }

  async confirmStory(projectId: string): Promise<{ project_id: string; current_stage: string; message: string }> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "story.confirm",
      version: 1,
      label: "Confirm story",
      input: {},
    });
    return {
      project_id: projectId,
      current_stage: "STORY_APPROVED",
      message: "Narrative IR approved successfully.",
    };
  }

  async listCharacters(projectId: string): Promise<CharacterEntity[]> {
    return this.request<CharacterEntity[]>(`/api/projects/${projectId}/characters`);
  }

  async updateCharacter(
    projectId: string,
    characterId: string,
    updates: {
      display_name?: string;
      canonical_name?: string;
      role?: string;
      aliases?: string[];
      description?: string;
      status?: string;
      reference_asset_id?: string | null;
      generation_params?: Record<string, unknown>;
      proposed_changes?: Record<string, unknown>;
      change_status?: "NONE" | "PENDING_REVIEW" | "APPROVED" | "REJECTED";
    }
  ): Promise<CharacterEntity | undefined> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "character.update",
      version: 1,
      label: "Update character",
      input: {
        character_id: characterId,
        ...updates,
      },
    });
    const chars = await this.listCharacters(projectId);
    return chars.find(c => c.character_id === characterId || (c as any).id === characterId);
  }

  async mergeCharacters(projectId: string, sourceCharacterId: string, targetCharacterId: string): Promise<any> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "character.merge",
      version: 1,
      label: "Merge characters",
      input: {
        source_character_id: sourceCharacterId,
        target_character_id: targetCharacterId,
      },
    });
    const chars = await this.listCharacters(projectId);
    const target = chars.find(c => c.character_id === targetCharacterId || (c as any).id === targetCharacterId);
    return {
      id: targetCharacterId,
      display_name: target?.display_name || "",
      aliases: target?.aliases || [],
      message: "Characters merged successfully.",
    };
  }

  async splitCharacter(
    projectId: string,
    characterId: string,
    newName: string,
    panelIds: string[]
  ): Promise<any> {
    const newCharId = `char_${globalThis.crypto.randomUUID().replace(/-/g, "").slice(0, 8)}`;
    await this.executeProjectHistoryCommand(projectId, {
      type: "character.split",
      version: 1,
      label: "Split character",
      input: {
        character_id: characterId,
        new_name: newName,
        panel_ids: panelIds,
        new_character_id: newCharId,
      },
    });
    const chars = await this.listCharacters(projectId);
    const created = chars.find(c => c.character_id === newCharId || (c as any).id === newCharId || c.display_name === newName);
    return {
      id: created?.character_id || newCharId,
      character_id: created?.character_id || newCharId,
      display_name: newName,
      message: "Character identity split successfully.",
    };
  }

  async listScenes(projectId: string): Promise<SceneEntity[]> {
    return this.request<SceneEntity[]>(`/api/projects/${projectId}/scenes`);
  }

  async mergeScenes(projectId: string, sceneId1: string, sceneId2: string): Promise<any> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "scene.merge",
      version: 1,
      label: "Merge scenes",
      input: {
        scene_id_1: sceneId1,
        scene_id_2: sceneId2,
      },
    });
    const scenes = await this.listScenes(projectId);
    const merged = scenes.find(s => s.scene_id === sceneId1 || (s as any).id === sceneId1);
    return {
      id: sceneId1,
      scene_id: sceneId1,
      title: merged?.title || "",
      message: "Scenes merged successfully.",
    };
  }

  // Script Adaptation (Milestone 4 - Layer C)
  async waitForWorkflowJob(jobId: string, onProgress?: (job: Job) => void): Promise<Job> {
    for (;;) {
      const job = await this.getJob(jobId);
      onProgress?.(job);
      if (job.status === "SUCCEEDED") return job;
      if (job.status === "FAILED" || job.status === "CANCELLED") throw new Error(job.error || job.message);
      await new Promise(resolve => setTimeout(resolve, 1500));
    }
  }

  async generateScriptJob(projectId: string, adaptationProfile: string): Promise<{job_id: string}> {
    return this.request(`/api/projects/${projectId}/scripts/generate-job`, {
      method: "POST", body: JSON.stringify({ adaptation_profile: adaptationProfile }),
    });
  }

  async generateAudioJob(projectId: string, voiceCasting?: Record<string, string>): Promise<{job_id: string}> {
    return this.request(`/api/projects/${projectId}/audio/generate-job`, {
      method: "POST",
      body: JSON.stringify({ voice_casting: voiceCasting }),
    });
  }

  async generateScript(projectId: string, adaptationProfile: AdaptationProfile | string = "FAITHFUL"): Promise<VideoScript> {
    return this.request<VideoScript>(`/api/projects/${projectId}/scripts/generate`, {
      method: "POST",
      body: JSON.stringify({
        adaptation_profile: adaptationProfile,
      }),
    });
  }

  async getScript(projectId: string): Promise<VideoScript> {
    return this.request<VideoScript>(`/api/projects/${projectId}/scripts`);
  }

  async updateScriptSegment(
    projectId: string,
    scriptId: string,
    segmentId: string,
    updates: {
      text?: string;
      speaker_character_id?: string;
      emotion?: string;
      intensity?: number;
      estimated_duration?: number;
    }
  ): Promise<any> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "script.segment.update",
      version: 1,
      label: "Update script segment",
      input: {
        script_id: scriptId,
        segment_id: segmentId,
        ...updates,
      },
    });
    const script = await this.getScript(projectId);
    const seg = script?.segments?.find((s: any) => s.segment_id === segmentId || s.id === segmentId);
    return {
      id: segmentId,
      text: seg?.text,
      estimated_duration: seg?.estimated_duration,
      manual_override: true,
    };
  }

  async editScriptSegment(projectId: string, scriptId: string, segmentId: string, action: string): Promise<VideoScript> {
    return this.request<VideoScript>(`/api/projects/${projectId}/scripts/${scriptId}/segments/${segmentId}/action`, {
      method: "POST", body: JSON.stringify({ action }),
    });
  }

  async validateScript(projectId: string, scriptId: string): Promise<ScriptValidationReport> {
    return this.request<ScriptValidationReport>(`/api/projects/${projectId}/scripts/${scriptId}/validate`, {
      method: "POST",
    });
  }

  async approveScript(projectId: string, scriptId: string): Promise<{ script_id: string; status: string; message: string }> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "script.approve",
      version: 1,
      label: "Approve script",
      input: {
        script_id: scriptId,
      },
    });
    return {
      script_id: scriptId,
      status: "APPROVED",
      message: "Script approved! Project advanced to SCRIPT_APPROVED.",
    };
  }

  // ---------------------------------------------------------------------------
  // Audio Director (Milestone 6 & 8)
  // ---------------------------------------------------------------------------
  async listNarrationReview(): Promise<NarrationReviewItem[]> {
    return this.request<NarrationReviewItem[]>("/api/narration/review");
  }

  async listNarrationRuns(projectId: string): Promise<NarrationRunSummary[]> {
    return this.request<NarrationRunSummary[]>(`/api/narration/runs/${encodeURIComponent(projectId)}`);
  }

  async getNarrationRun(projectId: string, runId: string): Promise<NarrationRunDetail> {
    return this.request<NarrationRunDetail>(
      `/api/narration/runs/${encodeURIComponent(projectId)}/${encodeURIComponent(runId)}`
    );
  }

  async narrationLineAction(
    projectId: string,
    runId: string,
    lineId: string,
    body: NarrationLineActionRequest
  ): Promise<NarrationLine | { job_id: string }> {
    return this.request<NarrationLine | { job_id: string }>(
      `/api/narration/runs/${encodeURIComponent(projectId)}/${encodeURIComponent(runId)}/lines/${encodeURIComponent(lineId)}`,
      { method: "POST", body: JSON.stringify(body) }
    );
  }

  async getNarrationCast(projectId: string): Promise<NarrationProjectCast> {
    return this.request<NarrationProjectCast>(
      `/api/narration/projects/${encodeURIComponent(projectId)}/cast`
    );
  }

  async setNarrationCast(
    projectId: string,
    characterId: string,
    profileId: string
  ): Promise<{ series_key: string; assigned: Record<string, string> }> {
    return this.request<{ series_key: string; assigned: Record<string, string> }>(
      `/api/narration/projects/${encodeURIComponent(projectId)}/cast`,
      { method: "POST", body: JSON.stringify({ character_id: characterId, profile_id: profileId }) }
    );
  }

  async acceptNarrationCast(
    projectId: string
  ): Promise<{ series_key: string; assigned: Record<string, string> }> {
    return this.request<{ series_key: string; assigned: Record<string, string> }>(
      `/api/narration/projects/${encodeURIComponent(projectId)}/cast/accept`,
      { method: "POST" }
    );
  }

  async listNarrationStopPoints(
    projectId: string,
    runId: string
  ): Promise<{ stop_points: NarrationStopPoint[] }> {
    return this.request<{ stop_points: NarrationStopPoint[] }>(
      `/api/narration/runs/${encodeURIComponent(projectId)}/${encodeURIComponent(runId)}/stop-points`
    );
  }

  async answerNarrationStopPoint(
    projectId: string,
    runId: string,
    kind: string,
    choice: string
  ): Promise<{ stop_points: NarrationStopPoint[] }> {
    return this.request<{ stop_points: NarrationStopPoint[] }>(
      `/api/narration/runs/${encodeURIComponent(projectId)}/${encodeURIComponent(runId)}/stop-points`,
      { method: "POST", body: JSON.stringify({ kind, choice }) }
    );
  }

  async approveNarrationRun(projectId: string, runId: string): Promise<NarrationApproveResponse> {
    return this.request<NarrationApproveResponse>(
      `/api/narration/runs/${encodeURIComponent(projectId)}/${encodeURIComponent(runId)}/approve`,
      { method: "POST" }
    );
  }

  async getAudioTimeline(projectId: string): Promise<AudioTimelineResponse> {
    return this.request<AudioTimelineResponse>(`/api/projects/${projectId}/audio/timeline`);
  }

  async generateAudio(
    projectId: string,
    voiceCasting?: Record<string, string>
  ): Promise<AudioTimelineResponse> {
    return this.request<AudioTimelineResponse>(`/api/projects/${projectId}/audio/generate`, {
      method: "POST",
      body: JSON.stringify({ voice_casting: voiceCasting }),
    });
  }

  async regenerateAudioSegment(
    projectId: string,
    segmentId: string
  ): Promise<{ status: string; segment_id: string; total_duration: number; timeline: MasterAudioTimeline }> {
    return this.request<any>(`/api/projects/${projectId}/audio/regenerate-segment`, {
      method: "POST",
      body: JSON.stringify({ segment_id: segmentId }),
    });
  }

  async approveAudio(projectId: string): Promise<{ approved: boolean; message: string }> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "audio.approve",
      version: 1,
      label: "Approve audio",
      input: {},
    });
    return { approved: true, message: "Audio timeline approved" };
  }

  async acceptAudioDraft(projectId: string, draft: any): Promise<any> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "audio.draft.accept",
      version: 1,
      label: "Accept audio draft",
      input: { draft },
    });
    return this.getAudioTimeline(projectId);
  }

  async acceptSynthesizedAudio(projectId: string, result: any): Promise<any> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "audio.synthesized.accept",
      version: 1,
      label: "Accept synthesized audio",
      input: { result },
    });
    return this.getAudioTimeline(projectId);
  }

  async approveAudioTimeline(projectId: string): Promise<{ approved: boolean; message: string }> {
    return this.approveAudio(projectId);
  }

  getAudioFileUrl(projectId: string, filePath: string): string {
    if (/^https?:\/\//i.test(filePath)) return filePath;

    let resolvedPath = filePath;
    const streamedRoute = `/api/projects/${projectId}/audio/file`;
    if (filePath.startsWith(streamedRoute)) {
      const parsed = new URL(filePath, this.baseUrl);
      resolvedPath = parsed.searchParams.get("path") || filePath;
    } else {
      const dialoguePrefix = `/api/projects/${projectId}/audio/dialogue/`;
      if (filePath.startsWith(dialoguePrefix)) {
        resolvedPath = `audio/dialogue/${decodeURIComponent(filePath.slice(dialoguePrefix.length))}`;
      }
    }

    return `${this.resourceUrl(`/api/projects/${projectId}/audio/file`)}?path=${encodeURIComponent(resolvedPath)}`;
  }

  async getAudioProviders(): Promise<{
    primary_provider: string;
    providers: Array<{
      id: string;
      name: string;
      location: string;
      license: string;
      commercial_use: string;
      status: string;
      notes?: string;
      device?: string;
      capabilities?: any;
      voices?: any[];
    }>;
  }> {
    return this.request<any>("/api/audio/providers");
  }

  async draftNarration(
    projectId: string,
    scenes: any[],
    providerId?: string,
    modelName?: string,
    mode?: "full" | "page_only" | "panel_only" | "harmonize",
    targetPageSequence?: number,
    existingPageScripts?: Record<string, any>,
    signal?: AbortSignal
  ): Promise<any> {
    return this.request<any>(`/api/projects/${projectId}/narration/draft`, {
      method: "POST",
      signal,
      body: JSON.stringify({
        scenes,
        provider_id: providerId,
        model_name: modelName,
        mode: mode || "full",
        target_page_sequence: targetPageSequence,
        existing_page_scripts: existingPageScripts,
      }),
    });
  }

  async draftNarrationJob(
    projectId: string,
    scenes: any[],
    providerId?: string,
    modelName?: string,
    mode?: "full" | "page_only" | "panel_only" | "harmonize",
    targetPageSequence?: number,
    existingPageScripts?: Record<string, any>
  ): Promise<{ job_id: string; status: string; message: string }> {
    return this.request<{ job_id: string; status: string; message: string }>(
      `/api/projects/${projectId}/narration/draft-job`,
      {
        method: "POST",
        body: JSON.stringify({
          scenes,
          provider_id: providerId,
          model_name: modelName,
          mode: mode || "full",
          target_page_sequence: targetPageSequence,
          existing_page_scripts: existingPageScripts,
        }),
      }
    );
  }

  async getNarrationPlan(projectId: string): Promise<any> {
    return this.request<any>(`/api/projects/${projectId}/narration/plan`);
  }

  async harmonizeNarration(
    projectId: string,
    scenes: any[],
    pageScripts: Record<string, any>,
    providerId?: string,
    modelName?: string
  ): Promise<any> {
    return this.request<any>(`/api/projects/${projectId}/narration/harmonize`, {
      method: "POST",
      body: JSON.stringify({
        scenes,
        page_scripts: pageScripts,
        provider_id: providerId,
        model_name: modelName,
      }),
    });
  }

  async analyzePanelVision(
    projectId: string,
    panelId: string,
    modelName?: string
  ): Promise<{ panel_id: string; visual_description: string; model_used: string }> {
    return this.request<{ panel_id: string; visual_description: string; model_used: string }>(
      `/api/projects/${projectId}/panels/${panelId}/analyze-vision${modelName ? `?model_name=${encodeURIComponent(modelName)}` : ""}`,
      {
        method: "POST",
      }
    );
  }

  async synthesizeNarrationSegment(
    projectId: string,
    params: {
      segment_id: string;
      text: string;
      voice?: string;
      emotion?: string;
      intensity?: number;
      speed?: number;
      text_revision?: number;
      content_hash?: string;
      force?: boolean;
    }
  ): Promise<{
    success: boolean;
    segment_id: string;
    audio_path: string;
    audio_url: string;
    measured_duration_sec: number;
    sample_rate: number;
    channels: number;
    generated_audio_revision: number;
    content_hash?: string;
  }> {
    return this.request<any>(`/api/projects/${projectId}/narration/synthesize-segment`, {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async synthesizeNarrationBatch(
    projectId: string,
    segments: Array<{
      segment_id: string;
      text: string;
      voice?: string;
      emotion?: string;
      intensity?: number;
      speed?: number;
      text_revision?: number;
      content_hash?: string;
      force?: boolean;
    }>
  ): Promise<{
    project_id: string;
    results: Array<{
      id: string;
      success: boolean;
      audio_path?: string;
      audio_url?: string;
      duration?: number;
      error?: string;
    }>;
  }> {
    return this.request<any>(`/api/projects/${projectId}/narration/synthesize-batch`, {
      method: "POST",
      body: JSON.stringify({ segments }),
    });
  }

  // ---------------------------------------------------------------------------
  // Motion Director (Milestone 6 & 8)
  // ---------------------------------------------------------------------------
  async getMotionTimeline(projectId: string): Promise<MotionTimelineResponse> {
    return this.request<MotionTimelineResponse>(`/api/projects/${projectId}/motion/timeline`);
  }

  async planMotion(
    projectId: string,
    stylePreset: string = "cinematic",
    overrides?: Record<string, any>
  ): Promise<MotionTimelineResponse> {
    return this.request<MotionTimelineResponse>(`/api/projects/${projectId}/motion/plan`, {
      method: "POST",
      body: JSON.stringify({
        style_preset: stylePreset,
        overrides,
      }),
    });
  }

  async applyMotionOverrides(
    projectId: string,
    overrides: Record<string, any>
  ): Promise<MotionTimelineResponse> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "motion.overrides",
      version: 1,
      label: "Set shot overrides",
      input: { overrides },
    });
    return this.getMotionTimeline(projectId);
  }

  async setShotOverrides(
    projectId: string,
    overrides: Record<string, any>
  ): Promise<MotionTimelineResponse> {
    return this.applyMotionOverrides(projectId, overrides);
  }

  async approveMotion(projectId: string): Promise<{ approved: boolean; message: string }> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "motion.approve",
      version: 1,
      label: "Approve motion",
      input: {},
    });
    return { approved: true, message: "Motion timeline approved" };
  }


  async previewShotVideo(
    projectId: string,
    panelId: string,
    cameraDirection: string = "push_in",
    customPrompt?: string,
    engine: string = "fast_h3",
    intensity: string = "balanced",
    fx: string = "none"
  ): Promise<{ video_url: string; duration_sec: number; engine: string }> {
    return this.request<{ video_url: string; duration_sec: number; engine: string }>(
      `/api/projects/${projectId}/motion/preview-shot`,
      {
        method: "POST",
        body: JSON.stringify({
          panel_id: panelId,
          camera_direction: cameraDirection,
          custom_prompt: customPrompt || "",
          engine,
          intensity,
          fx,
        }),
      }
    );
  }

  async approveMotionTimeline(projectId: string): Promise<{ approved: boolean; message: string }> {
    return this.approveMotion(projectId);
  }

  async acceptMotionPlan(projectId: string, plan: any): Promise<MotionTimelineResponse> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "motion.plan.accept",
      version: 1,
      label: "Accept motion plan",
      input: { plan },
    });
    return this.getMotionTimeline(projectId);
  }

  // ---------------------------------------------------------------------------
  // Production Renderer (Milestone 7 & 8)
  // ---------------------------------------------------------------------------
  async startRender(
    projectId: string,
    options: {
      profileName?: string;
      customOutputPath?: string;
      subtitleEnabled?: boolean;
      bgmVolumeDb?: number;
      dialogueGainDb?: number;
      isDraft?: boolean;
      timelineData?: any;
      minPanelDuration?: number;
      panelZoomMode?: "fit" | "motion" | "cover";
      narrationSpeed?: number;
      videoEngine?: string;
      motionFx?: string;
    } = {}
  ): Promise<RenderJob> {
    return this.request<RenderJob>(`/api/projects/${projectId}/render/jobs`, {
      method: "POST",
      body: JSON.stringify({
        profile_name: options.profileName || "standard_1080p",
        custom_output_path: options.customOutputPath,
        subtitle_enabled: options.subtitleEnabled ?? false,
        bgm_volume_db: options.bgmVolumeDb ?? -10.0,
        dialogue_gain_db: options.dialogueGainDb ?? 0.0,
        is_draft: options.isDraft ?? false,
        timeline_data: options.timelineData,
        min_panel_duration: options.minPanelDuration ?? 4.0,
        panel_zoom_mode: options.panelZoomMode || "fit",
        narration_speed: options.narrationSpeed ?? 1.0,
        video_engine: options.videoEngine || "fast_h3",
        motion_fx: options.motionFx || "none",
      }),
    });
  }

  async getQuickDestinations(projectId?: string): Promise<{
    destinations: Array<{ id: string; label: string; path: string; exists: boolean; is_default?: boolean }>;
    default_directory: string;
  }> {
    const url = projectId
      ? `/api/system/quick-destinations?project_id=${encodeURIComponent(projectId)}`
      : `/api/system/quick-destinations`;
    return this.request(url);
  }

  async pickDirectoryNative(initialDir?: string, title?: string): Promise<{ selected: boolean; path: string | null }> {
    return this.request(`/api/system/pick-directory`, {
      method: "POST",
      body: JSON.stringify({ initial_dir: initialDir, title }),
    });
  }

  async pickSaveFileNative(
    initialDir?: string,
    defaultFilename?: string,
    title?: string
  ): Promise<{ selected: boolean; path: string | null }> {
    return this.request(`/api/system/pick-save-file`, {
      method: "POST",
      body: JSON.stringify({ initial_dir: initialDir, default_filename: defaultFilename, title }),
    });
  }

  async preflightTimelineRender(projectId: string, timelineData?: any): Promise<any> {
    return this.request<any>(`/api/projects/${projectId}/render/preflight`, {
      method: "POST",
      body: JSON.stringify({ timeline_data: timelineData }),
    });
  }

  async getRenderProfiles(): Promise<{ profiles: any[] }> {
    return this.request<{ profiles: any[] }>(`/api/render/profiles`);
  }

  async listRenders(projectId: string): Promise<RenderJob[]> {
    return this.request<RenderJob[]>(`/api/projects/${projectId}/render/jobs`);
  }

  async getRender(projectId: string, renderId: string): Promise<RenderJob> {
    return this.request<RenderJob>(`/api/projects/${projectId}/render/jobs/${renderId}`);
  }

  async cancelRender(projectId: string, renderId: string): Promise<{ cancelled: boolean; render_id: string }> {
    return this.request<{ cancelled: boolean; render_id: string }>(`/api/projects/${projectId}/render/jobs/${renderId}/cancel`, {
      method: "POST",
    });
  }

  getRenderVideoUrl(projectId: string, renderId: string): string {
    return this.resourceUrl(`/api/projects/${projectId}/render/jobs/${renderId}/output`);
  }

  getRenderContactSheetUrl(projectId: string, renderId: string): string {
    return this.resourceUrl(`/api/projects/${projectId}/render/jobs/${renderId}/contact-sheet`);
  }

  getRenderAuditSampleUrl(projectId: string, renderId: string, sampleIndex: number): string {
    return this.resourceUrl(`/api/projects/${projectId}/render/jobs/${renderId}/samples/${sampleIndex}`);
  }

  async getRenderValidation(projectId: string, renderId: string): Promise<RenderValidationReport> {
    return this.request<RenderValidationReport>(`/api/projects/${projectId}/render/jobs/${renderId}/validation`);
  }

  subscribeRenderEvents(
    onProgress: (event: any) => void,
    onError?: (error: any) => void
  ): () => void {
    const eventSource = new EventSource(this.resourceUrl("/api/render/events"));
    eventSource.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        onProgress(data);
      } catch (e) {
        // Heartbeat or malformed comment
      }
    };
    eventSource.onerror = (err) => {
      if (onError) onError(err);
    };
    return () => {
      eventSource.close();
    };
  }

  // ---------------------------------------------------------------------------
  // System & Provider Health (Milestone 8)
  // ---------------------------------------------------------------------------
  async getProviderHealth(): Promise<SystemProvidersResponse> {
    return this.request<SystemProvidersResponse>("/api/system/providers");
  }

  async getHardwareDiagnostics(): Promise<HardwareDiagnostics> {
    return this.request<HardwareDiagnostics>("/api/system/hardware");
  }

  async exportDiagnostics(): Promise<SanitizedDiagnostics> {
    return this.request<SanitizedDiagnostics>("/api/system/diagnostics");
  }

  async openPath(path: string, selectFile: boolean = false): Promise<{ opened: boolean; path: string }> {
    return this.request<{ opened: boolean; path: string }>("/api/system/open-path", {
      method: "POST",
      body: JSON.stringify({ path, select_file: selectFile }),
    });
  }

  async getDependenciesStatus(): Promise<{
    comfyui: { running: boolean; installed: boolean; root: string | null; endpoint: string; can_launch: boolean };
    ollama: { running: boolean; endpoint: string; model: string };
    ffmpeg: { installed: boolean; version: string | null; path: string | null };
  }> {
    return this.request("/api/system/dependencies/status");
  }

  async launchComfyUI(waitSeconds: number = 0): Promise<{
    status: string;
    running: boolean;
    message?: string;
    endpoint?: string;
    pid?: number;
  }> {
    return this.request(`/api/system/dependencies/launch_comfyui?wait_seconds=${waitSeconds}`, {
      method: "POST",
    });
  }

  // ---------------------------------------------------------------------------
  // Ollama Configuration & Capabilities
  // ---------------------------------------------------------------------------
  async getOllamaConfig(): Promise<OllamaConfig> {
    return this.request<OllamaConfig>("/api/system/ollama/config");
  }

  async saveOllamaConfig(config: Partial<OllamaConfig> & { auth_token?: string }): Promise<OllamaConfig> {
    return this.request<OllamaConfig>("/api/system/ollama/config", {
      method: "POST",
      body: JSON.stringify(config),
    });
  }

  async getOllamaModels(): Promise<OllamaModelsResponse> {
    return this.request<OllamaModelsResponse>("/api/system/ollama/models");
  }

  async testOllamaConnection(params: { endpoint_url?: string; is_remote?: boolean; auth_token?: string } = {}): Promise<any> {
    return this.request<any>("/api/system/ollama/test", {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  // ---------------------------------------------------------------------------
  // Cloud & Free LLM Gateway (OpenRouter, Groq, Custom OpenAI-Compatible)
  // ---------------------------------------------------------------------------
  async getCloudLLMConfig(): Promise<CloudLLMConfig> {
    return this.request<CloudLLMConfig>("/api/system/llm/cloud-config");
  }

  async saveCloudLLMConfig(config: CloudLLMConfig): Promise<CloudLLMConfig> {
    return this.request<CloudLLMConfig>("/api/system/llm/cloud-config", {
      method: "POST",
      body: JSON.stringify(config),
    });
  }

  async testCloudLLMConnection(params: CloudLLMTestRequest): Promise<CloudLLMTestResponse> {
    return this.request<CloudLLMTestResponse>("/api/system/llm/cloud-test", {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async chatWithCloudLLM(params: CloudLLMChatRequest): Promise<CloudLLMChatResponse> {
    return this.request<CloudLLMChatResponse>("/api/system/llm/cloud-chat", {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async getAllAvailableLLMProviders(): Promise<AvailableLLMProvidersResponse> {
    return this.request<AvailableLLMProvidersResponse>("/api/system/llm/providers/all");
  }

  async getGlobalLLMSettings(): Promise<GlobalLLMSettings> {
    return this.request<GlobalLLMSettings>("/api/system/llm/global-settings");
  }

  async saveGlobalLLMSettings(settings: SaveGlobalLLMSettingsRequest): Promise<any> {
    return this.request<any>("/api/system/llm/global-settings", {
      method: "POST",
      body: JSON.stringify(settings),
    });
  }

  // ---------------------------------------------------------------------------
  // System Resource Telemetry & Concurrency
  // ---------------------------------------------------------------------------
  async getSystemResources(): Promise<SystemResourcesResponse> {
    return this.request<SystemResourcesResponse>("/api/system/resources");
  }

  async setConcurrencySettings(params: { concurrency_mode: string; max_gpu_concurrency: number }): Promise<any> {
    return this.request<any>("/api/system/concurrency", {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async runConcurrencyBenchmark(model?: string): Promise<any> {
    return this.request<any>("/api/system/benchmark", {
      method: "POST",
      body: JSON.stringify({ model }),
    });
  }

  // ---------------------------------------------------------------------------
  // Visual Storyboard & Alignment
  // ---------------------------------------------------------------------------
  async getStoryboard(projectId: string): Promise<StoryboardDocument> {
    return this.request<StoryboardDocument>(`/api/projects/${projectId}/storyboard`);
  }

  async updateStoryboardSegment(
    projectId: string,
    segmentId: string,
    update: StoryboardSegmentUpdate
  ): Promise<StoryboardSegment> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "storyboard.segment.update",
      version: 1,
      label: "Update storyboard segment",
      input: {
        segment_id: segmentId,
        updates: update,
      },
    });
    const storyboard = await this.getStoryboard(projectId);
    const seg = storyboard.segments.find(s => s.segment_id === segmentId);
    if (!seg) throw new Error("Storyboard segment was not found after update");
    return seg;
  }

  async realignStoryboard(projectId: string): Promise<StoryboardDocument> {
    await this.executeProjectHistoryCommand(projectId, {
      type: "storyboard.realign",
      version: 1,
      label: "Realign storyboard",
      input: {},
    });
    return this.getStoryboard(projectId);
  }

  // ---------------------------------------------------------------------------
  // Multi-Project Job Queue
  // ---------------------------------------------------------------------------
  async listAllJobs(status?: string, projectId?: string, limit: number = 50): Promise<Job[]> {
    const params = new URLSearchParams();
    if (status) params.append("status", status);
    if (projectId) params.append("project_id", projectId);
    params.append("limit", limit.toString());
    return this.request<Job[]>(`/api/jobs?${params.toString()}`);
  }

  async listJobs(status?: string, projectId?: string, limit: number = 50): Promise<Job[]> {
    return this.listAllJobs(status, projectId, limit);
  }

  async retryJob(jobId: string): Promise<any> {
    return this.request<any>(`/api/jobs/${jobId}/retry`, {
      method: "POST",
    });
  }

  // ---------------------------------------------------------------------------
  // Chapter 9: Story-Aware AI Music & Sound Design
  // ---------------------------------------------------------------------------
  async getMusicServiceHealth(): Promise<{ service: string; health: any; gpu: any; recommended_tier: string }> {
    return this.request<{ service: string; health: any; gpu: any; recommended_tier: string }>("/api/music/health");
  }

  async getSFXCapabilityReport(): Promise<SFXCapabilityReport> {
    return this.request<SFXCapabilityReport>("/api/music/sfx/capability");
  }

  async getProjectMusicPlan(projectId: string, forceReplan: boolean = false): Promise<MusicDirectionPlan> {
    return this.request<MusicDirectionPlan>(`/api/projects/${projectId}/music/plan?force_replan=${forceReplan}`);
  }

  async saveProjectMusicPlan(projectId: string, plan: MusicDirectionPlan): Promise<{ saved: boolean; plan_id: string; updated_at: number }> {
    return this.request<{ saved: boolean; plan_id: string; updated_at: number }>(`/api/projects/${projectId}/music/plan`, {
      method: "POST",
      body: JSON.stringify(plan),
    });
  }

  async updateCuePrompt(projectId: string, cueId: string, prompt: string, bpm?: number, intensity?: number): Promise<MusicCuePlan> {
    return this.request<MusicCuePlan>(`/api/projects/${projectId}/music/plan/cue-prompt`, {
      method: "POST",
      body: JSON.stringify({ cue_id: cueId, prompt, bpm, intensity }),
    });
  }

  async generateMusic(projectId: string, req: MusicGenerationRequest): Promise<MusicTakeRecord> {
    return this.request<MusicTakeRecord>(`/api/projects/${projectId}/music/generate`, {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  async listProjectMusicTakes(projectId: string, cueId?: string): Promise<MusicTakeRecord[]> {
    const url = cueId
      ? `/api/projects/${projectId}/music/takes?cue_id=${encodeURIComponent(cueId)}`
      : `/api/projects/${projectId}/music/takes`;
    return this.request<MusicTakeRecord[]>(url);
  }

  async selectMusicTake(projectId: string, cueId: string, takeId: string): Promise<MusicDirectionPlan> {
    return this.request<MusicDirectionPlan>(`/api/projects/${projectId}/music/takes/${takeId}/select`, {
      method: "POST",
      body: JSON.stringify({ cue_id: cueId, take_id: takeId }),
    });
  }

  async addTakeToTimeline(
    projectId: string,
    takeId: string,
    params: { cue_id: string; volume?: number; fade_in_sec?: number; fade_out_sec?: number; loop?: boolean; start_time_sec?: number }
  ): Promise<any> {
    return this.request<any>(`/api/projects/${projectId}/music/takes/${takeId}/add-to-timeline`, {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async getTakeQA(projectId: string, takeId: string): Promise<any> {
    return this.request<any>(`/api/projects/${projectId}/music/takes/${takeId}/qa`);
  }

  async makeTakeSeamlessLoop(projectId: string, takeId: string, cueId: string, crossfadeSec = 1.5, trimSilence = true): Promise<MusicTakeRecord> {
    return this.request<MusicTakeRecord>(`/api/projects/${projectId}/music/takes/${takeId}/loop`, {
      method: "POST",
      body: JSON.stringify({ cue_id: cueId, crossfade_sec: crossfadeSec, trim_silence: trimSilence }),
    });
  }

  async findAudioEffects(params: { description: string; kind: string; limit?: number; surface?: string; duration_sec?: number; intensity?: number }): Promise<{ candidates: any[] }> {
    return this.request<{ candidates: any[] }>("/api/audio/library/effects/find", {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async generateGameSfx(req: { game_name: string; out_dir: string; items: any[] }): Promise<any> {
    return this.request<any>("/api/game-assets/generate-sfx", {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  async auditGameAudio(rootDir: string): Promise<any> {
    return this.request<any>("/api/game-assets/audio-qa", {
      method: "POST",
      body: JSON.stringify({ root_dir: rootDir }),
    });
  }

  // ComfyUI image generation
  async listApprovedComfyWorkflows(): Promise<{ workflows: ComfyWorkflowInfo[]; errors: string[] }> {
    return this.request<{ workflows: ComfyWorkflowInfo[]; errors: string[] }>("/api/comfyui/workflow-registry");
  }

  async generateComfyImage(projectId: string, request: ComfyImageRequest): Promise<{ job_id: string; status: string; workflow_id: string }> {
    return this.request<{ job_id: string; status: string; workflow_id: string }>(`/api/projects/${projectId}/comfyui/image`, {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  async inpaintComfyImage(projectId: string, request: ComfyInpaintRequest): Promise<{ job_id: string; status: string; workflow_id: string }> {
    return this.request<{ job_id: string; status: string; workflow_id: string }>(`/api/projects/${projectId}/comfyui/inpaint`, {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  /** Edit a picture from a written instruction, with the MiniMax-H3-Image workflow. */
  async editComfyImage(projectId: string, request: ComfyEditRequest): Promise<{ job_id: string; status: string; workflow_id: string; pose_asset_id?: string | null }> {
    return this.request<{ job_id: string; status: string; workflow_id: string; pose_asset_id?: string | null }>(`/api/projects/${projectId}/comfyui/edit`, {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  /** Keep a picture edited by hand in the image studio (colour grade, cut and/or Fusion effects, rendered there) as a new project asset. */
  async saveGradedImage(projectId: string, request: { image_data: string; source_asset_id: string; grade?: unknown; cut?: unknown; fusion?: unknown }): Promise<GeneratedAsset> {
    return this.request<GeneratedAsset>(`/api/projects/${projectId}/assets/graded`, {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  // ChronoFlow art generation (Qwen Image 2.1 with character-locked ref2image)
  async listChronoFlowCharacters(): Promise<{ characters: Array<{ id: string; name: string; role: string; image: string; description: string }> }> {
    return this.request<{ characters: Array<{ id: string; name: string; role: string; image: string; description: string }> }>("/api/chronoflow/characters");
  }

  async generateChronoFlowImage(request: {
    prompt: string;
    negative_prompt?: string;
    width?: number;
    height?: number;
    seed?: number;
    refine?: boolean;
    ref_images?: string[];
    character_ids?: string[];
  }): Promise<{
    success: boolean;
    filename: string;
    url: string;
    character_lock?: { ref_images: string[]; characters: Array<{ id: string; name: string; image: string }> };
    refine?: { status: string; generations: number; repaired?: boolean };
  }> {
    return this.request<{
      success: boolean;
      filename: string;
      url: string;
      character_lock?: { ref_images: string[]; characters: Array<{ id: string; name: string; image: string }> };
      refine?: { status: string; generations: number; repaired?: boolean };
    }>("/api/chronoflow/generate_image", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  async uploadChronoFlowReferenceImage(bytes: ArrayBuffer, filename: string): Promise<{ success: boolean; filename: string; url: string }> {
    return this.request<{ success: boolean; filename: string; url: string }>("/api/chronoflow/upload_image", {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream", "x-filename": filename },
      body: bytes as unknown as string,
    });
  }

  async listGeneratedAssets(projectId: string): Promise<{ assets: GeneratedAsset[] }> {
    return this.request<{ assets: GeneratedAsset[] }>(`/api/projects/${projectId}/assets`);
  }

  getGeneratedAssetUrl(projectId: string, assetId: string): string {
    return this.resourceUrl(`/api/projects/${projectId}/assets/${assetId}/file`);
  }

  // Browser AI Bridge (ChatGPT, Gemini, Meta AI, Claude, and Custom Web Tools)
  async getBrowserBridgeStatus(): Promise<BrowserBridgeStatus> {
    return this.request<BrowserBridgeStatus>("/api/browser-bridge/status");
  }

  async openBrowserBridgeSession(url = "https://chatgpt.com"): Promise<{ success: boolean; message: string; profile_dir: string; url: string }> {
    return this.request<{ success: boolean; message: string; profile_dir: string; url: string }>("/api/browser-bridge/open-session", {
      method: "POST",
      body: JSON.stringify({ url }),
    });
  }

  async executeBrowserBridgePrompt(request: BrowserBridgeExecuteRequest): Promise<BrowserBridgeResult> {
    return this.request<BrowserBridgeResult>("/api/browser-bridge/execute", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  async stageBrowserBridgePrompt(request: BrowserBridgeStageRequest): Promise<{ success: boolean; message: string; staged_prompt?: any }> {
    return this.request<{ success: boolean; message: string; staged_prompt?: any }>("/api/browser-bridge/stage-prompt", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  async importBrowserBridgeAsset(request: BrowserBridgeImportRequest): Promise<any> {
    return this.request<any>("/api/browser-bridge/import-asset", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  // YouTube Packaging & ComfyUI Thumbnail Research
  async getYoutubePackaging(projectId: string, refresh = false, profileName?: string): Promise<YouTubePackagingData> {
    const params = new URLSearchParams();
    if (refresh) params.set("refresh", "true");
    if (profileName) params.set("profile_name", profileName);
    const query = params.toString() ? `?${params.toString()}` : "";
    return this.request<YouTubePackagingData>(`/api/projects/${projectId}/youtube/packaging${query}`);
  }

  async generateYoutubePackaging(projectId: string, request: YouTubePackagingGenerateRequest): Promise<YouTubePackagingData> {
    return this.request<YouTubePackagingData>(`/api/projects/${projectId}/youtube/packaging/generate`, {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  // End-to-End Pipeline Auto-Pilot
  async startAutoPilot(projectId: string, request: AutoPilotStartRequest = {}): Promise<AutoPilotStatusResponse> {
    return this.request<AutoPilotStatusResponse>(`/api/projects/${projectId}/autopilot/run`, {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  async getAutoPilotStatus(projectId: string): Promise<AutoPilotStatusResponse> {
    return this.request<AutoPilotStatusResponse>(`/api/projects/${projectId}/autopilot/status`);
  }

  async cancelAutoPilot(projectId: string): Promise<{ cancelled: boolean; project_id: string }> {
    return this.request<{ cancelled: boolean; project_id: string }>(`/api/projects/${projectId}/autopilot/cancel`, {
      method: "POST",
    });
  }

  // ---------------------------------------------------------------------------
  // Setup & Model Onboarding Engine
  // ---------------------------------------------------------------------------
  async locateFfmpeg(): Promise<{ found: boolean; ffmpeg_path: string | null; ffprobe_path: string | null; version: string | null; injected_into_path: boolean }> {
    return this.request<{ found: boolean; ffmpeg_path: string | null; ffprobe_path: string | null; version: string | null; injected_into_path: boolean }>("/api/system/locate-ffmpeg", {
      method: "POST",
    });
  }

  async provisionVoices(): Promise<{ success: boolean; voice_directory: string; copied_count: number; total_profiles: number; profiles: any[] }> {
    return this.request<{ success: boolean; voice_directory: string; copied_count: number; total_profiles: number; profiles: any[] }>("/api/system/provision-voices", {
      method: "POST",
    });
  }

  async getToolLocations(): Promise<{ items: ToolLocation[] }> {
    return this.request<{ items: ToolLocation[] }>("/api/system/locations");
  }

  /** value null or "" resets that item to the environment variable / built-in default. */
  async saveToolLocations(values: Record<string, string | null>): Promise<{ items: ToolLocation[] }> {
    return this.request<{ items: ToolLocation[] }>("/api/system/locations", {
      method: "PUT",
      body: JSON.stringify({ values }),
    });
  }

  async installPlaywrightBrowsers(): Promise<{ status: string; message: string }> {
    return this.request<{ status: string; message: string }>("/api/system/install-playwright", {
      method: "POST",
    });
  }

  async getPlaywrightInstallStatus(): Promise<{ status: string; log_lines: string[]; error_message: string | null; exit_code: number | null }> {
    return this.request<{ status: string; log_lines: string[]; error_message: string | null; exit_code: number | null }>("/api/system/install-playwright/status");
  }

  async pullOllamaModel(model: string, endpointUrl?: string): Promise<{ status: string; model: string; message?: string }> {
    return this.request<{ status: string; model: string; message?: string }>("/api/system/ollama/pull", {
      method: "POST",
      body: JSON.stringify({ model, endpoint_url: endpointUrl }),
    });
  }

  async getOllamaPullStatus(): Promise<{ status: string; model_name: string; status_text: string; completed_bytes: number; total_bytes: number; percent: number; error_message: string | null }> {
    return this.request<{ status: string; model_name: string; status_text: string; completed_bytes: number; total_bytes: number; percent: number; error_message: string | null }>("/api/system/ollama/pull/status");
  }

  // ---------------------------------------------------------------------------
  // Series & Multi-Chapter Batch Video Generation API
  // ---------------------------------------------------------------------------
  async inspectSeries(sourceUrl: string): Promise<SeriesInspectResponse> {
    return this.request<SeriesInspectResponse>("/api/series/inspect", {
      method: "POST",
      body: JSON.stringify({ source_url: sourceUrl }),
    });
  }

  async startBatchGeneration(params: BatchGenerateParams): Promise<{ job_id: string; status: string; message: string }> {
    return this.request<{ job_id: string; status: string; message: string }>("/api/series/batch-generate", {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async getBatchJobStatus(jobId: string): Promise<BatchJobStatusInfo> {
    return this.request<BatchJobStatusInfo>(`/api/series/batch-status/${jobId}`);
  }

  async listBatchJobs(): Promise<BatchJobStatusInfo[]> {
    return this.request<BatchJobStatusInfo[]>("/api/series/batch-jobs");
  }

  // ---------------------------------------------------------------------------
  // Anime & Video Review Pipeline API
  // ---------------------------------------------------------------------------
  async inspectAnimeVideo(videoPath: string, seriesTitle = "Anime Series", episodeNumber = 1.0): Promise<AnimeInspectResponse> {
    return this.request<AnimeInspectResponse>("/api/anime/inspect", {
      method: "POST",
      body: JSON.stringify({ video_path: videoPath, series_title: seriesTitle, episode_number: episodeNumber }),
    });
  }

  async startAnimeReview(config: AnimeReviewConfigParams): Promise<{ job_id: string; status: string; message: string }> {
    return this.request<{ job_id: string; status: string; message: string }>("/api/anime/generate-review", {
      method: "POST",
      body: JSON.stringify(config),
    });
  }

  async getAnimeJobStatus(jobId: string): Promise<AnimeJobStatusInfo> {
    return this.request<AnimeJobStatusInfo>(`/api/anime/status/${jobId}`);
  }

  async listAnimeJobs(): Promise<AnimeJobStatusInfo[]> {
    return this.request<AnimeJobStatusInfo[]>("/api/anime/jobs");
  }

  // ---------------------------------------------------------------------------
  // Super Motion Graphics API
  // ---------------------------------------------------------------------------
  async getMotionPresets(): Promise<MotionPresetInfo[]> {
    return this.request<MotionPresetInfo[]>("/api/motion-graphics/presets");
  }

  async getMotionPreset(presetId: string): Promise<MotionPresetInfo> {
    return this.request<MotionPresetInfo>(`/api/motion-graphics/presets/${presetId}`);
  }

  async previewMotionFrame(req: MotionPreviewRequest): Promise<MotionPreviewResponse> {
    return this.request<MotionPreviewResponse>("/api/motion-graphics/preview", {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  async renderMotionGraphic(req: MotionRenderRequest): Promise<MotionRenderResponse> {
    return this.request<MotionRenderResponse>("/api/motion-graphics/render", {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  // Anime review workflow
  async listAnimeChannels(): Promise<AnimeChannelPreset[]> {
    return this.request<AnimeChannelPreset[]>("/api/anime/review/channels");
  }

  async saveAnimeChannel(preset: Partial<AnimeChannelPreset> & { name: string }): Promise<AnimeChannelPreset> {
    return this.request<AnimeChannelPreset>("/api/anime/review/channels", { method: "PUT", body: JSON.stringify(preset) });
  }

  async queueAnimeReviews(items: AnimeQueueItem[]): Promise<{ title: string; project_id: string; job_id: string }[]> {
    return this.request("/api/anime/review/queue", { method: "POST", body: JSON.stringify(items) });
  }

  async listAnimeReviewJobs(): Promise<Job[]> {
    return this.request<Job[]>("/api/anime/review/jobs");
  }

  // Original story studio
  async listOriginalSeries(): Promise<OriginalSeries[]> {
    return this.request<OriginalSeries[]>("/api/original/series");
  }

  async createOriginalSeries(req: { name: string; genre: string; idea?: string; channel_id?: string }): Promise<OriginalSeries> {
    return this.request<OriginalSeries>("/api/original/series", { method: "POST", body: JSON.stringify(req) });
  }

  async queueOriginalEpisodes(seriesId: string, req: { count: number; start_date?: string; scenes?: number; refine?: boolean; animate?: boolean; preview?: boolean }): Promise<{ episode: number; job_id: string }[]> {
    return this.request(`/api/original/series/${encodeURIComponent(seriesId)}/episodes`, { method: "POST", body: JSON.stringify(req) });
  }

  async listOriginalStories(): Promise<OriginalStorySummary[]> {
    return this.request<OriginalStorySummary[]>("/api/original/stories");
  }

  async openOriginalStory(slug: string, target: "folder" | "video"): Promise<{ opened: boolean; path: string }> {
    return this.request(`/api/original/story/${encodeURIComponent(slug)}/open`, { method: "POST", body: JSON.stringify({ target }) });
  }

  async listChronoFlowJobs(): Promise<ChronoFlowJobSummary[]> {
    const res = await this.request<{ jobs: ChronoFlowJobSummary[] }>("/api/chronoflow/jobs");
    return res.jobs ?? [];
  }

  async listOriginalJobs(): Promise<Job[]> {
    return this.request<Job[]>("/api/original/jobs");
  }

  async listSceneRuns(opts: { unreviewed?: boolean; limit?: number; offset?: number } = {}): Promise<SceneRunList> {
    const params = new URLSearchParams();
    if (opts.unreviewed) params.set("unreviewed", "true");
    if (opts.limit !== undefined) params.set("limit", String(opts.limit));
    if (opts.offset !== undefined) params.set("offset", String(opts.offset));
    const qs = params.toString() ? `?${params.toString()}` : "";
    return this.request<SceneRunList>(`/api/original/scene/runs${qs}`);
  }

  async getSceneRun(runId: string): Promise<SceneRun> {
    return this.request<SceneRun>(`/api/original/scene/runs/${encodeURIComponent(runId)}`);
  }

  sceneRunImageUrl(runId: string): string {
    return this.resourceUrl(`/api/original/scene/runs/${encodeURIComponent(runId)}/image`); // an <img> cannot send the token header
  }

  async submitSceneFeedback(runId: string, body: SceneFeedbackInput): Promise<SceneRun> {
    return this.request<SceneRun>(`/api/original/scene/runs/${encodeURIComponent(runId)}/feedback`, { method: "POST", body: JSON.stringify(body) });
  }

  async dismissSceneRun(runId: string): Promise<SceneRun> {
    return this.request<SceneRun>(`/api/original/scene/runs/${encodeURIComponent(runId)}/dismiss`, { method: "POST" });
  }

  async sceneProposal(brief: string, sceneType?: string): Promise<SceneProposal> {
    return this.request<SceneProposal>("/api/original/scene/propose", { method: "POST", body: JSON.stringify({ brief, ...(sceneType ? { scene_type: sceneType } : {}) }) });
  }

  async sceneCorrect(plan: ScenePlanData, corrections: Record<string, string>): Promise<{ plan: ScenePlanData; summary: string }> {
    return this.request("/api/original/scene/correct", { method: "POST", body: JSON.stringify({ plan, corrections }) });
  }

  async sceneGenerate(projectId: string, plan: ScenePlanData, seed?: number): Promise<{ job_id: string; status: string }> {
    return this.request("/api/original/scene/generate", { method: "POST", body: JSON.stringify({ project_id: projectId, plan, ...(seed !== undefined ? { seed } : {}) }) });
  }

  async sceneKnowledgeStats(): Promise<Record<string, unknown>> {
    return this.request<Record<string, unknown>>("/api/original/scene/knowledge/stats");
  }

  async scriptDirectorCollaborate(params: {
    raw_copy: string;
    target_format?: string;
    genre?: string;
    visual_style?: string;
    target_duration_s?: number;
    session_id?: string;
    use_frontier?: boolean;
    frontier_provider?: string;
  }): Promise<ScriptDirectorPackage> {
    return this.request<ScriptDirectorPackage>("/api/script-director/collaborate", {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async getScriptDirectorFormats(): Promise<{ formats: string[]; default_format: string; sample_prompts: string[] }> {
    return this.request("/api/script-director/formats");
  }

  async startProducerSession(params: {
    raw_copy: string;
    target_format?: string;
    genre?: string;
    visual_style?: string;
    target_duration_s?: number;
    session_id?: string;
  }): Promise<InteractiveSessionState> {
    return this.request<InteractiveSessionState>("/api/script-director/session/start", {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async getProducerSession(sessionId: string): Promise<InteractiveSessionState> {
    return this.request<InteractiveSessionState>(`/api/script-director/session/${encodeURIComponent(sessionId)}`);
  }

  async advanceProducerSession(
    sessionId: string,
    params?: {
      producer_notes?: string;
      overrides?: Record<string, any>;
    },
  ): Promise<InteractiveSessionState> {
    return this.request<InteractiveSessionState>(`/api/script-director/session/${encodeURIComponent(sessionId)}/advance`, {
      method: "POST",
      body: JSON.stringify(params ?? {}),
    });
  }

  async reviseProducerSession(sessionId: string, revisionDirectives: string): Promise<InteractiveSessionState> {
    return this.request<InteractiveSessionState>(`/api/script-director/session/${encodeURIComponent(sessionId)}/revise`, {
      method: "POST",
      body: JSON.stringify({ revision_directives: revisionDirectives }),
    });
  }

  async generateCharacterTurnaround(params: {
    character: Record<string, any>;
    visual_style?: string;
    color_palette?: string;
    workflow_id?: string;
    seed?: number;
  }): Promise<CharacterTurnaroundPackage> {
    return this.request<CharacterTurnaroundPackage>("/api/script-director/characters/turnaround", {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async generateBatchCharacterTurnarounds(params: {
    characters: Array<Record<string, any>>;
    visual_style?: string;
    color_palette?: string;
    workflow_id?: string;
    package_id?: string;
  }): Promise<MultiCharacterTurnaroundManifest> {
    return this.request<MultiCharacterTurnaroundManifest>("/api/script-director/characters/batch-turnaround", {
      method: "POST",
      body: JSON.stringify(params),
    });
  }

  async getCharacterTurnaround(characterId: string): Promise<CharacterTurnaroundPackage> {
    return this.request<CharacterTurnaroundPackage>(`/api/script-director/characters/${encodeURIComponent(characterId)}/turnaround`);
  }

  getOriginalPanelImageUrl(slug: string, panelId: string, episode?: string, candidate?: number): string {
    const params = new URLSearchParams();
    if (episode) params.set("episode", episode);
    if (candidate !== undefined) params.set("candidate", String(candidate));
    const qs = params.toString() ? `?${params.toString()}` : "";
    return `${this.baseUrl}/api/original/story/${encodeURIComponent(slug)}/panel/${encodeURIComponent(panelId)}/file${qs}`;
  }

  async getOriginalStoryWorkbench(slug: string, episode?: string): Promise<StoryboardWorkbenchData> {
    const q = episode ? `?episode=${encodeURIComponent(episode)}` : "";
    return this.request<StoryboardWorkbenchData>(`/api/original/story/${encodeURIComponent(slug)}/workbench${q}`);
  }

  async approveOriginalPanel(slug: string, panelId: string, req?: OriginalPanelApproveRequest): Promise<OriginalPanelApproveResponse> {
    return this.request<OriginalPanelApproveResponse>(
      `/api/original/story/${encodeURIComponent(slug)}/panel/${encodeURIComponent(panelId)}/approve`,
      {
        method: "POST",
        body: JSON.stringify(req ?? {}),
      },
    );
  }

  async rerollOriginalPanel(slug: string, panelId: string, req?: OriginalPanelRerollRequest): Promise<OriginalPanelRerollResponse> {
    return this.request<OriginalPanelRerollResponse>(
      `/api/original/story/${encodeURIComponent(slug)}/panel/${encodeURIComponent(panelId)}/reroll`,
      {
        method: "POST",
        body: JSON.stringify(req ?? {}),
      },
    );
  }

  async scaleOriginalPanel(slug: string, panelId: string, req?: OriginalPanelScaleRequest): Promise<OriginalPanelScaleResponse> {
    return this.request<OriginalPanelScaleResponse>(
      `/api/original/story/${encodeURIComponent(slug)}/panel/${encodeURIComponent(panelId)}/scale`,
      {
        method: "POST",
        body: JSON.stringify(req ?? {}),
      },
    );
  }

  async scaleOriginalStory(slug: string, req?: OriginalStoryScaleRequest): Promise<OriginalStoryScaleResponse> {
    return this.request<OriginalStoryScaleResponse>(
      `/api/original/story/${encodeURIComponent(slug)}/scale`,
      {
        method: "POST",
        body: JSON.stringify(req ?? {}),
      },
    );
  }

  async inpaintOriginalPanel(
    storySlug: string,
    panelId: string,
    req: OriginalPanelInpaintRequest,
  ): Promise<OriginalPanelInpaintResponse> {
    return this.request<OriginalPanelInpaintResponse>(
      `/api/original/story/${encodeURIComponent(storySlug)}/panel/${encodeURIComponent(panelId)}/inpaint`,
      {
        method: "POST",
        body: JSON.stringify(req),
      },
    );
  }

  // YouTube connection and upload
  async youtubeStatus(channelId?: string): Promise<YouTubeStatus> {
    const q = channelId ? `?channel_id=${encodeURIComponent(channelId)}` : "";
    return this.request<YouTubeStatus>(`/api/youtube/status${q}`);
  }

  async saveYoutubeClient(client_id: string, client_secret: string, channelId?: string): Promise<YouTubeStatus> {
    return this.request<YouTubeStatus>("/api/youtube/client", {
      method: "PUT",
      body: JSON.stringify({ client_id, client_secret, channel_id: channelId }),
    });
  }

  async uploadYoutubeClientFile(content: string | Record<string, any>, channelId?: string): Promise<YouTubeStatus> {
    return this.request<YouTubeStatus>("/api/youtube/client/file", {
      method: "POST",
      body: JSON.stringify({ content, channel_id: channelId }),
    });
  }

  async youtubeConnect(channelId?: string): Promise<{ auth_url: string }> {
    const q = channelId ? `?channel_id=${encodeURIComponent(channelId)}` : "";
    return this.request<{ auth_url: string }>(`/api/youtube/connect${q}`, { method: "POST" });
  }

  async youtubeDisconnect(channelId?: string): Promise<YouTubeStatus> {
    return this.request<YouTubeStatus>("/api/youtube/disconnect", {
      method: "POST",
      body: JSON.stringify({ channel_id: channelId }),
    });
  }

  async listYoutubeChannels(): Promise<{ channels: YouTubeChannelProfile[]; active_channel_id: string }> {
    return this.request<{ channels: YouTubeChannelProfile[]; active_channel_id: string }>("/api/youtube/channels");
  }

  async createYoutubeChannel(name: string, channelId?: string): Promise<{ created: YouTubeChannelProfile; status: YouTubeStatus }> {
    return this.request<{ created: YouTubeChannelProfile; status: YouTubeStatus }>("/api/youtube/channels", {
      method: "POST",
      body: JSON.stringify({ name, channel_id: channelId }),
    });
  }

  async activateYoutubeChannel(channelId: string): Promise<YouTubeStatus> {
    return this.request<YouTubeStatus>(`/api/youtube/channels/${encodeURIComponent(channelId)}/activate`, {
      method: "POST",
    });
  }

  async deleteYoutubeChannel(channelId: string): Promise<YouTubeStatus> {
    return this.request<YouTubeStatus>(`/api/youtube/channels/${encodeURIComponent(channelId)}`, {
      method: "DELETE",
    });
  }

  async getYoutubeAgentSettings(): Promise<YouTubeAgentSettings> {
    return this.request<YouTubeAgentSettings>("/api/youtube/agent-settings");
  }

  async updateYoutubeAgentSettings(settings: YouTubeAgentSettings): Promise<YouTubeAgentSettings> {
    return this.request<YouTubeAgentSettings>("/api/youtube/agent-settings", {
      method: "PUT",
      body: JSON.stringify(settings),
    });
  }

  async uploadOriginalEpisode(
    seriesId: string,
    episode: number,
    req: { made_for_kids: boolean; privacy?: string; schedule?: boolean; confirm_public?: boolean },
  ): Promise<{ status: string }> {
    return this.request(`/api/original/series/${encodeURIComponent(seriesId)}/episodes/${episode}/upload`, {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  // Audio Studio & Sound Library
  async listAudioLibraryFiles(): Promise<AudioLibraryFileItem[]> {
    return this.request<AudioLibraryFileItem[]>("/api/audio/studio/library/files");
  }

  async uploadAudioLibraryFile(file: File): Promise<AudioLibraryFileItem> {
    const formData = new FormData();
    formData.append("file", file);
    return this.request<AudioLibraryFileItem>("/api/audio/studio/library/upload", {
      method: "POST",
      body: formData,
    });
  }

  async searchAudioCatalog(query: string, track = "sfx", limit = 12): Promise<AudioCatalogSearchResult[]> {
    return this.request<AudioCatalogSearchResult[]>("/api/audio/studio/search", {
      method: "POST",
      body: JSON.stringify({ query, track, limit }),
    });
  }

  async getAudioStudioPlan(planId: string): Promise<AudioStudioPlanResponse> {
    return this.request<AudioStudioPlanResponse>(`/api/audio/studio/plans/${encodeURIComponent(planId)}`);
  }

  async getAudioCueWaveform(planId: string, cueId: string, bins = 80): Promise<{ peaks: number[] }> {
    return this.request<{ peaks: number[] }>(
      `/api/audio/studio/plans/${encodeURIComponent(planId)}/cues/${encodeURIComponent(cueId)}/waveform?bins=${bins}`
    );
  }

  async importAudioCueFile(planId: string, cueId: string, filePath: string, label = ""): Promise<AudioStudioPlanResponse> {
    return this.request<AudioStudioPlanResponse>(
      `/api/audio/studio/plans/${encodeURIComponent(planId)}/cues/${encodeURIComponent(cueId)}/import_file`,
      {
        method: "POST",
        body: JSON.stringify({ file_path: filePath, label }),
      }
    );
  }

  async critiqueAudioStudioPlan(planId: string): Promise<AudioCritiqueReportResponse> {
    return this.request<AudioCritiqueReportResponse>(
      `/api/audio/studio/plans/${encodeURIComponent(planId)}/critique`,
      { method: "POST" }
    );
  }

  async applyAudioStudioRemediations(planId: string, remediationIds: string[]): Promise<{ plan: AudioStudioPlanResponse; applied_ids: string[] }> {
    return this.request<{ plan: AudioStudioPlanResponse; applied_ids: string[] }>(
      `/api/audio/studio/plans/${encodeURIComponent(planId)}/critique/apply`,
      {
        method: "POST",
        body: JSON.stringify({ remediation_ids: remediationIds }),
      }
    );
  }

  async loopAudioCue(planId: string, cueId: string, crossfadeSec = 1.5): Promise<{ plan: AudioStudioPlanResponse; loop_path: string; duration_s: number }> {
    return this.request<{ plan: AudioStudioPlanResponse; loop_path: string; duration_s: number }>(
      `/api/audio/studio/plans/${encodeURIComponent(planId)}/cues/${encodeURIComponent(cueId)}/loop?crossfade_sec=${crossfadeSec}`,
      { method: "POST" }
    );
  }

  async isolateAudioCueStems(planId: string, cueId: string): Promise<{ stems: Record<string, string> }> {
    return this.request<{ stems: Record<string, string> }>(
      `/api/audio/studio/plans/${encodeURIComponent(planId)}/cues/${encodeURIComponent(cueId)}/stems`,
      { method: "POST" }
    );
  }

  async masterBroadcastPlan(
    planId: string,
    options?: { standard?: "youtube" | "ebu_r128" | "custom"; target_lufs?: number; mux?: boolean }
  ): Promise<{ out_wav: string; out_video?: string | null; loudness: Record<string, any>; compliance: Record<string, any> }> {
    return this.request<{ out_wav: string; out_video?: string | null; loudness: Record<string, any>; compliance: Record<string, any> }>(
      `/api/audio/studio/plans/${encodeURIComponent(planId)}/master`,
      {
        method: "POST",
        body: JSON.stringify(options || {}),
      }
    );
  }

  async exportDawPackage(
    planId: string,
    options?: { standard?: "youtube" | "ebu_r128" | "custom"; target_lufs?: number; make_zip?: boolean }
  ): Promise<{ out_dir: string; zip_path?: string | null; manifest: Record<string, any>; files: string[] }> {
    return this.request<{ out_dir: string; zip_path?: string | null; manifest: Record<string, any>; files: string[] }>(
      `/api/audio/studio/plans/${encodeURIComponent(planId)}/export_daw`,
      {
        method: "POST",
        body: JSON.stringify(options || {}),
      }
    );
  }

  async autoFoleySoundPlan(
    planId: string,
    scenes: Array<Record<string, any>>,
    autoSource = true
  ): Promise<{ success: boolean; plan_id: string; cue_count: number; note: string; plan: AudioStudioPlanResponse }> {
    return this.request<{ success: boolean; plan_id: string; cue_count: number; note: string; plan: AudioStudioPlanResponse }>(
      `/api/audio/studio/plans/${encodeURIComponent(planId)}/auto_foley`,
      {
        method: "POST",
        body: JSON.stringify({ scenes, auto_source: autoSource }),
      }
    );
  }

  // Qwen Voice Cloning & Speech Studio
  async getVoiceProfiles(): Promise<VoicesResponse> {
    return this.request<VoicesResponse>("/api/audio/studio/voices");
  }

  async getQwenVoiceProfiles(): Promise<QwenVoiceProfile[]> {
    const res = await this.getVoiceProfiles();
    return res.qwen3_profiles || [];
  }

  async cloneVoice(params: VoiceCloneUploadParams): Promise<QwenVoiceProfile> {
    const formData = new FormData();
    formData.append("file", params.file, (params.file as File).name || "reference.wav");
    formData.append("name", params.name);
    if (params.transcript) formData.append("transcript", params.transcript);
    if (params.gender) formData.append("gender", params.gender);
    if (params.description) formData.append("description", params.description);

    return this.request<QwenVoiceProfile>("/api/audio/studio/voices/clone", {
      method: "POST",
      body: formData,
    });
  }

  async testVoiceSynthesis(req: VoiceTestRequest): Promise<VoiceTestResponse> {
    return this.request<VoiceTestResponse>("/api/audio/studio/voices/test", {
      method: "POST",
      body: JSON.stringify({
        voice: req.voice,
        text: req.text,
        language: req.language || "English",
      }),
    });
  }

  async deleteVoiceClone(voiceName: string): Promise<{ deleted: string; success: boolean }> {
    return this.request<{ deleted: string; success: boolean }>(
      `/api/audio/studio/voices/${encodeURIComponent(voiceName)}`,
      { method: "DELETE" }
    );
  }

  async assembleChronoFlowStoryboard(request: ChronoFlowStoryboardAssembleRequest): Promise<ChronoFlowStoryboardAssembleResponse> {
    return this.request<ChronoFlowStoryboardAssembleResponse>("/api/chronoflow/storyboard/assemble", {
      method: "POST",
      body: JSON.stringify(request),
    });
  }

  async checkChronoFlowAssemblyReadiness(scenes: Array<Record<string, any>>, approvedOnly = false): Promise<{ success: boolean; is_ready: boolean; problems: string[] }> {
    return this.request<{ success: boolean; is_ready: boolean; problems: string[] }>("/api/chronoflow/storyboard/check_readiness", {
      method: "POST",
      body: JSON.stringify({ scenes, approved_only: approvedOnly }),
    });
  }

  async invalidateDownstreamStoryboardCards(scenes: Array<Record<string, any>>, modifiedIndex: number): Promise<{ success: boolean; invalidated_indices: number[]; scenes: Array<Record<string, any>> }> {
    return this.request<{ success: boolean; invalidated_indices: number[]; scenes: Array<Record<string, any>> }>("/api/chronoflow/storyboard/invalidate_downstream", {
      method: "POST",
      body: JSON.stringify({ scenes, modified_index: modifiedIndex }),
    });
  }

  async generateCharacterModelSheet(characterId: string, seed?: number): Promise<{ success: boolean; character: any; model_sheet: string; views: Record<string, string>; has_embedding: boolean }> {
    const url = `/api/chronoflow/characters/${encodeURIComponent(characterId)}/model_sheet${seed !== undefined ? `?seed=${seed}` : ""}`;
    return this.request<{ success: boolean; character: any; model_sheet: string; views: Record<string, string>; has_embedding: boolean }>(url, {
      method: "POST",
    });
  }

  async verifyCharacterFace(queryImage: string, referenceImage: string, threshold = 0.72): Promise<FaceVerificationReportResponse> {
    return this.request<FaceVerificationReportResponse>("/api/chronoflow/characters/verify_face", {
      method: "POST",
      body: JSON.stringify({ query_image: queryImage, reference_image: referenceImage, threshold }),
    });
  }

  async pinCharacterReferences(scene: Record<string, any>, maxReferences = 4): Promise<{ success: boolean; references: string[] }> {
    return this.request<{ success: boolean; references: string[] }>("/api/chronoflow/characters/pin_references", {
      method: "POST",
      body: JSON.stringify({ scene, max_references: maxReferences }),
    });
  }

  // ---------------------------------------------------------------------------
  // YouTube Shorts & Reels 9:16 Auto-Cut Engine (Milestone 8)
  // ---------------------------------------------------------------------------
  async autocutReel(req: ReelAutoCutApiRequest): Promise<ReelAutoCutApiResponse> {
    return this.request<ReelAutoCutApiResponse>("/api/reels/autocut", {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  async previewReelReframing(req: PreviewReframingRequest): Promise<PreviewReframingResponse> {
    return this.request<PreviewReframingResponse>("/api/reels/preview_reframing", {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  async generateReelSubtitles(req: GenerateSubtitlesRequest): Promise<GenerateSubtitlesResponse> {
    return this.request<GenerateSubtitlesResponse>("/api/reels/generate_subtitles", {
      method: "POST",
      body: JSON.stringify(req),
    });
  }

  // ---------------------------------------------------------------------------
  // Production Readiness & Preflight Health Auditor (Milestone 10)
  // ---------------------------------------------------------------------------
  async checkProductionReadiness(): Promise<ProductionReadinessReportResponse> {
    return this.request<ProductionReadinessReportResponse>("/api/system/readiness");
  }

  // ---------------------------------------------------------------------------
  // Motion Bank & Guide Model Subsystem
  // ---------------------------------------------------------------------------
  async getMotionBankStatus(): Promise<MotionBankStatusResponse> {
    return this.request<MotionBankStatusResponse>("/api/motion_bank/status");
  }

  async ingestMotionSource(payload: {
    source: string;
    rights: MotionRights;
    title?: string;
  }): Promise<MotionIngestResponse> {
    return this.request<MotionIngestResponse>("/api/motion_bank/ingest", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async segmentMotionVideo(payload: {
    local_path: string;
    min_duration_sec?: number;
    scene_threshold?: number;
  }): Promise<MotionSegmentResponse[]> {
    return this.request<MotionSegmentResponse[]>("/api/motion_bank/segment", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async extractMotion(payload: {
    video_path: string;
    action_title: string;
    action_tags?: string[];
    action_summary?: string;
    start_sec?: number;
    end_sec?: number;
    synthetic?: boolean;
    rights?: MotionRights;
  }): Promise<MotionRecordResponse> {
    return this.request<MotionRecordResponse>("/api/motion_bank/extract", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  async listMotions(params?: { tag?: string; limit?: number }): Promise<MotionRecordResponse[]> {
    const q = new URLSearchParams();
    if (params?.tag) q.set("tag", params.tag);
    if (params?.limit) q.set("limit", String(params.limit));
    const qs = q.toString() ? `?${q.toString()}` : "";
    return this.request<MotionRecordResponse[]>(`/api/motion_bank/motions${qs}`);
  }

  async getMotion(motionId: string): Promise<MotionRecordResponse> {
    return this.request<MotionRecordResponse>(`/api/motion_bank/motions/${encodeURIComponent(motionId)}`);
  }

  motionControlVideoUrl(motionId: string): string {
    return this.resourceUrl(`/api/motion_bank/motions/${encodeURIComponent(motionId)}/control_video`);
  }

  motionThumbnailUrl(motionId: string): string {
    return this.resourceUrl(`/api/motion_bank/motions/${encodeURIComponent(motionId)}/thumbnail`);
  }

  async updateMotion(
    motionId: string,
    patch: { action_title?: string; action_summary?: string; action_tags?: string[] },
  ): Promise<MotionRecordResponse> {
    return this.request<MotionRecordResponse>(`/api/motion_bank/motions/${encodeURIComponent(motionId)}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    });
  }

  async deleteMotion(motionId: string): Promise<{ deleted: string }> {
    return this.request<{ deleted: string }>(`/api/motion_bank/motions/${encodeURIComponent(motionId)}`, { method: "DELETE" });
  }

  async searchMotions(q: string, limit?: number): Promise<MotionRecordResponse[]> {
    const p = new URLSearchParams({ q });
    if (limit) p.set("limit", String(limit));
    return this.request<MotionRecordResponse[]>(`/api/motion_bank/search?${p.toString()}`);
  }

  async trainMotionGuide(payload?: { num_epochs?: number; batch_size?: number; include_synthetic?: boolean }): Promise<{
    status: string;
    epochs?: number;
    final_loss?: number;
    duration_sec?: number;
    checkpoint?: string;
  }> {
    return this.request("/api/motion_bank/guide/train", {
      method: "POST",
      body: JSON.stringify(payload || {}),
    });
  }

  async generateMotionChoreography(payload: {
    prompt: string;
    num_frames?: number;
    fps?: number;
    width?: number;
    height?: number;
    render_video?: boolean;
  }): Promise<GenerateChoreographyResponse> {
    return this.request<GenerateChoreographyResponse>("/api/motion_bank/guide/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  // --- Visual Quality Inspector & Auto-Correction API ---

  async inspectorHealth(): Promise<InspectorHealthResponse> {
    return this.request<InspectorHealthResponse>("/api/inspector/health");
  }

  async inspectImage(
    imagePath: string,
    options?: { characterCount?: number; characterDescription?: string; prompt?: string; enableVlm?: boolean }
  ): Promise<QualityDecision> {
    return this.request<QualityDecision>("/api/inspector/image", {
      method: "POST",
      body: JSON.stringify({
        image_path: imagePath,
        character_count: options?.characterCount,
        character_description: options?.characterDescription,
        prompt: options?.prompt,
        enable_vlm: options?.enableVlm ?? true,
      }),
    });
  }

  async inspectVideo(
    videoPath: string,
    options?: { sampleFps?: number; maxFrames?: number }
  ): Promise<VideoQualityDecision> {
    return this.request<VideoQualityDecision>("/api/inspector/video", {
      method: "POST",
      body: JSON.stringify({
        video_path: videoPath,
        sample_fps: options?.sampleFps ?? 2.0,
        max_frames: options?.maxFrames ?? 120,
      }),
    });
  }

  async repairImage(
    imagePath: string,
    prompt?: string,
    decision?: QualityDecision
  ): Promise<ImageRepairResponse> {
    return this.request<ImageRepairResponse>("/api/inspector/repair/image", {
      method: "POST",
      body: JSON.stringify({
        image_path: imagePath,
        prompt,
        decision,
      }),
    });
  }

  async repairVideo(
    videoPath: string,
    decision?: VideoQualityDecision
  ): Promise<VideoRepairResponse> {
    return this.request<VideoRepairResponse>("/api/inspector/repair/video", {
      method: "POST",
      body: JSON.stringify({
        video_path: videoPath,
        decision,
      }),
    });
  }

  // --- Studio Team (manager surface). Keys are write-only: no response carries one, `has_key` is the only trace. ---

  teamBriefs(): Promise<TeamBriefRow[]> { return this.request<TeamBriefRow[]>("/api/team/briefs"); }
  teamBrief(id: string): Promise<TeamBriefBoard> { return this.request<TeamBriefBoard>(`/api/team/briefs/${encodeURIComponent(id)}`); }
  teamSubmitBrief(body: { channel_id: string; topic: string; brief?: string; budget_usd?: number; length_s?: number }): Promise<{ id: string; status: string; job_id: string | null }> {
    return this.request("/api/team/briefs", { method: "POST", body: JSON.stringify({ format: "short_stickman", ...body }) });
  }
  teamRedo(briefId: string, stage: string, note?: string): Promise<{ id: string; reset_stages: number }> {
    return this.request(`/api/team/briefs/${encodeURIComponent(briefId)}/redo`, { method: "POST", body: JSON.stringify({ stage, client: "desktop", note: note || "redo requested" }) });
  }
  teamUploadPrivate(briefId: string): Promise<{ video_id: string | null; privacy: string }> {
    return this.request(`/api/team/briefs/${encodeURIComponent(briefId)}/upload-private`, { method: "POST", body: JSON.stringify({ client: "desktop", confirm: true }) });
  }
  teamInbox(state: string = "pending"): Promise<TeamCardSummary[]> { return this.request<TeamCardSummary[]>(`/api/team/inbox?state=${encodeURIComponent(state)}`); }
  teamCard(id: number): Promise<TeamCard> { return this.request<TeamCard>(`/api/team/inbox/${id}`); }
  teamDecide(id: number, decision: "approved" | "rejected" | "redo", ownerStatement?: string, note?: string): Promise<TeamCard> {
    return this.request<TeamCard>(`/api/team/inbox/${id}/decide`, { method: "POST", body: JSON.stringify({ decision, client: "desktop", owner_statement: ownerStatement || undefined, note: note || undefined }) });
  }
  teamOverride(id: number, gateIds: string[], reason: string): Promise<TeamCard> {
    return this.request<TeamCard>(`/api/team/inbox/${id}/override`, { method: "POST", body: JSON.stringify({ gate_ids: gateIds, reason, client: "desktop" }) });
  }
  teamAgents(): Promise<TeamAgentRow[]> { return this.request<TeamAgentRow[]>("/api/team/agents"); }
  teamBudget(): Promise<TeamBudget> { return this.request<TeamBudget>("/api/team/budget"); }
  teamChannels(): Promise<TeamChannel[]> { return this.request<TeamChannel[]>("/api/team/channels"); }
  teamProviders(): Promise<TeamProvider[]> { return this.request<TeamProvider[]>("/api/team/providers"); }
  teamPutProvider(id: string, body: { kind: string; endpoint: string; models: string[]; local: boolean; api_key?: string }): Promise<TeamProvider> {
    return this.request<TeamProvider>(`/api/team/providers/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(body) });
  }
  teamTestProvider(id: string): Promise<{ ok: boolean; latency_ms: number; error: string | null }> {
    return this.request(`/api/team/providers/${encodeURIComponent(id)}/test`, { method: "POST", body: "{}" });
  }
  teamSdkKeyStatus(): Promise<{ has_key: boolean }> { return this.request<{ has_key: boolean }>("/api/team/sdk-key"); }
  teamPutSdkKey(apiKey: string): Promise<{ has_key: boolean }> {
    return this.request<{ has_key: boolean }>("/api/team/sdk-key", { method: "PUT", body: JSON.stringify({ api_key: apiKey }) });
  }
  teamDeleteSdkKey(): Promise<{ has_key: boolean }> { return this.request<{ has_key: boolean }>("/api/team/sdk-key", { method: "DELETE" }); }
  teamSettings(): Promise<{ agy_enabled: boolean }> { return this.request<{ agy_enabled: boolean }>("/api/team/settings"); }
  teamPutSettings(agyEnabled: boolean): Promise<{ agy_enabled: boolean }> {
    return this.request<{ agy_enabled: boolean }>("/api/team/settings", { method: "PUT", body: JSON.stringify({ agy_enabled: agyEnabled }) });
  }
  teamCrews(): Promise<Array<{ crew_id: string; roles: string[] }>> {
    return this.request<Array<{ crew_id: string; roles: string[] }>>("/api/team/crews");
  }
  teamProfiles(crew?: string): Promise<TeamProfile[]> {
    const q = crew ? `?crew=${encodeURIComponent(crew)}` : "";
    return this.request<TeamProfile[]>(`/api/team/profiles${q}`);
  }
  teamPutProfile(profile: TeamProfile): Promise<TeamProfile> {
    return this.request<TeamProfile>(`/api/team/profiles/${encodeURIComponent(profile.agent_id)}`, { method: "PUT", body: JSON.stringify(profile) });
  }
  teamProduceViral(body: ViralProductionRequest): Promise<ViralLaunchResponse> {
    return this.request<ViralLaunchResponse>("/api/team/autonomous/produce", { method: "POST", body: JSON.stringify(body) });
  }
  teamViralDialogue(briefId: string): Promise<ViralDialogueResponse> {
    return this.request<ViralDialogueResponse>(`/api/team/autonomous/${encodeURIComponent(briefId)}/dialogue`);
  }
  teamFrontierStatus(): Promise<FrontierStatusResponse> {
    return this.request<FrontierStatusResponse>("/api/team/autonomous/frontier-status");
  }

  // --- 2D Game Studio ---

  gameStudioCrew(): Promise<GameStudioCrewResponse> {
    return this.request<GameStudioCrewResponse>("/api/game-studio/crew");
  }
  gameStudioProjects(): Promise<GameStudioProject[]> {
    return this.request<GameStudioProject[]>("/api/game-studio/projects");
  }
  gameStudioCreateProject(body: {
    title: string; target_dir?: string; genre?: string; theme?: string;
    style_preset?: string; platforms?: string[]; monetization?: string; seed_brief?: string;
  }): Promise<GameStudioProject> {
    return this.request<GameStudioProject>("/api/game-studio/projects", { method: "POST", body: JSON.stringify(body) });
  }
  gameStudioProject(projectId: string): Promise<GameStudioProjectDetail> {
    return this.request<GameStudioProjectDetail>(`/api/game-studio/projects/${encodeURIComponent(projectId)}`);
  }
  gameStudioLaunch(projectId: string, body: { prefer_frontier?: boolean; budget_usd?: number } = {}): Promise<{ work_order_id: string; job_id: string | null; project_id: string; template: string }> {
    return this.request(`/api/game-studio/projects/${encodeURIComponent(projectId)}/launch`, { method: "POST", body: JSON.stringify(body) });
  }
  gameStudioOpenEditor(projectId: string): Promise<{ launched: boolean; pid: number; project_dir: string }> {
    return this.request(`/api/game-studio/projects/${encodeURIComponent(projectId)}/open-editor`, { method: "POST", body: "{}" });
  }
  gameStudioVerify(projectId: string): Promise<{ ok: boolean; parse: GameCheckResult; gut: GameCheckResult; toolkit: GameCheckResult }> {
    return this.request(`/api/game-studio/projects/${encodeURIComponent(projectId)}/verify`, { method: "POST", body: "{}" });
  }
  gameStudioPrompts(params: { q?: string; category?: string; genre?: string } = {}): Promise<{ categories: string[]; templates: GamePromptTemplate[] }> {
    const qs = new URLSearchParams();
    if (params.q) qs.set("q", params.q);
    if (params.category) qs.set("category", params.category);
    if (params.genre) qs.set("genre", params.genre);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return this.request(`/api/game-studio/prompts${suffix}`);
  }
  gameStudioPromptDetail(slugOrId: string): Promise<GamePromptTemplate> {
    return this.request<GamePromptTemplate>(`/api/game-studio/prompts/${encodeURIComponent(slugOrId)}`);
  }
  gameStudioSavePrompt(body: {
    slug: string; title: string; category: string; prompt_text: string;
    genre?: string; style_preset?: string; negative_prompt?: string; notes?: string;
    approved?: boolean; activate?: boolean;
  }): Promise<GamePromptTemplate> {
    return this.request<GamePromptTemplate>("/api/game-studio/prompts", { method: "POST", body: JSON.stringify(body) });
  }
  gameStudioApprovePrompt(slugOrId: string, version: number, activate: boolean = true): Promise<GamePromptTemplate> {
    return this.request<GamePromptTemplate>(`/api/game-studio/prompts/${encodeURIComponent(slugOrId)}/approve`, {
      method: "POST",
      body: JSON.stringify({ version, activate }),
    });
  }
  gameStudioLineage(projectId?: string): Promise<GameAssetLineage[]> {
    const q = projectId ? `?project_id=${encodeURIComponent(projectId)}` : "";
    return this.request<GameAssetLineage[]>(`/api/game-studio/lineage${q}`);
  }
  gameStudioScreenshotUrl(projectId: string, filename: string): string {
    return this.resourceUrl(`/api/game-studio/projects/${encodeURIComponent(projectId)}/screenshots/${encodeURIComponent(filename)}`);
  }
  gameStudioAssets(projectId: string, qaStatus?: string): Promise<GameAssetLineage[]> {
    const q = qaStatus ? `?qa_status=${encodeURIComponent(qaStatus)}` : "";
    return this.request<GameAssetLineage[]>(`/api/game-studio/projects/${encodeURIComponent(projectId)}/assets${q}`);
  }
  gameStudioStageAsset(projectId: string, body: {
    asset_kind: "sprite" | "tileset" | "parallax" | "bgm";
    prompt: string; target_rel_path: string; style?: string; seed?: number; template_id?: string; bpm?: number; duration_sec?: number;
  }): Promise<GameAssetLineage> {
    return this.request<GameAssetLineage>(`/api/game-studio/projects/${encodeURIComponent(projectId)}/assets/generate`, {
      method: "POST", body: JSON.stringify(body),
    });
  }
  gameStudioDecideAsset(lineageId: string, body: {
    decision: "accept" | "reject"; reason?: string; target_rel_path?: string;
    improved_prompt?: string; save_prompt_slug?: string; run_diagnosis?: boolean;
  }): Promise<{ asset: GameAssetLineage; diagnosis: { findings: string[]; suggestions: string[]; metrics: Record<string, unknown> } | null }> {
    return this.request(`/api/game-studio/assets/${encodeURIComponent(lineageId)}/decide`, {
      method: "POST", body: JSON.stringify(body),
    });
  }
  gameStudioAssetFileUrl(projectId: string, assetPath: string): string {
    return this.resourceUrl(`/api/game-studio/projects/${encodeURIComponent(projectId)}/asset-file?path=${encodeURIComponent(assetPath)}`);
  }

  // --- AI Studio Profiles & Scoped Chat ---

  aiStudioProfiles(): Promise<{ active_profile_id: string; profiles: AiStudioProfile[] }> {
    return this.request("/api/ai-studio/profiles");
  }
  aiStudioCreateProfile(body: {
    name: string; description?: string; crew_id?: "game_studio" | "video_crew" | "none";
    default_template?: string; default_provider?: string; system_instructions?: string; activate?: boolean;
  }): Promise<{ profile: AiStudioProfile; active_profile_id: string }> {
    return this.request("/api/ai-studio/profiles", { method: "POST", body: JSON.stringify(body) });
  }
  aiStudioUpdateProfile(profileId: string, body: {
    name?: string; description?: string; crew_id?: "game_studio" | "video_crew" | "none";
    default_template?: string; default_provider?: string; system_instructions?: string;
  }): Promise<AiStudioProfile> {
    return this.request<AiStudioProfile>(`/api/ai-studio/profiles/${encodeURIComponent(profileId)}`, {
      method: "PUT", body: JSON.stringify(body),
    });
  }
  aiStudioActivateProfile(profileId: string): Promise<{ profile: AiStudioProfile; active_profile_id: string }> {
    return this.request(`/api/ai-studio/profiles/${encodeURIComponent(profileId)}/activate`, { method: "POST", body: "{}" });
  }
  aiStudioDeleteProfile(profileId: string): Promise<{ deleted: boolean; active_profile_id: string }> {
    return this.request(`/api/ai-studio/profiles/${encodeURIComponent(profileId)}`, { method: "DELETE" });
  }
  chatThreads(projectId: string): Promise<{ threads: ChatThreadRow[] }> {
    return this.request(`/api/chat/threads?project_id=${encodeURIComponent(projectId)}`);
  }
  chatCreateThread(body: { title: string; project_id: string; active_provider: string; objective?: string }): Promise<{ thread: ChatThreadRow }> {
    return this.request("/api/chat/threads", { method: "POST", body: JSON.stringify(body) });
  }
  chatThread(threadId: string): Promise<{ thread: ChatThreadRow; turns: ChatTurnRow[]; decisions: Array<{ id: string; title: string; detail: string; kind: string }> }> {
    return this.request(`/api/chat/threads/${encodeURIComponent(threadId)}`);
  }
  chatDeleteThread(threadId: string): Promise<{ deleted: boolean; thread_id: string }> {
    return this.request(`/api/chat/threads/${encodeURIComponent(threadId)}`, { method: "DELETE" });
  }
  chatSendMessage(threadId: string, body: { prompt: string; provider_id?: string; modality?: string }): Promise<Record<string, unknown>> {
    return this.request(`/api/chat/threads/${encodeURIComponent(threadId)}/send`, { method: "POST", body: JSON.stringify(body) });
  }
  chatSearchMemory(q: string, projectId: string): Promise<{ results: Array<{ seq: number; thread_id: string; provider_id: string; role: string; content: string }> }> {
    return this.request(`/api/chat/search?q=${encodeURIComponent(q)}&project_id=${encodeURIComponent(projectId)}`);
  }
}

export interface MotionBankStatusResponse {
  status: string;
  storage_dir: string;
  dwpose_ready: boolean;
  dwpose_providers: string[];
  motion_count: number;
  synthetic_count: number;
  manifest: Array<{ id: string; name: string; filename: string; size_bytes: number; url: string }>;
}

export interface MotionRights {
  status: string;
  license_type?: string;
  license_url?: string;
  holder?: string;
  permission_notes?: string;
}

export interface MotionIngestResponse {
  source_uri: string;
  source_type: string;
  local_path: string;
  sha256: string;
  title: string;
  duration_sec: number;
  width: number;
  height: number;
  fps: number;
  has_audio: boolean;
}

export interface MotionSegmentResponse {
  segment_id: string;
  start_sec: number;
  end_sec: number;
  duration_sec: number;
  fps: number;
  frame_count: number;
  score: number;
}

export interface MotionRecordResponse {
  id: string;
  source_uri: string;
  action_title: string;
  action_summary: string;
  action_tags: string[];
  duration_sec: number;
  fps: number;
  frame_count: number;
  resolution: [number, number];
  actor_track_id: number;
  keypoints_path: string;
  control_video_path: string;
  preview_video_path?: string | null;
  thumbnail_path?: string | null;
  created_at: number;
  metadata?: Record<string, any>;
}

export interface GenerateChoreographyResponse {
  prompt: string;
  frame_count: number;
  fps: number;
  duration_sec: number;
  control_video_path?: string | null;
  control_video_url?: string | null;
  poses: Array<{
    frame_index: number;
    timestamp_sec: number;
    body: Array<[number, number, number]>;
    left_hand?: Array<[number, number, number]> | null;
    right_hand?: Array<[number, number, number]> | null;
    face?: Array<[number, number, number]> | null;
    bbox?: [number, number, number, number] | null;
  }>;
}


export interface CapabilityCheckResponse {
  name: string;
  category: "model" | "vision" | "audio" | "hardware" | "tool";
  status: "ok" | "warning" | "error";
  available: boolean;
  details: string;
  recommendation?: string | null;
}

export interface ProductionReadinessReportResponse {
  ready: boolean;
  all_ok: boolean;
  summary: string;
  recommendations: string[];
  checks: Record<string, CapabilityCheckResponse>;
}

export interface ReelAutoCutApiRequest {
  input_video_path: string;
  output_path?: string;
  hook_text?: string;
  transcript?: string;
  audio_path?: string;
  shot_cuts?: number[];
  burn_subtitles?: boolean;
  target_duration?: number;
  reframing_mode?: "shot_stable" | "smooth_pan" | "center";
  title?: string;
  tags?: string;
}

export interface ReelAutoCutApiResponse {
  success: boolean;
  output_video_path: string;
  duration_sec: number;
  aspect_ratio: string;
  resolution: number[];
  publish_meta_path: string;
  subtitles_ass_path?: string;
  crop_filter_expr: string;
  message: string;
}

export interface PreviewReframingRequest {
  video_path: string;
  shot_cuts?: number[];
  reframing_mode?: "shot_stable" | "smooth_pan" | "center";
}

export interface PreviewReframingResponse {
  source_width: number;
  source_height: number;
  crop_width: number;
  crop_height: number;
  target_width: number;
  target_height: number;
  ffmpeg_filter: string;
  crop_expression: string;
  shot_crops: Array<{
    shot_index: number;
    start_t: number;
    end_t: number;
    crop_x: number;
  }>;
}

export interface GenerateSubtitlesRequest {
  transcript: string;
  hook?: string;
  audio_path?: string;
  duration_sec?: number;
}

export interface GenerateSubtitlesResponse {
  ass_content: string;
  word_count: number;
}

export interface FaceVerificationReportResponse {
  success: boolean;
  matched: boolean;
  similarity: number;
  status: "match" | "plausible" | "drift" | "no_face_detected";
  reference_detected: boolean;
  generated_detected: boolean;
  message: string;
}


export interface ChronoFlowStoryboardAssembleRequest {
  scenes: Array<Record<string, any>>;
  title?: string;
  target_width?: number;
  target_height?: number;
  fps?: number;
  approved_only?: boolean;
  create_sound_plan?: boolean;
}

export interface ChronoFlowStoryboardAssembleResponse {
  success: boolean;
  master_video: string;
  filename: string;
  duration: number;
  fps: number;
  width: number;
  height: number;
  shot_count: number;
  sound_plan_id: string | null;
}


export interface AudioLibraryFileItem {
  name: string;
  path: string;
  size: number;
}

export interface AudioCatalogSearchResult {
  id: string;
  name: string;
  type: string;
  duration_sec: number;
  file_url: string;
  license: string;
  source: string;
}

export interface AudioStudioPlanResponse {
  id: string;
  video_path: string;
  fps: number;
  duration: number;
  tracks: any[];
  cues: any[];
  version: number;
}

export interface AudioRemediation {
  id: string;
  cue_id: string;
  action: "hpf" | "lpf" | "ducking" | "pan" | "gain";
  value: number;
  reason: string;
}

export interface AudioCritiqueIssue {
  id: string;
  cue_id: string;
  track: string;
  rule: string;
  severity: "error" | "warn" | "info";
  message: string;
  remediation?: AudioRemediation;
}

export interface AudioCritiqueReportResponse {
  plan_id: string;
  overall_quality_score: number;
  spectral_balance: Record<string, { sub_ratio: number; mud_ratio: number; presence_ratio: number; harsh_ratio: number; air_ratio: number }>;
  issues: AudioCritiqueIssue[];
  remediations: AudioRemediation[];
}

export interface QwenVoiceProfile {
  id: string;
  name: string;
  filename: string;
  is_custom: boolean;
  gender: string;
  timbre: string;
  ref_text: string;
  duration_s: number;
  sample_url: string;
}

export interface VoiceCloneUploadParams {
  file: File | Blob;
  name: string;
  transcript?: string;
  gender?: string;
  description?: string;
}

export interface VoiceTestRequest {
  voice: string;
  text: string;
  language?: string;
}

export interface VoiceTestResponse {
  success: boolean;
  voice: string;
  text: string;
  duration_s: number;
  sample_rate: number;
  file_url: string;
  file_path: string;
}

export interface VoicesResponse {
  voices: Record<string, string[]>;
  providers: Record<string, { ok: boolean; reason?: string }>;
  qwen3_profiles: QwenVoiceProfile[];
}

// --- Studio Team types ---
export interface TeamBriefRow { id: string; channel_id: string; template: string; status: string; topic: string | null; progress: string; created_at: number }
export interface TeamStage { key: string; role: string; status: string; attempts: number; error: string | null; result: unknown }
export interface TeamBriefBoard {
  id: string; channel_id: string; template: string; status: string; error: string | null; topic: string | null; spec_slug: string | null;
  progress: string; budget_usd: number | null; stages: TeamStage[]; cards: Array<{ id: number; kind: string; state: string; title: string }>;
}
export interface TeamCardSummary {
  id: number; kind: string; title: string; state: string; work_order_id: string | null; requires_human_prompt: boolean; requested_by: string;
  created_at: number; decision_source: string | null; blockers: string[]; ready_effective: boolean;
}
export interface TeamGate { gate_id: string; status: string; summary: string; redo?: Array<{ role: string; what: string }>; not_verified?: string[] }
export interface TeamCard extends TeamCardSummary {
  payload: { gates?: TeamGate[]; overrides?: Array<{ gate_id: string; reason: string; source: string }>; models?: Array<{ model_id: string; name: string; status: string; note: string }>; question?: string; video?: string; verdict?: string; [key: string]: unknown };
  owner_statement: string | null; note: string | null;
}
export interface TeamAgentRow { role: string; title: string; job: string; tier: string; brain: { backend: string; model: string } | null; allow_cloud: boolean; calls: number; tokens: number; cost_usd: string; last_activity: number | null }
export interface TeamBudget {
  summary: { calls: number; tokens_in: number; tokens_out: number; cost_usd: string; frontier_share: number; by_tier: Record<string, number> };
  by_role: Record<string, { tokens: number; calls: number; cost_usd: string }>;
  finished_videos: number; tokens_per_finished_video: number | null; baseline: { status: string; [key: string]: unknown };
}
export interface TeamChannel { id: string; name: string; connected: boolean; configured: boolean; profile: { look: string; format_targets: string[]; default_privacy: string } }
export interface TeamProvider { provider_id: string; kind: string; endpoint: string; models: string[]; local: boolean; has_key: boolean }
export interface TeamProfile { agent_id: string; tier: number; targets: Array<{ backend: string; model: string; provider_id?: string | null }>; escalation: unknown[]; allow_cloud: boolean; max_tokens: number; budget_usd: string | null }
export interface ViralProductionRequest {
  prompt: string; channel_id?: string; format_mode?: "reel" | "full" | "both"; length_s?: number; visual_style?: string;
  prefer_frontier?: boolean; preferred_web_provider?: string; use_frontier_media?: boolean; avoid_local_gpu?: boolean; budget_usd?: number;
}
export interface ViralLaunchResponse {
  id: string; channel_id: string; spec_slug: string; job_id: string | null;
  template: string; prefer_frontier: boolean; status: string;
}
export interface ViralDialogueMessage {
  id: number; ts: number; kind: string; sender: string; recipient: string;
  stage_key: string | null; subject: string; body: unknown;
}
export interface ViralDialogueResponse {
  work_order_id: string; channel_id: string; template: string; status: string; error: string | null;
  prompt: string | null; spec_slug: string | null; prefer_frontier: boolean;
  stages: TeamStage[]; messages: ViralDialogueMessage[];
  trending_concept: Record<string, any> | null; concept_summary: Record<string, any> | null;
  review_summary: Record<string, any> | null; packaging_summary: Record<string, any> | null;
}
export interface FrontierStatusResponse {
  frontier: {
    browser_bridge_active: boolean; open_web_portals: string[];
    cloud_gateways: Array<{ provider_id: string; kind: string; models: string[]; has_key: boolean }>;
    sdk_configured: boolean; agy_enabled: boolean; ready: boolean;
  };
  local_gpu: { backend: string; model: string; ready: boolean };
}

// --- 2D Game Studio types ---
export interface GameStudioRole {
  role: string; title: string; job: string; tier: string; max_steps: number | null;
  tools: string[]; handoff_to: string[]; allow_cloud: boolean;
  brain: { backend: string; model: string } | null;
}
export interface GameStudioCrewResponse { crew_id: string; roles: GameStudioRole[] }
export interface GameStudioProject {
  id: string; title: string; slug: string; root_dir: string; genre: string; theme: string;
  style_preset: string; platforms: string[]; monetization: string; toolkit_source: string;
  seed_brief: string; latest_work_order_id: string | null; status: string; created_at: number; updated_at: number;
}
export interface GameCheckResult { ok: boolean; returncode: number; duration_ms: number; stdout: string; stderr: string }
export interface GameStudioProjectDetail {
  project: GameStudioProject;
  files: string[];
  screenshots: string[];
  work_order: { id: string; status: string; error: string | null; stages: TeamStage[] } | null;
  messages: ViralDialogueMessage[];
  stage_reports: Record<string, unknown>;
}
export interface GamePromptVersion {
  id: number; template_id: string; version: number; prompt_text: string;
  negative_prompt: string; system_prompt: string; default_params: Record<string, unknown>;
  notes: string; approved: boolean; created_by: string; created_at: number;
}
export interface GamePromptTemplate {
  id: string; slug: string; title: string; category: string; description: string;
  genre: string; style_preset: string; variables: string[]; tags: string[];
  active_version: number; active: GamePromptVersion | null; version_count: number;
  versions?: GamePromptVersion[]; created_at: number; updated_at: number;
}
export interface GameAssetLineage {
  id: string; project_id: string; work_order_id: string | null; stage_key: string | null;
  role_id: string; asset_path: string; asset_kind: string; template_id: string | null;
  template_version: number | null; rendered_prompt: string; negative_prompt: string;
  backend: string; model: string; seed: number | null; params: Record<string, unknown>;
  qa_status: string; approved_by_owner: boolean; created_at: number;
}
export interface AiStudioProfile {
  id: string; name: string; description: string; crew_id: "game_studio" | "video_crew" | "none";
  default_template: string; chat_scope_id: string; default_provider: string;
  system_instructions: string; is_builtin: boolean; is_active: boolean;
  created_at: number; updated_at: number;
}
export interface ChatThreadRow {
  id: string; project_id: string; title: string; active_provider: string;
  status: string; created_at: string; updated_at: string;
}
export interface ChatTurnRow {
  id: string; seq: number; role: string; provider_id: string; model_label: string;
  content: string; status: string; created_at: string;
}

export const api = new PanelFlowApiClient();

export interface DefectRecord {
  defect_id: string;
  category: string;
  bbox?: [number, number, number, number];
  confidence: number;
  severity: "minor" | "moderate" | "severe";
  evidence: string;
  recommended_action: "inpaint" | "redraw" | "manual";
  tile: string;
  details: Record<string, any>;
}

export interface TemporalDefectRecord {
  defect_id: string;
  category: string;
  start_sec: number;
  end_sec: number;
  frame_indices: number[];
  confidence: number;
  severity: "minor" | "moderate" | "severe";
  evidence: string;
  recommended_action: "inpaint" | "redraw" | "manual";
  details: Record<string, any>;
}

export interface QualityDecision {
  overall_score: number;
  status: "PASS" | "RETRY" | "MANUAL_REVIEW";
  clean: boolean;
  defects: DefectRecord[];
  people_detected?: number;
  faces_detected: number;
  hands_detected?: number;
  summary: string;
  seconds: number;
  timestamp: number;
  metadata: Record<string, any>;
}

export interface VideoQualityDecision {
  overall_score: number;
  status: "PASS" | "RETRY" | "MANUAL_REVIEW";
  clean: boolean;
  defects: TemporalDefectRecord[];
  duration_sec: number;
  total_frames: number;
  fps: number;
  shots_detected: number;
  summary: string;
  seconds: number;
  timestamp: number;
  metadata: Record<string, any>;
}

export interface InspectorHealthResponse {
  status: "ready" | "degraded";
  models: Record<string, boolean>;
  ollama_ready: boolean;
  licensing: {
    cv_models: string;
    inpaint_checkpoint: string;
    commercial_cleared: boolean;
  };
  vram_usage: string;
}

export interface ImageRepairResponse {
  repaired_image_path: string;
  original_image_path: string;
  revalidated_decision: QualityDecision;
  attempts: number;
  actions_taken: string[];
  success: boolean;
}

export interface VideoRepairResponse {
  repaired_video_path: string;
  revalidated_decision: VideoQualityDecision;
  metadata: Record<string, any>;
}



