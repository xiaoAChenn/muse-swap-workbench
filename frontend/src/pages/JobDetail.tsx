import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowLeft,
  Check,
  Copy,
  Download,
  ExternalLink,
  FolderOpen,
  Layers,
  Play,
  RefreshCw,
  RotateCcw,
  Send,
  Terminal,
  Upload,
  AlertTriangle,
  FileArchive,
  Users,
  X,
} from 'lucide-react';
import type { Character, Job, JobEvent, MuseAccount, SwapScope, ZipInspect } from '../lib/types';
import { api, fmtBytes, fmtDuration, mediaUrl } from '../lib/api';
import { DEFAULT_FIRST_PROMPT, PIPELINE_STEPS, SCOPE_LABELS, STATUS_META } from '../lib/status';

interface CandidateBinding {
  character_id: string;
  scope: SwapScope;
}

interface JobDetailProps {
  jobId: string;
  liveJob: Job | null;
  characters: Character[];
  accounts: MuseAccount[];
  liveEvents: JobEvent[];
  onBack: () => void;
  onRefreshBoard: () => Promise<void>;
  onToast: (msg: string) => void;
}

export const JobDetail: React.FC<JobDetailProps> = ({
  jobId,
  liveJob,
  characters,
  accounts,
  liveEvents,
  onBack,
  onRefreshBoard,
  onToast,
}) => {
  const [job, setJob] = useState<Job | null>(null);
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  // Active focused candidate + independent binding per candidate (empty character_id = not swapped)
  const [activeCandidateId, setActiveCandidateId] = useState<string>('');
  const [candidateBindings, setCandidateBindings] = useState<Record<string, CandidateBinding>>({});
  const bindingsRef = useRef<Record<string, CandidateBinding>>({});
  const [editingCast, setEditingCast] = useState(false);
  const initializedJobIdRef = useRef<string | null>(null);

  // ZIP drawer
  const [zipInspect, setZipInspect] = useState<ZipInspect | null>(null);
  const [showZipModal, setShowZipModal] = useState(false);
  const [activeSegIdx, setActiveSegIdx] = useState(0);

  const logBoxRef = useRef<HTMLDivElement>(null);

  const charMap = useMemo(() => {
    const m = new Map<string, Character>();
    characters.forEach((c) => m.set(c.id, c));
    return m;
  }, [characters]);

  useEffect(() => {
    bindingsRef.current = candidateBindings;
  }, [candidateBindings]);

  const initBindingsFromJob = (j: Job) => {
    const candidates = j.scan_result?.candidates || [];
    if (candidates.length === 0) {
      bindingsRef.current = {};
      setCandidateBindings({});
      setActiveCandidateId('');
      return;
    }
    const existingBySourceId = new Map(
      (j.cast_mappings || [])
        .filter((m) => m.source_id)
        .map((m) => [String(m.source_id), m])
    );
    const next: Record<string, CandidateBinding> = {};
    let firstBoundId = '';
    candidates.forEach((c) => {
      const existing = existingBySourceId.get(String(c.id));
      if (existing?.character_id) {
        if (!firstBoundId) firstBoundId = c.id;
        next[c.id] = {
          character_id: existing.character_id,
          scope: existing.scope || 'full',
        };
      } else {
        next[c.id] = {
          character_id: '',
          scope: 'full',
        };
      }
    });
    bindingsRef.current = next;
    setCandidateBindings(next);
    setActiveCandidateId(firstBoundId || candidates[0].id);
  };

  const load = async (forceInitBindings = false) => {
    try {
      const data = await api.getJob(jobId);
      setJob(data.job);
      setEvents(data.events.slice(-400));
      if (
        forceInitBindings ||
        initializedJobIdRef.current !== data.job.id ||
        (data.job.scan_result?.candidates?.length && Object.keys(bindingsRef.current).length === 0)
      ) {
        initBindingsFromJob(data.job);
        initializedJobIdRef.current = data.job.id;
      }
    } catch (err) {
      onToast(err instanceof Error ? err.message : '加载任务失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setLoading(true);
    setEditingCast(false);
    initializedJobIdRef.current = null;
    bindingsRef.current = {};
    load(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId]);

  useEffect(() => {
    if (!liveJob || liveJob.id !== jobId) return;
    setJob((prev) => (prev === liveJob ? prev : liveJob));
    if (
      liveJob.scan_result?.candidates?.length &&
      Object.keys(bindingsRef.current).length === 0
    ) {
      initBindingsFromJob(liveJob);
      initializedJobIdRef.current = liveJob.id;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [liveJob, jobId]);

  useEffect(() => {
    const mine = liveEvents.filter((e) => e.job_id === jobId);
    if (mine.length === 0) return;
    setEvents((prev) => {
      const seen = new Set(prev.map((x) => x.id));
      const added = mine.filter((x) => !seen.has(x.id));
      if (added.length === 0) return prev;
      return [...prev, ...added].slice(-400);
    });
  }, [liveEvents, jobId]);

  const lastEventId = events[events.length - 1]?.id;

  useEffect(() => {
    if (logBoxRef.current) {
      logBoxRef.current.scrollTop = logBoxRef.current.scrollHeight;
    }
  }, [lastEventId]);

  const runAction = async (fn: () => Promise<unknown>, okMsg: string) => {
    setBusy(true);
    try {
      await fn();
      onToast(okMsg);
      await load();
      await onRefreshBoard();
    } catch (err) {
      onToast(err instanceof Error ? err.message : '操作失败');
    } finally {
      setBusy(false);
    }
  };

  const updateCandidateBinding = (candId: string, patch: Partial<CandidateBinding>) => {
    setCandidateBindings((prev) => ({
      ...prev,
      [candId]: {
        character_id: prev[candId]?.character_id || '',
        scope: prev[candId]?.scope || 'full',
        ...patch,
      },
    }));
  };

  const handlePickCharacterForActive = (charId: string) => {
    if (!activeCandidateId) return;
    const currCharId = candidateBindings[activeCandidateId]?.character_id || '';
    updateCandidateBinding(activeCandidateId, {
      character_id: currCharId === charId ? '' : charId,
    });
  };

  const handleConfirmCastPick = () => {
    if (!job?.scan_result?.candidates) return;
    const chosen = job.scan_result.candidates.filter((c) => !!candidateBindings[c.id]?.character_id);
    if (chosen.length === 0) {
      onToast('请先点击一位原片人物，并在下方为他选择目标替换角色');
      return;
    }
    const mappings = chosen.map((c) => {
      const b = candidateBindings[c.id];
      return {
        source_id: c.id,
        source_desc: `${c.label}（${c.first_seen}，${c.features}）`,
        character_id: b.character_id,
        scope: b.scope || 'full',
      };
    });
    setEditingCast(false);
    runAction(
      () => api.startJob(job.id, { cast_mappings: mappings, skip_packaging: false }),
      `已锁定 ${mappings.length} 位人物选角并加入打包 → 发送至 Muse 队列`
    );
  };

  const handleCopyPrompt = async () => {
    const txt = job?.muse_prompt || DEFAULT_FIRST_PROMPT;
    try {
      await navigator.clipboard.writeText(txt);
      onToast('已复制首轮发送提示词');
    } catch {
      onToast('复制失败，请手动选中复制');
    }
  };

  const handleOpenZip = async () => {
    if (!job) return;
    try {
      const info = await api.inspectZip(job.id);
      setZipInspect(info);
      setActiveSegIdx(0);
      setShowZipModal(true);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '读取 ZIP 失败');
    }
  };

  const handleManualAttach = (kind: 'swapped', file?: File) => {
    if (!job || !file) return;
    runAction(() => api.attachOutput(job.id, kind, file), '已挂载纯净替换版，可一键组装纯净上下对比版');
  };

  if (loading) {
    return <div className="glass-card p-8 text-center text-[13px] text-white/55">加载任务详情…</div>;
  }

  if (!job) {
    return (
      <div className="glass-card flex flex-col items-center gap-3 p-8">
        <div className="text-white/70">未找到该任务</div>
        <button type="button" onClick={onBack} className="glass-btn px-3 py-1.5 text-[12px]">
          返回看板
        </button>
      </div>
    );
  }

  const stMeta = STATUS_META[job.status] || { label: job.status, step: 0 };
  const acc = accounts.find((a) => a.id === job.muse_account_id) || accounts.find((a) => a.is_default);
  const origVideoForCompare = job.trimmed_video_path || job.source_video_path;
  const isSent = ['SENT_TO_MUSE', 'WAITING_PREVIEW_APPROVAL', 'RENDERING_PREVIEW', 'RENDERING_FULL'].includes(job.status);
  const isBusyPipeline = ['IMPORTING', 'SCANNING_CAST', 'QUEUED', 'PACKAGING', 'UPLOADING_MUSE', 'POST_PROCESSING'].includes(job.status);
  const hasCandidates = !!job.scan_result?.candidates?.length;
  const showCastPicker = hasCandidates && (job.status === 'WAITING_CAST_PICK' || editingCast);
  const candidates = job.scan_result?.candidates || [];
  const activeCandidate =
    candidates.find((c) => c.id === activeCandidateId) || candidates[0] || null;
  const activeBinding = activeCandidate
    ? candidateBindings[activeCandidate.id] || { character_id: '', scope: 'full' as SwapScope }
    : null;
  const boundCandidates = candidates.filter((c) => !!candidateBindings[c.id]?.character_id);

  return (
    <div className="flex flex-col gap-3">
      {/* Header Control Bar */}
      <section className="glass-card flex flex-wrap items-center justify-between gap-3 p-[var(--pad-card)]">
        <div className="flex min-w-0 items-center gap-3">
          <button type="button" onClick={onBack} className="glass-btn h-8 w-8 shrink-0">
            <ArrowLeft className="h-4 w-4" />
          </button>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="truncate text-[15px] font-semibold text-white/95">{job.title}</h2>
              <span className={`glass-pill ${stMeta.inverted ? 'glass-pill-solid' : 'text-white/90'}`}>
                {stMeta.active && <span className="dot-pulse h-1.5 w-1.5 rounded-full bg-white" />}
                {stMeta.label}
              </span>
            </div>
            <div className="mt-0.5 truncate text-[11px] tabular-nums text-white/48">
              {job.video_meta?.width ? `${job.video_meta.width}×${job.video_meta.height} · ${Math.round(job.video_meta.fps || 0)}fps · ${fmtDuration(job.video_meta.duration)}` : '视频信息待读取'}
              {' · '}账号：{acc?.name || '未绑定'}
              {job.zip_size_bytes ? ` · ZIP ${fmtBytes(job.zip_size_bytes)}` : ''}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={() => load()} className="glass-btn px-2.5 py-1.5 text-[12px]">
            <RefreshCw className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">刷新</span>
          </button>
          {job.zip_path && (
            <button type="button" onClick={handleOpenZip} className="glass-btn px-2.5 py-1.5 text-[12px]">
              <FileArchive className="h-3.5 w-3.5" />
              <span>看 ZIP 提示词</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => api.openJobFolder(job.id).catch(() => {})}
            className="glass-btn px-2.5 py-1.5 text-[12px]"
          >
            <FolderOpen className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">目录</span>
          </button>
          {job.status === 'PACKAGED' && (
            <button
              type="button"
              disabled={busy}
              onClick={() => runAction(() => api.startJob(job.id, { skip_packaging: true }), '已加入队列：发送 ZIP 与提示词至 Muse')}
              className="glass-btn-primary px-3 py-1.5 text-[12px]"
            >
              <Send className="h-3.5 w-3.5" />
              <span>发给 Muse</span>
            </button>
          )}
          {job.status === 'DRAFT' && job.source_video_path && (
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                job.mode === 'scan'
                  ? runAction(() => api.scanJob(job.id), '已开始自动扫片')
                  : runAction(() => api.startJob(job.id, { skip_packaging: false }), '已加入打包与发送队列')
              }
              className="glass-btn-primary px-3 py-1.5 text-[12px]"
            >
              <Play className="h-3.5 w-3.5" />
              <span>{job.mode === 'scan' ? '开始扫片选人' : '打包并发送到 Muse'}</span>
            </button>
          )}
        </div>
      </section>

      {/* 5-Step Glass Pipeline Rail */}
      <section className="glass-card px-3 py-2.5 md:px-4">
        <div className="grid grid-cols-5 gap-2">
          {PIPELINE_STEPS.map((step, idx) => {
            const done = idx < stMeta.step || job.status === 'COMPLETED';
            const curr = idx === stMeta.step && job.status !== 'COMPLETED';
            return (
              <div key={step.key} className="flex flex-col items-center gap-1">
                <div
                  className={`flex h-6 w-6 items-center justify-center rounded-full border text-[10px] font-semibold transition-all duration-200 ${
                    done
                      ? 'border-white/90 bg-white text-[#09090b]'
                      : curr
                        ? 'border-white/65 bg-white/20 text-white'
                        : 'border-white/12 bg-white/[0.04] text-white/35'
                  }`}
                >
                  {done ? <Check className="h-3 w-3" strokeWidth={3} /> : idx + 1}
                </div>
                <span className={`truncate text-[10px] ${done || curr ? 'text-white/90' : 'text-white/38'}`}>
                  {step.label}
                </span>
              </div>
            );
          })}
        </div>
      </section>

      {/* ── Sent to Muse Handoff Card ── */}
      {isSent && (
        <section className="glass-elevated flex flex-wrap items-center justify-between gap-3 p-4">
          <div className="min-w-0 flex-1">
            <h3 className="text-[14px] font-semibold text-white">已将 ZIP 与首轮提示词发送至 Muse</h3>
            <p className="mt-1 text-[12px] text-white/68">
              自动流程到此结束，后续试片确认、返修与成片下载请直接在 Muse 页面手动操作。下载回纯净替换版后，可在下方手动挂载并一键组装纯净上下对比版。
            </p>
            {job.muse_thread_url && (
              <div className="mt-1.5 truncate text-[11px] text-white/50">{job.muse_thread_url}</div>
            )}
          </div>
          <div className="flex flex-wrap shrink-0 gap-2">
            <button type="button" onClick={handleCopyPrompt} className="glass-btn px-3 py-2 text-[12px]">
              <Copy className="h-3.5 w-3.5" />
              <span>复制提示词</span>
            </button>
            {job.zip_path && (
              <button
                type="button"
                disabled={busy}
                onClick={() => runAction(() => api.startJob(job.id, { skip_packaging: true }), '已重新加入队列发送到新旁聊')}
                className="glass-btn px-3 py-2 text-[12px]"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>重新发送</span>
              </button>
            )}
            {job.muse_thread_url && (
              <a
                href={job.muse_thread_url}
                target="_blank"
                rel="noreferrer"
                className="glass-btn-primary px-4 py-2 text-[12px]"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                <span>打开 Muse 会话</span>
              </a>
            )}
          </div>
        </section>
      )}

      {/* ── Manual Action Required (Login / Captcha) ── */}
      {job.status === 'NEEDS_USER_ACTION' && (
        <section className="glass-elevated flex flex-col gap-3 p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-white" />
              <div>
                <h3 className="text-[14px] font-semibold text-white">需要人工接管</h3>
                <p className="mt-0.5 text-[12px] text-white/75">{job.pending_action_reason || job.last_error}</p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              {acc && (
                <button
                  type="button"
                  onClick={() => api.openAccountBrowser(acc.id).then(() => onToast('已弹出专用 Chrome 窗口'))}
                  className="glass-btn px-3 py-1.5 text-[12px]"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  <span>打开 Chrome 窗口处理</span>
                </button>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={() => runAction(() => api.resumeJob(job.id), '已从断点恢复排队')}
                className="glass-btn-primary px-3 py-1.5 text-[12px]"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>我已处理，继续执行</span>
              </button>
            </div>
          </div>

          {job.pending_screenshot_path && (
            <div className="overflow-hidden rounded-[var(--r-ctrl)] border border-white/15 bg-black/50">
              <img
                src={`${mediaUrl(job.pending_screenshot_path)}&v=${encodeURIComponent(job.updated_at)}`}
                alt="当前页面截图"
                className="max-h-64 w-full object-contain"
              />
            </div>
          )}
        </section>
      )}

      {/* ── Cast Picker after Auto-Scan (Single Active Focus -> Per-Candidate Binding) ── */}
      {showCastPicker && job.scan_result && (
        <section className="glass-elevated flex flex-col gap-3.5 p-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 className="text-[14px] font-semibold text-white">
                {job.status === 'WAITING_CAST_PICK'
                  ? '扫片完成 · 点击某位原片人物高亮，再在下方为他选择替换角色'
                  : '调整选角并重新打包 · 点击某位原片人物切换并选择替换角色'}
              </h3>
              <p className="mt-0.5 text-[12px] text-white/65">{job.scan_result.summary}</p>
              {job.scan_result.watermarks && job.scan_result.watermarks.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {job.scan_result.watermarks.map((w, i) => (
                    <span key={i} className="glass-pill text-white/80">
                      水印：{w}
                    </span>
                  ))}
                  {job.scan_result.has_douyin_outro && (
                    <span className="glass-pill text-white/80">
                      检出抖音片尾（{job.scan_result.douyin_outro_start_sec}s 起）
                    </span>
                  )}
                </div>
              )}
            </div>
            <div className="flex items-center gap-2">
              <span className="glass-pill text-white/85">
                已配置 {boundCandidates.length} / {candidates.length} 位替换
              </span>
              {job.status !== 'WAITING_CAST_PICK' && (
                <button
                  type="button"
                  onClick={() => setEditingCast(false)}
                  className="glass-btn h-7 w-7"
                  title="取消修改"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>

          {/* Step 1: Click one candidate card at a time to focus & configure */}
          <div>
            <div className="mb-1.5 text-[11px] text-white/55">
              第一步：点击要配置的人物（点哪位哪位亮，切到下一位时上一位自动保留已选角色）
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {candidates.map((c) => {
                const isActive = activeCandidate?.id === c.id;
                const binding = candidateBindings[c.id];
                const boundChar = binding?.character_id ? charMap.get(binding.character_id) : undefined;
                return (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => setActiveCandidateId(c.id)}
                    className={`relative flex items-center gap-3 rounded-[var(--r-ctrl)] border p-2.5 text-left transition-all duration-200 ${
                      isActive
                        ? 'border-white bg-white/[0.18] shadow-[0_0_0_1px_rgba(255,255,255,0.65),inset_0_1px_0_rgba(255,255,255,0.45)]'
                        : 'border-white/12 bg-white/[0.03] opacity-78 hover:border-white/30 hover:opacity-100'
                    }`}
                  >
                    {c.thumb_path && (
                      <img
                        src={mediaUrl(c.thumb_path)}
                        alt={c.label}
                        className="h-16 w-22 shrink-0 rounded-[8px] object-cover"
                      />
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <div className="truncate text-[12px] font-semibold text-white">
                          #{c.id} {c.label}
                        </div>
                        {isActive ? (
                          <span className="glass-pill glass-pill-solid shrink-0 px-1.5 py-0.5 text-[10px]">
                            正在配置
                          </span>
                        ) : boundChar ? (
                          <span className="flex h-4.5 w-4.5 shrink-0 items-center justify-center rounded-full bg-white/85 text-[#09090b]">
                            <Check className="h-2.5 w-2.5" strokeWidth={3} />
                          </span>
                        ) : null}
                      </div>
                      <div className="text-[10px] text-white/50">首次出现：{c.first_seen}</div>
                      <div className="line-clamp-2 text-[10px] text-white/60">{c.features}</div>
                      <div className="mt-1.5 flex items-center gap-1.5 text-[10px]">
                        {boundChar ? (
                          <span className="inline-flex max-w-full items-center gap-1 overflow-hidden rounded-full border border-white/25 bg-white/[0.12] px-2 py-0.5 text-white/95">
                            <Check className="h-2.5 w-2.5 shrink-0" strokeWidth={3} />
                            <span className="truncate">
                              {boundChar.name} · {SCOPE_LABELS[binding?.scope || 'full']}
                            </span>
                          </span>
                        ) : (
                          <span className="text-white/40">未替换（保持原样）</span>
                        )}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Step 2: Focused single-candidate target character picker */}
          {activeCandidate && activeBinding && (
            <div className="glass-well flex flex-col gap-3 border-white/25 p-3.5">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex min-w-0 flex-1 items-center gap-2.5">
                  {activeCandidate.thumb_path && (
                    <img
                      src={mediaUrl(activeCandidate.thumb_path)}
                      alt={activeCandidate.label}
                      className="h-10 w-14 shrink-0 rounded-[8px] border border-white/20 object-cover"
                    />
                  )}
                  <div className="min-w-0">
                    <div className="truncate text-[13px] font-semibold text-white">
                      第二步：为「#{activeCandidate.id} {activeCandidate.label}」选择替换角色
                    </div>
                    <div className="truncate text-[11px] text-white/55">
                      {activeBinding.character_id
                        ? `当前已选：${charMap.get(activeBinding.character_id)?.name || activeBinding.character_id}（再次点击或点右侧按钮可取消替换）`
                        : '当前不替换此人；点击下方任意角色五视图即可绑定'}
                    </div>
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-2">
                  <select
                    aria-label="当前人物替换范围"
                    value={activeBinding.scope}
                    onChange={(e) =>
                      updateCandidateBinding(activeCandidate.id, {
                        scope: e.target.value as SwapScope,
                      })
                    }
                    className="glass-input w-auto min-w-[110px] cursor-pointer py-1.5 text-[11px]"
                  >
                    {Object.entries(SCOPE_LABELS).map(([k, v]) => (
                      <option key={k} value={k} className="bg-[#141418]">
                        {v}
                      </option>
                    ))}
                  </select>
                  {activeBinding.character_id && (
                    <button
                      type="button"
                      onClick={() =>
                        updateCandidateBinding(activeCandidate.id, { character_id: '' })
                      }
                      className="glass-btn px-2.5 py-1.5 text-[11px] text-white/75 hover:text-white"
                    >
                      <X className="h-3 w-3" />
                      <span>不替换此人</span>
                    </button>
                  )}
                </div>
              </div>

              {characters.length === 0 ? (
                <div className="text-[11px] text-amber-300/90">
                  角色库暂无可用五视图，请先前往「角色库」上传定妆照
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-6">
                  {characters.map((ch) => {
                    const isPicked = activeBinding.character_id === ch.id;
                    return (
                      <button
                        key={ch.id}
                        type="button"
                        onClick={() => handlePickCharacterForActive(ch.id)}
                        className={`relative overflow-hidden rounded-[10px] border text-left transition-all duration-150 active:scale-[0.98] ${
                          isPicked
                            ? 'border-white bg-white/[0.18] shadow-[0_0_0_1px_rgba(255,255,255,0.6),inset_0_1px_0_rgba(255,255,255,0.45)]'
                            : 'border-white/12 bg-white/[0.03] hover:border-white/30'
                        }`}
                      >
                        <div className="aspect-[16/9] w-full overflow-hidden bg-black/40">
                          <img
                            src={mediaUrl(ch.image_path, false, 360)}
                            alt={ch.name}
                            className="h-full w-full object-cover object-top"
                          />
                        </div>
                        <div className="flex items-center justify-between gap-1 px-2 py-1.5">
                          <span className="truncate text-[11px] text-white/92">{ch.name}</span>
                          {isPicked && (
                            <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-white text-[#09090b]">
                              <Check className="h-2.5 w-2.5" strokeWidth={3} />
                            </span>
                          )}
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* Summary bar + submit */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/10 pt-3">
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              {boundCandidates.length > 0 ? (
                boundCandidates.map((c, idx) => {
                  const b = candidateBindings[c.id];
                  const ch = charMap.get(b?.character_id || '');
                  return (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => setActiveCandidateId(c.id)}
                      className={`glass-pill cursor-pointer transition-colors ${
                        activeCandidate?.id === c.id
                          ? 'glass-pill-solid'
                          : 'text-white/85 hover:border-white/40'
                      }`}
                    >
                      <span>
                        {String.fromCharCode(65 + idx)}: #{c.id} {c.label.slice(0, 8)} → {ch?.name || '未选'}
                      </span>
                    </button>
                  );
                })
              ) : (
                <span className="text-white/48">尚未选择任何替换人物，请点亮上方人物并在角色库中点选定妆照</span>
              )}
            </div>
            <button
              type="button"
              disabled={busy || boundCandidates.length === 0}
              onClick={handleConfirmCastPick}
              className="glass-btn-primary ml-auto px-4 py-2 text-[12px] disabled:opacity-45"
            >
              <Send className="h-3.5 w-3.5" />
              <span>
                {job.status === 'WAITING_CAST_PICK'
                  ? `确认这 ${boundCandidates.length} 位选角并打包发送到 Muse`
                  : `按这 ${boundCandidates.length} 位选角重新打包并发送`}
              </span>
            </button>
          </div>
        </section>
      )}

      {/* ── Current Bound Cast Mappings Summary (when picker is collapsed) ── */}
      {!showCastPicker && (job.cast_mappings.length > 0 || hasCandidates) && (
        <section className="glass-card flex flex-col gap-2.5 p-[var(--pad-card)]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Users className="h-4 w-4 text-white/80" />
              <h3 className="text-[13px] font-semibold text-white/95">
                当前角色映射（共 {job.cast_mappings.length} 位）
              </h3>
            </div>
            {hasCandidates && !isBusyPipeline && (
              <button
                type="button"
                onClick={() => {
                  initBindingsFromJob(job);
                  setEditingCast(true);
                }}
                className="glass-btn px-2.5 py-1 text-[11px]"
              >
                <Users className="h-3 w-3" />
                <span>修改选角 / 多人重打包</span>
              </button>
            )}
          </div>
          {job.cast_mappings.length > 0 ? (
            <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
              {job.cast_mappings.map((m, idx) => {
                const ch = charMap.get(m.character_id);
                return (
                  <div key={`${m.source_id || idx}-${m.character_id}`} className="glass-well flex items-center gap-2.5 p-2.5">
                    {ch?.image_path && (
                      <img
                        src={mediaUrl(ch.image_path, false, 128)}
                        alt={ch.name}
                        className="h-11 w-11 shrink-0 rounded-[8px] border border-white/20 object-cover object-top"
                      />
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <span className="glass-pill text-white/85">角色 {String.fromCharCode(65 + idx)}</span>
                        <span className="truncate text-[12px] font-medium text-white/92">
                          → {ch?.name || m.character_id}
                        </span>
                        <span className="text-[10px] text-white/50">· {SCOPE_LABELS[m.scope] || m.scope}</span>
                      </div>
                      <div className="mt-0.5 truncate text-[10px] text-white/50">
                        原片{m.source_id ? ` #${m.source_id}` : ''}：{m.source_desc}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="text-[11px] text-white/48">尚未绑定替换角色</div>
          )}
        </section>
      )}

      {/* Main Split Grid: Optional Comparison Assembler & Live Log */}
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
        <section className="glass-card flex flex-col gap-3 p-[var(--pad-card)] xl:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-[14px] font-semibold text-white/95">素材与对比版组装（可选）</h3>
              <p className="text-[11px] text-white/48">从 Muse 手动下载替换版 MP4 后上传到此处，可一键拼纯净上下对比版</p>
            </div>
            {job.swapped_video_path && (
              <button
                type="button"
                disabled={busy}
                onClick={() => runAction(() => api.composeComparison(job.id), '已加入队列组装纯净上下对比版')}
                className="glass-btn-primary px-3 py-1.5 text-[12px]"
              >
                <Layers className="h-3.5 w-3.5" />
                <span>{job.comparison_video_path ? '重拼纯净上下对比版' : '组装纯净上下对比版'}</span>
              </button>
            )}
          </div>

          <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
            <div className="glass-well flex flex-col gap-2 p-2.5">
              <div className="flex items-center justify-between text-[11px]">
                <span className="font-medium text-white/85">替换版 MP4（手动上传）</span>
                {job.swapped_video_path && (
                  <a
                    href={mediaUrl(job.swapped_video_path, true)}
                    className="flex items-center gap-1 text-white/70 hover:text-white"
                  >
                    <Download className="h-3 w-3" />
                    <span>下载</span>
                  </a>
                )}
              </div>
              {job.swapped_video_path ? (
                <video
                  src={mediaUrl(job.swapped_video_path)}
                  controls
                  playsInline
                  className="aspect-video w-full rounded-[10px] bg-black"
                />
              ) : (
                <div className="flex aspect-video flex-col items-center justify-center gap-2 rounded-[10px] border border-dashed border-white/12 text-[11px] text-white/40">
                  <span>在 Muse 渲染完成后下载上传</span>
                  <label className="glass-btn cursor-pointer px-2.5 py-1 text-[10px]">
                    <Upload className="h-3 w-3" />
                    <span>上传替换版成片</span>
                    <input
                      type="file"
                      accept="video/*"
                      className="hidden"
                      onChange={(e) => handleManualAttach('swapped', e.target.files?.[0])}
                    />
                  </label>
                </div>
              )}
            </div>

            <div className="glass-well flex flex-col gap-2 p-2.5">
              <div className="flex items-center justify-between text-[11px]">
                <span className="font-medium text-white/85">纯净上下对比版</span>
                {job.comparison_video_path && (
                  <a
                    href={mediaUrl(job.comparison_video_path, true)}
                    className="flex items-center gap-1 text-white/70 hover:text-white"
                  >
                    <Download className="h-3 w-3" />
                    <span>下载</span>
                  </a>
                )}
              </div>
              {job.comparison_video_path ? (
                <video
                  src={mediaUrl(job.comparison_video_path)}
                  controls
                  playsInline
                  className="aspect-video w-full rounded-[10px] bg-black"
                />
              ) : (
                <div className="flex aspect-video items-center justify-center rounded-[10px] border border-dashed border-white/12 px-3 text-center text-[11px] text-white/40">
                  原片在上 · 替换版在下 · 无黑边无文字 · 复用原声
                </div>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {origVideoForCompare && (
              <a
                href={mediaUrl(origVideoForCompare, true)}
                className="glass-btn justify-between px-3 py-2 text-[12px]"
              >
                <span className="truncate">原片{job.trimmed_video_path ? '（已裁片尾）' : ''}</span>
                <Download className="h-3.5 w-3.5 shrink-0" />
              </a>
            )}
            {job.zip_path && (
              <a
                href={mediaUrl(job.zip_path, true)}
                className="glass-btn justify-between px-3 py-2 text-[12px]"
              >
                <span className="truncate">交接 ZIP（{fmtBytes(job.zip_size_bytes)}）</span>
                <Download className="h-3.5 w-3.5 shrink-0" />
              </a>
            )}
          </div>

          {job.last_error && job.status === 'FAILED' && (
            <div className="rounded-[var(--r-ctrl)] border border-white/25 bg-white/[0.08] p-3 text-[12px] text-white/90">
              <div className="mb-1 font-semibold">最近错误</div>
              <div className="whitespace-pre-wrap text-[11px] text-white/70">{job.last_error}</div>
              <button
                type="button"
                disabled={busy}
                onClick={() => runAction(() => api.resumeJob(job.id), '已重新入队尝试恢复')}
                className="glass-btn mt-2 px-3 py-1 text-[11px]"
              >
                <RotateCcw className="h-3 w-3" />
                <span>重试 / 断点继续</span>
              </button>
            </div>
          )}
        </section>

        <section className="glass-card flex flex-col p-[var(--pad-card)] xl:col-span-5">
          <div className="mb-2.5 flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-[13px] font-semibold text-white/92">
              <Terminal className="h-3.5 w-3.5" />
              <span>执行日志</span>
            </div>
            <span className="text-[10px] tabular-nums text-white/45">{events.length} 条记录</span>
          </div>
          <div ref={logBoxRef} className="glass-well h-[300px] overflow-y-auto p-3 font-mono text-[11px] leading-relaxed xl:h-[360px]">
            {events.length === 0 ? (
              <div className="text-white/35">等待任务启动事件…</div>
            ) : (
              events.map((ev) => (
                <div key={ev.id} className="mb-1.5 flex gap-2">
                  <span className="shrink-0 text-white/30">
                    {(ev.created_at || '').slice(11, 19)}
                  </span>
                  <span className="shrink-0 rounded bg-white/[0.08] px-1 text-[10px] text-white/65">
                    {ev.stage}
                  </span>
                  <span
                    className={
                      ev.level === 'error'
                        ? 'text-white underline decoration-white/45'
                        : ev.level === 'warning'
                          ? 'text-white/88'
                          : 'text-white/68'
                    }
                  >
                    {ev.message}
                  </span>
                </div>
              ))
            )}
          </div>
        </section>
      </div>

      {/* ZIP Prompt Inspector Modal */}
      {showZipModal && zipInspect && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-md"
          onClick={() => setShowZipModal(false)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="glass-elevated flex max-h-[85vh] w-full max-w-3xl flex-col gap-3 p-5"
          >
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-[15px] font-semibold text-white">交接 ZIP 内容检视</h3>
                <p className="text-[11px] text-white/50">
                  {fmtBytes(zipInspect.size_bytes)} · 共 {zipInspect.files.length} 个文件 ·{' '}
                  {zipInspect.verify_error ? `校验异常: ${zipInspect.verify_error}` : 'CRC 与 SHA256SUMS 全部通过'}
                </p>
              </div>
              <button type="button" onClick={() => setShowZipModal(false)} className="glass-btn h-7 w-7">
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="glass-well whitespace-pre-wrap p-3 text-[12px] text-white/80">
              {zipInspect.start_txt}
            </div>

            <div className="flex flex-wrap gap-1.5">
              {zipInspect.segments.map((seg, idx) => (
                <button
                  key={seg.name}
                  type="button"
                  onClick={() => setActiveSegIdx(idx)}
                  className={`glass-pill cursor-pointer ${
                    idx === activeSegIdx ? 'glass-pill-solid' : 'text-white/75'
                  }`}
                >
                  {seg.name.replace('segments/', '')} · {seg.utf16_len}字
                </button>
              ))}
            </div>

            <div className="glass-well flex-1 overflow-y-auto whitespace-pre-wrap p-3 text-[12px] leading-relaxed text-white/82">
              {zipInspect.segments[activeSegIdx]?.content || '无分段提示词'}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
