import { useNavigate } from 'react-router-dom'
import { useGet } from '../hooks/useApi'
import { Badge, Card, ErrorBox, Mono, PageHeader, Spinner, Stat, StatusBadge, Table } from '../components/ui'
import { fmtDate } from '../utils/format'
import { STAGE_HELP } from '../content/help'

export default function Reviews() {
  const nav = useNavigate()
  const a = useGet<any>('/reviews/assigned'); const h = useGet<any>('/reviews/history')
  if (a.isLoading) return <Spinner />
  if (a.error) return <ErrorBox error={a.error} />
  const items = a.data.items
  const pending = items.filter((i: any) => i.status === 'ASSIGNED')
  return (
    <>
      <PageHeader title="My review assignments" info={`Your personal to-do list as a reviewer. A newly assigned question appears here by itself when your stage starts. ${STAGE_HELP}`} subtitle="You can open only questions assigned to you, and only while their stage is active. The creator's identity and the full paper are never shown." />
      <div className="mb-6 grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Actionable now" info="Reviews you can open and decide right now." value={pending.filter((i: any) => i.actionable).length} tone="good" />
        <Stat label="Waiting for earlier stage" info="Questions assigned to you whose earlier review stage is not finished. They stay hidden until it is your turn." value={a.data.waiting ?? pending.filter((i: any) => !i.actionable).length} />
        <Stat label="Overdue" info="Reviews past their deadline." value={pending.filter((i: any) => i.overdue).length} tone={pending.some((i: any) => i.overdue) ? 'bad' : 'good'} />
        <Stat label="Completed" info="Reviews you have submitted for questions still visible to you." value={items.filter((i: any) => i.status === 'COMPLETED').length} />
      </div>
      <Card title="Pending reviews" info="Click a row marked Open to read the question and give your decision.">
        <Table rows={pending} empty="You have no pending assignments." onRow={r => r.actionable && nav(`/reviews/${r.assignment_id}`)} cols={[
          { key: 'question_code', header: 'Question', info: 'The question code. The author is deliberately not shown.', render: r => <Mono>{r.question_code}</Mono> }, { key: 'subject_name', header: 'Subject / topic', render: r => `${r.subject_name} / ${r.topic_name}` },
          { key: 'stage', header: 'Your stage', info: STAGE_HELP, render: r => <StatusBadge value={r.stage} /> }, { key: 'difficulty', header: 'Difficulty', render: r => <StatusBadge value={r.difficulty} /> },
          { key: 'due_at', header: 'Deadline', info: 'Date by which your decision is expected.', render: r => <span className={r.overdue ? 'font-semibold text-rose-600' : ''}>{fmtDate(r.due_at)}</span> },
          { key: 'actionable', header: '', render: r => r.actionable ? <Badge tone="good">Open</Badge> : <Badge>Not yet active</Badge> }]} /></Card>
      <Card className="mt-6" title="Completed reviews" info="Your past decisions. They cannot be edited."><Table rows={h.data?.items ?? []} empty="No completed reviews yet." cols={[
        { key: 'question_code', header: 'Question', render: r => <Mono>{r.question_code}</Mono> }, { key: 'stage', header: 'Stage', render: r => <StatusBadge value={r.stage} /> },
        { key: 'decision', header: 'Decision', render: r => <StatusBadge value={r.decision} /> }, { key: 'comments', header: 'Your comments' }, { key: 'submitted_at', header: 'Submitted', render: r => fmtDate(r.submitted_at) }]} /></Card>
    </>
  )
}
