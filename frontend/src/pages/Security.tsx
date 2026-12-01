import { useState } from 'react'
import { ShieldCheck } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../services/api'
import { useGet } from '../hooks/useApi'
import { Badge, Button, Card, ErrorBox, Mono, PageHeader, Pagination, Spinner, Stat, StatusBadge, Table, Tabs } from '../components/ui'
import { fmtDate } from '../utils/format'

function Graph({ g }: { g: any }) {
  const nodes = g.nodes as any[]; const R = 150, C = 190
  const pos: Record<number, [number, number]> = {}
  nodes.forEach((n, i) => { const a = (2 * Math.PI * i) / Math.max(1, nodes.length) - Math.PI / 2; pos[n.id] = [C + R * Math.cos(a), C + R * Math.sin(a)] })
  const hot = new Set<string>([...g.unusual_overlaps.map((u: any) => `${u.a}-${u.b}`)])
  return (
    <svg viewBox="0 0 380 380" className="mx-auto h-96 w-full max-w-md" role="img" aria-label="Reviewer relationship graph">
      {g.edges.filter((e: any) => e.type === 'RECIPROCAL' || hot.has(`${e.a}-${e.b}`) || e.weight >= 1).map((e: any, i: number) => pos[e.a] && pos[e.b] && (
        <line key={i} x1={pos[e.a][0]} y1={pos[e.a][1]} x2={pos[e.b][0]} y2={pos[e.b][1]} stroke={e.type === 'RECIPROCAL' ? '#e11d48' : hot.has(`${e.a}-${e.b}`) ? '#f59e0b' : '#cbd5e1'} strokeWidth={e.type === 'RECIPROCAL' || hot.has(`${e.a}-${e.b}`) ? 2.5 : 0.6} />))}
      {nodes.map(n => <g key={n.id}><circle cx={pos[n.id][0]} cy={pos[n.id][1]} r={11} fill={n.roles.includes('SETTER') ? '#10b981' : '#1c3055'} /><text x={pos[n.id][0]} y={pos[n.id][1] + 24} textAnchor="middle" fontSize="9" fill="#475569">{n.full_name.split(' ')[0]}</text></g>)}
    </svg>
  )
}

export default function Security() {
  const qc = useQueryClient()
  const [tab, setTab] = useState('alerts'); const [off, setOff] = useState(0); const [oos, setOos] = useState(false)
  const [ver, setVer] = useState<any>(null); const [err, setErr] = useState<unknown>(null); const [busy, setBusy] = useState(false)
  const alerts = useGet<any>('/security/alerts', { limit: 25, offset: off })
  const risk = useGet<any>(tab === 'risk' || tab === 'graph' ? '/security/insider-risk' : null)
  const logs = useGet<any>(tab === 'access' ? '/security/access-logs' : null, { limit: 25, offset: off, in_scope: oos ? 'false' : undefined })
  const rnd = useGet<any>(tab === 'integrity' ? '/security/randomization' : null)
  const [rv, setRv] = useState<Record<number, any>>({})
  const act = async (fn: () => Promise<any>) => { setBusy(true); setErr(null); try { await fn(); await qc.invalidateQueries() } catch (e) { setErr(e) } finally { setBusy(false) } }
  const openAlerts = alerts.data?.items.filter((a: any) => a.status === 'OPEN').length ?? 0
  return (
    <>
      <PageHeader title="Security operations" info="Where suspicious activity is watched and investigated. Use the tabs below; each has its own explanation." subtitle="Explainable rules first; ML outliers are advisory and never proof of collusion." />
      <Tabs active={tab} onChange={t => { setTab(t); setOff(0) }} tabs={[{ id: 'alerts', label: 'Alerts', info: 'Warnings the system raised automatically.' }, { id: 'risk', label: 'Insider risk', info: 'A score per user showing whose behaviour looks unusual.' }, { id: 'graph', label: 'Reviewer graph', info: 'A picture of who reviews with or for whom, to spot possible collusion.' }, { id: 'access', label: 'Access logs', info: 'Every time someone viewed a question.' }, { id: 'integrity', label: 'Integrity & randomness', info: 'Proof that records were not altered and random choices were fair.' }]} />
      {!!err && <div className="mb-4"><ErrorBox error={err} /></div>}
      {tab === 'alerts' && <>
        <div className="mb-4 grid grid-cols-2 gap-4 md:grid-cols-4"><Stat label="Alerts (total)" info="All security alerts ever raised." value={alerts.data?.total ?? '-'} /><Stat label="Open on this page" info="Alerts in the visible page that nobody has acknowledged yet." value={openAlerts} tone={openAlerts ? 'bad' : 'good'} />
          <Stat label="Canary / leak alerts" info="Alerts (on this page) where a decoy question was touched or a viewer watermark turned up outside the platform, both signs of a leak." value={alerts.data?.items.filter((a: any) => ['CANARY_TRIGGERED', 'WATERMARK_LEAK'].includes(a.alert_type)).length ?? '-'} tone="warn" /></div>
        <Card title="Security alerts" info="One row per warning. Acknowledge marks that someone is looking into it; it does not delete it.">{alerts.isLoading ? <Spinner /> : <><Table rows={alerts.data.items} cols={[
          { key: 'created_at', header: 'When', render: r => fmtDate(r.created_at) }, { key: 'alert_type', header: 'Type', info: 'What triggered the alert, for example too many questions opened quickly (ACCESS_BURST) or a viewing outside someone\'s assignment.', render: r => <Mono>{r.alert_type}</Mono> }, { key: 'severity', header: 'Severity', info: 'Low, Medium, High or Critical.', render: r => <StatusBadge value={r.severity} /> },
          { key: 'user_name', header: 'User', render: r => r.user_name ?? '-' }, { key: 'question_code', header: 'Question', render: r => r.question_code ?? '-' }, { key: 'description', header: 'Description', info: 'What happened, in words.' },
          { key: 'status', header: 'Status', info: 'Open, Acknowledged, Resolved or False positive.', render: r => <StatusBadge value={r.status} /> },
          { key: 'act', header: '', render: r => r.status === 'OPEN' ? <Button variant="ghost" onClick={() => act(() => api(`/security/alerts/${r.id}`, { method: 'PATCH', body: { status: 'ACKNOWLEDGED' } }))}>Acknowledge</Button> : null }]} />
          <Pagination total={alerts.data.total} limit={25} offset={off} onChange={setOff} /></>}</Card></>}
      {tab === 'risk' && <Card title="Insider risk scores" info="A 0-100 score per user built from simple, explainable signals. Run scan saves current high scores as alerts. A high score calls for a human check; it is not proof of wrongdoing." actions={<Button loading={busy} variant="ghost" onClick={() => act(() => api('/security/insider-risk', { query: { persist: true } }))}>Run scan & persist alerts</Button>}
        subtitle={risk.data && `Weights: ${Object.entries(risk.data.weights).map(([k, v]) => `${k} ${v}`).join(' · ')}`}>
        {risk.isLoading ? <Spinner /> : <Table rows={risk.data.scores.filter((s: any) => s.score > 0).map((s: any) => ({ ...s, id: s.user_id }))} cols={[
          { key: 'full_name', header: 'User' }, { key: 'roles', header: 'Roles', render: r => r.roles.join(', ') },
          { key: 'score', header: 'Score', info: '0 means nothing unusual; higher means more unusual behaviour.', render: r => <div className="flex items-center gap-2"><div className="h-2 w-24 rounded bg-slate-100"><div className="h-2 rounded bg-rose-500" style={{ width: `${r.score}%` }} /></div>{r.score}</div> },
          { key: 'level', header: 'Level', info: 'The score grouped as Low, Medium, High or Critical.', render: r => <StatusBadge value={r.level} /> }, { key: 'max_burst', header: 'Peak 10-min accesses', info: 'Most question views by this user within any 10 minutes.' }, { key: 'oos', header: 'Out of scope', info: 'Views of questions the user was not assigned to.' }, { key: 'failed', header: 'Failed logins', info: 'Number of wrong-password sign-in attempts.' },
          { key: 'ml_outlier_score', header: 'ML outlier (advisory)', info: 'How different a machine-learning model finds this user from the rest. A hint only.', render: r => r.ml_outlier_score ?? '-' }, { key: 'explanation', header: 'Why', info: 'The main reasons behind the score.', render: r => <ul className="text-xs text-slate-500">{r.explanation.slice(0, 3).map((x: string) => <li key={x}>{x}</li>)}</ul> }]} />}</Card>}
      {tab === 'graph' && (risk.isLoading ? <Spinner /> : risk.data && <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Reviewer relationship graph" info="Each dot is a person; a line joins people connected through reviews. Red lines: two people reviewing each other's work. Amber lines: pairs assigned together far more often than chance. Green dots also write questions." subtitle="Red: reciprocal review · amber: unusual co-assignment · green nodes: also setters"><Graph g={risk.data.graph} /></Card>
        <div className="space-y-6"><Card title="Unusual overlapping assignments" info="Pairs of reviewers who share many more questions than random assignment would produce."><Table rows={risk.data.graph.unusual_overlaps.map((u: any, i: number) => ({ ...u, id: i }))} empty="None above 2σ." cols={[{ key: 'a', header: 'Reviewer A', info: 'User ID number.' }, { key: 'b', header: 'Reviewer B', info: 'User ID number.' },
          { key: 'shared_questions', header: 'Shared', info: 'Questions both reviewed.' }, { key: 'expected', header: 'Expected', info: 'How many shared questions chance would predict.' }, { key: 'z', header: 'z-score', info: 'How far above chance. Higher is more unusual.' }, { key: 'non_random', header: 'Manual assigns', info: 'Shared assignments chosen by a person, not at random.' }]} /></Card>
          <Card title="Reciprocal review relationships" info="Pairs where each has reviewed the other's questions."><Table rows={risk.data.graph.reciprocal.map((u: any, i: number) => ({ ...u, id: i }))} empty="None." cols={[{ key: 'a', header: 'User A' }, { key: 'b', header: 'User B' }, { key: 'a_reviews_b', header: 'A→B', info: 'Times A reviewed B.' }, { key: 'b_reviews_a', header: 'B→A', info: 'Times B reviewed A.' }]} />
            <p className="mt-3 text-xs text-slate-500">{risk.data.graph.disclaimer}</p></Card></div></div>)}
      {tab === 'access' && <Card title="Question access log" info="A record of every question view: who, what and when. Tick Out-of-scope only to see attempts by people who had no right to that question." actions={<label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={oos} onChange={e => { setOos(e.target.checked); setOff(0) }} />Out-of-scope only</label>}>
        {logs.isLoading ? <Spinner /> : <><Table rows={logs.data.items} cols={[{ key: 'accessed_at', header: 'When', render: r => fmtDate(r.accessed_at) }, { key: 'user_name', header: 'User' }, { key: 'question_code', header: 'Question' },
          { key: 'access_type', header: 'Type', info: 'What was viewed: details only, question content or answer key.' }, { key: 'in_scope', header: 'In scope', info: 'Whether the person was entitled to see it at that moment.', render: r => <Badge tone={r.in_scope ? 'good' : 'bad'}>{r.in_scope ? 'yes' : 'NO'}</Badge> }, { key: 'ip_address', header: 'IP', info: 'Network address the request came from.' }]} />
          <Pagination total={logs.data.total} limit={25} offset={off} onChange={setOff} /></>}</Card>}
      {tab === 'integrity' && <div className="space-y-6">
        <Card title="Audit chain & ledger" info="Press Verify now to recompute the fingerprints linking all history records. Green means nothing was altered." actions={<Button loading={busy} onClick={() => act(async () => setVer(await api('/security/verify-ledger', { method: 'POST', body: {} })))}><ShieldCheck className="h-4 w-4" />Verify now</Button>}>
          {ver ? <div className="flex flex-wrap gap-3"><Badge tone={ver.chain.ok ? 'good' : 'bad'}>Hash chain: {ver.chain.ok ? `intact (${ver.chain.checked} events)` : `BROKEN at #${ver.chain.first_bad_id}`}</Badge>
            <Badge tone={ver.ledger.ok ? 'good' : 'bad'}>Merkle ledger: {ver.ledger.ok ? `${ver.ledger.blocks.length} blocks verified` : 'MISMATCH'}</Badge></div> : <p className="text-sm text-slate-500">Recomputes every SHA-256 link and Merkle root inside PostgreSQL.</p>}</Card>
        <Card title="Randomisation records" info="Every random draw (reviewer assignment, final paper choice) is recorded. An auditor can press Verify to replay it and confirm the result was not rigged." subtitle="Commit-reveal (simulated 3 parties). Seeds are sealed; auditors replay the selection to verify it.">
          {rnd.isLoading ? <Spinner /> : <Table rows={rnd.data.items} cols={[{ key: 'id', header: '#' }, { key: 'purpose', header: 'Purpose', info: 'What the random draw decided.' }, { key: 'entity_id', header: 'Entity', info: 'ID of the question or exam concerned.' }, { key: 'combined_seed_hash', header: 'Seed hash', info: 'Fingerprint of the random seed, committed in advance.', render: r => <Mono>{r.combined_seed_hash.slice(0, 12)}…</Mono> },
            { key: 'v', header: 'Replay', info: 'Re-runs the draw to check it gives the same result (auditors only).', render: r => rv[r.id] ? <Badge tone={rv[r.id].ok ? 'good' : 'bad'}>{rv[r.id].ok ? 'verified' : 'FAILED'}</Badge> : <Button variant="ghost" onClick={() => act(async () => setRv({ ...rv, [r.id]: await api(`/security/randomization/${r.id}/verify`) }))}>Verify</Button> }]} />}</Card></div>}
    </>
  )
}
