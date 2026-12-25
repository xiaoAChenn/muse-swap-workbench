import React, { useMemo, useState } from 'react';
import {
  ArrowUpRight,
  Trash2,
  Send,
  Film,
  CheckCircle2,
  AlertCircle,
  Sparkles,
  FolderOpen,
  ExternalLink,
} from 'lucide-react';
import type { Character, Job, MuseAccount } from '../lib/types';
import { api, fmtBytes, fmtDuration, mediaUrl } from '../lib/api';
import { PIPELINE_STEPS, STATUS_META } from '../lib/status';

interface JobsBoardProps {
  jobs: Job[];
  characters: Character[];
  accounts: MuseAccount[];
  onSelectJob: (jobId: string) => void;
  onNewJob: () => void;
  onRefresh: () => Promise<void>;
  onToast: (msg: string) => void;
}

type FilterKey = 'ALL' | 'ATTENTION' | 'ACTIVE' | 'PACKAGED' | 'SENT' | 'COMPLETED';

const FILTERS: { key: FilterKey; label: string }[] = [
  { key: 'ALL', label: '全部' },
  { key: 'ATTENTION', label: '待处理' },
  { key: 'ACTIVE', label: '运行·排队' },
  { key: 'PACKAGED', label: '待发 Muse' },
  { key: 'SENT', label: '已发 Muse' },
  { key: 'COMPLETED', label: '已完成' },
];

export const JobsBoard: React.FC<JobsBoardProps> = ({
  jobs,
  characters,
  accounts,
  onSelectJob,
  onNewJob,
  onRefresh,
  onToast,
}) => {
  const [filter, setFilter] = useState<FilterKey>('ALL');
  const [busyId, setBusyId] = useState<string | null>(null);

  const charMap = useMemo(() => {
    const m = new Map<string, Character>();
    characters.forEach((c) => m.set(c.id, c));
    return m;
  }, [characters]);

  const accMap = useMemo(() => {
    const m = new Map<string, MuseAccount>();
    accounts.forEach((a) => m.set(a.id, a));
    return m;
  }, [accounts]);

  const stats = useMemo(() => {
    const attention = jobs.filter((j) =>
      ['NEEDS_USER_ACTION', 'WAITING_CAST_PICK', 'FAILED'].includes(j.status)
    ).length;
    const sent = jobs.filter((j) =>
      ['SENT_TO_MUSE', 'WAITING_PREVIEW_APPROVAL', 'RENDERING_PREVIEW', 'RENDERING_FULL'].includes(j.status)
    ).length;
    const completed = jobs.filter((j) => j.status === 'COMPLETED').length;
    const packaged = jobs.filter((j) => j.status === 'PACKAGED').length;
    return { total: jobs.length, attention, sent, completed, packaged };
  }, [jobs]);

  const filtered = useMemo(() => {
    return jobs.filter((j) => {
      if (filter === 'ALL') return true;
      if (filter === 'ATTENTION')
        return ['NEEDS_USER_ACTION', 'WAITING_CAST_PICK', 'FAILED'].includes(j.status);
      if (filter === 'ACTIVE')
        return ['IMPORTING', 'SCANNING_CAST', 'QUEUED', 'PACKAGING', 'UPLOADING_MUSE', 'POST_PROCESSING'].includes(j.status);
      if (filter === 'PACKAGED') return j.status === 'PACKAGED';
      if (filter === 'SENT')
        return ['SENT_TO_MUSE', 'WAITING_PREVIEW_APPROVAL', 'RENDERING_PREVIEW', 'RENDERING_FULL'].includes(j.status);
      if (filter === 'COMPLETED') return j.status === 'COMPLETED';
      return true;
    });
  }, [jobs, filter]);

  const handleQuickPush = async (e: React.MouseEvent, job: Job) => {
    e.stopPropagation();
    setBusyId(job.id);
    try {
      await api.startJob(job.id, { skip_packaging: true });
      onToast(`已加入队列，正在将「${job.title}」的 ZIP 和提示词发给 Muse`);
      await onRefresh();
    } catch (err) {
      onToast(err instanceof Error ? err.message : '发送失败');
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (e: React.MouseEvent, job: Job) => {
    e.stopPropagation();
    if (!confirm(`确认从工作台移除任务「${job.title}」？（不会删除根目录原始素材文件）`)) return;
    setBusyId(job.id);
    try {
      await api.deleteJob(job.id);
      onToast('已移除任务');
      await onRefresh();
    } catch (err) {
      onToast(err instanceof Error ? err.message : '删除失败');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="flex flex-col gap-3">
      {/* Compact High-Density KPI Strip */}
      <div className="grid grid-cols-2 gap-2.5 md:grid-cols-4 xl:gap-3">
        {[
          { label: '全部任务', value: stats.total, sub: `${stats.packaged} 个待发 Muse`, icon: Film },
          { label: '待我处理', value: stats.attention, sub: '选角 / 登录接管', icon: AlertCircle, highlight: stats.attention > 0 },
          { label: '已发 Muse', value: stats.sent, sub: '在 Muse 页面手动跟进', icon: Send },
          { label: '已交付', value: stats.completed, sub: '替换版 / 对比版', icon: CheckCircle2 },
        ].map(({ label, value, sub, icon: Icon, highlight }) => (
          <div
            key={label}
            className={`glass-card flex items-center justify-between px-3.5 py-3 xl:px-4 ${
              highlight ? 'border-white/32 bg-white/[0.11]' : ''
            }`}
          >
            <div className="min-w-0">
              <div className="text-[11px] text-white/50">{label}</div>
              <div className="mt-0.5 text-[22px] font-semibold tracking-tight tabular-nums text-white/95 md:text-[24px]">
                {value}
              </div>
              <div className="truncate text-[10px] text-white/40">{sub}</div>
            </div>
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[12px] border border-white/15 bg-white/[0.06] text-white/75">
              <Icon className="h-4 w-4" />
            </div>
          </div>
        ))}
      </div>

      {/* Filter Segmented Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="glass-segment overflow-x-auto">
          {FILTERS.map((f) => (
            <button
              key={f.key}
              type="button"
              onClick={() => setFilter(f.key)}
              className={`glass-segment-item whitespace-nowrap ${
                filter === f.key ? 'glass-segment-item-active' : ''
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
        <div className="hidden text-[11px] text-white/45 md:block">
          自动打包并将 ZIP + 提示词发给 Muse 为止 · 后续手动确认 · 可随时上传成片组装对比版
        </div>
      </div>

      {/* Adaptive Responsive Job Cards Grid */}
      {filtered.length === 0 ? (
        <div className="glass-card flex flex-col items-center justify-center gap-3 px-6 py-16 text-center">
          <Sparkles className="h-7 w-7 text-white/35" />
          <div className="text-[14px] font-medium text-white/80">当前筛选下暂无任务</div>
          <div className="max-w-sm text-[12px] text-white/45">
            拖入本地 MP4 或粘贴抖音视频链接，工作台自动完成扫片打包并发送至 Muse。
          </div>
          <button type="button" onClick={onNewJob} className="glass-btn-primary mt-1 px-4 py-2 text-[12px]">
            新建第一个任务
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-[var(--gap-grid)] md:grid-cols-2 xl:grid-cols-3">
          {filtered.map((job) => {
            const meta = STATUS_META[job.status] || { label: job.status, step: 0 };
            const mappedChars = job.cast_mappings
              .map((m) => ({ mapping: m, char: charMap.get(m.character_id) }))
              .filter((x) => x.mapping.source_desc || x.char);
            const firstMapping = job.cast_mappings[0];
            const char = firstMapping ? charMap.get(firstMapping.character_id) : undefined;
            const uniqueChars = Array.from(
              new Map(
                mappedChars
                  .filter((x): x is { mapping: typeof firstMapping; char: Character } => !!x.char)
                  .map((x) => [x.char.id, x.char])
              ).values()
            );
            const acc = job.muse_account_id ? accMap.get(job.muse_account_id) : undefined;
            const v = job.video_meta || {};
            const isSent = ['SENT_TO_MUSE', 'WAITING_PREVIEW_APPROVAL', 'RENDERING_PREVIEW', 'RENDERING_FULL'].includes(job.status);

            return (
              <article
                key={job.id}
                onClick={() => onSelectJob(job.id)}
                className="glass-card glass-card-interactive group flex cursor-pointer flex-col overflow-hidden"
              >
                <div className="relative aspect-video w-full overflow-hidden border-b border-white/10 bg-black/45">
                  {job.thumbnail_path ? (
                    <img
                      src={mediaUrl(job.thumbnail_path)}
                      alt={job.title}
                      className="h-full w-full object-cover opacity-90 transition-transform duration-300 group-hover:scale-[1.025]"
                      loading="lazy"
                    />
                  ) : (
                    <div className="flex h-full w-full items-center justify-center text-white/25">
                      <Film className="h-8 w-8" />
                    </div>
                  )}

                  <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/75 via-transparent to-black/30" />

                  <div className="absolute left-2.5 right-2.5 top-2.5 flex items-center justify-between gap-2">
                    <span className={`glass-pill ${meta.inverted ? 'glass-pill-solid' : 'glass-pill-scrim'}`}>
                      {meta.active && <span className="dot-pulse h-1.5 w-1.5 rounded-full bg-white" />}
                      {meta.label}
                    </span>
                    <div className="flex items-center gap-1">
                      {job.is_legacy && <span className="glass-pill glass-pill-scrim">历史</span>}
                      {job.options?.remove_watermark && <span className="glass-pill glass-pill-scrim">去水印</span>}
                    </div>
                  </div>

                  <div className="absolute bottom-2 left-2.5 right-2.5 flex items-center justify-between text-[11px] text-white/80">
                    <span className="tabular-nums">
                      {v.width && v.height ? `${v.width}×${v.height}` : '待解析'}
                      {v.fps ? ` · ${Math.round(v.fps)}fps` : ''}
                      {v.duration ? ` · ${fmtDuration(v.duration)}` : ''}
                    </span>
                    {job.zip_size_bytes > 0 && (
                      <span className="rounded-md bg-black/55 px-1.5 py-0.5 text-[10px] tabular-nums text-white/85 backdrop-blur-md">
                        ZIP {fmtBytes(job.zip_size_bytes)}
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex flex-1 flex-col gap-2.5 p-[var(--pad-card)]">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <h3 className="truncate text-[14px] font-semibold tracking-tight text-white/95">
                        {job.title}
                      </h3>
                      <p className="mt-0.5 truncate text-[11px] text-white/48">
                        {job.cast_mappings.length > 1
                          ? `共 ${job.cast_mappings.length} 位人物 → ${uniqueChars.map((c) => c.name).join(' / ') || '已绑角色'}`
                          : firstMapping?.source_desc
                            ? `${firstMapping.source_desc} → ${char?.name || '已绑角色'}`
                            : job.source_url || '待配置目标角色'}
                      </p>
                    </div>
                    {uniqueChars.length > 0 && (
                      <div className="flex shrink-0 -space-x-2">
                        {uniqueChars.slice(0, 3).map((c) => (
                          <img
                            key={c.id}
                            src={mediaUrl(c.image_path, false, 128)}
                            alt={c.name}
                            title={c.name}
                            className="h-9 w-9 shrink-0 rounded-[10px] border border-white/25 bg-[#121216] object-cover object-top"
                          />
                        ))}
                      </div>
                    )}
                  </div>

                  {/* 5-step monochrome progress rail */}
                  <div className="flex items-center gap-1" title={`阶段：${PIPELINE_STEPS[meta.step]?.label || ''}`}>
                    {PIPELINE_STEPS.map((st, idx) => (
                      <div
                        key={st.key}
                        className={`h-[3px] flex-1 rounded-full transition-all duration-200 ${
                          idx < meta.step
                            ? 'bg-white/80'
                            : idx === meta.step
                              ? meta.active
                                ? 'dot-pulse bg-white'
                                : job.status === 'COMPLETED'
                                  ? 'bg-white/90'
                                  : 'bg-white/60'
                              : 'bg-white/12'
                        }`}
                      />
                    ))}
                  </div>

                  <div className="mt-auto flex items-center justify-between gap-2 border-t border-white/8 pt-2.5">
                    <div className="min-w-0 truncate text-[10px] text-white/45">
                      {acc?.name || '默认账号'} · {job.test_segment ? `试片 ${job.test_segment}` : '未打包'}
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      {job.status === 'PACKAGED' && job.zip_path && (
                        <button
                          type="button"
                          disabled={busyId === job.id}
                          onClick={(e) => handleQuickPush(e, job)}
                          className="glass-btn-primary px-2.5 py-1 text-[11px]"
                        >
                          <Send className="h-3 w-3" />
                          <span>发给 Muse</span>
                        </button>
                      )}
                      {isSent && job.muse_thread_url && (
                        <a
                          href={job.muse_thread_url}
                          target="_blank"
                          rel="noreferrer"
                          onClick={(e) => e.stopPropagation()}
                          className="glass-btn-primary px-2.5 py-1 text-[11px]"
                        >
                          <ExternalLink className="h-3 w-3" />
                          <span>去 Muse</span>
                        </a>
                      )}
                      {job.status === 'COMPLETED' && job.comparison_video_path && (
                        <span className="glass-pill text-white/80">含对比版</span>
                      )}
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          api.openJobFolder(job.id).catch(() => {});
                        }}
                        className="glass-btn h-7 w-7"
                        title="打开目录"
                      >
                        <FolderOpen className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        disabled={busyId === job.id}
                        onClick={(e) => handleDelete(e, job)}
                        className="glass-btn h-7 w-7 text-white/55 hover:text-white"
                        title="删除任务"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                      <ArrowUpRight className="h-3.5 w-3.5 text-white/40 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-white/90" />
                    </div>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
};
