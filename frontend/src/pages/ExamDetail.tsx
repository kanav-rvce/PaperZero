import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { CheckCircle2, Dice5, Lock, ShieldCheck, Sparkles } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../services/api'
import { useGet } from '../hooks/useApi'
import { useAuth } from '../contexts/AuthContext'
import { Badge, Button, Card, ErrorBox, Mono, PageHeader, Spinner, Stat, StatusBadge, Table } from '../components/ui'
import { fmtDate, short } from '../utils/format'
import { InfoTip } from '../components/InfoTip'
import { EXPOSURE_HELP } from '../content/help'
import type { Taxonomy } from '../types'

const STEPS = ['DRAFT', 'BLUEPRINT_READY', 'CANDIDATES_GENERATED', 'FINAL_SELECTED', 'AUTHORIZED', 'RELEASED']

export default function ExamDetail() {
  const { id } = useParams(); const qc = useQueryClient(); const { hasRole, user } = useAuth()
  const ex = useGet<any>(`/examinations/${id}`); const tax = useGet<Taxonomy>('/meta/taxonomy')
  const canPlan = hasRole('ADMIN', 'EXAM_AUTHORITY')
  const cands = useGet<any>(hasRole('ADMIN', 'EXAM_AUTHORITY', 'AUDITOR') ? `/examinations/${id}/candidates` : null)
  const rel = useGet<any>(`/releases/${id}/status`)
  const [err, setErr] = useState<unknown>(null); const [msg, setMsg] = useState<string | null>(null); const [busy, setBusy] = useState(false)
  const [count, setCount] = useState(6); const [palm, setPalm] = useState(false); const [cmp, setCmp] = useState<number[]>([]); const [paper, setPaper] = useState<any>(null)
  const [bp, setBp] = useState<{ subj: Record<number, number>; diff: Record<string, number>; topic: number }>({ subj: {}, diff: { EASY: 0, MEDIUM: 0, HARD: 0 }, topic: 1 })
  const [sel, setSel] = useState<number | null>(null)
  const qs = useGet<any>(sel ? `/examinations/${id}/candidates/${sel}/questions` : null)
  if (ex.isLoading) return <Spinner />
  if (ex.error) return <ErrorBox error={ex.error} />
  const e = ex.data.examination
  const run = async (fn: () => Promise<any>, ok: string) => { setBusy(true); setErr(null); setMsg(null); try { const r = await fn(); setMsg(typeof ok === 'string' ? ok : ''); await qc.invalidateQueries(); return r } catch (x) { setErr(x) } finally { setBusy(false) } }
  const step = STEPS.indexOf(e.status)
  const saveBp = () => run(() => api(`/examinations/${id}/blueprint`, { method: 'PUT', body: { rules: [
    ...Object.entries(bp.subj).filter(([, n]) => n > 0).map(([s, n]) => ({ rule_type: 'SUBJECT', subject_id: Number(s), required_count: n })),
    ...Object.entries(bp.diff).filter(([, n]) => n > 0).map(([d, n]) => ({ rule_type: 'DIFFICULTY', difficulty: d, required_count: n })),
    ...(bp.topic > 0 ? (tax.data?.topics ?? []).filter(t => (bp.subj[t.subject_id] ?? 0) > 0).map(t => ({ rule_type: 'TOPIC', topic_id: t.id, required_count: bp.topic })) : [])] } }), 'Blueprint validated by the database and saved')
  const myVote = rel.data?.authorizations.find((a: any) => a.authority_id === user?.id)
  const shown = (cands.data?.items ?? []).filter((c: any) => cmp.includes(c.paper_id))
  return (
    <>
      <PageHeader title={e.name} info="One examination from planning to release. The coloured steps below show how far it has progressed." subtitle={`${e.num_questions} questions · ${e.total_marks} marks · ${e.duration_minutes} min · ${fmtDate(e.exam_date)}`} actions={<StatusBadge value={e.status} />} />
      <div className="mb-2 flex items-center gap-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Progress<InfoTip title="Progress" text="Draft: created. Blueprint ready: the rules for the paper are saved. Candidates generated: alternative papers exist. Final selected: one was chosen at random. Authorized: enough release authorities approved. Released: the paper is unlocked." /></div>
      <ol className="mb-6 flex flex-wrap gap-2 text-xs" aria-label="Examination progress">{STEPS.map((s, i) => (
        <li key={s} className={`flex items-center gap-1.5 rounded-full px-3 py-1 font-medium ${i <= step ? 'bg-brand-600 text-white' : 'bg-slate-200 text-slate-600'}`}>{i < step && <CheckCircle2 className="h-3 w-3" />}{s.replace(/_/g, ' ')}</li>))}</ol>
      {msg && <div className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{msg}</div>}
      {!!err && <div className="mb-4"><ErrorBox error={err} /></div>}
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Blueprint" info="The recipe for the paper: how many questions come from each subject and difficulty, and the minimum per topic." subtitle="Subject and difficulty counts are exact; topic counts are minimums.">
          <Table rows={ex.data.blueprint} empty="No blueprint yet." cols={[{ key: 'rule_type', header: 'Rule', info: 'Whether the rule is about a subject, a difficulty or a topic.', render: r => <Badge tone="navy">{r.rule_type}</Badge> },
            { key: 'what', header: 'Dimension', info: 'The subject, topic or difficulty the rule applies to.', render: r => r.subject_name ?? r.topic_name ?? r.difficulty }, { key: 'required_count', header: 'Required', info: 'Number of questions needed.' }]} />
          {canPlan && ['DRAFT', 'BLUEPRINT_READY'].includes(e.status) && (
            <div className="mt-5 rounded-lg bg-slate-50 p-4">
              <div className="mb-3 flex items-center gap-1"><h4 className="text-xs font-semibold uppercase text-slate-500">Edit blueprint (must sum to {e.num_questions})</h4><InfoTip title="Edit blueprint" text="Top row: questions per subject. Second row: questions per difficulty, plus the minimum from each topic. Subject counts and difficulty counts must each add up to the total. The database rejects impossible combinations." /></div>
              <div className="grid gap-3 md:grid-cols-4">{tax.data?.subjects.map(s => <div key={s.id}><label className="label">{s.name}</label><input aria-label={`${s.name} count`} type="number" min={0} className="input" value={bp.subj[s.id] ?? 0} onChange={ev => setBp({ ...bp, subj: { ...bp.subj, [s.id]: +ev.target.value } })} /></div>)}</div>
              <div className="mt-3 grid gap-3 md:grid-cols-4">{['EASY', 'MEDIUM', 'HARD'].map(d => <div key={d}><label className="label">{d}</label><input aria-label={`${d} count`} type="number" min={0} className="input" value={bp.diff[d]} onChange={ev => setBp({ ...bp, diff: { ...bp.diff, [d]: +ev.target.value } })} /></div>)}
                <div><label className="label">Min per topic</label><input type="number" min={0} className="input" value={bp.topic} onChange={ev => setBp({ ...bp, topic: +ev.target.value })} /></div></div>
              <Button className="mt-4" loading={busy} onClick={saveBp}>Validate &amp; save blueprint</Button>
            </div>)}
        </Card>
        <div className="space-y-4">
          <Stat label="Valid candidates" info="Generated papers that passed every check, out of all generated. Flagged ones need a human look." value={`${ex.data.statistics.valid_candidates} / ${ex.data.statistics.candidates}`} tone="good" hint={`${ex.data.statistics.flagged_candidates} flagged for human review`} />
          <Stat label="Authorisations" info="Release approvals received compared with the number required." value={`${ex.data.statistics.approvals} of ${e.auth_threshold}`} hint={`Pool of ${e.auth_pool_size} authorities`} />
          <Stat label="Avg exposure (final)" info={`Average exposure of the questions in the chosen paper. ${EXPOSURE_HELP}`} value={ex.data.statistics.avg_exposure_final ?? '-'} />
        </div>
      </div>
      {cands.data && (
        <Card className="mt-6" title="Candidate papers" info="Alternative papers built from approved questions to the same blueprint. Choose how many and press Generate. Random final selection then picks one fairly, in a way that can be verified. Tick two to compare them; click a row to list its questions." subtitle="Every candidate is stored with its integrity hash; none is overwritten."
          actions={canPlan && ['BLUEPRINT_READY', 'CANDIDATES_GENERATED'].includes(e.status) && <>
            <input aria-label="Candidate count" type="number" min={2} max={20} className="input !w-20" value={count} onChange={ev => setCount(+ev.target.value)} />
            <Button loading={busy} onClick={() => run(() => api(`/examinations/${id}/generate-candidates`, { body: { count } }), 'Candidates generated and validated in one transaction')}><Sparkles className="h-4 w-4" />Generate</Button>
            {e.status === 'CANDIDATES_GENERATED' && <Button variant="navy" loading={busy} onClick={() => run(() => api(`/examinations/${id}/select-final`, { method: 'POST', body: {} }), 'Final paper chosen by verifiable randomness')}><Dice5 className="h-4 w-4" />Random final selection</Button>}</>}>
          <Table rows={cands.data.items.map((c: any) => ({ ...c, id: c.paper_id }))} empty="No candidates yet." onRow={r => setSel(r.paper_id)} cols={[
            { key: 'cmp', header: 'Compare', info: 'Tick two papers to see them side by side.', render: r => <input type="checkbox" aria-label={`Compare candidate ${r.candidate_no}`} checked={cmp.includes(r.paper_id)} onClick={ev => ev.stopPropagation()} onChange={() => setCmp(cmp.includes(r.paper_id) ? cmp.filter(x => x !== r.paper_id) : [...cmp.slice(-1), r.paper_id])} /> },
            { key: 'candidate_no', header: '#', info: 'Candidate number. A star marks the chosen final paper.', render: r => `C${r.candidate_no}${r.is_final ? ' ★' : ''}` }, { key: 'validation_status', header: 'Status', info: 'Valid: passed all checks. Flagged: needs human review. Invalid: breaks a rule.', render: r => <StatusBadge value={r.validation_status} /> },
            { key: 'validations', header: 'Validators', info: 'Automatic checks (green passed, red failed). COMP: blueprint composition. ANSW: answer keys intact. EXPO: exposure limit. DUPL: repeated questions. SIMI: near-identical wording. SOLV: independent solver agrees with the key. AMBI: unclear wording.', render: r => <span className="flex flex-wrap gap-1">{r.validations.map((v: any) => <span key={v.validator} title={JSON.stringify(v.details).slice(0, 200)}><Badge tone={v.passed ? 'good' : 'bad'}>{v.validator.slice(0, 4)}</Badge></span>)}</span> },
            { key: 'total_marks', header: 'Marks', info: 'Total score of this candidate paper.' }, { key: 'integrity_hash', header: 'Integrity hash', info: 'Fingerprint of the whole paper; any later change would alter it.', render: r => <Mono>{short(r.integrity_hash, 10)}</Mono> }]} />
          {shown.length === 2 && <div className="mt-4 grid gap-4 md:grid-cols-2">{shown.map((c: any) => <div key={c.paper_id} className="rounded-lg border border-slate-200 p-3 text-sm"><b>Candidate C{c.candidate_no}</b>
            <div className="mt-1">Difficulty: {c.mix.map((m: any) => `${m.difficulty} ${m.n}`).join(' · ')}</div><div>Subjects: {c.subjects.map((m: any) => `${m.code} ${m.n}`).join(' · ')}</div>
            {c.validations.filter((v: any) => !v.passed).map((v: any) => <div key={v.validator} className="text-rose-700">{v.validator}: {JSON.stringify(v.details).slice(0, 140)}</div>)}</div>)}</div>}
          {sel && qs.data && <div className="mt-4"><div className="mb-2 flex items-center gap-1"><h4 className="text-xs font-semibold uppercase text-slate-500">Questions of candidate (metadata only)</h4><InfoTip title="Questions of candidate" text="Which questions are in the selected paper, in order. The wording stays hidden." /></div>
            <Table rows={qs.data.items.map((q: any) => ({ ...q, id: q.position }))} cols={[{ key: 'position', header: '#' }, { key: 'question_code', header: 'ID', render: r => <Mono>{r.question_code}</Mono> }, { key: 'subject_code', header: 'Subject' },
              { key: 'topic_name', header: 'Topic' }, { key: 'difficulty', header: 'Difficulty', render: r => <StatusBadge value={r.difficulty} /> }, { key: 'exposure_score', header: 'Exposure' }]} /></div>}
        </Card>)}
      {rel.data && step >= 3 && (
        <Card className="mt-6" title="Release authorisation" info="The final paper stays encrypted until enough release authorities approve. Ticking the palm-vein box simulates an identity scan; Authorise records a signed approval; Execute controlled release then unlocks the paper." subtitle="Threshold approval is database-enforced. Key-share custody is SIMULATED in this prototype - not an HSM.">
          <div className="mb-4 h-3 overflow-hidden rounded-full bg-slate-100"><div className="h-3 bg-brand-500 transition-all" style={{ width: `${Math.min(100, (rel.data.approvals / rel.data.threshold) * 100)}%` }} /></div>
          <p className="mb-3 text-sm">{rel.data.approvals} of {rel.data.threshold} required authorities have approved{rel.data.threshold_met && <Badge tone="good"> threshold met</Badge>}</p>
          <Table rows={rel.data.authorizations} empty="No authorisations yet." cols={[{ key: 'full_name', header: 'Authority', info: 'The release authority who voted.' }, { key: 'decision', header: 'Decision', info: 'Approve or deny.', render: r => <StatusBadge value={r.decision} /> },
            { key: 'signature_valid', header: 'Ed25519 signature', info: 'Confirms the vote was really signed by that authority and has not been altered.', render: r => <Badge tone={r.signature_valid ? 'good' : 'bad'}>{r.signature_valid ? 'valid' : 'INVALID'}</Badge> }, { key: 'created_at', header: 'When', render: r => fmtDate(r.created_at) }]} />
          {hasRole('RELEASE_AUTHORITY') && ['FINAL_SELECTED', 'AUTHORIZED'].includes(e.status) && !myVote && (
            <div className="mt-4 flex flex-wrap items-center gap-3 rounded-lg bg-slate-50 p-3">
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={palm} onChange={ev => setPalm(ev.target.checked)} />Simulate palm-vein scan <Badge tone="warn">dev adapter</Badge></label>
              <Button disabled={!palm} loading={busy} onClick={() => run(() => api(`/releases/${id}/authorize`, { body: { decision: 'APPROVE', palm_proof: `SIMULATED-PALM-OK:${user!.id}` } }), 'Your signed authorisation was recorded')}><ShieldCheck className="h-4 w-4" />Authorise release</Button></div>)}
          {myVote && <p className="mt-3 text-sm text-slate-500">You have already cast your decision ({myVote.decision}).</p>}
          {hasRole('RELEASE_AUTHORITY', 'ADMIN') && e.status === 'AUTHORIZED' && <Button className="mt-4" variant="navy" loading={busy} onClick={() => run(() => api(`/releases/${id}/execute`, { method: 'POST', body: {} }), 'Released: key reconstructed from approving shares, packages verified')}><Lock className="h-4 w-4" />Execute controlled release</Button>}
          {hasRole('RELEASE_AUTHORITY') && e.status === 'RELEASED' && <Button className="mt-4" variant="ghost" onClick={async () => { try { setPaper(await api(`/releases/${id}/paper`)) } catch (x) { setErr(x) } }}>View released paper</Button>}
          {paper && <div className="mt-4 max-h-80 overflow-auto rounded-lg border p-3 text-sm">{paper.paper.questions.map((q: any) => <div key={q.position} className="mb-3"><b>{q.position}.</b> {q.text}<div className="ml-4 text-slate-500">{q.options.map((o: any) => `${o.label}) ${o.text}`).join('   ')}</div></div>)}</div>}
        </Card>)}
    </>
  )
}
