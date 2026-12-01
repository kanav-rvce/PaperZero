import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Plus } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../services/api'
import { useGet } from '../hooks/useApi'
import { useAuth } from '../contexts/AuthContext'
import { Button, Card, ErrorBox, Field, Modal, PageHeader, Spinner, StatusBadge, Table } from '../components/ui'
import { fmtDate } from '../utils/format'
import { InfoTip } from '../components/InfoTip'
import type { Exam } from '../types'

const schema = z.object({
  name: z.string().min(3, 'Name is required'), exam_date: z.string().min(1, 'Date is required'), duration_minutes: z.coerce.number().min(10).max(600),
  total_marks: z.coerce.number().gt(0), num_questions: z.coerce.number().int().min(1).max(300), candidate_target: z.coerce.number().int().min(2).max(20),
  auth_threshold: z.coerce.number().int().min(1), auth_pool_size: z.coerce.number().int().min(1), max_exposure_score: z.coerce.number().min(0).max(100), negative_marking: z.boolean(),
}).refine(v => v.auth_pool_size >= v.auth_threshold, { path: ['auth_pool_size'], message: 'Pool must be at least the threshold' })
type F = z.infer<typeof schema>

export default function Examinations() {
  const { hasRole } = useAuth(); const nav = useNavigate(); const qc = useQueryClient()
  const { data, error, isLoading } = useGet<{ items: Exam[] }>('/examinations')
  const [open, setOpen] = useState(false); const [err, setErr] = useState<unknown>(null)
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<F>({ resolver: zodResolver(schema) as any,
    defaultValues: { duration_minutes: 120, total_marks: 74, num_questions: 40, candidate_target: 8, auth_threshold: 3, auth_pool_size: 4, max_exposure_score: 60, negative_marking: true } })
  const create = async (v: F) => {
    setErr(null)
    try { const r = await api<{ id: number }>('/examinations', { body: { ...v, exam_date: new Date(v.exam_date).toISOString() } }); await qc.invalidateQueries(); nav(`/examinations/${r.id}`) } catch (e) { setErr(e) }
  }
  return (
    <>
      <PageHeader title={hasRole('RELEASE_AUTHORITY') ? 'Release console' : 'Examinations'} info={hasRole('RELEASE_AUTHORITY') ? 'All examinations and how far each has progressed. Open one that is ready (Final selected) to give your approval.' : 'All examinations and their progress. Open one to set its blueprint, generate papers and follow its release.'} subtitle="Blueprint → candidates → verifiable random selection → t-of-n authorisation → controlled release."
        actions={hasRole('ADMIN', 'EXAM_AUTHORITY') && <><Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" />New examination</Button><InfoTip title="New examination" text="Creates an exam in Draft. You then add its blueprint on its own page." /></>} />
      <Card title="Examination list" info="Each row is one exam. Click it for details. Stages: Draft → Blueprint ready → Candidates generated → Final selected → Authorized → Released.">{isLoading ? <Spinner /> : error ? <ErrorBox error={error} /> :
        <Table<Exam> rows={data!.items.map(e => ({ ...e, id: e.examination_id }))} onRow={r => nav(`/examinations/${r.examination_id}`)} cols={[
          { key: 'name', header: 'Examination', info: 'Name of the exam.', render: r => <span className="font-medium text-navy-900">{r.name}</span> }, { key: 'exam_date', header: 'Date', render: r => fmtDate(r.exam_date) },
          { key: 'status', header: 'Status', info: 'Current stage of the exam.', render: r => <StatusBadge value={r.status} /> }, { key: 'num_questions', header: 'Questions', info: 'How many questions the paper contains.' }, { key: 'total_marks', header: 'Marks', info: 'Maximum score of the paper.' },
          { key: 'candidates', header: 'Candidates', info: 'Alternative draft papers: how many passed every check, out of all generated.', render: r => `${r.valid_candidates} valid / ${r.candidates}` }, { key: 'approvals', header: 'Authorisations', info: 'Release approvals received out of the number required.', render: r => `${r.approvals} / ${r.auth_threshold}` }]} />}
      </Card>
      <Modal open={open} onClose={() => setOpen(false)} title="Create examination" wide>
        <form onSubmit={handleSubmit(create)} className="grid gap-4 md:grid-cols-2" noValidate>
          <div className="md:col-span-2"><Field label="Name" info="A title for the exam." error={errors.name?.message}><input className="input" {...register('name')} /></Field></div>
          <Field label="Date & time" info="When the exam is scheduled." error={errors.exam_date?.message}><input className="input" type="datetime-local" {...register('exam_date')} /></Field>
          <Field label="Duration (min)" info="Length of the exam in minutes (10-600)." error={errors.duration_minutes?.message}><input className="input" type="number" {...register('duration_minutes')} /></Field>
          <Field label="Number of questions" info="How many questions each paper must have. The blueprint counts must add up to this." error={errors.num_questions?.message}><input className="input" type="number" {...register('num_questions')} /></Field>
          <Field label="Total marks" info="Total score of the paper. Generated papers must be compatible with it." error={errors.total_marks?.message}><input className="input" type="number" step="0.25" {...register('total_marks')} /></Field>
          <Field label="Candidate papers to generate" info="How many alternative papers to prepare. One is later chosen at random."><input className="input" type="number" {...register('candidate_target')} /></Field>
          <Field label="Max exposure score" info="Questions with a higher exposure score (likely seen too widely) are not used."><input className="input" type="number" {...register('max_exposure_score')} /></Field>
          <Field label="Authorisation threshold (t)" info="Minimum number of release authorities who must approve." error={errors.auth_threshold?.message}><input className="input" type="number" {...register('auth_threshold')} /></Field>
          <Field label="Authority pool (n)" info="Total number of release authorities holding a share of the key." error={errors.auth_pool_size?.message}><input className="input" type="number" {...register('auth_pool_size')} /></Field>
          <div className="flex items-center gap-1"><label className="flex items-center gap-2 text-sm"><input type="checkbox" {...register('negative_marking')} />Negative marking</label><InfoTip title="Negative marking" text="If ticked, wrong answers lose marks." /></div>
          <div className="md:col-span-2">{!!err && <ErrorBox error={err} />}</div>
          <div className="flex justify-end gap-2 md:col-span-2"><Button type="button" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button><Button type="submit" loading={isSubmitting}>Create</Button></div>
        </form>
      </Modal>
    </>
  )
}
