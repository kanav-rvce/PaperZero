import { useEffect, useRef, useState } from 'react'
import { useFieldArray, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { useNavigate, useParams } from 'react-router-dom'
import { Plus, Trash2, Upload } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../services/api'
import { useGet } from '../hooks/useApi'
import { Button, Card, ErrorBox, Field, PageHeader, Spinner } from '../components/ui'
import { InfoTip } from '../components/InfoTip'
import { DIFFICULTY_HELP, MARKS_HELP, SUBJECT_HELP } from '../content/help'
import type { Taxonomy } from '../types'

const schema = z.object({
  subject_id: z.coerce.number().min(1, 'Choose a subject'), topic_id: z.coerce.number().min(1, 'Choose a topic'),
  question_text: z.string().min(10, 'Question text needs at least 10 characters').max(4000),
  difficulty: z.enum(['EASY', 'MEDIUM', 'HARD']), marks: z.coerce.number().gt(0, 'Marks must be positive').max(20),
  negative_marks: z.coerce.number().min(0), language: z.string().regex(/^[a-z]{2,3}(-[A-Z]{2})?$/, 'e.g. en'),
  options: z.array(z.object({ label: z.string(), text: z.string().min(1, 'Option text is required') })).min(2, 'At least two options').max(8),
  correct_label: z.string().min(1, 'Choose the correct answer'), tags: z.string().optional(), change_note: z.string().optional(),
}).refine(v => v.negative_marks <= v.marks, { path: ['negative_marks'], message: 'Negative marks cannot exceed marks' })
  .refine(v => v.options.some(o => o.label === v.correct_label), { path: ['correct_label'], message: 'Correct answer must be one of the options' })
type F = z.infer<typeof schema>
const LETTERS = 'ABCDEFGH'

export default function QuestionForm() {
  const { id } = useParams()
  const editing = !!id
  const nav = useNavigate(); const qc = useQueryClient()
  const tax = useGet<Taxonomy>('/meta/taxonomy')
  const existing = useGet<any>(editing ? `/questions/${id}` : null)
  const [err, setErr] = useState<unknown>(null)
  const file = useRef<HTMLInputElement>(null)
  const { register, control, handleSubmit, watch, reset, setValue, formState: { errors, isSubmitting } } = useForm<F>({
    resolver: zodResolver(schema) as any,
    defaultValues: { difficulty: 'MEDIUM', marks: 1, negative_marks: 0.25, language: 'en', options: [0, 1, 2, 3].map(i => ({ label: LETTERS[i], text: '' })), correct_label: '', tags: '' },
  })
  const { fields, append, remove } = useFieldArray({ control, name: 'options' })
  const subj = watch('subject_id')
  useEffect(() => {
    const d = existing.data
    if (editing && d?.content) {
      reset({ subject_id: d.meta.subject_id, topic_id: d.meta.topic_id, question_text: d.content.question_text, difficulty: d.meta.difficulty, marks: Number(d.meta.marks), negative_marks: Number(d.meta.negative_marks),
        language: d.meta.language, options: d.content.options.map((o: any) => ({ label: o.label, text: o.option_text })), correct_label: d.correct_label ?? '', tags: '', change_note: '' })
    }
  }, [existing.data, editing, reset])

  const onUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {   // "upload question metadata" - JSON file prefills the form (still validated server-side)
    const f = e.target.files?.[0]; if (!f) return
    try {
      const j = JSON.parse(await f.text())
      reset({ ...watch(), ...j, options: j.options?.map((o: any, i: number) => ({ label: o.label ?? LETTERS[i], text: o.text })) ?? watch('options'), tags: Array.isArray(j.tags) ? j.tags.join(',') : j.tags ?? '' })
    } catch { setErr(new Error('That file is not valid JSON metadata')) }
    e.target.value = ''
  }
  const onSubmit = async (v: F) => {
    setErr(null)
    const body: any = { ...v, options: v.options.map(o => ({ label: o.label, text: o.text.trim() })), tags: (v.tags ?? '').split(',').map(t => t.trim().toLowerCase()).filter(Boolean) }
    try {
      if (editing) {
        const r = await api<{ version_no: number }>(`/questions/${id}/versions`, { body: { ...body, expected_row_version: existing.data.meta.row_version } })
        qc.invalidateQueries(); nav(`/questions/${id}`, { state: { flash: `Version ${r.version_no} created` } })
      } else {
        const r = await api<{ id: number }>('/questions', { body }); qc.invalidateQueries(); nav(`/questions/${r.id}`, { state: { flash: 'Saved as draft. Next step: press "Submit for review" so it can be assigned to reviewers.' } })
      }
    } catch (e) { setErr(e) }
  }
  if (editing && existing.isLoading) return <Spinner />
  const topics = tax.data?.topics.filter(t => t.subject_id === Number(subj)) ?? []
  return (
    <>
      <PageHeader title={editing ? 'Revise question (new immutable version)' : 'New question'} info="Write the question here. Saving creates a draft: administrators can see that it exists, but reviewers get it only after you submit it and reviewers are assigned." subtitle="The answer key is encrypted on the server and never returned by list endpoints."
        actions={<><input ref={file} type="file" accept="application/json" className="hidden" onChange={onUpload} aria-label="Upload metadata" />
          <Button variant="ghost" onClick={() => file.current?.click()}><Upload className="h-4 w-4" />Upload JSON metadata</Button>
          <InfoTip title="Upload JSON metadata" text="Optional shortcut: choose a .json file containing fields such as question_text, difficulty, marks, options and tags to fill the form automatically. Nothing is saved until you press the save button." /></>} />
      <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-6">
        <Card title="Classification" info="Describes the question so it can be found and placed into the right exam papers.">
          <div className="grid gap-4 md:grid-cols-4">
            <Field label="Subject" info={`${SUBJECT_HELP} Cannot be changed after the first save.`} error={errors.subject_id?.message}><select className="input" disabled={editing} {...register('subject_id')}><option value="">Select…</option>{tax.data?.subjects.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
            <Field label="Topic" info="A chapter or area inside the subject. Choose the subject first. Cannot be changed after the first save." error={errors.topic_id?.message}><select className="input" disabled={editing} {...register('topic_id')}><option value="">Select…</option>{topics.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select></Field>
            <Field label="Difficulty" info={DIFFICULTY_HELP}><select className="input" {...register('difficulty')}>{['EASY', 'MEDIUM', 'HARD'].map(d => <option key={d}>{d}</option>)}</select></Field>
            <Field label="Language" info="Short language code of the question, for example en for English or hi for Hindi." error={errors.language?.message}><input className="input" {...register('language')} /></Field>
            <Field label="Marks" info={`${MARKS_HELP} At most 20.`} error={errors.marks?.message}><input className="input" type="number" step="0.25" {...register('marks')} /></Field>
            <Field label="Negative marks" info="Points deducted for a wrong answer. Cannot be more than the marks. Use 0 for no penalty." error={errors.negative_marks?.message}><input className="input" type="number" step="0.25" {...register('negative_marks')} /></Field>
            <div className="md:col-span-2"><Field label="Tags (comma separated)" info="Optional keywords to help organise questions, for example: algebra, equations"><input className="input" {...register('tags')} /></Field></div>
          </div>
        </Card>
        <Card title="Question and options" info="The wording, the answer choices (2 to 8) and which choice is correct. Select the round button beside the correct option. The answer is stored encrypted." actions={<Button type="button" variant="ghost" disabled={fields.length >= 8} onClick={() => append({ label: LETTERS[fields.length], text: '' })}><Plus className="h-4 w-4" />Add option</Button>}>
          <Field label="Question text" info="The question as candidates will read it. At least 10 characters." error={errors.question_text?.message}><textarea className="input min-h-[96px]" {...register('question_text')} /></Field>
          <div className="mt-4 space-y-2">
            {fields.map((f, i) => (
              <div key={f.id} className="flex items-start gap-2">
                <label className="mt-2 flex items-center gap-1.5 text-sm font-semibold text-navy-800"><input type="radio" value={f.label} aria-label={`Correct answer ${f.label}`} {...register('correct_label')} />{f.label}</label>
                <div className="flex-1"><input className="input" aria-label={`Option ${f.label}`} placeholder={`Option ${f.label}`} {...register(`options.${i}.text` as const)} />
                  {errors.options?.[i]?.text && <p className="mt-1 text-xs text-rose-600">{errors.options[i]!.text!.message}</p>}</div>
                <button type="button" aria-label={`Remove option ${f.label}`} disabled={fields.length <= 2} className="mt-1.5 rounded p-1.5 text-slate-400 hover:bg-slate-100 hover:text-rose-600 disabled:opacity-30"
                  onClick={() => { remove(i); const left = watch('options'); left.forEach((o, j) => setValue(`options.${j}.label`, LETTERS[j])) }}><Trash2 className="h-4 w-4" /></button>
              </div>
            ))}
          </div>
          {(errors.options as any)?.message && <p className="mt-2 text-xs text-rose-600">{(errors.options as any).message}</p>}
          {errors.correct_label && <p className="mt-2 text-xs text-rose-600" role="alert">{errors.correct_label.message}</p>}
          {editing && <div className="mt-4"><Field label="Change note" info="A short explanation of what you changed, kept in the version history."><input className="input" {...register('change_note')} placeholder="Why is this version being created?" /></Field></div>}
        </Card>
        {!!err && <ErrorBox error={err} />}
        <div className="flex justify-end gap-2"><Button type="button" variant="ghost" onClick={() => nav(-1)}>Cancel</Button><Button type="submit" loading={isSubmitting}>{editing ? 'Create new version' : 'Save as draft'}</Button>
          <InfoTip title={editing ? 'Create new version' : 'Save as draft'} text={editing ? 'Saves your changes as a new version. The earlier version is kept unchanged.' : 'Stores the question as a draft. On the next screen, press Submit for review to send it onward.'} /></div>
      </form>
    </>
  )
}
