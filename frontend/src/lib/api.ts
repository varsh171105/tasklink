export type RunStatus = 'queued' | 'running' | 'waiting_for_user' | 'succeeded' | 'failed' | 'cancelled'

export interface Task {
  slug: string
  title: string
  instructions: string
  start_url: string | null
  created_at: string
  share_url: string
  has_replay: boolean
  run_count: number
  last_status: RunStatus | null
}

export interface Run {
  id: number
  task_slug: string
  status: RunStatus
  mode: 'agent' | 'replay'
  model: string | null
  result: string | null
  error: string | null
  steps_taken: number
  cost_usd: number | null
  created_at: string
  finished_at: string | null
}

export interface Step {
  index: number
  kind: 'action' | 'info' | 'handoff' | 'error' | 'done'
  text: string
  url: string | null
}

export interface Health {
  ok: boolean
  model: string
  browser: string
  api_key_set: boolean
  /** True on the computer TaskLink runs on; false for people opening a shared link. */
  owner: boolean
  /** The address clients use (the tunnel), empty when there is none. */
  public_url: string
}

export interface Profile {
  enabled: boolean
  window_open: boolean
  has_saved_data: boolean
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!res.ok) {
    let message = `Request failed (${res.status})`
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') message = body.detail
      else if (Array.isArray(body.detail)) message = body.detail.map((d: { msg: string }) => d.msg).join(', ')
    } catch {
      /* keep the generic message */
    }
    throw new ApiError(res.status, message)
  }
  return res.json() as Promise<T>
}

export const api = {
  health: () => request<Health>('/api/health'),
  listTasks: () => request<Task[]>('/api/tasks'),
  getTask: (slug: string) => request<Task>(`/api/tasks/${slug}`),
  createTask: (body: { instructions: string; title?: string; start_url?: string }) =>
    request<Task>('/api/tasks', { method: 'POST', body: JSON.stringify(body) }),
  clearReplay: (slug: string) => request<Task>(`/api/tasks/${slug}/replay`, { method: 'DELETE' }),
  startRun: (slug: string) => request<Run>(`/api/tasks/${slug}/runs`, { method: 'POST' }),
  // Run calls carry the task's slug: someone with a link can only reach runs of that task.
  getRun: (id: number, slug: string) => request<Run>(`/api/runs/${id}?slug=${slug}`),
  getSteps: (id: number, slug: string) => request<Step[]>(`/api/runs/${id}/steps?slug=${slug}`),
  getFrame: (id: number, slug: string) =>
    request<{ data: string; width: number; height: number; url: string }>(`/api/runs/${id}/frame?slug=${slug}`),
  resume: (id: number, slug: string, note = '') =>
    request<{ ok: boolean }>(`/api/runs/${id}/resume?slug=${slug}`, {
      method: 'POST',
      body: JSON.stringify({ note }),
    }),
  cancel: (id: number, slug: string) =>
    request<{ ok: boolean }>(`/api/runs/${id}/cancel?slug=${slug}`, { method: 'POST' }),
  getProfile: () => request<Profile>('/api/profile'),
  openSignInWindow: () => request<Profile>('/api/profile/open', { method: 'POST' }),
  closeSignInWindow: () => request<Profile>('/api/profile/close', { method: 'POST' }),
  forgetSignIns: () => request<Profile>('/api/profile', { method: 'DELETE' }),
}

export function shareUrl(slug: string, publicBase?: string) {
  // The tunnel's address when there is one, so a link copied on this Mac works on a client's device.
  return `${publicBase || window.location.origin}/t/${slug}`
}
