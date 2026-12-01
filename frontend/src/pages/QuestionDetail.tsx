import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { Eye, EyeOff, Fingerprint, History, Send, UserPlus } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../services/api'
import { useGet } from '../hooks/useApi'
import { useAuth } from '../contexts/AuthContext'
import { Badge, Button, Card, ErrorBox, Mono, PageHeader, Spinner, StatusBadge, Table, Tabs } from '../components/ui'
import { fmtDate, short } from '../utils/format'
import { InfoTip } from '../components/InfoTip'
import { EXPOSURE_HELP, HASH_HELP, STAGE_HELP, STATUS_HELP } from '../content/help'

export default function QuestionDetail() {
  const { id } = useParams(); const nav = useNavigate(); const qc = useQueryClient()
  const { hasRole } = useAuth()
  const loc = useLocation() as any
  const [tab, setTab] = useState('content')
  const [msg, setMsg] = useState<string | null>(loc.state?.flash ?? null)
  const [err, setErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)
  const q = useGet<any>(`/questions/${id}`)
  const hist = useGet<any>(`/questions/${id}/history`)
  const privileged = hasRole('ADMIN', 'EXAM_AUTHORITY', 'AUDITOR')
  const cycle = useGet<any>(privileged ? `/reviews/question/${id}` : null)
  const expo = useGet<any>(privileged ? `/questions/${id}/exposure` : null)
  const mine = useGet<any>(hasRole('REVIEWER') ? '/reviews/assigned' : null)
  // Poll a content-free status endpoint; reload the question only when it actually changed.
  const live = useGet<any>(q.data ? `/questions/${id}/status` : null)
  const stamp = live.data?.state ? `${live.data.state.status}|${live.data.state.current_version_no}|${live.data.state.updated_at}` : null
  const seen = useRef<string | null>(null)
  useEffect(() => {
    if (!stamp) return
    if (seen.current && seen.current !== stamp) qc.invalidateQueries({ predicate: x => { const k = String(x.queryKey[0] ?? ''); return k.startsWith(`/questions/${id}`) && !k.endsWith('/status') || k === `/reviews/question/${id}` || k === '/reviews/assigned' } })
    seen.current = stamp
  }, [stamp, id, qc])
  if (q.isLoading) return <Spinner />
  if (q.error) return <ErrorBox error={q.error} />
  const m = q.data.meta, c = q.data.content
  const act = async (fn: () => Promise<any>, ok: string) => { setBusy(true); setErr(null); setMsg(null); try { await fn(); setMsg(ok); await qc.invalidateQueries() } catch (e) { setErr(e) } finally { setBusy(false) } }
  const myAssignment = mine.data?.items.find((a: any) => a.question_id === Number(id) && a.actionable)
  const tabs = [{ id: 'content', label: 'Content', info: 'The question itself (visible only to its author and assigned reviewers) and its digital identity.' }, { id: 'versions', label: 'Version history', info: 'Every saved version of this question. Old versions can never be edited or deleted.' },
    ...(privileged ? [{ id: 'workflow', label: 'Approvals & workflow', info: 'Which reviewers were assigned, what they decided and how the status changed over time.' }, { id: 'exposure', label: 'Exposure', info: EXPOSURE_HELP }] : [])]
  return (
    <>
      <PageHeader title={`${m.question_code}  ·  ${m.subject_name} / ${m.topic_name}`} info={`Everything about one question: its code, subject, topic, status, difficulty, marks and version. Buttons on the right appear only when you are allowed to take that step. ${STATUS_HELP}`}
        subtitle={<span className="flex flex-wrap items-center gap-2"><StatusBadge value={m.status} /><StatusBadge value={m.difficulty} /><span>{m.marks} marks</span><span>v{m.current_version_no}</span>
          {m.exposure_level && <><StatusBadge value={m.exposure_level} /><span className="text-xs">score {m.exposure_score}</span></>}</span>}
        actions={<>
          {hasRole('SETTER') && ['DRAFT', 'REVISION_REQUIRED'].includes(m.status) && q.data.correct_label && <>
            <Link to={`/questions/${id}/edit`} className="btn-ghost">Revise (new version)</Link>
            <InfoTip title="Revise" text="Edit the question. Your edit is saved as a new version." />
            {m.status === 'DRAFT' && <Button loading={busy} onClick={() => act(() => api(`/questions/${id}/submit`, { method: 'POST' }), 'Submitted - identity verified by the database')}><Send className="h-4 w-4" />Submit for review</Button>}
            {m.status === 'DRAFT' && <InfoTip title="Submit for review" text="Sends the draft onward. The database checks it has not been altered, then it waits for an administrator or examination authority to assign reviewers." />}</>}
          {hasRole('ADMIN', 'EXAM_AUTHORITY') && m.status === 'IDENTITY_VERIFIED' && <Button loading={busy} onClick={() => act(() => api(`/reviews/assign/${id}`, { method: 'POST', body: {} }), 'Reviewers randomly assigned (see randomisation record)')}><UserPlus className="h-4 w-4" />Assign reviewers</Button>}
          {hasRole('ADMIN', 'EXAM_AUTHORITY') && m.status === 'IDENTITY_VERIFIED' && <InfoTip title="Assign reviewers" text="Picks three different eligible reviewers at random, one per stage. The author, colleagues from the same institution and people with a declared conflict are excluded. Names then appear under Approvals & workflow." />}
          {hasRole('ADMIN', 'EXAM_AUTHORITY') && m.status === 'APPROVED' && <Button loading={busy} onClick={() => act(() => api(`/reviews/vault/${id}`, { method: 'POST', body: {} }), 'Exposure scored; vault decision recorded')}>Release to vault</Button>}
          {hasRole('ADMIN', 'EXAM_AUTHORITY') && m.status === 'APPROVED' && <InfoTip title="Release to vault" text="Checks the exposure score and, if safe, makes the question available for use in examination papers." />}
          {myAssignment && <Button onClick={() => nav(`/reviews/${myAssignment.assignment_id}`)}>Review this question</Button>}
        </>} />
      {msg && <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{msg}</div>}
      {!!err && <div className="mb-4"><ErrorBox error={err} /></div>}
      <Tabs tabs={tabs} active={tab} onChange={setTab} />
      {tab === 'content' && (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="lg:col-span-2">
            {c ? (
              <Card title="Question" info="The wording and answer choices. Your viewing is recorded. The official answer is highlighted only for the author." subtitle={`Version ${c.version_no} - viewing is audited and counts towards exposure`}>
                <p className="whitespace-pre-wrap text-[15px] leading-relaxed text-navy-900">{c.question_text}</p>
                <ul className="mt-4 space-y-2">
                  {c.options.map((o: any) => (
                    <li key={o.label} className={`flex gap-3 rounded-lg border px-3 py-2 text-sm ${q.data.correct_label === o.label ? 'border-emerald-300 bg-emerald-50' : 'border-slate-200'}`}>
                      <b className="w-5 text-navy-700">{o.label}</b><span>{o.option_text}</span>{q.data.correct_label === o.label && <Badge tone="good">Official key</Badge>}</li>))}
                </ul>
                {q.data.watermark && <p className="mt-4 text-[11px] text-slate-400">Session watermark <Mono>{q.data.watermark}</Mono> - unique to you; leaks are traceable.</p>}
              </Card>
            ) : <Card title="Content protected" info="By design, only the author and the currently assigned reviewer may read a question. This stops any single administrator or auditor from learning exam content."><p className="text-sm text-slate-600"><EyeOff className="mr-1 inline h-4 w-4" />Question text, options and answer keys are never available to {privileged ? 'administrators and auditors' : 'users outside the active review scope'}. Only metadata and the cryptographic identity are shown.</p></Card>}
            {q.data.feedback?.length > 0 && (
              <Card className="mt-6" title="Reviewer feedback (anonymous)" info="Decisions and comments from reviewers. Their names are hidden from the author."><ul className="space-y-3">{q.data.feedback.map((f: any, i: number) => (
                <li key={i} className="rounded-lg bg-slate-50 p-3 text-sm"><div className="mb-1 flex gap-2"><StatusBadge value={f.stage} /><StatusBadge value={f.decision} /><span className="text-xs text-slate-500">{fmtDate(f.submitted_at)}</span></div>{f.comments}{f.rejection_reason && <div className="mt-1 text-rose-700">Reason: {f.rejection_reason}</div>}</li>))}</ul></Card>)}
          </div>
          <Card title="Cryptographic identity" info="Digital proof of what this question contains and who wrote it: a content fingerprint, the creator's signature, a row version that stops two people overwriting each other, and an automatic quality score when available."><dl className="space-y-3 text-sm">
            <div><dt className="label">Content hash (SHA-256)</dt><dd className="break-all font-mono text-[11px]">{m.content_hash}</dd></div>
            {c?.signature && <div><dt className="label">Creator signature (Ed25519)</dt><dd className="break-all font-mono text-[11px]">{short(c.signature, 24)}</dd></div>}
            <div><dt className="label">Row version (optimistic lock)</dt><dd>{m.row_version ?? '-'}</dd></div>
            {m.quality_score != null && <div><dt className="label">Academic quality score</dt><dd>{m.quality_score}/100</dd></div>}
          </dl><p className="mt-3 flex items-center gap-1.5 text-xs text-slate-500"><Fingerprint className="h-3.5 w-3.5" />Recomputed by the database on every identity check.</p></Card>
        </div>)}
      {tab === 'versions' && (<Card title="Immutable version history" info="One row per saved version, with its fingerprint and the note explaining the change." subtitle="A trigger forbids UPDATE/DELETE of any version row.">
        {hist.isLoading ? <Spinner /> : <Table rows={hist.data?.versions ?? []} cols={[{ key: 'version_no', header: 'Version', info: 'v1 is the original; each revision adds one.', render: r => `v${r.version_no}` }, { key: 'difficulty', header: 'Difficulty', render: r => <StatusBadge value={r.difficulty} /> },
          { key: 'marks', header: 'Marks' }, { key: 'content_hash', header: 'Content hash', info: HASH_HELP, render: r => <Mono>{short(r.content_hash, 16)}</Mono> }, { key: 'change_note', header: 'Note' }, { key: 'created_at', header: 'Created', render: r => fmtDate(r.created_at) }]} />}</Card>)}
      {tab === 'workflow' && (
        <div className="space-y-6">
          <Card title="Review assignments (randomised)" info={STAGE_HELP} subtitle={<><History className="mr-1 inline h-3 w-3" />Reviewer identities are visible to administrators/auditors only.</>}>
            <Table rows={cycle.data?.assignments ?? []} empty="No reviewers assigned yet." cols={[{ key: 'stage', header: 'Stage', render: r => <StatusBadge value={r.stage} /> }, { key: 'reviewer', header: 'Reviewer', info: 'Name and sign-in username of the assigned reviewer.', render: r => <span>{r.reviewer} <span className="text-xs text-slate-500">@{r.reviewer_username}</span></span> },
              { key: 'status', header: 'Status', render: r => <StatusBadge value={r.status} /> }, { key: 'decision', header: 'Decision', render: r => <StatusBadge value={r.decision} /> },
              { key: 'randomization_id', header: 'Randomisation', info: 'Reference to the recorded random draw that chose this reviewer, so it can be re-checked. "manual" means a person chose.', render: r => r.randomization_id ? <Mono>#{r.randomization_id}</Mono> : <Badge tone="warn">manual</Badge> }, { key: 'due_at', header: 'Due', render: r => fmtDate(r.due_at) }]} /></Card>
          <Card title="Stage approvals" info="Each review stage that has been passed, who approved it and when."><Table rows={hist.data?.approvals ?? []} empty="No stage has been approved yet." cols={[{ key: 'stage', header: 'Stage', render: r => <StatusBadge value={r.stage} /> }, { key: 'approved_by', header: 'Approved by' }, { key: 'created_at', header: 'When', render: r => fmtDate(r.created_at) }]} /></Card>
          <Card title="State transitions" info="The question's journey: each change from one status to another."><Table rows={(hist.data?.workflow ?? []).map((w: any, i: number) => ({ ...w, id: i }))} cols={[{ key: 'from_state', header: 'From', render: r => <StatusBadge value={r.from_state} /> }, { key: 'to_state', header: 'To', render: r => <StatusBadge value={r.to_state} /> }, { key: 'created_at', header: 'When', render: r => fmtDate(r.created_at) }]} /></Card>
        </div>)}
      {tab === 'exposure' && expo.data && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card title="Exposure score" info="The score combines four parts: viewers (how many people saw it), frequency (how often), unusual (out-of-scope attempts) and alerts. Each part is multiplied by its weight." subtitle="Σ weight × component (each 0-100)">
            <div className="mb-4 flex items-baseline gap-3"><span className="text-4xl font-semibold tabular-nums">{expo.data.question.exposure_score}</span><StatusBadge value={expo.data.question.exposure_level} /></div>
            {(['viewers', 'frequency', 'unusual', 'alerts'] as const).map(k => (
              <div key={k} className="mb-2"><div className="flex justify-between text-xs"><span className="capitalize">{k} × {expo.data.weights?.[k]}</span><span>{expo.data.components?.[k]}</span></div>
                <div className="h-2 rounded bg-slate-100"><div className="h-2 rounded bg-brand-500" style={{ width: `${expo.data.components?.[k] ?? 0}%` }} /></div></div>))}
          </Card>
          <Card title="Exposure assistant (advisory)" info="Plain-language notes explaining the score, plus earlier scores. Advice only; it changes nothing."><ul className="list-disc space-y-1 pl-5 text-sm">{expo.data.assistant.notes.map((n: string, i: number) => <li key={i}>{n}</li>)}</ul>
            <p className="mt-3 text-xs text-slate-500"><Eye className="mr-1 inline h-3 w-3" />{expo.data.assistant.disclaimer}</p>
            <h4 className="mt-4 text-xs font-semibold uppercase text-slate-500">History</h4><Table rows={expo.data.history.map((h: any, i: number) => ({ ...h, id: i }))} cols={[{ key: 'computed_at', header: 'Computed', render: r => fmtDate(r.computed_at) }, { key: 'score', header: 'Score' }, { key: 'level', header: 'Level', render: r => <StatusBadge value={r.level} /> }]} /></Card>
        </div>)}
    </>
  )
}
