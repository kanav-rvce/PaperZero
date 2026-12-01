import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { KeyRound } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../services/api'
import { useGet } from '../hooks/useApi'
import { Button, Card, ErrorBox, Field, Mono, PageHeader, Spinner, StatusBadge } from '../components/ui'
import { STAGE_HELP } from '../content/help'

const schema = z.object({ decision: z.enum(['APPROVE', 'REJECT', 'REQUEST_CHANGES']), comments: z.string().max(4000).optional(), rejection_reason: z.string().max(1000).optional(), technical_observations: z.string().max(4000).optional() })
  .superRefine((v, ctx) => {
    if (v.decision === 'REJECT' && !(v.rejection_reason ?? '').trim()) ctx.addIssue({ code: 'custom', path: ['rejection_reason'], message: 'A rejection reason is required' })
    if (v.decision === 'REQUEST_CHANGES' && !(v.comments ?? '').trim()) ctx.addIssue({ code: 'custom', path: ['comments'], message: 'Explain which changes are needed' })
  })
type F = z.infer<typeof schema>

export default function ReviewPage() {
  const { assignmentId } = useParams(); const nav = useNavigate(); const qc = useQueryClient()
  const list = useGet<any>('/reviews/assigned')
  const a = list.data?.items.find((x: any) => String(x.assignment_id) === assignmentId)
  const q = useGet<any>(a ? `/questions/${a.question_id}` : null)
  const [key, setKey] = useState<string | null>(null)
  const [err, setErr] = useState<unknown>(null)
  const { register, handleSubmit, watch, formState: { errors, isSubmitting } } = useForm<F>({ resolver: zodResolver(schema), defaultValues: { decision: 'APPROVE' } })
  const decision = watch('decision')
  if (list.isLoading) return <Spinner />
  if (!a) return <ErrorBox error={new Error('Assignment not found')} />
  if (q.isLoading) return <Spinner />
  if (q.error) return <ErrorBox error={q.error} />
  const c = q.data.content
  const reveal = async () => { setErr(null); try { setKey((await api<any>(`/reviews/${assignmentId}/reveal-answer`, { method: 'POST', body: {} })).correct_label) } catch (e) { setErr(e) } }
  const submit = async (v: F) => {
    setErr(null)
    try { await api(`/reviews/${assignmentId}/submit`, { body: v }); await qc.invalidateQueries(); nav('/reviews') } catch (e) { setErr(e) }
  }
  const canKey = ['TECHNICAL_REVIEW', 'SUBJECT_REVIEW'].includes(a.stage)
  return (
    <>
      <PageHeader title={`Review ${a.question_code}`} info={`Read the question on the left and record your decision on the right. ${STAGE_HELP}`} subtitle={<span className="flex items-center gap-2"><StatusBadge value={a.stage} /><span>{a.subject_name} / {a.topic_name}</span><StatusBadge value={a.difficulty} /></span>} />
      <div className="grid gap-6 lg:grid-cols-5">
        <div className="lg:col-span-3">
          <Card title="Question under review" info="The question and its choices. The watermark is a hidden-in-plain-sight code unique to you, so a leaked copy can be traced. Reveal key shows the official answer, only in Technical and Subject stages, and is recorded." subtitle="Your access to this item is logged and watermarked.">
            <p className="whitespace-pre-wrap text-[15px] leading-relaxed text-navy-900">{c.question_text}</p>
            <ul className="mt-4 space-y-2">{c.options.map((o: any) => (
              <li key={o.label} className={`flex gap-3 rounded-lg border px-3 py-2 text-sm ${key === o.label ? 'border-emerald-300 bg-emerald-50' : 'border-slate-200'}`}><b className="w-5">{o.label}</b>{o.option_text}</li>))}</ul>
            <div className="mt-4 flex items-center justify-between rounded-lg bg-slate-50 p-3 text-sm">
              {key ? <span>Official key: <b>{key}</b></span> : <span className="text-slate-500">{canKey ? 'The key is hidden by default; revealing it is audited and raises the question\'s exposure.' : 'Answer keys are not needed at this stage.'}</span>}
              {canKey && !key && <Button variant="ghost" onClick={reveal}><KeyRound className="h-4 w-4" />Reveal key (audited)</Button>}
            </div>
            <p className="mt-3 text-[11px] text-slate-400">Watermark <Mono>{q.data.watermark}</Mono></p>
          </Card>
        </div>
        <div className="lg:col-span-2">
          <Card title="Your decision" info="Approve: passes this stage. Request changes: returns it to the setter to fix. Reject: removes it from use. A submitted decision cannot be changed.">
            <form className="space-y-4" onSubmit={handleSubmit(submit)} noValidate>
              <fieldset className="space-y-2">{[['APPROVE', 'Approve'], ['REQUEST_CHANGES', 'Request changes'], ['REJECT', 'Reject']].map(([v, l]) => (
                <label key={v} className="flex items-center gap-2 text-sm"><input type="radio" value={v} {...register('decision')} />{l}</label>))}</fieldset>
              {decision === 'REJECT' && <Field label="Rejection reason" info="Required when rejecting: why the question should not be used." error={errors.rejection_reason?.message}><textarea className="input" rows={2} {...register('rejection_reason')} /></Field>}
              <Field label="Comments (confidential to auditors and the author)" info="Your remarks to the author. Required when requesting changes. Your name is not shown to the author." error={errors.comments?.message}><textarea className="input" rows={3} {...register('comments')} /></Field>
              <Field label="Technical observations" info="Optional notes about correctness, formatting or syllabus fit."><textarea className="input" rows={2} {...register('technical_observations')} /></Field>
              {!!err && <ErrorBox error={err} />}
              <Button type="submit" loading={isSubmitting} className="w-full">Submit review</Button>
            </form>
          </Card>
        </div>
      </div>
    </>
  )
}
