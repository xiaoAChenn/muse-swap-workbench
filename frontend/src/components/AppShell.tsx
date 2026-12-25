import React from 'react';
import {
  LayoutGrid,
  Plus,
  Users,
  Settings2,
  Wifi,
  WifiOff,
  Layers,
} from 'lucide-react';
import type { MuseAccount } from '../lib/types';

export type NavTab = 'board' | 'new' | 'characters' | 'settings';

interface AppShellProps {
  activeTab: NavTab;
  onNavigate: (tab: NavTab) => void;
  accounts: MuseAccount[];
  onSwitchAccount: (id: string) => void;
  wsConnected: boolean;
  attentionCount: number;
  activeJobId: string | null;
  queuedCount: number;
  children: React.ReactNode;
}

const NAV_ITEMS: { id: NavTab; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: 'board', label: '看板', icon: LayoutGrid },
  { id: 'new', label: '新建任务', icon: Plus },
  { id: 'characters', label: '角色库', icon: Users },
  { id: 'settings', label: '账号与设置', icon: Settings2 },
];

export const AppShell: React.FC<AppShellProps> = ({
  activeTab,
  onNavigate,
  accounts,
  onSwitchAccount,
  wsConnected,
  attentionCount,
  activeJobId,
  queuedCount,
  children,
}) => {
  const defaultAcc = accounts.find((a) => a.is_default) || accounts[0];

  return (
    <div className="relative min-h-screen w-full overflow-x-hidden">
      {/* Layered Monochrome Ambient Background */}
      <div className="ambient-canvas" />
      <div className="ambient-orb ambient-orb-1" />
      <div className="ambient-orb ambient-orb-2" />
      <div className="ambient-orb ambient-orb-3" />

      {/* Main Three-Tier Responsive Shell */}
      <div className="relative z-10 mx-auto flex min-h-screen w-full max-w-[1680px] gap-3 p-3 pb-24 md:p-4 md:pb-4">
        {/* ── Tablet / Desktop Floating Liquid Glass Sidebar ── */}
        <aside className="glass-shell sticky top-3 hidden h-[calc(100vh-24px)] shrink-0 flex-col justify-between p-3 md:flex md:w-[74px] xl:top-4 xl:h-[calc(100vh-32px)] xl:w-[228px]">
          <div className="flex flex-col gap-4">
            {/* Brand */}
            <button
              type="button"
              onClick={() => onNavigate('board')}
              className="flex items-center gap-2.5 px-1.5 py-1 text-left transition-transform duration-200 active:scale-95"
            >
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[12px] border border-white/25 bg-white/90 text-[#09090b] shadow-[inset_0_1px_0_rgba(255,255,255,1)]">
                <Layers className="h-4.5 w-4.5" strokeWidth={2.2} />
              </div>
              <div className="hidden min-w-0 xl:block">
                <div className="truncate text-[13px] font-semibold tracking-tight text-white/95">
                  MUSE SWAP
                </div>
                <div className="truncate text-[10px] tracking-[0.08em] text-white/45 uppercase">
                  Studio 26 · Glass
                </div>
              </div>
            </button>

            {/* Navigation */}
            <nav className="flex flex-col gap-1">
              {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
                const isActive = activeTab === id;
                const badge = id === 'board' && attentionCount > 0 ? attentionCount : 0;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => onNavigate(id)}
                    title={label}
                    className={`group relative flex items-center justify-center gap-2.5 rounded-[var(--r-ctrl)] px-2.5 py-2.5 text-[13px] font-medium transition-all duration-200 active:scale-[0.97] xl:justify-start ${
                      isActive
                        ? 'border border-white/25 bg-white/[0.15] text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.28)]'
                        : 'border border-transparent text-white/62 hover:border-white/10 hover:bg-white/[0.08] hover:text-white/95'
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span className="hidden truncate xl:inline">{label}</span>
                    {badge > 0 && (
                      <span className="glass-pill-solid ml-auto flex h-4.5 min-w-4.5 items-center justify-center rounded-full px-1 text-[10px] md:absolute md:right-1 md:top-1 xl:static">
                        {badge}
                      </span>
                    )}
                  </button>
                );
              })}
            </nav>
          </div>

          {/* Bottom Status Module (Desktop full / Tablet compact) */}
          <div className="flex flex-col gap-2">
            {accounts.length > 0 && (
              <div className="hidden rounded-[var(--r-ctrl)] border border-white/10 bg-black/25 p-2.5 xl:block">
                <div className="mb-1.5 flex items-center justify-between text-[10px] tracking-wider text-white/45 uppercase">
                  <span>Muse 账号</span>
                  <span className={`h-1.5 w-1.5 rounded-full ${defaultAcc?.status === 'ready' ? 'bg-white' : 'bg-white/35'}`} />
                </div>
                <select
                  aria-label="切换默认 Muse 账号"
                  value={defaultAcc?.id || ''}
                  onChange={(e) => onSwitchAccount(e.target.value)}
                  className="w-full cursor-pointer rounded-[8px] border border-white/12 bg-white/[0.06] px-2 py-1.5 text-[12px] text-white/90 outline-none transition hover:border-white/25"
                >
                  {accounts.map((a) => (
                    <option key={a.id} value={a.id} className="bg-[#141418] text-white">
                      {a.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="flex items-center justify-center gap-2 rounded-[var(--r-ctrl)] border border-white/10 bg-white/[0.04] px-2 py-2 text-[11px] text-white/60 xl:justify-between">
              <div className="flex items-center gap-1.5">
                {wsConnected ? (
                  <Wifi className="h-3.5 w-3.5 text-white/85" />
                ) : (
                  <WifiOff className="h-3.5 w-3.5 text-white/35" />
                )}
                <span className="hidden xl:inline">{wsConnected ? '实时同步在线' : '连接断开'}</span>
              </div>
              <span className="hidden text-[10px] text-white/45 xl:inline">
                {activeJobId ? `运行 · 队列 ${queuedCount}` : '空闲'}
              </span>
            </div>
          </div>
        </aside>

        {/* ── Main Content Stage ── */}
        <div className="flex min-w-0 flex-1 flex-col gap-3">
          {/* Floating Top Status Island */}
          <header className="glass-shell flex items-center justify-between gap-3 px-3.5 py-2.5 md:px-4">
            <div className="flex min-w-0 items-center gap-2.5">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] bg-white/90 text-[#09090b] md:hidden">
                <Layers className="h-4 w-4" strokeWidth={2.2} />
              </div>
              <div className="min-w-0">
                <div className="truncate text-[14px] font-semibold tracking-tight text-white/95 md:text-[15px]">
                  {activeTab === 'board' && '换角任务看板'}
                  {activeTab === 'new' && '新建换角任务'}
                  {activeTab === 'characters' && '五视图角色资产库'}
                  {activeTab === 'settings' && 'Muse 多账号与引擎设置'}
                </div>
                <div className="hidden truncate text-[11px] text-white/45 sm:block">
                  本地 agy + muse-swap 打包 · 自动发给 muse.ai · 后续手动操作
                </div>
              </div>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              {activeJobId && (
                <span className="glass-pill text-white/85">
                  <span className="dot-pulse h-1.5 w-1.5 rounded-full bg-white" />
                  <span className="hidden sm:inline">队列运行中</span>
                  {queuedCount > 0 && <span>+{queuedCount}</span>}
                </span>
              )}
              {attentionCount > 0 && (
                <button
                  type="button"
                  onClick={() => onNavigate('board')}
                  className="glass-pill glass-pill-solid cursor-pointer active:scale-95"
                >
                  <span>待处理 {attentionCount}</span>
                </button>
              )}
              {activeTab !== 'new' && (
                <button
                  type="button"
                  onClick={() => onNavigate('new')}
                  className="glass-btn-primary px-3 py-1.5 text-[12px]"
                >
                  <Plus className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">新建任务</span>
                </button>
              )}
            </div>
          </header>

          {/* Dynamic Workspace Container */}
          <main className="min-w-0 flex-1">{children}</main>
        </div>
      </div>

      {/* ── Phone Floating Liquid Glass Bottom Dock (<768px) ── */}
      <nav
        className="glass-elevated fixed inset-x-3 bottom-3 z-40 flex items-center justify-around px-2 py-2 md:hidden"
        style={{ borderRadius: '26px' }}
      >
        {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
          const isActive = activeTab === id;
          const badge = id === 'board' && attentionCount > 0 ? attentionCount : 0;
          return (
            <button
              key={id}
              type="button"
              onClick={() => onNavigate(id)}
              className={`relative flex flex-1 flex-col items-center gap-0.5 rounded-[18px] py-1.5 text-[10px] font-medium transition-all duration-200 active:scale-95 ${
                isActive ? 'bg-white/[0.16] text-white' : 'text-white/55'
              }`}
            >
              <Icon className="h-4.5 w-4.5" />
              <span>{label}</span>
              {badge > 0 && (
                <span className="absolute right-3 top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-white px-1 text-[9px] font-bold text-[#09090b]">
                  {badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>
    </div>
  );
};
