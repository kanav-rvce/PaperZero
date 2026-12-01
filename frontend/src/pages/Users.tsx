import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Plus } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../services/api'
import { useGet } from '../hooks/useApi'
import { Badge, Button, Card, ErrorBox, Field, Modal, PageHeader, Spinner, StatusBadge, Table } from '../components/ui'
import { fmtDate } from '../utils/format'
import { InfoTip } from '../components/InfoTip'
import type { Taxonomy } from '../types'

const ROLES = ['ADMIN', 'EXAM_AUTHORITY', 'SETTER', 'REVIEWER', 'AUDITOR', 'RELEASE_AUTHORITY']
const schema = z.object({ username: z.string().regex(/^[a-z0-9_.]{3,40}$/, 'lowercase letters, digits, . _ (3-40)'), email: z.string().email(), full_name: z.string().min(2),
  password: z.string().min(10, 'At least 10 characters'), institution_id: z.coerce.number().min(1), role: z.string().min(1) })
type F = z.infer<typeof schema>

export default function Users() {
  const qc = useQueryClient(); const { data, error, isLoading } = useGet<any>('/users', { limit: 200 }); const tax = useGet<Taxonomy>('/meta/taxonomy')
  const [open, setOpen] = useState(false); const [err, setErr] = useState<unknown>(null)
  const { register, handleSubmit, reset, formState: { errors, isSubmitting } } = useForm<F>({ resolver: zodResolver(schema) as any })
  const create = async (v: F) => { setErr(null); try { await api('/users', { body: { ...v, roles: [v.role] } }); await qc.invalidateQueries(); reset(); setOpen(false) } catch (e) { setErr(e) } }
  const toggle = async (u: any) => { try { await api(`/users/${u.id}`, { method: 'PATCH', body: { status: u.status === 'ACTIVE' ? 'DISABLED' : 'ACTIVE', expected_row_version: u.row_version } }); await qc.invalidateQueries() } catch (e) { setErr(e) } }
  return (
    <>
      <PageHeader title="Users & roles" info="Everyone who can sign in. A user's role decides which screens and data they get." subtitle="Passwords are Argon2id hashed; signing keys are held outside the database." actions={<><Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" />New user</Button><InfoTip title="New user" text="Creates an account with one role." /></>} />
      {!!err && <div className="mb-4"><ErrorBox error={err} /></div>}
      <Card title="Accounts" info="One row per user. Disable blocks sign-in immediately; Enable restores it and also unlocks a locked account.">{isLoading ? <Spinner /> : error ? <ErrorBox error={error} /> :
        <Table rows={data.items} cols={[{ key: 'full_name', header: 'Name', info: 'Person\'s full name.' }, { key: 'username', header: 'Username', info: 'Name used to sign in.' }, { key: 'institution', header: 'Institution', info: 'Organisation the person belongs to. Reviewers never review questions from their own institution.' },
          { key: 'roles', header: 'Roles', info: 'Setter writes questions; Reviewer checks them; Exam authority builds exams; Release authority approves release; Auditor oversees; Admin manages.', render: r => <span className="flex flex-wrap gap-1">{r.roles.map((x: string) => <Badge key={x} tone="navy">{x}</Badge>)}</span> },
          { key: 'status', header: 'Status', info: 'Active, Disabled, or Locked after repeated wrong passwords.', render: r => <StatusBadge value={r.status} /> }, { key: 'last_login_at', header: 'Last login', info: 'Most recent successful sign-in.', render: r => fmtDate(r.last_login_at) },
          { key: 'act', header: '', render: r => <Button variant="ghost" onClick={() => toggle(r)}>{r.status === 'ACTIVE' ? 'Disable' : 'Enable'}</Button> }]} />}</Card>
      <Modal open={open} onClose={() => setOpen(false)} title="Create user">
        <form onSubmit={handleSubmit(create)} className="space-y-3" noValidate>
          <Field label="Full name" info="The person's name." error={errors.full_name?.message}><input className="input" {...register('full_name')} /></Field>
          <Field label="Username" info="Sign-in name: 3-40 lowercase letters, digits, dots or underscores." error={errors.username?.message}><input className="input" {...register('username')} /></Field>
          <Field label="Email" info="Contact email address." error={errors.email?.message}><input className="input" {...register('email')} /></Field>
          <Field label="Password" info="At least 10 characters." error={errors.password?.message}><input type="password" className="input" {...register('password')} /></Field>
          <Field label="Institution" info="Organisation the user belongs to; used to avoid conflicts of interest."><select className="input" {...register('institution_id')}>{tax.data?.institutions.map(i => <option key={i.id} value={i.id}>{i.name}</option>)}</select></Field>
          <Field label="Role" info="What the user is allowed to do."><select className="input" {...register('role')}>{ROLES.map(r => <option key={r}>{r}</option>)}</select></Field>
          <div className="flex justify-end"><Button type="submit" loading={isSubmitting}>Create</Button></div>
        </form>
      </Modal>
    </>
  )
}
