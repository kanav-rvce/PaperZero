export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}
const TOKEN_KEY = 'pz_token'
const ROLE_KEY = 'pz_role'
const safe = {
  get: (k: string) => { try { return sessionStorage.getItem(k) } catch { return null } },
  set: (k: string, v: string) => { try { sessionStorage.setItem(k, v) } catch { /* storage unavailable */ } },
  del: (k: string) => { try { sessionStorage.removeItem(k) } catch { /* ignore */ } },
}
export const tokenStore = { get: () => safe.get(TOKEN_KEY), set: (t: string) => safe.set(TOKEN_KEY, t), clear: () => { safe.del(TOKEN_KEY); safe.del(ROLE_KEY) } }
export const roleStore = { get: () => safe.get(ROLE_KEY), set: (r: string) => safe.set(ROLE_KEY, r) }

type Opts = { method?: string; body?: unknown; query?: Record<string, string | number | boolean | undefined | null> }

export async function api<T = any>(path: string, opts: Opts = {}): Promise<T> {
  const qs = opts.query
    ? '?' + Object.entries(opts.query).filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join('&')
    : ''
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  const t = tokenStore.get(); if (t) headers.Authorization = `Bearer ${t}`
  const r = roleStore.get(); if (r) headers['X-Acting-Role'] = r
  const res = await fetch(`/api${path}${qs === '?' ? '' : qs}`, { method: opts.method ?? (opts.body ? 'POST' : 'GET'), headers, body: opts.body ? JSON.stringify(opts.body) : undefined })
  let data: any = null
  try { data = await res.json() } catch { /* empty body */ }
  if (!res.ok) {
    if (res.status === 401 && t) { tokenStore.clear(); window.dispatchEvent(new Event('pz-logout')) }
    const d = data?.detail
    const msg = typeof d === 'string' ? d : Array.isArray(d) ? d.map((e: any) => `${(e.loc || []).slice(1).join('.')}: ${e.msg}`).join('; ') : res.statusText
    throw new ApiError(res.status, msg || 'Request failed')
  }
  return data as T
}
