import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Navigate, useNavigate } from 'react-router-dom'
import { ShieldCheck, Lock, ChevronDown } from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { Button, ErrorBox, Field } from '../components/ui'
import { InfoTip } from '../components/InfoTip'
import { DEMO_GROUPS, DemoAccount } from '../content/demoAccounts'
import { HOME } from '../App'

const schema = z.object({ username: z.string().min(3, 'Username is required'), password: z.string().min(1, 'Password is required') })
type F = z.infer<typeof schema>

export default function Login() {
  const { login, user, activeRole } = useAuth()
  const nav = useNavigate()
  const [error, setError] = useState<unknown>(null)
  const { register, handleSubmit, setValue, formState: { errors, isSubmitting } } = useForm<F>({ resolver: zodResolver(schema) })
  if (user && activeRole) return <Navigate to={HOME[activeRole]} replace />
  const onSubmit = async (v: F) => {
    setError(null)
    try { await login(v.username, v.password); nav('/') } catch (e) { setError(e) }
  }
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden flex-col justify-between bg-navy-900 p-12 text-navy-100 lg:flex">
        <div className="flex items-center gap-3"><span className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-500 text-xl font-black text-navy-950">P</span><span className="text-lg font-semibold text-white">PaperZero</span></div>
        <div>
          <h2 className="max-w-md text-3xl font-semibold leading-tight text-white">No individual should be able to reconstruct the paper before it is authorised to exist.</h2>
          <p className="mt-4 max-w-md text-sm text-navy-300">Database-enforced review workflows, hash-chained audit, randomised reviewer fragmentation and t-of-n release authorisation.</p>
          <ul className="mt-8 space-y-2 text-sm text-navy-200">
            {['Versioned, cryptographically identified questions', 'Row-level security: reviewers see only what they are assigned', 'Tamper-evident audit ledger with Merkle roots', 'Constraint-based candidate generation + independent AI checks'].map(t => <li key={t} className="flex gap-2"><ShieldCheck className="mt-0.5 h-4 w-4 text-brand-400" />{t}</li>)}
          </ul>
        </div>
        <p className="text-xs text-navy-400">Prototype for a DBMS Experiential Learning project - all data is synthetic.</p>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <div className="flex items-center gap-1.5"><h1 className="text-2xl font-semibold">Sign in</h1><InfoTip title="What is PaperZero?" text="A prototype system for preparing examination papers securely. Setters write questions, reviewers check them, authorities build papers from approved questions, and several officials must agree before a paper is released. Every action is recorded." /></div>
          <p className="mt-1 text-sm text-slate-500">Use your PaperZero credentials.</p>
          <form onSubmit={handleSubmit(onSubmit)} className="mt-6 space-y-4" noValidate>
            <Field label="Username" info="Your account name. For a demo, pick an account from the list below." error={errors.username?.message}><input className="input" autoComplete="username" {...register('username')} /></Field>
            <Field label="Password" info="Your account password. Five wrong attempts lock the account." error={errors.password?.message}><input className="input" type="password" autoComplete="current-password" {...register('password')} /></Field>
            {!!error && <ErrorBox error={error} />}
            <Button type="submit" loading={isSubmitting} className="w-full"><Lock className="h-4 w-4" />Sign in</Button>
          </form>
          <DemoAccounts onPick={a => { setValue('username', a.username, { shouldValidate: true }); setValue('password', a.password, { shouldValidate: true }); setError(null) }} />
        </div>
      </div>
    </div>
  )
}

function DemoAccounts({ onPick }: { onPick: (a: DemoAccount) => void }) {
  const [open, setOpen] = useState(false)
  const [picked, setPicked] = useState<DemoAccount | null>(null)
  return (
    <div className="mt-8 rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex items-center gap-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Demo accounts
        <InfoTip title="Demo accounts" text="Ready-made practice users, one or more per job in the examination process. Pick one to fill in its username and password, then press the sign-in button. The i button beside each account explains what that person does. All data is synthetic." /></div>
      <button type="button" aria-expanded={open} aria-controls="demo-list" onClick={() => setOpen(!open)} className="input mt-2 flex items-center justify-between text-left">
        <span>{picked ? <><b>{picked.username}</b> <span className="text-slate-500">- {picked.name}</span></> : <span className="text-slate-500">Choose a demo account…</span>}</span>
        <ChevronDown className={`h-4 w-4 text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <ul id="demo-list" className="mt-2 max-h-72 overflow-y-auto rounded-lg border border-slate-200">
          {DEMO_GROUPS.map(g => (
            <li key={g.role}>
              <div className="sticky top-0 bg-slate-100 px-3 py-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">{g.role}</div>
              <ul>{g.accounts.map(a => (
                <li key={a.username} className="flex items-center gap-2 border-t border-slate-100 px-2 hover:bg-brand-50">
                  <InfoTip title={`${a.username} - ${g.role}`} text={a.about} />
                  <button type="button" className="flex flex-1 items-center justify-between py-2 text-left text-sm" onClick={() => { onPick(a); setPicked(a); setOpen(false) }}>
                    <b className="text-navy-900">{a.username}</b><span className="text-xs text-slate-500">{a.name}</span>
                  </button>
                </li>))}</ul>
            </li>))}
        </ul>)}
      <p className="mt-2 text-xs text-slate-500">Each account has its own password; selecting one fills it in for you.</p>
    </div>
  )
}
