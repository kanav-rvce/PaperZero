import { describe, it, expect, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import { mockFetch, wrap } from './utils'
import { tokenStore } from '../services/api'

const admin = { id: 1, username: 'admin', full_name: 'Aarav Menon', roles: ['ADMIN'] }
const reviewer = { id: 9, username: 'reviewer1', full_name: 'Vikram Nair', roles: ['REVIEWER'] }
const dash = {
  kpis: { total_questions: 140, approved_questions: 108, pending_questions: 11, rejected_questions: 6, quarantined_questions: 1, high_exposure_questions: 2, total_examinations: 5, active_review_cycles: 11, open_alerts: 7 },
  questions_by_subject: [{ subject: 'Physics', approved: 27, pending: 2, blocked: 1, draft: 1 }], approval_trend: [{ day: '2026-11-01', approved: 2, submitted: 3 }], reviewer_workload: [{ full_name: 'A', open_assignments: 1, completed_reviews: 3, overdue: 0 }],
  exposure_distribution: [{ level: 'LOW', questions: 100 }], alerts_over_time: [{ day: '2026-11-01', low_medium: 1, high: 1, critical: 0 }], recent_audit: [{ id: 1, created_at: '2026-11-01T10:00:00Z', event_type: 'LOGIN', severity: 'INFO', user_name: 'x', entity_type: 'user', entity_id: '1' }], reviewer_activity: [],
}

beforeEach(() => { sessionStorage.clear(); tokenStore.clear() })

describe('authentication', () => {
  it('redirects unauthenticated users to login', async () => {
    mockFetch({})
    render(wrap(<App />, '/dashboard'))
    expect(await screen.findByRole('button', { name: /sign in/i })).toBeInTheDocument()
  })
  it('validates the form client-side', async () => {
    mockFetch({})
    render(wrap(<App />, '/login'))
    await userEvent.click(await screen.findByRole('button', { name: /sign in/i }))
    expect(await screen.findByText('Username is required')).toBeInTheDocument()
  })
  it('shows the server error on bad credentials', async () => {
    mockFetch({ '/auth/login': () => new Response(JSON.stringify({ detail: 'Invalid credentials' }), { status: 401 }) })
    render(wrap(<App />, '/login'))
    await userEvent.type(await screen.findByLabelText('Username'), 'admin'); await userEvent.type(screen.getByLabelText('Password'), 'bad')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid credentials')
  })
  it('logs in as admin, lands on the dashboard with real KPI values and an admin-only menu', async () => {
    mockFetch({ '/auth/login': () => ({ access_token: 't', user: admin }), '/analytics/dashboard': () => dash })
    render(wrap(<App />, '/login'))
    await userEvent.type(await screen.findByLabelText('Username'), 'admin'); await userEvent.type(screen.getByLabelText('Password'), 'x')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))
    expect(await screen.findByRole('heading', { name: 'Operations dashboard' })).toBeInTheDocument()
    expect(screen.getByTestId('stat-Total questions')).toHaveTextContent('140')
    expect(screen.getByRole('link', { name: /Database Intelligence/ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Users/ })).toBeInTheDocument()
  })
})

describe('role-based navigation and protected routes', () => {
  it('reviewer sees only reviewer navigation and is blocked from admin pages', async () => {
    tokenStore.set('t')
    mockFetch({ '/auth/me': () => reviewer, '/reviews/assigned': () => ({ items: [] }), '/reviews/history': () => ({ items: [] }) })
    render(wrap(<App />, '/security'))
    expect(await screen.findByText('Access denied')).toBeInTheDocument()
  })
  it('reviewer workspace hides audit/security/database links', async () => {
    tokenStore.set('t')
    mockFetch({ '/auth/me': () => reviewer, '/reviews/assigned': () => ({ items: [] }), '/reviews/history': () => ({ items: [] }) })
    render(wrap(<App />, '/reviews'))
    expect(await screen.findByRole('heading', { name: 'My review assignments' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Audit Explorer/ })).toBeNull(); expect(screen.queryByRole('link', { name: /Security Ops/ })).toBeNull()
    expect(screen.getByRole('link', { name: /My Reviews/ })).toBeInTheDocument()
  })
})

describe('question creation', () => {
  const setter = { id: 4, username: 'setter1', full_name: 'Meera Iyer', roles: ['SETTER'] }
  const tax = { subjects: [{ id: 1, code: 'MATH', name: 'Mathematics' }], topics: [{ id: 1, subject_id: 1, name: 'Algebra' }], institutions: [] }
  it('blocks submission until the form is valid, then posts the encrypted-key payload', async () => {
    tokenStore.set('t')
    const calls = mockFetch({ '/auth/me': () => setter, '/meta/taxonomy': () => tax, '/questions': () => ({ id: 77 }), '/questions/77': () => ({ meta: { question_code: 'Q-00077', status: 'DRAFT', subject_name: 'Mathematics', topic_name: 'Algebra', difficulty: 'MEDIUM', marks: 2, current_version_no: 1, content_hash: 'a'.repeat(64) }, content: null }), '/questions/77/history': () => ({ versions: [] }) })
    render(wrap(<App />, '/questions/new'))
    await userEvent.click(await screen.findByRole('button', { name: 'Save as draft' }))
    expect(await screen.findByText('Question text needs at least 10 characters')).toBeInTheDocument()
    expect(calls.find(c => c.url === '/api/questions' && c.body)).toBeUndefined()
    await userEvent.selectOptions(screen.getAllByRole('combobox')[0], '1'); await userEvent.selectOptions(screen.getAllByRole('combobox')[1], '1')
    await userEvent.type(screen.getByLabelText('Question text'), 'Solve for x: 2x + 3 = 11')
    for (const [l, t] of [['A', '4'], ['B', '5'], ['C', '6'], ['D', '7']]) await userEvent.type(screen.getByLabelText(`Option ${l}`), t)
    await userEvent.click(screen.getByLabelText('Correct answer A'))
    await userEvent.click(screen.getByRole('button', { name: 'Save as draft' }))
    await waitFor(() => expect(calls.find(c => c.url === '/api/questions' && c.body)).toBeTruthy())
    const body = calls.find(c => c.url === '/api/questions' && c.body)!.body
    expect(body.correct_label).toBe('A'); expect(body.options).toHaveLength(4); expect(body.subject_id).toBe(1)
  })
})

describe('review submission and error states', () => {
  it('requires a reason when rejecting', async () => {
    tokenStore.set('t')
    const item = { assignment_id: 5, question_id: 3, question_code: 'Q-00003', stage: 'TECHNICAL_REVIEW', status: 'ASSIGNED', actionable: true, subject_name: 'Physics', topic_name: 'Optics', difficulty: 'EASY', due_at: '2027-01-01T00:00:00Z' }
    const calls = mockFetch({ '/auth/me': () => reviewer, '/reviews/assigned': () => ({ items: [item] }),
      '/questions/3': () => ({ meta: {}, content: { question_text: 'What is the angle of reflection?', options: [{ label: 'A', option_text: '30' }], version_no: 1 }, watermark: 'abc' }), '/reviews/5/submit': () => ({ question_status_after: 'SUBJECT_REVIEW' }), '/reviews/history': () => ({ items: [] }) })
    render(wrap(<App />, '/reviews/5'))
    await userEvent.click(await screen.findByLabelText('Reject'))
    await userEvent.click(screen.getByRole('button', { name: 'Submit review' }))
    expect(await screen.findByText('A rejection reason is required')).toBeInTheDocument()
    expect(calls.some(c => c.url.endsWith('/submit'))).toBe(false)
  })
  it('renders API errors instead of crashing', async () => {
    tokenStore.set('t')
    mockFetch({ '/auth/me': () => admin, '/analytics/dashboard': () => new Response(JSON.stringify({ detail: 'Database error' }), { status: 500 }) })
    render(wrap(<App />, '/dashboard'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Database error')
  })
})

describe('examination generation', () => {
  it('lets planners generate candidates and shows validator badges', async () => {
    tokenStore.set('t')
    const exam = { examination: { id: 2, name: 'Mock B', status: 'BLUEPRINT_READY', num_questions: 30, total_marks: 50, duration_minutes: 120, exam_date: '2027-01-01T00:00:00Z', auth_threshold: 3, auth_pool_size: 4 }, blueprint: [], statistics: { valid_candidates: 1, candidates: 1, flagged_candidates: 0, approvals: 0, avg_exposure_final: null } }
    const cand = { items: [{ paper_id: 9, candidate_no: 1, validation_status: 'VALID', is_final: false, total_marks: 50, integrity_hash: 'f'.repeat(64), mix: [], subjects: [], validations: [{ validator: 'SOLVER', passed: true, details: {} }, { validator: 'SIMILARITY', passed: false, details: {} }] }] }
    const calls = mockFetch({ '/auth/me': () => admin, '/examinations/2': () => exam, '/meta/taxonomy': () => ({ subjects: [], topics: [], institutions: [] }), '/examinations/2/candidates': () => cand,
      '/releases/2/status': () => ({ approvals: 0, threshold: 3, authorizations: [], threshold_met: false }), '/examinations/2/generate-candidates': () => ({ generated: 1 }) })
    render(wrap(<App />, '/examinations/2'))
    expect(await screen.findByText('Candidate papers')).toBeInTheDocument(); expect(screen.getByText('Valid')).toBeInTheDocument()
    expect(screen.getByText('SOLV')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Generate/ }))
    await waitFor(() => expect(calls.some(c => c.url.endsWith('/generate-candidates'))).toBe(true))
    expect(await screen.findByText(/Candidates generated/)).toBeInTheDocument()
  })
})
