import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Plus, Search } from 'lucide-react'
import { useGet } from '../hooks/useApi'
import { useAuth } from '../contexts/AuthContext'
import { Card, ErrorBox, Mono, PageHeader, Pagination, Spinner, StatusBadge, Table } from '../components/ui'
import { fmtDate, short } from '../utils/format'
import { InfoTip } from '../components/InfoTip'
import { DIFFICULTY_HELP, EXPOSURE_HELP, HASH_HELP, MARKS_HELP, STATUS_HELP, SUBJECT_HELP } from '../content/help'
import type { Paged, QuestionRow, Taxonomy } from '../types'

const STATUSES = ['DRAFT', 'SUBMITTED', 'IDENTITY_VERIFIED', 'TECHNICAL_REVIEW', 'SUBJECT_REVIEW', 'DIFFICULTY_REVIEW', 'APPROVED', 'AVAILABLE_FOR_EXAMINATION', 'REJECTED', 'REVISION_REQUIRED', 'QUARANTINED']
const LIMIT = 20

export default function Questions() {
  const { hasRole } = useAuth()
  const nav = useNavigate()
  const [f, setF] = useState({ search: '', status: '', subject_id: '', difficulty: '' })
  const [offset, setOffset] = useState(0)
  const tax = useGet<Taxonomy>('/meta/taxonomy')
  const { data, error, isLoading } = useGet<Paged<QuestionRow>>('/questions', { ...f, limit: LIMIT, offset })
  const upd = (k: string, v: string) => { setF({ ...f, [k]: v }); setOffset(0) }
  const meta = !hasRole('SETTER')
  return (
    <>
      <PageHeader title={hasRole('SETTER') ? 'My questions' : 'Question registry'}
        info={hasRole('SETTER') ? 'Every question you have written and where it is in the process. New ones appear at the top. Open a draft and press Submit for review to send it on.' : 'Every question in the system, newest first, including new drafts from setters. You see status and details only, never the wording or answers. The list updates by itself.'}
        subtitle={meta ? 'Metadata only - administrators and auditors never see question text or answer keys.' : 'Every change creates a new immutable version with a SHA-256 identity.'}
        actions={hasRole('SETTER') && <><Link to="/questions/new" className="btn-primary"><Plus className="h-4 w-4" />New question</Link><InfoTip title="New question" text="Opens a blank form to write a question." /></>} />
      <Card>
        <div className="mb-2 flex items-center gap-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Search and filters<InfoTip title="Search and filters" text={`Narrow the list by question ID, topic or subject name, or pick a status, subject or difficulty. ${STATUS_HELP}`} /></div>
        <div className="mb-4 grid gap-3 md:grid-cols-4">
          <div className="relative md:col-span-1"><Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input aria-label="Search" className="input pl-9" placeholder="Search code, topic, subject" value={f.search} onChange={e => upd('search', e.target.value)} /></div>
          <select aria-label="Status filter" className="input" value={f.status} onChange={e => upd('status', e.target.value)}><option value="">All statuses</option>{STATUSES.map(s => <option key={s} value={s}>{s.replace(/_/g, ' ')}</option>)}</select>
          <select aria-label="Subject filter" className="input" value={f.subject_id} onChange={e => upd('subject_id', e.target.value)}><option value="">All subjects</option>{tax.data?.subjects.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
          <select aria-label="Difficulty filter" className="input" value={f.difficulty} onChange={e => upd('difficulty', e.target.value)}><option value="">All difficulties</option>{['EASY', 'MEDIUM', 'HARD'].map(s => <option key={s}>{s}</option>)}</select>
        </div>
        {isLoading ? <Spinner /> : error ? <ErrorBox error={error} /> : (
          <>
            <Table<QuestionRow> rows={data!.items} onRow={r => nav(`/questions/${r.id}`)} empty="No questions match these filters." cols={[
              { key: 'question_code', header: 'ID', info: 'A unique code for the question.', render: r => <Mono>{r.question_code}</Mono> },
              { key: 'subject_name', header: 'Subject / topic', info: SUBJECT_HELP, render: r => <div><div className="font-medium text-navy-900">{r.subject_name}</div><div className="text-xs text-slate-500">{r.topic_name}</div></div> },
              { key: 'difficulty', header: 'Difficulty', info: DIFFICULTY_HELP, render: r => <StatusBadge value={r.difficulty} /> },
              { key: 'marks', header: 'Marks', info: MARKS_HELP }, { key: 'current_version_no', header: 'Ver.', info: 'Version number. Each edit creates a new version; old ones are kept forever.', render: r => `v${r.current_version_no}` },
              { key: 'status', header: 'Status', info: STATUS_HELP, render: r => <StatusBadge value={r.status} /> },
              ...(meta ? [{ key: 'exposure', header: 'Exposure', info: EXPOSURE_HELP, render: (r: QuestionRow) => r.exposure_level ? <span className="flex items-center gap-1.5"><StatusBadge value={r.exposure_level} /><span className="text-xs text-slate-500">{r.exposure_score}</span></span> : null }] : []),
              { key: 'created_at', header: 'Created', info: 'When the question was first saved.', render: r => fmtDate(r.created_at) },
              { key: 'content_hash', header: 'Content hash', info: HASH_HELP, render: r => <Mono>{short(r.content_hash, 8)}</Mono> },
            ]} />
            <Pagination total={data!.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Card>
    </>
  )
}
