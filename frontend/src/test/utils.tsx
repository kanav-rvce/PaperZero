import { ReactNode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider } from '../contexts/AuthContext'

export function wrap(ui: ReactNode, route = '/') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return <QueryClientProvider client={qc}><MemoryRouter initialEntries={[route]}><AuthProvider>{ui}</AuthProvider></MemoryRouter></QueryClientProvider>
}
export function mockFetch(routes: Record<string, (body: any) => any>, calls: { url: string; body: any }[] = []) {
  globalThis.fetch = vi.fn(async (url: any, init: any) => {
    const path = String(url).replace(/^\/api/, '').split('?')[0]
    const body = init?.body ? JSON.parse(init.body) : undefined
    calls.push({ url: String(url), body })
    const h = routes[path]
    if (!h) return new Response(JSON.stringify({ detail: `no mock for ${path}` }), { status: 404 })
    const r = h(body)
    if (r instanceof Response) return r
    return new Response(JSON.stringify(r), { status: 200 })
  }) as any
  return calls
}
