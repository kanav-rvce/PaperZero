import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../services/api'
import { useAuth } from '../contexts/AuthContext'

export const LIVE_MS = 3000

/** How often a screen re-reads an endpoint. `false` = only on demand.
 *  `/questions/{id}` and its history are never polled: reads are access-logged (and raise exposure or alerts). */
export function liveInterval(path: string): number | false {
  if (/^\/questions\/\d+(\/history)?$/.test(path) || path === '/meta/taxonomy' || path === '/analytics/sql-demos') return false
  if (path.startsWith('/analytics/database') || path === '/security/insider-risk') return 15000
  return LIVE_MS
}

/** GET query keyed by path, query-string and acting role (a role switch must never reuse another role's cached data).
 *  Lists and dashboards refresh automatically so work done by other users appears without reloading the page. */
export function useGet<T = any>(path: string | null, query?: Record<string, any>, opts: { enabled?: boolean; refetchInterval?: number } = {}) {
  const { activeRole } = useAuth()
  const every = path ? opts.refetchInterval ?? liveInterval(path) : false
  const live = every !== false
  return useQuery<T>({
    queryKey: [path, query, activeRole], queryFn: () => api<T>(path!, { query }), enabled: !!path && opts.enabled !== false,
    refetchInterval: every, ...(live ? { staleTime: 0, refetchOnMount: 'always' as const, refetchOnWindowFocus: 'always' as const } : {}),
  })
}
export function usePost<T = any, B = any>(path: string | ((b: B) => string), opts: { method?: string; invalidate?: string[] } = {}) {
  const qc = useQueryClient()
  return useMutation<T, Error, B>({
    mutationFn: (body: B) => api<T>(typeof path === 'function' ? path(body) : path, { method: opts.method ?? 'POST', body: (body as any) ?? {} }),
    onSuccess: () => { (opts.invalidate ?? []).forEach(k => qc.invalidateQueries({ predicate: q => String(q.queryKey[0] ?? '').startsWith(k) })) },
  })
}
