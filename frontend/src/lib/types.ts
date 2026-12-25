export type JobStatus =
  | 'DRAFT'
  | 'IMPORTING'
  | 'SCANNING_CAST'
  | 'WAITING_CAST_PICK'
  | 'QUEUED'
  | 'PACKAGING'
  | 'PACKAGED'
  | 'UPLOADING_MUSE'
  | 'SENT_TO_MUSE'
  | 'RENDERING_PREVIEW'
  | 'WAITING_PREVIEW_APPROVAL'
  | 'RENDERING_FULL'
  | 'POST_PROCESSING'
  | 'NEEDS_USER_ACTION'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED';

export type SwapScope = 'full' | 'face' | 'makeup';

export interface Character {
  id: string;
  name: string;
  image_path: string;
  image_hash: string;
  description: string;
  tags: string[];
  default_scope: SwapScope;
  created_at: string;
}

export interface MuseAccount {
  id: string;
  name: string;
  profile_dir: string;
  base_url: string;
  is_default: boolean;
  last_login_check: string | null;
  status: string;
  notes: string;
  created_at: string;
}

export interface CastMapping {
  source_id?: string | null;
  source_desc: string;
  character_id: string;
  scope: SwapScope;
}

export interface JobOptions {
  remove_watermark: boolean;
  trim_douyin_outro: boolean;
  ai_engine?: 'auto' | 'agy' | 'openai_compat' | 'gemini' | null;
  agy_model?: string | null;
  agy_effort?: string | null;
  extra_notes: string;
}

export interface ScanCandidate {
  id: string;
  label: string;
  first_seen: string;
  features: string;
  thumb_path?: string;
}

export interface ScanResult {
  summary?: string;
  duration?: number;
  has_douyin_outro?: boolean;
  douyin_outro_start_sec?: number | null;
  watermarks?: string[];
  candidates: ScanCandidate[];
}

export interface VideoMeta {
  width?: number;
  height?: number;
  fps?: number;
  frames?: number;
  duration?: number;
  video?: string;
  audio?: string[];
  cfr?: boolean;
  size_bytes?: number;
}

export interface Job {
  id: string;
  title: string;
  status: JobStatus;
  mode: 'scan' | 'direct';
  queue_order: number;
  source_type: 'local' | 'url' | 'legacy';
  source_url: string;
  source_video_path: string;
  trimmed_video_path: string;
  thumbnail_path: string;
  video_meta: VideoMeta;
  cast_mappings: CastMapping[];
  options: JobOptions;
  muse_account_id: string | null;
  agy_conversation_id: string | null;
  muse_thread_url: string | null;
  scan_result: ScanResult | null;
  work_dir: string;
  plan_json_path: string;
  zip_path: string;
  zip_size_bytes: number;
  test_segment: string;
  test_keep: number[];
  test_reason: string;
  muse_prompt: string;
  preview_ref_path: string;
  preview_video_path: string;
  swapped_video_path: string;
  comparison_video_path: string;
  qc_report_path: string;
  pending_action_reason: string;
  pending_action_stage: string;
  pending_screenshot_path: string;
  last_error: string;
  is_legacy: boolean;
  created_at: string;
  updated_at: string;
}

export interface JobEvent {
  id: number;
  job_id: string;
  stage: string;
  level: 'info' | 'warning' | 'error';
  message: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface ZipInspect {
  size_bytes: number;
  files: string[];
  start_txt: string;
  timeline: Record<string, unknown>;
  segments: { name: string; content: string; utf16_len: number }[];
  verify?: Record<string, unknown>;
  verify_error?: string;
}

export interface ResolvedAiEngine {
  engine: 'agy' | 'api' | 'none';
  provider?: string;
  available: boolean;
  reason: string;
  agy_bin?: string | null;
}

export interface EnvStatus {
  agy_bin: string | null;
  chrome_exists: boolean;
  chrome_path: string;
  packager_ready: boolean;
  ffmpeg: { available: boolean; mode: string; path?: string; version?: string; error?: string };
  ai_engine_resolved?: ResolvedAiEngine;
}

export interface AgyModelItem {
  id: string;
  label: string;
  family_id: string;
  family_label: string;
  effort: string | null;
}

export interface AgyModelFamily {
  id: string;
  label: string;
  efforts: string[];
  variants: Record<string, { id: string; label: string }>;
  supports_effort: boolean;
}

export interface ResolvedAgyConfig {
  requested_model: string;
  requested_effort: string;
  family_id: string;
  resolved_model: string | null;
  resolved_effort: string | null;
  display_label: string;
  cli_args: string[];
  cli_preview: string;
  warning: string;
}

export interface AgyModelsResponse {
  ok: boolean;
  error: string;
  agy_bin: string | null;
  models: AgyModelItem[];
  families: AgyModelFamily[];
  effort_labels: Record<string, string>;
  resolved_agy?: ResolvedAgyConfig;
}

export interface SettingsResponse {
  values: Record<string, unknown>;
  resolved_agy?: ResolvedAgyConfig;
  env: EnvStatus;
}
