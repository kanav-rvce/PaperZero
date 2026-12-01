import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis, Area, AreaChart } from 'recharts'

export const PALETTE = { navy: '#1c3055', emerald: '#10b981', slate: '#94a3b8', amber: '#f59e0b', rose: '#e11d48', sky: '#38bdf8' }
export const LEVEL_COLORS: Record<string, string> = { LOW: '#10b981', MEDIUM: '#f59e0b', HIGH: '#f97316', CRITICAL: '#e11d48' }
const axis = { fontSize: 11, fill: '#64748b' }
const tip = { contentStyle: { borderRadius: 8, border: '1px solid #e2e8f0', fontSize: 12 } }

export function StackedBars({ data, x, keys, colors, height = 260, layout = 'vertical' }: { data: any[]; x: string; keys: string[]; colors: string[]; height?: number; layout?: 'vertical' | 'horizontal' }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout={layout === 'horizontal' ? 'vertical' : 'horizontal'} margin={{ left: layout === 'horizontal' ? 40 : 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        {layout === 'horizontal' ? (<><XAxis type="number" tick={axis} /><YAxis dataKey={x} type="category" tick={axis} width={110} /></>) : (<><XAxis dataKey={x} tick={axis} /><YAxis tick={axis} allowDecimals={false} /></>)}
        <Tooltip {...tip} /><Legend wrapperStyle={{ fontSize: 12 }} />
        {keys.map((k, i) => <Bar key={k} dataKey={k} stackId="a" fill={colors[i]} radius={i === keys.length - 1 ? [3, 3, 0, 0] : 0} />)}
      </BarChart>
    </ResponsiveContainer>
  )
}
export function Trend({ data, x, keys, colors, height = 240, area = false }: { data: any[]; x: string; keys: string[]; colors: string[]; height?: number; area?: boolean }) {
  const C = area ? AreaChart : LineChart
  return (
    <ResponsiveContainer width="100%" height={height}>
      <C data={data}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" /><XAxis dataKey={x} tick={axis} minTickGap={24} /><YAxis tick={axis} allowDecimals={false} /><Tooltip {...tip} /><Legend wrapperStyle={{ fontSize: 12 }} />
        {keys.map((k, i) => area ? <Area key={k} dataKey={k} stroke={colors[i]} fill={colors[i]} fillOpacity={0.15} type="monotone" /> : <Line key={k} dataKey={k} stroke={colors[i]} strokeWidth={2} dot={false} type="monotone" />)}
      </C>
    </ResponsiveContainer>
  )
}
export function Donut({ data, nameKey, valueKey, colorMap, height = 240 }: { data: any[]; nameKey: string; valueKey: string; colorMap?: Record<string, string>; height?: number }) {
  const fallback = Object.values(PALETTE)
  return (
    <ResponsiveContainer width="100%" height={height}>
      <PieChart><Pie data={data} dataKey={valueKey} nameKey={nameKey} innerRadius={55} outerRadius={85} paddingAngle={2}>
        {data.map((d, i) => <Cell key={i} fill={colorMap?.[d[nameKey]] ?? fallback[i % fallback.length]} />)}</Pie><Tooltip {...tip} /><Legend wrapperStyle={{ fontSize: 12 }} /></PieChart>
    </ResponsiveContainer>
  )
}
export function SimpleBars({ data, x, y, color = PALETTE.navy, height = 260, horizontal = false }: { data: any[]; x: string; y: string; color?: string; height?: number; horizontal?: boolean }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} layout={horizontal ? 'vertical' : 'horizontal'} margin={{ left: horizontal ? 60 : 0 }}><CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
        {horizontal ? (<><XAxis type="number" tick={axis} /><YAxis dataKey={x} type="category" tick={axis} width={150} /></>) : (<><XAxis dataKey={x} tick={axis} /><YAxis tick={axis} /></>)}
        <Tooltip {...tip} /><Bar dataKey={y} fill={color} radius={3} /></BarChart>
    </ResponsiveContainer>
  )
}
