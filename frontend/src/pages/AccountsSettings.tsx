import React, { useEffect, useMemo, useState } from 'react';
import {
  Plus,
  ExternalLink,
  Radar,
  Check,
  Trash2,
  Save,
  Cpu,
  X,
  RefreshCw,
  AlertTriangle,
} from 'lucide-react';
import type { AgyModelsResponse, EnvStatus, MuseAccount, ResolvedAgyConfig } from '../lib/types';
import { api } from '../lib/api';
import { EFFORT_LABELS, matchAgyFamily } from '../lib/status';

const ALL_EFFORTS = ['low', 'medium', 'high', 'xhigh'];
const CUSTOM_FAMILY_SENTINEL = '__custom__';

interface AccountsSettingsProps {
  accounts: MuseAccount[];
  onRefreshAccounts: () => Promise<void>;
  onToast: (msg: string) => void;
}

export const AccountsSettings: React.FC<AccountsSettingsProps> = ({
  accounts,
  onRefreshAccounts,
  onToast,
}) => {
  const [env, setEnv] = useState<EnvStatus | null>(null);
  const [settings, setSettings] = useState<Record<string, unknown>>({});
  const [agyCatalog, setAgyCatalog] = useState<AgyModelsResponse | null>(null);
  const [loadingModels, setLoadingModels] = useState(false);
  const [savedResolvedAgy, setSavedResolvedAgy] = useState<ResolvedAgyConfig | null>(null);
  const [customModelMode, setCustomModelMode] = useState(false);
  const [selectorsText, setSelectorsText] = useState('');
  const [probeResult, setProbeResult] = useState<Record<string, unknown> | null>(null);
  const [busyAcc, setBusyAcc] = useState<string | null>(null);
  const [testingApi, setTestingApi] = useState(false);

  const [showAdd, setShowAdd] = useState(false);
  const [newName, setNewName] = useState('');
  const [newUrl, setNewUrl] = useState('https://muse.ai');
  const [newNotes, setNewNotes] = useState('');

  const loadModels = async (refresh = false) => {
    setLoadingModels(true);
    try {
      const mRes = await api.getAgyModels(refresh);
      setAgyCatalog(mRes);
      if (mRes.resolved_agy) setSavedResolvedAgy(mRes.resolved_agy);
      if (refresh) {
        onToast(
          mRes.ok
            ? `已从 agy CLI 拉取 ${mRes.models.length} 个可用模型（${mRes.families.length} 个系列）`
            : mRes.error || '拉取模型列表失败'
        );
      }
    } catch (err) {
      onToast(err instanceof Error ? err.message : '拉取 agy 模型列表失败');
    } finally {
      setLoadingModels(false);
    }
  };

  const loadAll = async () => {
    try {
      const [sRes, selRes] = await Promise.all([api.getSettings(), api.getSelectors()]);
      setEnv(sRes.env);
      setSettings(sRes.values);
      if (sRes.resolved_agy) setSavedResolvedAgy(sRes.resolved_agy);
      setSelectorsText(JSON.stringify(selRes, null, 2));
    } catch (err) {
      onToast(err instanceof Error ? err.message : '加载设置失败');
    }
    loadModels(false);
  };

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const currentModelRaw = String(settings.default_agy_model || '').trim();
  const currentEffortRaw = String(settings.default_agy_effort || '').trim().toLowerCase();

  const matchedFamily = useMemo(
    () => matchAgyFamily(agyCatalog, currentModelRaw),
    [agyCatalog, currentModelRaw]
  );

  const selectedFamilyValue = useMemo(() => {
    if (customModelMode) return CUSTOM_FAMILY_SENTINEL;
    if (!currentModelRaw) return '';
    if (matchedFamily) return matchedFamily.id;
    return agyCatalog?.families?.length ? CUSTOM_FAMILY_SENTINEL : '';
  }, [customModelMode, currentModelRaw, matchedFamily, agyCatalog]);

  const availableEfforts = useMemo(() => {
    if (selectedFamilyValue && selectedFamilyValue !== CUSTOM_FAMILY_SENTINEL && matchedFamily) {
      return matchedFamily.supports_effort ? matchedFamily.efforts : [];
    }
    return ALL_EFFORTS;
  }, [selectedFamilyValue, matchedFamily]);

  const livePreview = useMemo(() => {
    if (!currentModelRaw) {
      const eff = currentEffortRaw || '';
      return {
        display: eff ? `跟随 agy CLI 默认（思考强度：${EFFORT_LABELS[eff] || eff}）` : '跟随 agy CLI 默认',
        modelId: 'CLI 默认',
        effort: eff || 'CLI 默认',
        cli: eff ? `agy --effort ${eff}` : 'agy（跟随 CLI 默认）',
        warning: '',
      };
    }
    if (matchedFamily) {
      if (matchedFamily.supports_effort) {
        const eff =
          currentEffortRaw && matchedFamily.variants[currentEffortRaw]
            ? currentEffortRaw
            : matchedFamily.variants.high
              ? 'high'
              : matchedFamily.efforts[matchedFamily.efforts.length - 1];
        const variant = matchedFamily.variants[eff];
        const warn =
          currentEffortRaw && !matchedFamily.variants[currentEffortRaw]
            ? `${matchedFamily.label} 不支持 ${currentEffortRaw}，将自动使用 ${eff}`
            : '';
        return {
          display: variant?.label || matchedFamily.label,
          modelId: variant?.id || currentModelRaw,
          effort: eff,
          cli: `agy --model ${variant?.id || currentModelRaw} --effort ${eff}`,
          warning: warn,
        };
      }
      const variant = matchedFamily.variants.default || { id: matchedFamily.id, label: matchedFamily.label };
      return {
        display: variant.label,
        modelId: variant.id,
        effort: '固定（无独立档位）',
        cli: `agy --model ${variant.id}`,
        warning: '',
      };
    }
    const eff = currentEffortRaw || '';
    const cli = eff ? `agy --model ${currentModelRaw} --effort ${eff}` : `agy --model ${currentModelRaw}`;
    return {
      display: `${currentModelRaw}（自定义）`,
      modelId: currentModelRaw,
      effort: eff || '默认',
      cli,
      warning:
        agyCatalog?.ok && agyCatalog.models.length > 0
          ? `「${currentModelRaw}」不在本机 agy models 返回列表中，请确认拼写`
          : '',
    };
  }, [currentModelRaw, currentEffortRaw, matchedFamily, agyCatalog]);

  const handleSelectFamily = (val: string) => {
    if (val === CUSTOM_FAMILY_SENTINEL) {
      setCustomModelMode(true);
      return;
    }
    setCustomModelMode(false);
    if (!val) {
      setSettings((p) => ({ ...p, default_agy_model: '' }));
      return;
    }
    const fam = agyCatalog?.families.find((f) => f.id === val);
    if (!fam) {
      setSettings((p) => ({ ...p, default_agy_model: val }));
      return;
    }
    if (!fam.supports_effort) {
      const targetId = fam.variants.default?.id || fam.id;
      setSettings((p) => ({ ...p, default_agy_model: targetId, default_agy_effort: '' }));
      return;
    }
    const nextEffort =
      currentEffortRaw && fam.efforts.includes(currentEffortRaw)
        ? currentEffortRaw
        : fam.efforts.includes('high')
          ? 'high'
          : fam.efforts[fam.efforts.length - 1];
    const targetId = fam.variants[nextEffort]?.id || fam.id;
    setSettings((p) => ({
      ...p,
      default_agy_model: targetId,
      default_agy_effort: nextEffort,
    }));
  };

  const handleSelectEffort = (eff: string) => {
    if (matchedFamily && matchedFamily.supports_effort && !customModelMode) {
      const targetId = matchedFamily.variants[eff]?.id || matchedFamily.id;
      setSettings((p) => ({
        ...p,
        default_agy_model: targetId,
        default_agy_effort: eff,
      }));
      return;
    }
    setSettings((p) => ({ ...p, default_agy_effort: eff }));
  };

  const handleAddAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    try {
      await api.createAccount({
        name: newName.trim(),
        base_url: newUrl.trim() || 'https://muse.ai',
        notes: newNotes.trim(),
        is_default: accounts.length === 0,
      });
      await onRefreshAccounts();
      setShowAdd(false);
      setNewName('');
      setNewNotes('');
      onToast('已创建独立 Chrome Profile 账号');
    } catch (err) {
      onToast(err instanceof Error ? err.message : '新增失败');
    }
  };

  const handleOpenChrome = async (acc: MuseAccount) => {
    try {
      await api.openAccountBrowser(acc.id);
      onToast(`已拉起「${acc.name}」的独立 Chrome 窗口，登录完成后点“探测 DOM”校准`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '打开 Chrome 失败');
    }
  };

  const handleProbe = async (acc: MuseAccount) => {
    setBusyAcc(acc.id);
    try {
      const res = await api.probeAccount(acc.id);
      setProbeResult(res);
      await onRefreshAccounts();
      onToast(`DOM 探测完成，状态：${String(res.status)}`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : '探测失败');
    } finally {
      setBusyAcc(null);
    }
  };

  const handleSaveSettings = async (clearApiKey = false) => {
    try {
      const res = await api.putSettings(settings, clearApiKey);
      setSettings(res.values);
      if (res.env) setEnv(res.env);
      if (res.resolved_agy) setSavedResolvedAgy(res.resolved_agy);
      onToast(
        clearApiKey
          ? '已清空 API Key'
          : res.env?.ai_engine_resolved
            ? `全局参数已保存 · 当前引擎：${res.env.ai_engine_resolved.reason}`
            : '全局参数已保存'
      );
    } catch (err) {
      onToast(err instanceof Error ? err.message : '保存失败');
    }
  };

  const handleTestApi = async () => {
    setTestingApi(true);
    try {
      const provider = (String(settings.api_provider || 'openai_compat') === 'gemini'
        ? 'gemini'
        : 'openai_compat') as 'openai_compat' | 'gemini';
      const res = await api.testApiEngine({
        provider,
        base_url: String(settings.api_base_url || ''),
        api_key: String(settings.api_key || ''),
        model: String(settings.api_model || ''),
      });
      onToast(`API 连通成功（${res.provider} · ${res.model}）`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'API 连接测试失败');
    } finally {
      setTestingApi(false);
    }
  };

  const handleSaveSelectors = async () => {
    try {
      const parsed = JSON.parse(selectorsText);
      await api.putSelectors(parsed);
      onToast('muse_selectors.json 已更新');
    } catch (err) {
      onToast(err instanceof Error ? `JSON 格式错误：${err.message}` : '保存选择器失败');
    }
  };

  return (
    <div className="flex flex-col gap-3">
      {/* Multi-account Section */}
      <section className="glass-card p-[var(--pad-card)]">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-[14px] font-semibold text-white/95">Muse 多账号管理（独立 Chrome Profile）</h2>
            <p className="text-[11px] text-white/48">
              每个账号使用独立持久化目录，互不干扰，随时切换；遇登录或验证码自动暂停交由人工接管
            </p>
          </div>
          <button type="button" onClick={() => setShowAdd(true)} className="glass-btn-primary px-3 py-1.5 text-[12px]">
            <Plus className="h-3.5 w-3.5" />
            <span>新增账号</span>
          </button>
        </div>

        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
          {accounts.map((acc) => (
            <div
              key={acc.id}
              className={`glass-well flex flex-col gap-2.5 p-3.5 ${
                acc.is_default ? 'border-white/35 bg-white/[0.06]' : ''
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-[13px] font-semibold text-white">{acc.name}</span>
                    {acc.is_default && <span className="glass-pill glass-pill-solid">默认</span>}
                    <span className="glass-pill text-white/75">
                      {acc.status === 'ready'
                        ? '已就绪'
                        : acc.status === 'logged_out'
                          ? '未登录'
                          : acc.status === 'blocked'
                            ? '待验证'
                            : '待检测'}
                    </span>
                  </div>
                  <div className="mt-1 truncate text-[11px] text-white/48">{acc.base_url}</div>
                  {acc.notes && <div className="mt-0.5 text-[10px] text-white/42">{acc.notes}</div>}
                </div>
                {accounts.length > 1 && (
                  <button
                    type="button"
                    onClick={() => {
                      if (!confirm(`确认删除账号「${acc.name}」？`)) return;
                      api.deleteAccount(acc.id, false).then(onRefreshAccounts);
                    }}
                    className="glass-btn h-7 w-7 text-white/55"
                    title="移除账号"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>

              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => handleOpenChrome(acc)}
                  className="glass-btn px-2.5 py-1.5 text-[11px]"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  <span>打开 Chrome 登录</span>
                </button>
                <button
                  type="button"
                  disabled={busyAcc === acc.id}
                  onClick={() => handleProbe(acc)}
                  className="glass-btn px-2.5 py-1.5 text-[11px]"
                >
                  <Radar className="h-3.5 w-3.5" />
                  <span>{busyAcc === acc.id ? '探测中…' : '探测 DOM'}</span>
                </button>
                {!acc.is_default && (
                  <button
                    type="button"
                    onClick={() => api.setDefaultAccount(acc.id).then(onRefreshAccounts)}
                    className="glass-btn px-2.5 py-1.5 text-[11px]"
                  >
                    <Check className="h-3.5 w-3.5" />
                    <span>设为默认</span>
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>

        {probeResult && (
          <div className="mt-3">
            <div className="mb-1 text-[11px] font-medium text-white/75">最近一次 DOM 探测结果</div>
            <pre className="glass-well max-h-60 overflow-auto p-3 font-mono text-[11px] text-white/72">
              {JSON.stringify(probeResult, null, 2)}
            </pre>
          </div>
        )}
      </section>

      {/* Engine Environment + Global Settings */}
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
        <section className="glass-card flex flex-col gap-3 p-[var(--pad-card)] xl:col-span-5">
          <div className="flex items-center gap-2 text-[14px] font-semibold text-white/95">
            <Cpu className="h-4 w-4" />
            <span>本机引擎状态与参数</span>
          </div>

          {env && (
            <div className="grid grid-cols-2 gap-2 text-[11px]">
              <div className="glass-well p-2.5">
                <div className="text-white/45">agy CLI</div>
                <div className="mt-0.5 truncate text-white/90">{env.agy_bin ? '已就绪' : '未找到'}</div>
              </div>
              <div className="glass-well p-2.5">
                <div className="text-white/45">Chrome / Edge</div>
                <div className="mt-0.5 truncate text-white/90" title={env.chrome_path}>
                  {env.chrome_exists ? '已找到' : '未找到'}
                </div>
              </div>
              <div className="glass-well p-2.5">
                <div className="text-white/45">内置打包器</div>
                <div className="mt-0.5 truncate text-white/90">{env.packager_ready ? '已就绪' : '不可用'}</div>
              </div>
              <div className="glass-well p-2.5">
                <div className="text-white/45">FFmpeg</div>
                <div className="mt-0.5 truncate text-white/90">
                  {env.ffmpeg.available ? `就绪（${env.ffmpeg.mode}）` : '不可用'}
                </div>
              </div>
              {env.ai_engine_resolved && (
                <div className="glass-well col-span-2 p-2.5">
                  <div className="text-white/45">当前生效 AI 引擎</div>
                  <div className="mt-0.5 truncate text-white/90">{env.ai_engine_resolved.reason}</div>
                </div>
              )}
            </div>
          )}

          <div className="flex flex-col gap-2.5">
            <div>
              <label className="mb-1 block text-[11px] text-white/55">AI 执行引擎</label>
              <select
                aria-label="AI 执行引擎"
                value={String(settings.ai_engine || 'auto')}
                onChange={(e) => setSettings((p) => ({ ...p, ai_engine: e.target.value }))}
                className="glass-input cursor-pointer"
              >
                <option value="auto" className="bg-[#141418]">自动（有 agy CLI 优先，否则走多模态 API）</option>
                <option value="agy" className="bg-[#141418]">本机 agy CLI</option>
                <option value="openai_compat" className="bg-[#141418]">OpenAI 兼容多模态 API</option>
                <option value="gemini" className="bg-[#141418]">Google Gemini 原生 API</option>
              </select>
            </div>

            <div className="glass-well flex flex-col gap-2 p-3">
              <div className="text-[11px] font-medium text-white/80">多模态 API 配置（无 CLI 时可用）</div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <select
                  aria-label="API 协议"
                  value={String(settings.api_provider || 'openai_compat')}
                  onChange={(e) => {
                    const nextProv = e.target.value;
                    setSettings((p) => ({
                      ...p,
                      api_provider: nextProv,
                      api_base_url:
                        nextProv === 'gemini'
                          ? 'https://generativelanguage.googleapis.com/v1beta'
                          : String(p.api_base_url || '').includes('generativelanguage')
                            ? 'https://api.openai.com/v1'
                            : p.api_base_url || 'https://api.openai.com/v1',
                      api_model:
                        nextProv === 'gemini' && String(p.api_model || '').startsWith('gpt-')
                          ? 'gemini-2.5-flash'
                          : p.api_model || 'gpt-4o-mini',
                    }));
                  }}
                  className="glass-input cursor-pointer text-[11px]"
                >
                  <option value="openai_compat" className="bg-[#141418]">OpenAI 兼容接口</option>
                  <option value="gemini" className="bg-[#141418]">Gemini 原生接口</option>
                </select>
                <input
                  type="text"
                  value={String(settings.api_model || '')}
                  onChange={(e) => setSettings((p) => ({ ...p, api_model: e.target.value }))}
                  placeholder="模型名，如 gpt-4o-mini / gemini-2.5-flash"
                  className="glass-input text-[11px]"
                />
              </div>
              <input
                type="text"
                value={String(settings.api_base_url || '')}
                onChange={(e) => setSettings((p) => ({ ...p, api_base_url: e.target.value }))}
                placeholder="API Base URL（如 https://api.openai.com/v1）"
                className="glass-input font-mono text-[11px]"
              />
              <div className="flex gap-2">
                <input
                  type="password"
                  value={String(settings.api_key || '')}
                  onChange={(e) => setSettings((p) => ({ ...p, api_key: e.target.value }))}
                  placeholder={settings.api_key_set ? '已保存 Key（留空保持不变）' : '填入 API Key'}
                  className="glass-input flex-1 font-mono text-[11px]"
                />
                {Boolean(settings.api_key_set) && (
                  <button
                    type="button"
                    onClick={() => handleSaveSettings(true)}
                    className="glass-btn px-2.5 py-1.5 text-[11px] text-white/70"
                  >
                    清空
                  </button>
                )}
                <button
                  type="button"
                  disabled={testingApi}
                  onClick={handleTestApi}
                  className="glass-btn px-2.5 py-1.5 text-[11px]"
                >
                  {testingApi ? '测试中…' : '测试连接'}
                </button>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-white/55">自定义 agy CLI 路径（可选，留空自动探测 PATH）</label>
              <input
                type="text"
                value={String(settings.agy_bin || '')}
                onChange={(e) => setSettings((p) => ({ ...p, agy_bin: e.target.value }))}
                placeholder="留空自动探测"
                className="glass-input font-mono text-[11px]"
              />
            </div>

            <div>
              <div className="mb-1 flex items-center justify-between gap-2">
                <label className="text-[11px] text-white/55">
                  默认 agy 模型（自动读取本机 <code className="rounded bg-white/10 px-1">agy models</code>）
                </label>
                <button
                  type="button"
                  disabled={loadingModels}
                  onClick={() => loadModels(true)}
                  className="flex items-center gap-1 text-[11px] text-white/70 hover:text-white disabled:opacity-50"
                >
                  <RefreshCw className={`h-3 w-3 ${loadingModels ? 'animate-spin' : ''}`} />
                  <span>{loadingModels ? '拉取中…' : '刷新模型列表'}</span>
                </button>
              </div>
              {agyCatalog?.ok && agyCatalog.families.length > 0 ? (
                <select
                  aria-label="默认 agy 模型"
                  value={selectedFamilyValue}
                  onChange={(e) => handleSelectFamily(e.target.value)}
                  className="glass-input cursor-pointer"
                >
                  <option value="" className="bg-[#141418]">
                    跟随 agy CLI 默认
                  </option>
                  {agyCatalog.families.map((fam) => (
                    <option key={fam.id} value={fam.id} className="bg-[#141418]">
                      {fam.label}
                      {fam.supports_effort ? `（支持 ${fam.efforts.join(' / ')}）` : '（固定强度）'}
                    </option>
                  ))}
                  <option value={CUSTOM_FAMILY_SENTINEL} className="bg-[#141418]">
                    手动输入自定义模型 ID…
                  </option>
                </select>
              ) : (
                <div className="flex flex-col gap-1.5">
                  <input
                    type="text"
                    value={String(settings.default_agy_model || '')}
                    onChange={(e) => setSettings((p) => ({ ...p, default_agy_model: e.target.value }))}
                    placeholder={loadingModels ? '正在从本机 agy CLI 拉取模型列表…' : '例如：gemini-4-neon-xhigh 或留空'}
                    className="glass-input"
                  />
                  {agyCatalog && !agyCatalog.ok && (
                    <div className="flex items-center gap-1.5 text-[10px] text-amber-300/90">
                      <AlertTriangle className="h-3 w-3 shrink-0" />
                      <span>{agyCatalog.error || '未能加载本机 agy 模型列表，已切换为手动输入'}</span>
                    </div>
                  )}
                </div>
              )}
            </div>

            {selectedFamilyValue === CUSTOM_FAMILY_SENTINEL && agyCatalog?.ok && (
              <div>
                <label className="mb-1 block text-[11px] text-white/55">自定义模型 ID</label>
                <input
                  type="text"
                  value={String(settings.default_agy_model || '')}
                  onChange={(e) => setSettings((p) => ({ ...p, default_agy_model: e.target.value }))}
                  placeholder="例如：gemini-4-neon-xhigh"
                  className="glass-input font-mono text-[12px]"
                />
              </div>
            )}

            <div>
              <label className="mb-1 block text-[11px] text-white/55">思考强度（effort）</label>
              {availableEfforts.length > 0 ? (
                <select
                  aria-label="思考强度"
                  value={
                    availableEfforts.includes(currentEffortRaw)
                      ? currentEffortRaw
                      : availableEfforts.includes('high')
                        ? 'high'
                        : availableEfforts[availableEfforts.length - 1]
                  }
                  onChange={(e) => handleSelectEffort(e.target.value)}
                  className="glass-input cursor-pointer"
                >
                  {availableEfforts.map((lvl) => (
                    <option key={lvl} value={lvl} className="bg-[#141418]">
                      {EFFORT_LABELS[lvl] || lvl}
                    </option>
                  ))}
                </select>
              ) : (
                <div className="glass-well px-3 py-2 text-[11px] text-white/55">
                  当前所选模型为固定强度（无独立 effort 档位）
                </div>
              )}
            </div>

            {/* Live effective confirmation box */}
            <div className="glass-well flex flex-col gap-1.5 p-3 text-[11px]">
              <div className="flex items-center justify-between gap-2">
                <span className="text-white/50">将实际生效</span>
                <span className="font-semibold text-white/95">{livePreview.display}</span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-white/50">精确模型 ID / 强度</span>
                <span className="truncate font-mono text-[10px] text-white/80">
                  {livePreview.modelId} · {livePreview.effort}
                </span>
              </div>
              <div className="rounded bg-black/40 px-2 py-1 font-mono text-[10px] text-white/75">
                {livePreview.cli}
              </div>
              {livePreview.warning && (
                <div className="flex items-start gap-1.5 text-[10px] text-amber-300/90">
                  <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
                  <span>{livePreview.warning}</span>
                </div>
              )}
              {savedResolvedAgy && savedResolvedAgy.cli_preview !== livePreview.cli && (
                <div className="text-[10px] text-white/45">
                  已保存生效：{savedResolvedAgy.display_label}（点下方「保存参数」生效新选择）
                </div>
              )}
            </div>

            <button type="button" onClick={() => handleSaveSettings(false)} className="glass-btn-primary mt-1 w-fit px-4 py-2 text-[12px]">
              <Save className="h-3.5 w-3.5" />
              <span>保存参数</span>
            </button>
          </div>
        </section>

        <section className="glass-card flex flex-col gap-2.5 p-[var(--pad-card)] xl:col-span-7">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 className="text-[14px] font-semibold text-white/95">Muse 页面选择器（muse_selectors.json）</h3>
              <p className="text-[11px] text-white/48">外置可热改，登录校准后直接粘贴更新即可适配页面改版</p>
            </div>
            <button type="button" onClick={handleSaveSelectors} className="glass-btn-primary px-3 py-1.5 text-[12px]">
              <Save className="h-3.5 w-3.5" />
              <span>保存选择器</span>
            </button>
          </div>
          <textarea
            value={selectorsText}
            onChange={(e) => setSelectorsText(e.target.value)}
            rows={15}
            spellCheck={false}
            className="glass-input flex-1 resize-y font-mono text-[11px] leading-relaxed"
          />
        </section>
      </div>

      {/* Add Account Modal */}
      {showAdd && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-md"
          onClick={() => setShowAdd(false)}
        >
          <form
            onClick={(e) => e.stopPropagation()}
            onSubmit={handleAddAccount}
            className="glass-elevated flex w-full max-w-md flex-col gap-3 p-5"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-[15px] font-semibold text-white">新增 Muse 账号</h3>
              <button type="button" onClick={() => setShowAdd(false)} className="glass-btn h-7 w-7">
                <X className="h-4 w-4" />
              </button>
            </div>
            <input
              type="text"
              required
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="账号备注（如：Muse 主号 / 备用号 B）"
              className="glass-input"
            />
            <input
              type="text"
              value={newUrl}
              onChange={(e) => setNewUrl(e.target.value)}
              placeholder="https://muse.ai"
              className="glass-input"
            />
            <textarea
              value={newNotes}
              onChange={(e) => setNewNotes(e.target.value)}
              rows={2}
              placeholder="备注（可选）"
              className="glass-input resize-none"
            />
            <div className="flex justify-end gap-2 pt-1">
              <button type="button" onClick={() => setShowAdd(false)} className="glass-btn px-3 py-1.5 text-[12px]">
                取消
              </button>
              <button type="submit" className="glass-btn-primary px-4 py-1.5 text-[12px]">
                创建 Profile
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
