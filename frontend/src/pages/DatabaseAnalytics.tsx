import { useState } from 'react'
import { Play, RefreshCw, Timer } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../services/api'
import { useGet } from '../hooks/useApi'
import { useAuth } from '../contexts/AuthContext'
import { Badge, Button, Card, ErrorBox, Mono, PageHeader, Spinner, Stat, Table, Tabs } from '../components/ui'
import { PALETTE, SimpleBars, StackedBars, Trend } from '../charts/charts'
import { bytes, fmtDate, fmtDay } from '../utils/format'

export default function DatabaseAnalytics() {
  const qc = useQueryClient(); const { hasRole } = useAuth()
  const { data: d, isLoading, error } = useGet<any>('/analytics/database')
  const demos = useGet<any>('/analytics/sql-demos')
  const [tab, setTab] = useState('overview'); const [concept, setConcept] = useState('Joins'); const [res, setRes] = useState<any>(null)
  const [cmp, setCmp] = useState<any>(null); const [err, setErr] = useState<unknown>(null); const [busy, setBusy] = useState(false)
  if (isLoading) return <Spinner />
  if (error) return <ErrorBox error={error} />
  const o = d.objects, h = d.health
  const run = async (id: string) => { setErr(null); setBusy(true); try { setRes(await api(`/analytics/sql-demos/${id}/run`, { method: 'POST', body: {} })); qc.invalidateQueries({ predicate: q => q.queryKey[0] === '/analytics/database' }) } catch (e) { setErr(e) } finally { setBusy(false) } }
  const concepts = [...new Set<string>((demos.data?.items ?? []).map((x: any) => x.concept))]
  return (
    <>
      <PageHeader title="Database Intelligence & Analytics" info="What is happening inside the PostgreSQL database that powers the platform. Mainly for demonstrating database concepts." subtitle={`${h.database} · ${h.version.split(',')[0]} · ${h.size}`} />
      <Tabs active={tab} onChange={setTab} tabs={[{ id: 'overview', label: 'Overview', info: 'Headline counts and health charts.' }, { id: 'tables', label: 'Tables & indexes', info: 'Size and usage of every table and index.' }, { id: 'mv', label: 'Materialized views', info: 'Pre-computed query results and their speed advantage.' }, { id: 'sql', label: 'SQL demonstration panel', info: 'Run prepared example queries and see the results.' }]} />
      {!!err && <div className="mb-4"><ErrorBox error={err} /></div>}
      {tab === 'overview' && <>
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4 xl:grid-cols-8">
          <Stat label="Total records" info="Rows stored across all tables." value={d.total_records.toLocaleString()} /><Stat label="Tables" info="Number of tables that hold data." value={d.table_counts.length} /><Stat label="Indexes" info="Structures that make searches faster, like a book index." value={o.indexes} /><Stat label="Triggers" info="Rules the database runs automatically when data changes." value={o.triggers} />
          <Stat label="Functions" info="Stored programs inside the database that perform controlled operations." value={o.functions} /><Stat label="Views" info="Saved queries that behave like virtual tables." value={o.views} /><Stat label="RLS policies" info="Row-Level Security rules deciding which rows each role may see." value={o.rls_policies} /><Stat label="Cache hit" info="Share of data reads served from memory instead of disk. Higher is faster." value={`${h.cache_hit_ratio}%`} tone="good" /></div>
        <div className="mt-6 grid gap-6 lg:grid-cols-2">
          <Card title="Records per table" info="The 14 largest tables by number of rows." subtitle="Exact COUNT(*) via catalogue query"><SimpleBars horizontal height={420} data={d.table_counts.slice(0, 14)} x="name" y="rows" /></Card>
          <Card title="Audit log growth" info="How the history has grown over time. Commits: completed transactions. Rollbacks: cancelled ones. Deadlocks: transactions that blocked each other." subtitle="Events per day and cumulative total"><Trend area data={d.audit_growth.map((r: any) => ({ day: fmtDay(r.day), events: r.events, cumulative: Number(r.cumulative) }))} x="day" keys={['cumulative']} colors={[PALETTE.emerald]} />
            <div className="mt-4 grid grid-cols-3 gap-3 text-center text-sm"><div><div className="text-xs text-slate-500">Commits</div><b>{h.xact_commit.toLocaleString()}</b></div><div><div className="text-xs text-slate-500">Rollbacks</div><b>{h.xact_rollback.toLocaleString()}</b></div><div><div className="text-xs text-slate-500">Deadlocks</div><b>{h.deadlocks}</b></div></div></Card>
          <Card title="Scan behaviour per table" info="How the database searched each table: sequential scans read every row; index scans jump straight to matches." subtitle="Sequential vs index scans (pg_stat_user_tables)"><StackedBars layout="horizontal" height={380} data={d.table_stats.slice(0, 12)} x="name" keys={['seq_scan', 'idx_scan']} colors={[PALETTE.amber, PALETTE.emerald]} /></Card>
          <Card title="Database roles" info="Database-level identities with different permissions. NOLOGIN roles cannot connect directly; the application switches into them."><Table rows={d.roles.map((r: any) => ({ ...r, id: r.role }))} cols={[{ key: 'role', header: 'Role', info: 'Name of the database role.', render: r => <Mono>{r.role}</Mono> }, { key: 'can_login', header: 'Login', info: 'Whether the role can connect by itself.', render: r => <Badge tone={r.can_login ? 'warn' : 'neutral'}>{r.can_login ? 'LOGIN' : 'NOLOGIN'}</Badge> }]} />
            <p className="mt-3 text-xs text-slate-500">The API connects as <Mono>paperzero_app</Mono> and runs each request under <Mono>SET LOCAL ROLE</Mono> of the acting user.</p></Card></div></>}
      {tab === 'tables' && <div className="space-y-6">
        <Card title="Table sizes and activity" info="Storage used by each table and how often it has been read and written."><Table rows={d.table_stats.map((t: any) => ({ ...t, id: t.name }))} cols={[{ key: 'name', header: 'Table', info: 'Table name.', render: r => <Mono>{r.name}</Mono> }, { key: 'bytes', header: 'Size', info: 'Disk space including indexes.', render: r => bytes(r.bytes) },
          { key: 'seq_scan', header: 'Seq scans', info: 'Full reads of the table.' }, { key: 'idx_scan', header: 'Index scans', info: 'Lookups through an index.' }, { key: 'inserts', header: 'Inserts', info: 'Rows added.' }, { key: 'updates', header: 'Updates', info: 'Rows changed.' }, { key: 'deletes', header: 'Deletes', info: 'Rows removed.' }]} /></Card>
        <Card title="Index catalogue" info="Every index, which table it belongs to, how often it has been used and its definition." subtitle="Every index has a documented access path (docs/database_design.md)"><Table rows={d.indexes.map((i: any) => ({ ...i, id: i.name }))} cols={[{ key: 'table', header: 'Table' }, { key: 'name', header: 'Index', render: r => <Mono>{r.name}</Mono> },
          { key: 'idx_scan', header: 'Scans' }, { key: 'bytes', header: 'Size', render: r => bytes(r.bytes) }, { key: 'definition', header: 'Definition', render: r => <span className="text-xs text-slate-500">{r.definition.replace('CREATE ', '').replace('INDEX ', '').slice(0, 110)}</span> }]} /></Card></div>}
      {tab === 'mv' && <div className="space-y-6">
        <Card title="Materialized views" info="Query results saved on disk for speed. They show data as of the last refresh. An administrator can press Refresh all." actions={hasRole('ADMIN') && <Button loading={busy} onClick={async () => { setBusy(true); try { await api('/analytics/matviews/refresh', { body: {} }); await qc.invalidateQueries() } catch (e) { setErr(e) } finally { setBusy(false) } }}><RefreshCw className="h-4 w-4" />Refresh all</Button>}>
          <Table rows={d.matview_refresh.map((m: any) => ({ ...m, id: m.view_name }))} empty="Never refreshed." cols={[{ key: 'view_name', header: 'View', info: 'Name of the materialized view.', render: r => <Mono>{r.view_name}</Mono> }, { key: 'refreshed_at', header: 'Last refresh', info: 'When its data was last recalculated.', render: r => fmtDate(r.refreshed_at) }, { key: 'duration_ms', header: 'Duration (ms)', info: 'Time the refresh took, in milliseconds.' }]} /></Card>
        <Card title="Materialized view vs ordinary query" info="Press Benchmark to time the same question answered two ways. The dark boxes show PostgreSQL's execution plans." actions={<Button variant="ghost" loading={busy} onClick={async () => { setBusy(true); setErr(null); try { setCmp(await api('/analytics/matview-comparison')) } catch (e) { setErr(e) } finally { setBusy(false) } }}><Timer className="h-4 w-4" />Benchmark</Button>}>
          {cmp ? <><div className="mb-4 grid grid-cols-3 gap-4"><Stat label="Live query (avg ms)" value={cmp.live_query.avg_ms} /><Stat label="Materialized view (avg ms)" value={cmp.materialized_view.avg_ms} tone="good" /><Stat label="Speed-up" value={`${cmp.speedup}×`} tone="good" /></div>
            <div className="grid gap-4 lg:grid-cols-2"><pre className="max-h-72 overflow-auto rounded bg-slate-900 p-3 text-[11px] text-emerald-200">{cmp.explain_live.join('\n')}</pre><pre className="max-h-72 overflow-auto rounded bg-slate-900 p-3 text-[11px] text-emerald-200">{cmp.explain_mv.join('\n')}</pre></div></> : <p className="text-sm text-slate-500">Runs both queries 15× and shows EXPLAIN ANALYZE plans.</p>}</Card></div>}
      {tab === 'sql' && <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Curated read-only queries" info="Pick a database concept from the list, then click a query to run it. Queries can only read data." subtitle="Executed as paperzero_readonly in a READ ONLY transaction with a 5 s timeout. No free-form SQL is accepted.">
          <select aria-label="Concept" className="input mb-3" value={concept} onChange={e => setConcept(e.target.value)}>{concepts.map(c => <option key={c}>{c}</option>)}</select>
          <ul className="max-h-[28rem] space-y-1 overflow-auto">{(demos.data?.items ?? []).filter((x: any) => x.concept === concept).map((x: any) => (
            <li key={x.id}><button className={`flex w-full items-start gap-2 rounded-lg px-2.5 py-2 text-left text-sm hover:bg-slate-50 ${res?.id === x.id ? 'bg-brand-50' : ''}`} onClick={() => run(x.id)}><Play className="mt-0.5 h-3.5 w-3.5 text-brand-600" />{x.title}</button></li>))}</ul></Card>
        <div className="lg:col-span-2">{busy ? <Spinner /> : res ? <Card title={res.title} info="The SQL that ran, followed by the rows it returned and how long it took." subtitle={`${res.rows.length} rows · ${res.elapsed_ms} ms`}>
          <pre className="mb-4 overflow-auto rounded bg-slate-900 p-3 text-xs text-emerald-200">{res.sql}</pre>
          <div className="max-h-96 overflow-auto"><table className="min-w-full text-xs"><thead><tr>{res.columns.map((c: string) => <th key={c} className="th">{c}</th>)}</tr></thead>
            <tbody>{res.rows.map((r: any[], i: number) => <tr key={i} className="border-t border-slate-100">{r.map((v, j) => <td key={j} className="td whitespace-nowrap">{typeof v === 'object' && v !== null ? JSON.stringify(v).slice(0, 80) : String(v ?? '')}</td>)}</tr>)}</tbody></table></div></Card>
          : <Card><p className="text-sm text-slate-500">Choose a query to run it against the live database.</p></Card>}
          <Card className="mt-6" title="Recent runs" info="Demonstration queries run recently since the server started."><Table rows={d.recent_sql_runs.map((r: any, i: number) => ({ ...r, id: i }))} empty="No runs yet." cols={[{ key: 'title', header: 'Query' }, { key: 'rows', header: 'Rows' }, { key: 'ms', header: 'ms' }]} /></Card></div></div>}
    </>
  )
}
