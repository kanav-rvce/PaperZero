import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { Activity, Database, FileCheck2, FileText, LayoutDashboard, LogOut, Menu, ShieldAlert, ClipboardCheck, ScrollText, Users as UsersIcon, KeyRound } from 'lucide-react'
import { useState } from 'react'
import { useAuth } from '../contexts/AuthContext'
import { pretty } from '../utils/format'
import { InfoTip } from '../components/InfoTip'
import type { Role } from '../types'
import { HOME } from '../App'

const NAV: { to: string; label: string; info: string; icon: any; roles: Role[] }[] = [
  { to: '/dashboard', label: 'Dashboard', info: "An at-a-glance summary of questions, reviews, examinations and security alerts across the system.", icon: LayoutDashboard, roles: ['ADMIN', 'EXAM_AUTHORITY', 'AUDITOR'] },
  { to: '/questions', label: 'Questions', info: "The list of exam questions. Setters create and track their own here; administrators, authorities and auditors see status and metadata only.", icon: FileText, roles: ['ADMIN', 'EXAM_AUTHORITY', 'AUDITOR', 'SETTER'] },
  { to: '/reviews', label: 'My Reviews', info: "Questions assigned to you for checking, and the reviews you have already completed.", icon: ClipboardCheck, roles: ['REVIEWER'] },
  { to: '/examinations', label: 'Examinations', info: "Plan an exam: define its blueprint, generate candidate papers, pick the final one and follow its release.", icon: FileCheck2, roles: ['ADMIN', 'EXAM_AUTHORITY', 'AUDITOR'] },
  { to: '/examinations', label: 'Release Console', info: "Examinations waiting for your approval. A paper is released only after enough release authorities approve.", icon: KeyRound, roles: ['RELEASE_AUTHORITY'] },
  { to: '/security', label: 'Security Ops', info: "Security alerts, risky user behaviour, reviewer relationships, access logs and integrity checks.", icon: ShieldAlert, roles: ['ADMIN', 'AUDITOR'] },
  { to: '/audit', label: 'Audit Explorer', info: "The permanent history of every action, with tools to prove it has not been altered.", icon: ScrollText, roles: ['ADMIN', 'AUDITOR'] },
  { to: '/database', label: 'Database Intelligence', info: "A look inside the PostgreSQL database: size, tables, indexes, materialized views and ready-made SQL demonstrations.", icon: Database, roles: ['ADMIN', 'AUDITOR'] },
  { to: '/users', label: 'Users', info: "Create accounts, see their roles and enable or disable them.", icon: UsersIcon, roles: ['ADMIN'] },
]

const ROLE_HELP: Record<Role, string> = {
  ADMIN: 'Administrator: manages users, assigns reviewers, plans examinations and monitors security. Cannot read question text or answer keys.',
  EXAM_AUTHORITY: 'Examination authority: plans examinations, generates candidate papers and can assign reviewers. Cannot read question text.',
  SETTER: 'Question setter: writes questions and submits them for review. Sees only their own questions.',
  REVIEWER: 'Reviewer: checks only the questions assigned to them, only during their stage, without knowing the author.',
  AUDITOR: 'Auditor: read-only oversight of the audit trail, security and database. Cannot read question text.',
  RELEASE_AUTHORITY: 'Release authority: one of several officials who must approve before a final paper is unlocked.',
}

export default function AppLayout() {
  const { user, activeRole, setActiveRole, logout } = useAuth()
  const nav = useNavigate()
  const [open, setOpen] = useState(false)
  const items = NAV.filter(n => activeRole && n.roles.includes(activeRole))
  return (
    <div className="flex min-h-screen">
      <aside className={`${open ? 'translate-x-0' : '-translate-x-full'} fixed inset-y-0 left-0 z-40 w-64 bg-navy-900 text-navy-100 transition-transform md:static md:translate-x-0`}>
        <div className="flex h-16 items-center gap-2.5 border-b border-white/10 px-5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-500 text-lg font-black text-navy-950">P</span>
          <div className="leading-tight"><div className="text-sm font-semibold text-white">PaperZero</div><div className="text-[10px] uppercase tracking-widest text-navy-300">Zero-trust exams</div></div>
        </div>
        <nav className="space-y-0.5 overflow-y-auto p-3" aria-label="Main">
          {items.map(n => (
            <div key={n.label} className="flex items-center gap-1"><NavLink to={n.to} onClick={() => setOpen(false)}
              className={({ isActive }) => `flex flex-1 items-center gap-3 rounded-lg px-3 py-2 text-sm ${isActive ? 'bg-white/10 text-white' : 'text-navy-200 hover:bg-white/5 hover:text-white'}`}>
              <n.icon className="h-4 w-4" />{n.label}
            </NavLink><InfoTip light title={n.label} text={n.info} /></div>
          ))}
        </nav>
        <div className="absolute inset-x-0 bottom-0 border-t border-white/10 p-4 text-[11px] leading-relaxed text-navy-300">
          <Activity className="mb-1 h-3.5 w-3.5 text-brand-400" />PostgreSQL is the single source of truth. Every action on this platform is hash-chained.
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-black/40 md:hidden" onClick={() => setOpen(false)} />}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur md:px-8">
          <button className="rounded p-2 text-slate-600 hover:bg-slate-100 md:hidden" aria-label="Open menu" onClick={() => setOpen(true)}><Menu className="h-5 w-5" /></button>
          <div className="hidden items-center gap-1 text-xs text-slate-500 md:flex">Acting as <b className="text-navy-900">{pretty(activeRole)}</b>
            <InfoTip title="Acting role" text={activeRole ? ROLE_HELP[activeRole] : undefined} />
            <span className="ml-4 inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-700"><span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500" />Live</span>
            <InfoTip title="Live updates" text="Lists, dashboards and status badges refresh themselves every few seconds, so changes made by other users appear without reloading. Open question text is not re-fetched on a timer, because every reading of it is logged." /></div>
          <div className="flex items-center gap-3">
            {user && user.roles.length > 1 && (
              <select aria-label="Acting role" className="input !w-auto !py-1.5 text-xs" value={activeRole ?? ''} onChange={e => { const r = e.target.value as Role; setActiveRole(r); nav(HOME[r]) }}>
                {user.roles.map(r => <option key={r} value={r}>{pretty(r)}</option>)}
              </select>
            )}
            <div className="text-right leading-tight"><div className="text-sm font-medium text-navy-900">{user?.full_name}</div><div className="text-[11px] text-slate-500">@{user?.username}</div></div>
            <button className="btn-ghost !px-2.5" aria-label="Log out" onClick={async () => { await logout(); nav('/login') }}><LogOut className="h-4 w-4" /></button>
          </div>
        </header>
        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 md:px-8"><Outlet /></main>
      </div>
    </div>
  )
}
