import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Upload,
  Link2,
  ScanEye,
  Zap,
  Plus,
  X,
  Check,
  Sparkles,
  ImagePlus,
  ExternalLink,
  Cpu,
} from 'lucide-react';
import type {
  AgyModelsResponse,
  CastMapping,
  Character,
  Job,
  MuseAccount,
  SwapScope,
} from '../lib/types';
import { api, fmtBytes, mediaUrl } from '../lib/api';
import { EFFORT_LABELS, SCOPE_LABELS, matchAgyFamily } from '../lib/status';

const HELLOTIK_DOUYIN_URL = 'https://www.hellotik.app/zh/douyin';

function extractShareUrl(raw: string): string {
  const m = raw.trim().match(/https?:\/\/[^\s<>"'，。！？；、）】]+/);
  return m ? m[0].replace(/[).,;!?]+$/, '') : '';
}

interface NewJobProps {
  characters: Character[];
  accounts: MuseAccount[];
  onCreated: (job: Job) => void;
  onRefreshCharacters: () => Promise<void>;
  onToast: (msg: string) => void;
}

export const NewJob: React.FC<NewJobProps> = ({
  characters,
  accounts,
  onCreated,
  onRefreshCharacters,
  onToast,
}) => {
  const defaultAcc = accounts.find((a) => a.is_default) || accounts[0];

  const [sourceTab, setSourceTab] = useState<'local' | 'url'>('local');
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [urlText, setUrlText] = useState('');
  const [title, setTitle] = useState('');

  const [mode, setMode] = useState<'scan' | 'direct'>('scan');
  const [mappings, setMappings] = useState<CastMapping[]>([
    {
      source_desc: '画面主角',
      character_id: characters[0]?.id || '',
      scope: 'full',
    },
  ]);

  const [removeWatermark, setRemoveWatermark] = useState(true);
  const [trimOutro, setTrimOutro] = useState(true);
  const [accountId, setAccountId] = useState(defaultAcc?.id || '');
  const [accountTouched, setAccountTouched] = useState(false);
  const [extraNotes, setExtraNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // agy model/effort override (empty = inherit global settings)
  const [agyCatalog, setAgyCatalog] = useState<AgyModelsResponse | null>(null);
  const [agyModelOverride, setAgyModelOverride] = useState('');
  const [agyEffortOverride, setAgyEffortOverride] = useState('');

  // Quick add character modal
  const [showAddChar, setShowAddChar] = useState(false);
  const [addCharTargetIdx, setAddCharTargetIdx] = useState<number>(0);
  const [newCharName, setNewCharName] = useState('');
  const [newCharDesc, setNewCharDesc] = useState('');
  const [newCharFile, setNewCharFile] = useState<File | null>(null);
  const [addingChar, setAddingChar] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const parsedUrl = extractShareUrl(urlText);

  useEffect(() => {
    if (!accountTouched && defaultAcc?.id) {
      setAccountId(defaultAcc.id);
    }
  }, [defaultAcc?.id, accountTouched]);

  useEffect(() => {
    api.getAgyModels(false).then(setAgyCatalog).catch(() => {});
  }, []);

  useEffect(() => {
    if (characters.length === 0) return;
    setMappings((prev) => {
      const needsFill = prev.some((m) => !m.character_id);
      if (!needsFill) return prev;
      return prev.map((m, i) =>
        m.character_id ? m : { ...m, character_id: characters[i % characters.length].id }
      );
    });
  }, [characters]);

  const overrideFamily = useMemo(
    () => matchAgyFamily(agyCatalog, agyModelOverride),
    [agyCatalog, agyModelOverride]
  );

  const handleOverrideFamilyChange = (famId: string) => {
    if (!famId) {
      setAgyModelOverride('');
      setAgyEffortOverride('');
      return;
    }
    const fam = agyCatalog?.families.find((f) => f.id === famId);
    if (!fam) {
      setAgyModelOverride(famId);
      return;
    }
    if (!fam.supports_effort) {
      setAgyModelOverride(fam.variants.default?.id || fam.id);
      setAgyEffortOverride('');
      return;
    }
    const eff =
      agyEffortOverride && fam.efforts.includes(agyEffortOverride)
        ? agyEffortOverride
        : fam.efforts.includes('high')
          ? 'high'
          : fam.efforts[fam.efforts.length - 1];
    setAgyModelOverride(fam.variants[eff]?.id || fam.id);
    setAgyEffortOverride(eff);
  };

  const handleOverrideEffortChange = (eff: string) => {
    setAgyEffortOverride(eff);
    if (overrideFamily?.supports_effort) {
      setAgyModelOverride(overrideFamily.variants[eff]?.id || overrideFamily.id);
    }
  };

  const handleOpenHelloTik = async () => {
    const toCopy = parsedUrl || urlText.trim();
    if (toCopy) {
      try {
        await navigator.clipboard.writeText(toCopy);
        onToast('已复制抖音链接并打开 HelloTik，手动下载无水印视频后切回「本地文件」上传');
      } catch {
        onToast('已打开 HelloTik，请粘贴链接手动下载后切回「本地文件」上传');
      }
    } else {
      onToast('已打开 HelloTik，请粘贴抖音链接手动下载后切回「本地文件」上传');
    }
    window.open(HELLOTIK_DOUYIN_URL, '_blank', 'noopener,noreferrer');
  };

  const addMapping = () => {
    setMappings((prev) => {
      const used = new Set(prev.map((m) => m.character_id).filter(Boolean));
      const nextChar = characters.find((c) => !used.has(c.id)) || characters[0];
      return [
        ...prev,
        { source_desc: '', character_id: nextChar?.id || '', scope: 'full' },
      ];
    });
  };

  const updateMapping = (idx: number, patch: Partial<CastMapping>) => {
    setMappings((prev) => prev.map((m, i) => (i === idx ? { ...m, ...patch } : m)));
  };

  const removeMapping = (idx: number) => {
    setMappings((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleQuickCreateChar = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCharName.trim() || !newCharFile) {
      onToast('请填写角色名称并上传五视图图片');
      return;
    }
    setAddingChar(true);
    try {
      const fd = new FormData();
      fd.append('name', newCharName.trim());
      fd.append('description', newCharDesc.trim());
      fd.append('default_scope', 'full');
      fd.append('image', newCharFile);
      const created = await api.createCharacter(fd);
      await onRefreshCharacters();
      setMappings((prev) =>
        prev.map((m, i) => (i === addCharTargetIdx ? { ...m, character_id: created.id } : m))
      );
      setShowAddChar(false);
      setNewCharName('');
      setNewCharDesc('');
      setNewCharFile(null);
      onToast(`角色「${created.name}」已入库`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '入库失败');
    } finally {
      setAddingChar(false);
    }
  };

  const handleSubmit = async (autoStart: boolean) => {
    if (sourceTab === 'local' && !file) {
      onToast('请先拖入或选择本地 MP4 视频');
      return;
    }
    if (sourceTab === 'url' && !file) {
      onToast('请先点击「前往 HelloTik 下载」手动下载视频，再切回「本地文件」上传');
      return;
    }
    const cleanMappings =
      mode === 'direct'
        ? mappings.filter((m) => m.source_desc.trim() && m.character_id)
        : [];
    if (autoStart && mode === 'direct' && cleanMappings.length === 0) {
      onToast('直跑模式请至少填写一位目标人物并选择角色定妆照');
      return;
    }

    const opts = {
      remove_watermark: removeWatermark,
      trim_douyin_outro: trimOutro,
      agy_model: agyModelOverride || null,
      agy_effort: agyEffortOverride || null,
      extra_notes: extraNotes.trim(),
    };

    setSubmitting(true);
    try {
      const fd = new FormData();
      fd.append('video', file!);
      fd.append('title', title.trim());
      fd.append('mode', mode);
      fd.append('cast_mappings_json', JSON.stringify(cleanMappings));
      fd.append('options_json', JSON.stringify(opts));
      fd.append('muse_account_id', accountId || defaultAcc?.id || '');
      fd.append('auto_start', String(autoStart));
      const job = await api.uploadJob(fd);
      onToast(
        autoStart
          ? mode === 'scan'
            ? '任务已创建，开始自动扫片识别人物'
            : '任务已创建并加入流水线队列'
          : '任务草稿已创建'
      );
      onCreated(job);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '创建任务失败');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
      {/* Left Main Column */}
      <div className="flex flex-col gap-3 xl:col-span-8">
        {/* Source Video Glass Card */}
        <section className="glass-card p-[var(--pad-card)]">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[14px] font-semibold text-white/95">1. 导入原视频</h2>
              <p className="text-[11px] text-white/48">支持本地 MP4 拖拽上传，或粘贴抖音链接跳转 HelloTik 手动下载无水印视频后再上传</p>
            </div>
            <div className="glass-segment">
              <button
                type="button"
                onClick={() => setSourceTab('local')}
                className={`glass-segment-item flex items-center gap-1.5 ${
                  sourceTab === 'local' ? 'glass-segment-item-active' : ''
                }`}
              >
                <Upload className="h-3.5 w-3.5" />
                <span>本地文件</span>
              </button>
              <button
                type="button"
                onClick={() => setSourceTab('url')}
                className={`glass-segment-item flex items-center gap-1.5 ${
                  sourceTab === 'url' ? 'glass-segment-item-active' : ''
                }`}
              >
                <Link2 className="h-3.5 w-3.5" />
                <span>抖音 / 链接</span>
              </button>
            </div>
          </div>

          {sourceTab === 'local' ? (
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                const dropped = e.dataTransfer.files?.[0];
                if (dropped) {
                  setFile(dropped);
                  if (!title) setTitle(dropped.name.replace(/\.[^/.]+$/, ''));
                }
              }}
              onClick={() => fileInputRef.current?.click()}
              className={`glass-well flex cursor-pointer flex-col items-center justify-center gap-2 border-dashed px-4 py-10 text-center transition-all duration-200 ${
                dragging
                  ? 'border-white/55 bg-white/[0.10]'
                  : 'border-white/20 hover:border-white/38 hover:bg-white/[0.04]'
              }`}
            >
              <input
                ref={fileInputRef}
                type="file"
                accept="video/*"
                className="hidden"
                onChange={(e) => {
                  const picked = e.target.files?.[0];
                  if (picked) {
                    setFile(picked);
                    if (!title) setTitle(picked.name.replace(/\.[^/.]+$/, ''));
                  }
                }}
              />
              <div className="flex h-11 w-11 items-center justify-center rounded-[14px] border border-white/20 bg-white/[0.08] text-white/85">
                <Upload className="h-5 w-5" />
              </div>
              {file ? (
                <>
                  <div className="text-[13px] font-medium text-white/95">{file.name}</div>
                  <div className="text-[11px] tabular-nums text-white/50">
                    {fmtBytes(file.size)} · 点击可重新选择
                  </div>
                </>
              ) : (
                <>
                  <div className="text-[13px] font-medium text-white/85">拖拽视频到这里，或点击浏览</div>
                  <div className="text-[11px] text-white/45">支持 MP4 / MOV / MKV / WebM · 自动保留原片副本</div>
                </>
              )}
            </div>
          ) : (
            <div className="flex flex-col gap-2.5">
              <textarea
                value={urlText}
                onChange={(e) => setUrlText(e.target.value)}
                rows={3}
                placeholder="直接粘贴整段抖音分享口令或视频链接，例如：https://v.douyin.com/xxxxx/"
                className="glass-input resize-none"
              />
              {parsedUrl && (
                <div className="glass-well flex items-center gap-2 px-3 py-2 text-[11px] text-white/75">
                  <Link2 className="h-3.5 w-3.5 shrink-0 text-white/60" />
                  <span className="shrink-0 text-white/48">已提取链接：</span>
                  <span className="truncate font-mono text-white/90">{parsedUrl}</span>
                </div>
              )}
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handleOpenHelloTik}
                  className="glass-btn-primary px-3.5 py-2 text-[12px]"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  <span>{parsedUrl || urlText.trim() ? '复制链接并前往 HelloTik 下载' : '前往 HelloTik 下载抖音视频'}</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSourceTab('local');
                    onToast('已切回本地文件，请拖入或选择刚下载的视频');
                  }}
                  className="glass-btn px-3.5 py-2 text-[12px]"
                >
                  <Upload className="h-3.5 w-3.5" />
                  <span>已下载好，上传本地视频</span>
                </button>
              </div>
              <div className="text-[11px] text-white/45">
                点击上方按钮跳转到 hellotik.app/zh/douyin 手动下载无水印视频并保存到本地目录，下载完成后切回「本地文件」上传即可。
              </div>
            </div>
          )}

          <div className="mt-3">
            <label className="mb-1 block text-[11px] text-white/55">任务标题（可选）</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="例如：任意球换角 · 去水印版"
              className="glass-input"
            />
          </div>
        </section>

        {/* Cast Selection Dual Mode Card */}
        <section className="glass-card p-[var(--pad-card)]">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[14px] font-semibold text-white/95">2. 选人方式与角色绑定</h2>
              <p className="text-[11px] text-white/48">双模式自由切换：先扫片勾候选人编号，或直接描述目标跳过扫片</p>
            </div>
            <div className="glass-segment">
              <button
                type="button"
                onClick={() => setMode('scan')}
                className={`glass-segment-item flex items-center gap-1.5 ${
                  mode === 'scan' ? 'glass-segment-item-active' : ''
                }`}
              >
                <ScanEye className="h-3.5 w-3.5" />
                <span>自动扫片选人</span>
              </button>
              <button
                type="button"
                onClick={() => setMode('direct')}
                className={`glass-segment-item flex items-center gap-1.5 ${
                  mode === 'direct' ? 'glass-segment-item-active' : ''
                }`}
              >
                <Zap className="h-3.5 w-3.5" />
                <span>直接描述直跑</span>
              </button>
            </div>
          </div>

          {mode === 'scan' ? (
            <div className="glass-well flex items-start gap-3 p-3.5 text-[12px] text-white/75">
              <ScanEye className="mt-0.5 h-4 w-4 shrink-0 text-white/80" />
              <div className="leading-relaxed">
                启动后将调用本地 <code className="rounded bg-white/10 px-1 py-0.5 text-[11px]">agy</code> 驱动{' '}
                <code className="rounded bg-white/10 px-1 py-0.5 text-[11px]">muse-swap</code> 对原片执行{' '}
                <code className="rounded bg-white/10 px-1 py-0.5 text-[11px]">inspect</code>，自动提取每位候选人的截图、首次出现时间和特征以及水印/片尾位置。完成后你在详情页勾选编号并绑定角色库五视图即可一键继续打包推送到 Muse。
              </div>
            </div>
          ) : (
            <div className="flex flex-col gap-3">
              {mappings.map((m, idx) => (
                <div key={idx} className="glass-well flex flex-col gap-2.5 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="glass-pill text-white/80">映射 #{idx + 1}</span>
                    {mappings.length > 1 && (
                      <button
                        type="button"
                        onClick={() => removeMapping(idx)}
                        className="glass-btn h-6 w-6 text-white/55"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                    <input
                      type="text"
                      value={m.source_desc}
                      onChange={(e) => updateMapping(idx, { source_desc: e.target.value })}
                      placeholder="原片要改谁（如：红衣11号球员）"
                      className="glass-input sm:col-span-2"
                    />
                    <select
                      value={m.scope}
                      onChange={(e) => updateMapping(idx, { scope: e.target.value as SwapScope })}
                      className="glass-input cursor-pointer"
                    >
                      {Object.entries(SCOPE_LABELS).map(([k, lbl]) => (
                        <option key={k} value={k} className="bg-[#141418]">
                          {lbl}
                        </option>
                      ))}
                    </select>
                  </div>

                  {/* Character Library Picker */}
                  <div>
                    <div className="mb-1.5 flex items-center justify-between">
                      <span className="text-[11px] text-white/50">从角色库选择五视图</span>
                      <button
                        type="button"
                        onClick={() => {
                          setAddCharTargetIdx(idx);
                          setShowAddChar(true);
                        }}
                        className="flex items-center gap-1 text-[11px] text-white/75 hover:text-white"
                      >
                        <ImagePlus className="h-3 w-3" />
                        <span>现场新增角色</span>
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                      {characters.map((c) => {
                        const selected = m.character_id === c.id;
                        return (
                          <button
                            key={c.id}
                            type="button"
                            onClick={() => updateMapping(idx, { character_id: c.id })}
                            className={`relative overflow-hidden rounded-[12px] border text-left transition-all duration-200 active:scale-[0.97] ${
                              selected
                                ? 'border-white/75 bg-white/[0.14] shadow-[inset_0_1px_0_rgba(255,255,255,0.4)]'
                                : 'border-white/12 bg-white/[0.04] hover:border-white/28'
                            }`}
                          >
                            <div className="aspect-[16/9] w-full overflow-hidden bg-black/40">
                              <img
                                src={mediaUrl(c.image_path, false, 360)}
                                alt={c.name}
                                className="h-full w-full object-cover object-top"
                              />
                            </div>
                            <div className="flex items-center justify-between gap-1 px-2 py-1.5">
                              <span className="truncate text-[11px] text-white/88">{c.name}</span>
                              {selected && (
                                <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-white text-[#09090b]">
                                  <Check className="h-2.5 w-2.5" strokeWidth={3} />
                                </span>
                              )}
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              ))}

              <button type="button" onClick={addMapping} className="glass-btn w-fit px-3 py-1.5 text-[12px]">
                <Plus className="h-3.5 w-3.5" />
                <span>再加一位替换人物</span>
              </button>
            </div>
          )}
        </section>
      </div>

      {/* Right Control Rail */}
      <div className="flex flex-col gap-3 xl:col-span-4">
        <section className="glass-card flex flex-col gap-3 p-[var(--pad-card)] xl:sticky xl:top-4">
          <div>
            <h2 className="text-[14px] font-semibold text-white/95">3. 预设与执行参数</h2>
            <p className="text-[11px] text-white/48">自动发给 Muse 为止，后续试片与成片由你在 Muse 手动操作</p>
          </div>

          <div className="flex flex-col gap-2">
            {[
              {
                label: '去除原片水印',
                desc: '每段提示词强制写入擦除与纹理补全规则',
                on: removeWatermark,
                toggle: () => setRemoveWatermark((v) => !v),
              },
              {
                label: '自动裁抖音片尾并转 CFR',
                desc: '保留原片不动，另存干净恒定帧率正片',
                on: trimOutro,
                toggle: () => setTrimOutro((v) => !v),
              },
            ].map((item) => (
              <div
                key={item.label}
                onClick={item.toggle}
                className="flex cursor-pointer items-center justify-between gap-3 rounded-[var(--r-ctrl)] border border-white/10 bg-white/[0.04] px-3 py-2.5 transition-colors hover:border-white/22 hover:bg-white/[0.07]"
              >
                <div className="min-w-0">
                  <div className="text-[12px] font-medium text-white/90">{item.label}</div>
                  <div className="text-[10px] text-white/45">{item.desc}</div>
                </div>
                <div className="glass-toggle" data-on={item.on}>
                  <div className="glass-toggle-thumb" />
                </div>
              </div>
            ))}
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-white/55">目标 Muse 账号</label>
            <select
              value={accountId || defaultAcc?.id || ''}
              onChange={(e) => {
                setAccountTouched(true);
                setAccountId(e.target.value);
              }}
              className="glass-input cursor-pointer"
            >
              {accounts.map((a) => (
                <option key={a.id} value={a.id} className="bg-[#141418]">
                  {a.name}{a.is_default ? '（默认）' : ''}
                </option>
              ))}
            </select>
          </div>

          <div className="glass-well flex flex-col gap-2 p-2.5">
            <div className="flex items-center justify-between gap-1 text-[11px]">
              <span className="flex items-center gap-1 font-medium text-white/80">
                <Cpu className="h-3 w-3" />
                <span>agy 引擎模型与思考强度</span>
              </span>
              {!agyModelOverride && agyCatalog?.resolved_agy && (
                <span className="truncate text-[10px] text-white/55">
                  全局：{agyCatalog.resolved_agy.display_label}
                </span>
              )}
            </div>
            {agyCatalog?.ok && agyCatalog.families.length > 0 ? (
              <div className="grid grid-cols-1 gap-1.5">
                <select
                  value={overrideFamily?.id || ''}
                  onChange={(e) => handleOverrideFamilyChange(e.target.value)}
                  className="glass-input cursor-pointer py-1.5 text-[11px]"
                >
                  <option value="" className="bg-[#141418]">
                    跟随全局设置（{agyCatalog.resolved_agy?.display_label || 'CLI 默认'}）
                  </option>
                  {agyCatalog.families.map((fam) => (
                    <option key={fam.id} value={fam.id} className="bg-[#141418]">
                      {fam.label}
                    </option>
                  ))}
                </select>
                {overrideFamily?.supports_effort && (
                  <select
                    value={agyEffortOverride || 'high'}
                    onChange={(e) => handleOverrideEffortChange(e.target.value)}
                    className="glass-input cursor-pointer py-1.5 text-[11px]"
                  >
                    {overrideFamily.efforts.map((lvl) => (
                      <option key={lvl} value={lvl} className="bg-[#141418]">
                        思考强度：{EFFORT_LABELS[lvl] || lvl}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            ) : (
              <div className="text-[10px] text-white/48">
                {agyCatalog?.resolved_agy
                  ? `当前生效：${agyCatalog.resolved_agy.display_label}（可在设置页调整）`
                  : '跟随全局 agy 参数配置'}
              </div>
            )}
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-white/55">补充要求（可选）</label>
            <textarea
              value={extraNotes}
              onChange={(e) => setExtraNotes(e.target.value)}
              rows={2}
              placeholder="例如：保留左上角比分条、不要替换 20 号队友"
              className="glass-input resize-none"
            />
          </div>

          <div className="flex flex-col gap-2 pt-1">
            <button
              type="button"
              disabled={submitting}
              onClick={() => handleSubmit(true)}
              className="glass-btn-primary w-full py-2.5 text-[13px]"
            >
              <Sparkles className="h-4 w-4" />
              <span>
                {submitting
                  ? '正在创建…'
                  : mode === 'scan'
                    ? '导入并自动扫片选人'
                    : '一键打包并发送到 Muse'}
              </span>
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => handleSubmit(false)}
              className="glass-btn w-full py-2 text-[12px]"
            >
              先保存为草稿
            </button>
          </div>
        </section>
      </div>

      {/* Quick Add Character Modal */}
      {showAddChar && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-md"
          onClick={() => setShowAddChar(false)}
        >
          <form
            onClick={(e) => e.stopPropagation()}
            onSubmit={handleQuickCreateChar}
            className="glass-elevated flex w-full max-w-md flex-col gap-3 p-5"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-[15px] font-semibold text-white">新增五视图角色</h3>
              <button type="button" onClick={() => setShowAddChar(false)} className="glass-btn h-7 w-7">
                <X className="h-4 w-4" />
              </button>
            </div>
            <input
              type="text"
              required
              value={newCharName}
              onChange={(e) => setNewCharName(e.target.value)}
              placeholder="角色名称"
              className="glass-input"
            />
            <textarea
              value={newCharDesc}
              onChange={(e) => setNewCharDesc(e.target.value)}
              rows={2}
              placeholder="简短外貌与服装描述（可留空，打包时会看原图）"
              className="glass-input resize-none"
            />
            <input
              type="file"
              accept="image/*"
              required
              onChange={(e) => setNewCharFile(e.target.files?.[0] || null)}
              className="glass-input text-[12px]"
            />
            <div className="flex justify-end gap-2 pt-1">
              <button type="button" onClick={() => setShowAddChar(false)} className="glass-btn px-3 py-1.5 text-[12px]">
                取消
              </button>
              <button type="submit" disabled={addingChar} className="glass-btn-primary px-4 py-1.5 text-[12px]">
                {addingChar ? '入库中…' : '保存并选用'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
