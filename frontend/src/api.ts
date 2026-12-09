import { clearAuth, getToken } from './auth'

const BASE = '/api'

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  const response = await fetch(`${BASE}${path}`, { ...options, headers })
  if (!response.ok) {
    let message = `请求失败（${response.status}）`
    try {
      const data = await response.json()
      if (typeof data?.detail === 'string') message = data.detail
      else if (Array.isArray(data?.detail)) message = data.detail.map((d: any) => d.msg).join('；')
    } catch {
      // keep default
    }
    if (response.status === 401 && path !== '/auth/login') {
      clearAuth()
      if (window.location.pathname !== '/login') window.location.href = '/login'
    }
    throw new Error(message)
  }
  return response.json() as Promise<T>
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) }),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'PATCH', body: body === undefined ? undefined : JSON.stringify(body) }),
}

export function formatNumber(value: number, digits = 0): string {
  return new Intl.NumberFormat('zh-CN', {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
  }).format(value)
}

export function formatMoney(value: number): string {
  if (value >= 10000) return `${(value / 10000).toFixed(1)} 万`
  return `¥${formatNumber(value, 0)}`
}

export function timeRange(startMs: number, endMs: number): string {
  const fmt = (ms: number) => {
    const total = Math.floor(ms / 1000)
    const m = Math.floor(total / 60)
    const s = total % 60
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
  }
  return `${fmt(startMs)} — ${fmt(endMs)}`
}

export function statusLabel(status: string): string {
  const map: Record<string, string> = {
    draft: '草稿',
    review: '待审',
    ready: '待发布',
    published: '已发布',
    pilot: '试点',
    active: '在营',
    paused: '暂停',
    candidate: '候选',
    approved: '已采纳',
    rejected: '已拒绝',
    recorded: '已录制',
    processing: '处理中',
    done: '已完成',
  }
  return map[status] || status
}
