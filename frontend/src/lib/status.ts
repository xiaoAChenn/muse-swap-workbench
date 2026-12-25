import type { AgyModelFamily, AgyModelsResponse, JobStatus } from './types';

export interface StatusMeta {
  label: string;
  step: number; // 0..4
  active?: boolean;
  attention?: boolean;
  inverted?: boolean;
}

export const PIPELINE_STEPS = [
  { key: 'import', label: '导入' },
  { key: 'cast', label: '选角' },
  { key: 'pack', label: '打包' },
  { key: 'send', label: '发给 Muse' },
  { key: 'done', label: '已完成' },
];

export const STATUS_META: Record<JobStatus, StatusMeta> = {
  DRAFT: { label: '草稿待开始', step: 0 },
  IMPORTING: { label: '解析导入中', step: 0, active: true },
  SCANNING_CAST: { label: '扫片识别中', step: 1, active: true },
  WAITING_CAST_PICK: { label: '待选角色', step: 1, attention: true, inverted: true },
  QUEUED: { label: '队列排队中', step: 2, active: true },
  PACKAGING: { label: 'agy 打包中', step: 2, active: true },
  PACKAGED: { label: 'ZIP 已就绪', step: 3 },
  UPLOADING_MUSE: { label: '发送 Muse 中', step: 3, active: true },
  SENT_TO_MUSE: { label: '已发 Muse', step: 3, inverted: true },
  RENDERING_PREVIEW: { label: '已发 Muse', step: 3, inverted: true },
  WAITING_PREVIEW_APPROVAL: { label: '已发 Muse', step: 3, inverted: true },
  RENDERING_FULL: { label: '已发 Muse', step: 3, inverted: true },
  POST_PROCESSING: { label: '组装对比版', step: 4, active: true },
  NEEDS_USER_ACTION: { label: '需人工接管', step: 3, attention: true, inverted: true },
  COMPLETED: { label: '已完成', step: 4 },
  FAILED: { label: '执行失败', step: 0, attention: true },
  CANCELLED: { label: '已取消', step: 0 },
};

export const SCOPE_LABELS: Record<string, string> = {
  full: '整人换角',
  face: '仅换脸',
  makeup: '仅换妆',
};

export const EFFORT_LABELS: Record<string, string> = {
  none: '关闭 (none)',
  low: '低 (low)',
  medium: '中 (medium)',
  high: '高 (high)',
  xhigh: '超高 (xhigh)',
  max: '极限 (max)',
};

export const DEFAULT_FIRST_PROMPT =
  '请解压附件，先读 00_START.txt、AGENTS.md 和 timeline.json。每次仅用对应 segments 文件正文作生成提示词，原片段与角色图作为媒体输入。先只做指定试片给我确认。我通过后复用试片，在预算内完成余段、质检、返修及交付。遇到拦截或预算不足就停下，报告具体情况。';

export function matchAgyFamily(
  catalog: AgyModelsResponse | null,
  modelId: string
): AgyModelFamily | null {
  if (!catalog?.families?.length || !modelId) return null;
  const byFam = catalog.families.find((f) => f.id === modelId);
  if (byFam) return byFam;
  const byVar = catalog.models.find((m) => m.id === modelId);
  return byVar ? catalog.families.find((f) => f.id === byVar.family_id) || null : null;
}
