import { cloneElement, isValidElement, ReactElement, ReactNode, useEffect, useId } from 'react'
import { AlertTriangle, Loader2, X } from 'lucide-react'
import { motion, AnimatePresence } from 'framer-motion'
import { pretty } from '../utils/format'
import { InfoTip } from './InfoTip'

export function Card({ title, info, subtitle, actions, children, className = '' }: { title?: ReactNode; info?: ReactNode; subtitle?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-5 py-3.5">
          <div><div className="flex items-center gap-1"><h3 className="text-sm font-semibold text-navy-900">{title}</h3><InfoTip text={info} /></div>{subtitle && <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p>}</div>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  )
}

export function Stat({ label, info, value, hint, tone = 'default', icon }: { label: string; info?: ReactNode; value: ReactNode; hint?: ReactNode; tone?: 'default' | 'good' | 'warn' | 'bad'; icon?: ReactNode }) {
  const color = { default: 'text-navy-900', good: 'text-brand-600', warn: 'text-amber-600', bad: 'text-rose-600' }[tone]
  return (
    <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }} className="card p-4" data-testid={`stat-${label}`}>
      <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-slate-500"><span className="flex items-center gap-1">{label}<InfoTip text={info} title={label} /></span>{icon}</div>
      <div className={`mt-1.5 text-2xl font-semibold tabular-nums ${color}`}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-slate-500">{hint}</div>}
    </motion.div>
  )
}

const TONES: Record<string, string> = {
  neutral: 'bg-slate-100 text-slate-700', good: 'bg-emerald-100 text-emerald-800', warn: 'bg-amber-100 text-amber-800', bad: 'bg-rose-100 text-rose-800', info: 'bg-sky-100 text-sky-800', navy: 'bg-navy-100 text-navy-800',
}
export function Badge({ children, tone = 'neutral' }: { children: ReactNode; tone?: keyof typeof TONES }) {
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ${TONES[tone]}`}>{children}</span>
}
const STATUS_TONE: Record<string, string> = {
  AVAILABLE_FOR_EXAMINATION: 'good', APPROVED: 'good', RELEASED: 'good', VALID: 'good', COMPLETED: 'good', APPROVE: 'good', LOW: 'good', OK: 'good', RESOLVED: 'good', ACTIVE: 'good',
  REJECTED: 'bad', QUARANTINED: 'bad', CRITICAL: 'bad', INVALID: 'bad', DENY: 'bad', REJECT: 'bad', LOCKED: 'bad', DISABLED: 'bad', OPEN: 'bad',
  HIGH: 'warn', FLAGGED: 'warn', REVISION_REQUIRED: 'warn', REQUEST_CHANGES: 'warn', MEDIUM: 'warn', ALERT: 'warn', WARNING: 'warn', ACKNOWLEDGED: 'info',
  DRAFT: 'neutral', INFO: 'neutral', PENDING: 'neutral', ASSIGNED: 'info', AUTHORIZED: 'info', FINAL_SELECTED: 'info', CANDIDATES_GENERATED: 'info', BLUEPRINT_READY: 'info',
  SUBMITTED: 'info', IDENTITY_VERIFIED: 'info', TECHNICAL_REVIEW: 'navy', SUBJECT_REVIEW: 'navy', DIFFICULTY_REVIEW: 'navy', EASY: 'good', HARD: 'bad', NOTICE: 'info',
}
export const StatusBadge = ({ value }: { value?: string | null }) => (value ? <Badge tone={(STATUS_TONE[value] ?? 'neutral') as any}>{pretty(value)}</Badge> : null)

export function Button({ children, variant = 'primary', loading, ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'navy' | 'ghost' | 'danger'; loading?: boolean }) {
  return (
    <button {...rest} disabled={rest.disabled || loading} className={`btn-${variant} ${rest.className ?? ''}`}>
      {loading && <Loader2 className="h-4 w-4 animate-spin" />}{children}
    </button>
  )
}

export const Spinner = ({ label = 'Loading…' }: { label?: string }) => (
  <div className="flex items-center justify-center gap-2 py-10 text-sm text-slate-500" role="status"><Loader2 className="h-4 w-4 animate-spin" />{label}</div>
)
export function ErrorBox({ error }: { error: unknown }) {
  const msg = error instanceof Error ? error.message : String(error)
  return (
    <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2.5 text-sm text-rose-800">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /><span>{msg}</span>
    </div>
  )
}
export const Empty = ({ children = 'Nothing to show.' }: { children?: ReactNode }) => <div className="py-8 text-center text-sm text-slate-500">{children}</div>

export interface Col<T> { key: string; header: ReactNode; info?: ReactNode; render?: (r: T) => ReactNode; className?: string }
export function Table<T extends Record<string, any>>({ cols, rows, onRow, empty }: { cols: Col<T>[]; rows: T[]; onRow?: (r: T) => void; empty?: ReactNode }) {
  if (!rows.length) return <Empty>{empty}</Empty>
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full divide-y divide-slate-100">
        <thead><tr>{cols.map(c => <th key={c.key} className={`th ${c.className ?? ''}`}><span className="inline-flex items-center gap-1">{c.header}<InfoTip text={c.info} /></span></th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((r, i) => (
            <tr key={(r as any).id ?? i} onClick={onRow ? () => onRow(r) : undefined} className={onRow ? 'cursor-pointer hover:bg-slate-50' : ''}>
              {cols.map(c => <td key={c.key} className={`td ${c.className ?? ''}`}>{c.render ? c.render(r) : String(r[c.key] ?? '-')}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function Pagination({ total, limit, offset, onChange }: { total: number; limit: number; offset: number; onChange: (o: number) => void }) {
  if (total <= limit) return null
  return (
    <div className="mt-3 flex items-center justify-between text-xs text-slate-500">
      <span>{offset + 1}–{Math.min(offset + limit, total)} of {total}</span>
      <div className="flex gap-2">
        <Button variant="ghost" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>Previous</Button>
        <Button variant="ghost" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>Next</Button>
      </div>
    </div>
  )
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean }) {
  useEffect(() => { const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose(); if (open) window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h) }, [open, onClose])
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-navy-950/50 p-4 pt-16" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose}>
          <motion.div role="dialog" aria-label={title} className={`card w-full ${wide ? 'max-w-3xl' : 'max-w-lg'}`} initial={{ y: 12, opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: 8, opacity: 0 }} onClick={e => e.stopPropagation()}>
            <header className="flex items-center justify-between border-b border-slate-100 px-5 py-3"><h3 className="text-sm font-semibold">{title}</h3>
              <button aria-label="Close" onClick={onClose} className="rounded p-1 text-slate-500 hover:bg-slate-100"><X className="h-4 w-4" /></button></header>
            <div className="p-5">{children}</div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

export function Field({ label, info, error, children }: { label: string; info?: ReactNode; error?: string; children: ReactNode }) {
  const id = useId()
  const child = isValidElement(children) ? cloneElement(children as ReactElement<any>, { id: (children as ReactElement<any>).props.id ?? id }) : children
  return <div><div className="mb-1 flex items-center gap-1"><label className="label !mb-0" htmlFor={isValidElement(children) ? (children as ReactElement<any>).props.id ?? id : undefined}>{label}</label><InfoTip text={info} title={label} /></div>{child}{error && <p className="mt-1 text-xs text-rose-600" role="alert">{error}</p>}</div>
}
export const PageHeader = ({ title, info, subtitle, actions }: { title: string; info?: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) => (
  <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
    <div><div className="flex items-center gap-1.5"><h1 className="text-2xl font-semibold">{title}</h1><InfoTip text={info} title={title} /></div>{subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}</div>
    <div className="flex items-center gap-2">{actions}</div>
  </div>
)
export const Mono = ({ children }: { children: ReactNode }) => <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-700">{children}</code>
export function Tabs({ tabs, active, onChange }: { tabs: { id: string; label: string; info?: ReactNode }[]; active: string; onChange: (id: string) => void }) {
  return (
    <div className="mb-4 flex gap-1 overflow-x-auto border-b border-slate-200" role="tablist">
      {tabs.map(t => (
        <div key={t.id} className="flex items-center"><button role="tab" aria-selected={active === t.id} onClick={() => onChange(t.id)}
          className={`whitespace-nowrap border-b-2 px-3.5 py-2 text-sm font-medium ${active === t.id ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>{t.label}</button><InfoTip text={t.info} title={t.label} className="mr-2" /></div>
      ))}
    </div>
  )
}
