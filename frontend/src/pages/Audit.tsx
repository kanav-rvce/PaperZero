import { Fragment, useState } from 'react'
import { ShieldCheck } from 'lucide-react'
import { api } from '../services/api'
import { useGet } from '../hooks/useApi'
import { Badge, Button, Card, ErrorBox, Field, Mono, PageHeader, Pagination, Spinner, StatusBadge, Table, Tabs } from '../components/ui'
import { fmtDate, fmtDay, pretty } from '../utils/format'
import { InfoTip } from '../components/InfoTip'
import { SEVERITY_HELP } from '../content/help'

const LIMIT = 30
export default function Audit() {
  const [f, setF] = useState({ search: '', event_type: '', entity_type: '', severity: '', date_from: '', date_to: '' }); const [off, setOff] = useState(0)
  const [tab, setTab] = useState('events'); const [open, setOpen] = useState<number | null>(null)
  const [ver, setVer] = useState<any>(null); const [proof, setProof] = useState<any>(null); const [err, setErr] = useState<unknown>(null)
  const ev = useGet<any>('/audit/events', { ...f, limit: LIMIT, offset: off }); const roots = useGet<any>(tab === 'ledger' ? '/audit/merkle-roots' : null)
  const upd = (k: string, v: string) => { setF({ ...f, [k]: v }); setOff(0) }
  const days = ev.data ? [...new Set<string>(ev.data.items.map((e: any) => e.created_at.slice(0, 10)))] : []
  return (
    <>
      <PageHeader title="Audit explorer" info="The system's diary. Every sign-in, edit, review and release is recorded permanently. Verify hash chain proves no entry was changed or removed." subtitle="Append-only history. Any alteration breaks the hash chain; any rewrite of the chain breaks the Merkle ledger."
        actions={<Button onClick={async () => { setErr(null); try { setVer(await api('/audit/verify')) } catch (e) { setErr(e) } }}><ShieldCheck className="h-4 w-4" />Verify hash chain</Button>} />
      {ver && <div className="mb-4"><Badge tone={ver.ok ? 'good' : 'bad'}>{ver.ok ? `Chain intact - ${ver.checked} events verified` : `Chain broken at event #${ver.first_bad_id}: ${ver.reason}`}</Badge></div>}
      {!!err && <ErrorBox error={err} />}
      <Tabs active={tab} onChange={setTab} tabs={[{ id: 'events', label: 'Events', info: 'A table of history entries. Click a row for its details and proof.' }, { id: 'timeline', label: 'Timeline', info: 'The same entries grouped by day.' }, { id: 'ledger', label: 'Merkle roots & blocks', info: 'Sealed summaries of batches of entries, a second layer of tamper protection.' }]} />
      {tab !== 'ledger' && <Card className="mb-6"><div className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Field label="Search" info="Free text matched against user, event type and details."><input className="input" placeholder="user, event, metadata" value={f.search} onChange={e => upd('search', e.target.value)} /></Field>
        <Field label="Event" info="Exact event type, for example QUESTION_CREATED or REVIEW_SUBMITTED."><input className="input" placeholder="e.g. REVIEW_SUBMITTED" value={f.event_type} onChange={e => upd('event_type', e.target.value.toUpperCase())} /></Field>
        <Field label="Entity" info="Kind of item affected, for example question or user."><input className="input" placeholder="question" value={f.entity_type} onChange={e => upd('entity_type', e.target.value)} /></Field>
        <Field label="Severity" info={SEVERITY_HELP}><select className="input" value={f.severity} onChange={e => upd('severity', e.target.value)}><option value="">Any</option>{['INFO', 'NOTICE', 'WARNING', 'ALERT', 'CRITICAL'].map(s => <option key={s}>{s}</option>)}</select></Field>
        <Field label="From" info="Show entries on or after this date."><input type="date" className="input" value={f.date_from} onChange={e => upd('date_from', e.target.value)} /></Field>
        <Field label="To" info="Show entries on or before this date."><input type="date" className="input" value={f.date_to} onChange={e => upd('date_to', e.target.value)} /></Field></div></Card>}
      {tab === 'events' && <Card title="Audit events" info="Newest actions first. Click a row to see its fingerprints, extra data and a Merkle inclusion proof (evidence the entry belongs to a sealed block).">{ev.isLoading ? <Spinner /> : ev.error ? <ErrorBox error={ev.error} /> : <>
        <div className="overflow-x-auto"><table className="min-w-full divide-y divide-slate-100"><thead><tr>{([['#', 'Sequence number of the entry.'], ['When', 'Date and time it happened.'], ['Event', 'What was done.'], ['Severity', SEVERITY_HELP], ['Actor', 'Who did it; system means automatic.'], ['Entity', 'What it affected.'], ['Event hash', 'Fingerprint of this entry, which includes the previous one, forming a chain.']] as const).map(([h, t]) => <th key={h} className="th"><span className="inline-flex items-center gap-1">{h}<InfoTip text={t} /></span></th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">{ev.data.items.map((e: any) => <Fragment key={e.id}>
            <tr className="cursor-pointer hover:bg-slate-50" onClick={() => setOpen(open === e.id ? null : e.id)}><td className="td">{e.id}</td><td className="td">{fmtDate(e.created_at)}</td><td className="td">{pretty(e.event_type)}</td>
              <td className="td"><StatusBadge value={e.severity} /></td><td className="td">{e.user_name ?? 'system'}</td><td className="td">{e.entity_type} {e.entity_id}</td><td className="td"><Mono>{e.event_hash.slice(0, 12)}…</Mono></td></tr>
            {open === e.id && <tr><td colSpan={7} className="bg-slate-50 px-4 py-3 text-xs"><div className="grid gap-2 md:grid-cols-2"><div><b>prev_hash</b><div className="break-all font-mono">{e.prev_hash}</div></div><div><b>event_hash</b><div className="break-all font-mono">{e.event_hash}</div></div></div>
              <pre className="mt-2 overflow-auto rounded bg-white p-2">{JSON.stringify(e.metadata, null, 2)}</pre>
              <Button variant="ghost" className="mt-2" onClick={async () => { setErr(null); setProof(null); try { setProof(await api(`/audit/events/${e.id}/proof`)) } catch (x) { setErr(x) } }}>Merkle inclusion proof</Button>
              {proof?.event_id === e.id && <div className="mt-2"><Badge tone={proof.verified ? 'good' : 'bad'}>{proof.verified ? 'proof verifies against sealed root' : 'proof failed'}</Badge> <span className="font-mono">{proof.path.length} sibling hashes → root {proof.root.slice(0, 16)}…</span></div>}</td></tr>}</Fragment>)}</tbody></table></div>
        <Pagination total={ev.data.total} limit={LIMIT} offset={off} onChange={setOff} /></>}</Card>}
      {tab === 'timeline' && <Card title="Event timeline" info="Events in date order. The dot colour shows severity: red critical, amber warning or alert, green routine.">{ev.isLoading ? <Spinner /> : days.map(d => (
        <div key={d} className="mb-5"><div className="mb-2 text-xs font-semibold uppercase text-slate-500">{fmtDay(d)}</div>
          <ol className="relative ml-2 space-y-2 border-l border-slate-200 pl-5">{ev.data.items.filter((e: any) => e.created_at.startsWith(d)).map((e: any) => (
            <li key={e.id} className="relative text-sm"><span className={`absolute -left-[26px] top-1.5 h-2.5 w-2.5 rounded-full ${e.severity === 'CRITICAL' ? 'bg-rose-500' : e.severity === 'ALERT' || e.severity === 'WARNING' ? 'bg-amber-500' : 'bg-brand-500'}`} />
              <b>{pretty(e.event_type)}</b> <span className="text-slate-500">{e.user_name ?? 'system'} · {e.entity_type} {e.entity_id} · {new Date(e.created_at).toLocaleTimeString()}</span></li>))}</ol></div>))}
        <Pagination total={ev.data?.total ?? 0} limit={LIMIT} offset={off} onChange={setOff} /></Card>}
      {tab === 'ledger' && <Card title="Sealed ledger blocks" info="Entries are periodically grouped into blocks. Each block stores one summary fingerprint and links to the previous block.">{roots.isLoading ? <Spinner /> : <Table rows={roots.data.items} cols={[{ key: 'block_no', header: 'Block', info: 'Block number.' }, { key: 'events', header: 'Audit range', info: 'Which entries the block covers.', render: r => `#${r.first_audit_id} - #${r.last_audit_id} (${r.leaf_count})` },
        { key: 'root_hash', header: 'Merkle root', info: 'One fingerprint summarising all entries in the block.', render: r => <Mono>{r.root_hash.slice(0, 20)}…</Mono> }, { key: 'block_hash', header: 'Block hash', info: 'Fingerprint linking this block to the previous one.', render: r => <Mono>{r.block_hash?.slice(0, 16)}…</Mono> }, { key: 'created_at', header: 'Sealed', render: r => fmtDate(r.created_at) }]} />}</Card>}
    </>
  )
}
