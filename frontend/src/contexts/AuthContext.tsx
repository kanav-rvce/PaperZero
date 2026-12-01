import { createContext, useCallback, useContext, useEffect, useMemo, useState, ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api, roleStore, tokenStore } from '../services/api'
import type { Role, User } from '../types'

interface AuthCtx {
  user: User | null; loading: boolean; activeRole: Role | null
  login: (u: string, p: string) => Promise<User>; logout: () => Promise<void>; setActiveRole: (r: Role) => void
  hasRole: (...r: Role[]) => boolean
}
const Ctx = createContext<AuthCtx>(null as unknown as AuthCtx)
export const useAuth = () => useContext(Ctx)

const PRIORITY: Role[] = ['ADMIN', 'EXAM_AUTHORITY', 'AUDITOR', 'RELEASE_AUTHORITY', 'REVIEWER', 'SETTER']

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const [activeRole, setActive] = useState<Role | null>(null)

  const pick = (u: User): Role => {
    const saved = roleStore.get() as Role | null
    const r = saved && u.roles.includes(saved) ? saved : PRIORITY.find(x => u.roles.includes(x)) ?? u.roles[0]
    roleStore.set(r); return r
  }
  useEffect(() => {
    const onLogout = () => { qc.clear(); setUser(null); setActive(null) }
    window.addEventListener('pz-logout', onLogout)
    if (!tokenStore.get()) { setLoading(false); return () => window.removeEventListener('pz-logout', onLogout) }
    api<User>('/auth/me').then(u => { setUser(u); setActive(pick(u)) }).catch(() => tokenStore.clear()).finally(() => setLoading(false))
    return () => window.removeEventListener('pz-logout', onLogout)
  }, [])

  const login = useCallback(async (username: string, password: string) => {
    const r = await api<{ access_token: string; user: User }>('/auth/login', { body: { username, password, device: navigator.userAgent.slice(0, 80) } })
    qc.clear()   // never show one account the data cached for another
    tokenStore.set(r.access_token); setUser(r.user); setActive(pick(r.user)); return r.user
  }, [qc])
  const logout = useCallback(async () => {
    try { await api('/auth/logout', { method: 'POST' }) } catch { /* already invalid */ }
    tokenStore.clear(); qc.clear(); setUser(null); setActive(null)
  }, [qc])
  const setActiveRole = useCallback((r: Role) => { roleStore.set(r); setActive(r) }, [])
  const hasRole = useCallback((...r: Role[]) => !!activeRole && r.includes(activeRole), [activeRole])
  const value = useMemo(() => ({ user, loading, activeRole, login, logout, setActiveRole, hasRole }), [user, loading, activeRole, login, logout, setActiveRole, hasRole])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}
