import type {
  AgyModelsResponse,
  Character,
  Job,
  JobEvent,
  MuseAccount,
  ResolvedAgyConfig,
  SettingsResponse,
  ZipInspect,
} from './types';

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      detail = data.detail || detail;
    } catch {
      detail = (await res.text()) || detail;
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export function mediaUrl(path?: string | null, download = false, width?: number): string {
  if (!path) return '';
  const q = new URLSearchParams({ path });
  if (download) q.set('download', 'true');
  else if (width) q.set('w', String(width));
  return `/api/media?${q.toString()}`;
}

export function fmtBytes(bytes?: number): string {
  if (!bytes) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

export function fmtDuration(sec?: number): string {
  if (!sec && sec !== 0) return '—';
  const s = Math.round(sec);
  const m = Math.floor(s / 60);
  const r = s % 60;
  return m > 0 ? `${m}:${String(r).padStart(2, '0')}` : `${sec.toFixed(1)}s`;
}

export const api = {
  // Characters
  listCharacters: () => req<{ items: Character[] }>('/api/characters'),
  createCharacter: (fd: FormData) =>
    req<Character>('/api/characters', { method: 'POST', body: fd }),
  deleteCharacter: (id: string) =>
    req<{ deleted: boolean }>(`/api/characters/${id}`, { method: 'DELETE' }),

  // Accounts
  listAccounts: () => req<{ items: MuseAccount[] }>('/api/accounts'),
  createAccount: (body: { name: string; base_url: string; notes: string; is_default: boolean }) =>
    req<MuseAccount>('/api/accounts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  setDefaultAccount: (id: string) =>
    req<MuseAccount>(`/api/accounts/${id}/set-default`, { method: 'POST' }),
  openAccountBrowser: (id: string) =>
    req<{ opened: boolean; url: string; profile_dir: string }>(
      `/api/accounts/${id}/open-browser`,
      { method: 'POST' }
    ),
  probeAccount: (id: string) =>
    req<Record<string, unknown>>(`/api/accounts/${id}/probe`, { method: 'POST' }),
  deleteAccount: (id: string, purgeProfile = false) =>
    req<{ deleted: boolean }>(`/api/accounts/${id}?purge_profile=${purgeProfile}`, {
      method: 'DELETE',
    }),

  // Jobs
  listJobs: (status?: string) =>
    req<{ items: Job[]; active_job_id: string | null; queued_count: number }>(
      `/api/jobs${status && status !== 'ALL' ? `?status=${status}` : ''}`
    ),
  getJob: (id: string) => req<{ job: Job; events: JobEvent[] }>(`/api/jobs/${id}`),
  uploadJob: (fd: FormData) => req<Job>('/api/jobs/upload', { method: 'POST', body: fd }),
  deleteJob: (id: string) => req<{ deleted: boolean }>(`/api/jobs/${id}`, { method: 'DELETE' }),
  scanJob: (id: string) => req<Job>(`/api/jobs/${id}/scan`, { method: 'POST' }),
  startJob: (id: string, body?: Record<string, unknown>) =>
    req<Job>(`/api/jobs/${id}/start`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    }),
  resumeJob: (id: string) => req<Job>(`/api/jobs/${id}/resume`, { method: 'POST' }),
  composeComparison: (id: string) =>
    req<{ queued: boolean }>(`/api/jobs/${id}/compose-comparison`, { method: 'POST' }),
  attachOutput: (id: string, kind: 'preview' | 'swapped' | 'source', file: File) => {
    const fd = new FormData();
    fd.append('kind', kind);
    fd.append('file', file);
    return req<Job>(`/api/jobs/${id}/attach-output`, { method: 'POST', body: fd });
  },
  inspectZip: (id: string) => req<ZipInspect>(`/api/jobs/${id}/zip-inspect`),
  openJobFolder: (id: string) =>
    req<{ opened: boolean; path: string }>(`/api/jobs/${id}/open-folder`, { method: 'POST' }),

  // Settings
  getSettings: () => req<SettingsResponse>('/api/settings'),
  getAgyModels: (refresh = false) =>
    req<AgyModelsResponse>(`/api/settings/agy-models${refresh ? '?refresh=true' : ''}`),
  putSettings: (values: Record<string, unknown>, clearApiKey = false) =>
    req<{ values: Record<string, unknown>; resolved_agy?: ResolvedAgyConfig; env?: SettingsResponse['env'] }>(
      '/api/settings',
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ values, clear_api_key: clearApiKey }),
      }
    ),
  testApiEngine: (body: { provider: 'openai_compat' | 'gemini'; base_url: string; api_key: string; model: string }) =>
    req<{ ok: boolean; provider: string; model: string; reply: Record<string, unknown> }>(
      '/api/settings/test-api',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }
    ),
  getSelectors: () => req<Record<string, unknown>>('/api/settings/selectors'),
  putSelectors: (body: Record<string, unknown>) =>
    req<Record<string, unknown>>('/api/settings/selectors', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
};
