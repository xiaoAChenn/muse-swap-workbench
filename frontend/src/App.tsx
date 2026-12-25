import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AppShell, type NavTab } from './components/AppShell';
import { JobsBoard } from './pages/JobsBoard';
import { NewJob } from './pages/NewJob';
import { JobDetail } from './pages/JobDetail';
import { Characters } from './pages/Characters';
import { AccountsSettings } from './pages/AccountsSettings';
import { api } from './lib/api';
import type { Character, Job, JobEvent, MuseAccount } from './lib/types';

export default function App() {
  const [tab, setTab] = useState<NavTab>('board');
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);

  const [jobs, setJobs] = useState<Job[]>([]);
  const [characters, setCharacters] = useState<Character[]>([]);
  const [accounts, setAccounts] = useState<MuseAccount[]>([]);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [queuedCount, setQueuedCount] = useState(0);

  const [wsConnected, setWsConnected] = useState(false);
  const [liveEvents, setLiveEvents] = useState<JobEvent[]>([]);
  const [toast, setToast] = useState<string | null>(null);
  const toastTimer = useRef<number | null>(null);
  const selectedJobIdRef = useRef<string | null>(selectedJobId);

  useEffect(() => {
    selectedJobIdRef.current = selectedJobId;
    setLiveEvents((prev) => (prev.length === 0 ? prev : []));
  }, [selectedJobId]);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 3200);
  }, []);

  const refreshJobs = useCallback(async () => {
    const res = await api.listJobs();
    setJobs(res.items);
    setActiveJobId(res.active_job_id);
    setQueuedCount(res.queued_count);
  }, []);

  const refreshCharacters = useCallback(async () => {
    const res = await api.listCharacters();
    setCharacters(res.items);
  }, []);

  const refreshAccounts = useCallback(async () => {
    const res = await api.listAccounts();
    setAccounts(res.items);
  }, []);

  useEffect(() => {
    Promise.all([refreshJobs(), refreshCharacters(), refreshAccounts()]).catch((err) => {
      showToast(err instanceof Error ? err.message : '初始化数据失败');
    });
  }, [refreshJobs, refreshCharacters, refreshAccounts, showToast]);

  // WebSocket live event stream with auto-reconnect
  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let timer: number | null = null;

    const connect = () => {
      if (closed) return;
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
      ws = new WebSocket(`${proto}://${window.location.host}/ws/events`);
      ws.onopen = () => setWsConnected(true);
      ws.onclose = () => {
        setWsConnected(false);
        if (!closed) timer = window.setTimeout(connect, 2500);
      };
      ws.onmessage = (e) => {
        try {
          const msg = JSON.parse(e.data);
          if (msg.type === 'queue_status') {
            setActiveJobId(msg.active_job_id || null);
            setQueuedCount(Number(msg.queued_count || 0));
          } else if (msg.type === 'job_update' && msg.job) {
            setJobs((prev) => {
              const exists = prev.some((j) => j.id === msg.job.id);
              return exists
                ? prev.map((j) => (j.id === msg.job.id ? msg.job : j))
                : [msg.job, ...prev];
            });
          } else if (msg.type === 'job_event' && msg.event) {
            if (selectedJobIdRef.current && msg.event.job_id === selectedJobIdRef.current) {
              setLiveEvents((prev) => [...prev.slice(-199), msg.event]);
            }
          }
        } catch {
          // ignore malformed frame
        }
      };
    };

    connect();
    return () => {
      closed = true;
      if (timer) window.clearTimeout(timer);
      ws?.close();
    };
  }, []);

  const attentionCount = useMemo(
    () =>
      jobs.filter((j) =>
        ['NEEDS_USER_ACTION', 'WAITING_CAST_PICK'].includes(j.status)
      ).length,
    [jobs]
  );

  const handleSwitchAccount = async (id: string) => {
    try {
      await api.setDefaultAccount(id);
      await refreshAccounts();
      const target = accounts.find((a) => a.id === id);
      showToast(`已切换默认 Muse 账号为「${target?.name || id}」`);
    } catch (err) {
      showToast(err instanceof Error ? err.message : '切换失败');
    }
  };

  const handleNavigate = (next: NavTab) => {
    setSelectedJobId(null);
    setTab(next);
  };

  return (
    <AppShell
      activeTab={tab}
      onNavigate={handleNavigate}
      accounts={accounts}
      onSwitchAccount={handleSwitchAccount}
      wsConnected={wsConnected}
      attentionCount={attentionCount}
      activeJobId={activeJobId}
      queuedCount={queuedCount}
    >
      {selectedJobId ? (
        <JobDetail
          jobId={selectedJobId}
          liveJob={jobs.find((j) => j.id === selectedJobId) || null}
          characters={characters}
          accounts={accounts}
          liveEvents={liveEvents}
          onBack={() => setSelectedJobId(null)}
          onRefreshBoard={refreshJobs}
          onToast={showToast}
        />
      ) : tab === 'board' ? (
        <JobsBoard
          jobs={jobs}
          characters={characters}
          accounts={accounts}
          onSelectJob={(id) => setSelectedJobId(id)}
          onNewJob={() => setTab('new')}
          onRefresh={refreshJobs}
          onToast={showToast}
        />
      ) : tab === 'new' ? (
        <NewJob
          characters={characters}
          accounts={accounts}
          onCreated={async (job) => {
            await refreshJobs();
            setTab('board');
            setSelectedJobId(job.id);
          }}
          onRefreshCharacters={refreshCharacters}
          onToast={showToast}
        />
      ) : tab === 'characters' ? (
        <Characters
          characters={characters}
          onRefresh={refreshCharacters}
          onToast={showToast}
        />
      ) : (
        <AccountsSettings
          accounts={accounts}
          onRefreshAccounts={refreshAccounts}
          onToast={showToast}
        />
      )}

      {/* Subtle Glass Toast */}
      {toast && (
        <div className="glass-elevated fixed left-1/2 top-5 z-[60] -translate-x-1/2 rounded-full px-4 py-2 text-[12px] font-medium text-white shadow-lg">
          {toast}
        </div>
      )}
    </AppShell>
  );
}
