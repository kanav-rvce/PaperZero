import { AlertTriangle, CheckCircle2, Clock, FileText, Flame, Layers, ShieldAlert, XCircle } from 'lucide-react'
import { useGet } from '../hooks/useApi'
import { Card, ErrorBox, PageHeader, Spinner, Stat, StatusBadge, Table } from '../components/ui'
import { Donut, LEVEL_COLORS, PALETTE, SimpleBars, StackedBars, Trend } from '../charts/charts'
import { fmtDate, fmtDay, pretty } from '../utils/format'
import { EXPOSURE_HELP, SEVERITY_HELP } from '../content/help'

export default function Dashboard() {
  const { data: d, error, isLoading } = useGet('/analytics/dashboard')
  if (isLoading) return <Spinner />
  if (error) return <ErrorBox error={error} />
  const k = d.kpis
  return (
    <>
      <PageHeader title="Operations dashboard" info="The control room view: totals and charts about questions, reviews, examinations and security, refreshed automatically from the database." subtitle="Live figures computed by PostgreSQL views and materialized views." />
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-5">
        <Stat label="Total questions" info="All questions ever created, in any status (hidden decoy questions excluded)." value={k.total_questions} icon={<FileText className="h-4 w-4" />} />
        <Stat label="Approved" info="Questions that passed all three review stages, including those already in the exam vault." value={k.approved_questions} tone="good" icon={<CheckCircle2 className="h-4 w-4" />} />
        <Stat label="Pending review" info="Questions the setter has submitted that are still waiting for reviewers or moving through review stages. Drafts are not counted." value={k.pending_questions} tone="warn" icon={<Clock className="h-4 w-4" />} />
        <Stat label="Rejected" info="Questions a reviewer turned down. They cannot be used." value={k.rejected_questions} tone="bad" icon={<XCircle className="h-4 w-4" />} />
        <Stat label="Quarantined" info="Questions blocked for security reasons, for example too much exposure or a failed integrity check." value={k.quarantined_questions} tone="bad" icon={<ShieldAlert className="h-4 w-4" />} />
        <Stat label="Examinations" info="Number of examinations created, at any stage." value={k.total_examinations} icon={<Layers className="h-4 w-4" />} />
        <Stat label="Active review cycles" info="Questions currently assigned to reviewers whose review is not finished." value={k.active_review_cycles} />
        <Stat label="Open security alerts" info="Warnings about suspicious activity that are not yet resolved (open or acknowledged). See Security Ops for details." value={k.open_alerts} tone={k.open_alerts ? 'bad' : 'good'} icon={<AlertTriangle className="h-4 w-4" />} />
        <Stat label="High-exposure questions" info={`Questions rated High or Critical. ${EXPOSURE_HELP}`} value={k.high_exposure_questions} tone={k.high_exposure_questions ? 'warn' : 'good'} icon={<Flame className="h-4 w-4" />} />
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card title="Questions by subject" info="One bar per subject. Colours split it into approved, pending review, blocked (rejected, needs revision or quarantined) and draft." subtitle="Status breakdown (view: v_question_current)">
          <StackedBars data={d.questions_by_subject} x="subject" keys={['approved', 'pending', 'blocked', 'draft']} colors={[PALETTE.emerald, PALETTE.amber, PALETTE.rose, PALETTE.slate]} />
        </Card>
        <Card title="Question approval trend" info="Day by day for the last 30 days: how many questions were written (labelled submitted) and how many completed their final approval." subtitle="Last 30 days: authored vs fully approved">
          <Trend area data={d.approval_trend.map((r: any) => ({ ...r, day: fmtDay(r.day) }))} x="day" keys={['submitted', 'approved']} colors={[PALETTE.slate, PALETTE.emerald]} />
        </Card>
        <Card title="Reviewer workload" info="Each bar is a reviewer: finished reviews and assignments still open. Useful for spotting overloaded reviewers." subtitle="Open and completed assignments (view: v_reviewer_workload)">
          <StackedBars layout="horizontal" height={300} data={d.reviewer_workload} x="full_name" keys={['completed_reviews', 'open_assignments']} colors={[PALETTE.navy, PALETTE.amber]} />
        </Card>
        <Card title="Exposure distribution" info={EXPOSURE_HELP} subtitle="Prototype thresholds: LOW 0-30 · MEDIUM 31-60 · HIGH 61-80 · CRITICAL 81-100">
          <Donut data={d.exposure_distribution} nameKey="level" valueKey="questions" colorMap={LEVEL_COLORS} />
        </Card>
        <Card title="Security alerts over time" info="How many security alerts were raised each day, coloured by severity.">
          <StackedBars data={d.alerts_over_time.map((r: any) => ({ ...r, day: fmtDay(r.day) }))} x="day" keys={['low_medium', 'high', 'critical']} colors={[PALETTE.amber, '#f97316', PALETTE.rose]} />
        </Card>
        <Card title="Reviewer activity" subtitle="Live summary of submitted reviews" info="For each reviewer: number of reviews, how they decided, and the average hours between assignment and decision.">
          <Table rows={d.reviewer_activity.map((r: any, i: number) => ({ ...r, id: i }))} cols={[
            { key: 'full_name', header: 'Reviewer' }, { key: 'reviews_done', header: 'Reviews' }, { key: 'approvals', header: 'Approve' },
            { key: 'rejections', header: 'Reject' }, { key: 'change_requests', header: 'Changes', info: 'Times the reviewer asked the setter to make changes.' }, { key: 'avg_turnaround_hours', header: 'Avg h', info: 'Average hours from assignment to submitted review.' }]} />
        </Card>
      </div>
      <Card className="mt-6" title="Recent audit events" info="The latest actions recorded by the system. Entries can only be added, never edited, and each is cryptographically linked to the one before." subtitle="Append-only, hash-chained">
        <Table rows={d.recent_audit} cols={[
          { key: 'id', header: '#' }, { key: 'created_at', header: 'When', render: r => fmtDate(r.created_at) }, { key: 'event_type', header: 'Event', render: r => pretty(r.event_type) },
          { key: 'severity', header: 'Severity', info: SEVERITY_HELP, render: r => <StatusBadge value={r.severity} /> }, { key: 'user_name', header: 'Actor', info: 'Who performed the action. "system" means it happened automatically.', render: r => r.user_name ?? 'system' },
          { key: 'entity', header: 'Entity', info: 'What the action affected, for example a question or user, with its ID number.', render: r => `${r.entity_type ?? ''} ${r.entity_id ?? ''}` }]} />
      </Card>
    </>
  )
}
