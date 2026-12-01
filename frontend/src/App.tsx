import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './contexts/AuthContext'
import AppLayout from './layouts/AppLayout'
import ProtectedRoute from './components/ProtectedRoute'
import Login from './pages/Login'
import Unauthorized from './pages/Unauthorized'
import Dashboard from './pages/Dashboard'
import Questions from './pages/Questions'
import QuestionForm from './pages/QuestionForm'
import QuestionDetail from './pages/QuestionDetail'
import Reviews from './pages/Reviews'
import ReviewPage from './pages/ReviewPage'
import Examinations from './pages/Examinations'
import ExamDetail from './pages/ExamDetail'
import Security from './pages/Security'
import Audit from './pages/Audit'
import DatabaseAnalytics from './pages/DatabaseAnalytics'
import Users from './pages/Users'
import { Spinner } from './components/ui'
import type { Role } from './types'

export const HOME: Record<Role, string> = { ADMIN: '/dashboard', EXAM_AUTHORITY: '/dashboard', AUDITOR: '/dashboard', SETTER: '/questions', REVIEWER: '/reviews', RELEASE_AUTHORITY: '/examinations' }

function Home() {
  const { activeRole, loading } = useAuth()
  if (loading) return <Spinner />
  return <Navigate to={activeRole ? HOME[activeRole] : '/login'} replace />
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/unauthorized" element={<Unauthorized />} />
      <Route element={<ProtectedRoute><AppLayout /></ProtectedRoute>}>
        <Route index element={<Home />} />
        <Route path="/dashboard" element={<ProtectedRoute roles={['ADMIN', 'EXAM_AUTHORITY', 'AUDITOR']}><Dashboard /></ProtectedRoute>} />
        <Route path="/questions" element={<ProtectedRoute roles={['ADMIN', 'EXAM_AUTHORITY', 'AUDITOR', 'SETTER', 'REVIEWER']}><Questions /></ProtectedRoute>} />
        <Route path="/questions/new" element={<ProtectedRoute roles={['SETTER']}><QuestionForm /></ProtectedRoute>} />
        <Route path="/questions/:id/edit" element={<ProtectedRoute roles={['SETTER']}><QuestionForm /></ProtectedRoute>} />
        <Route path="/questions/:id" element={<ProtectedRoute roles={['ADMIN', 'EXAM_AUTHORITY', 'AUDITOR', 'SETTER', 'REVIEWER']}><QuestionDetail /></ProtectedRoute>} />
        <Route path="/reviews" element={<ProtectedRoute roles={['REVIEWER']}><Reviews /></ProtectedRoute>} />
        <Route path="/reviews/:assignmentId" element={<ProtectedRoute roles={['REVIEWER']}><ReviewPage /></ProtectedRoute>} />
        <Route path="/examinations" element={<ProtectedRoute roles={['ADMIN', 'EXAM_AUTHORITY', 'AUDITOR', 'RELEASE_AUTHORITY']}><Examinations /></ProtectedRoute>} />
        <Route path="/examinations/:id" element={<ProtectedRoute roles={['ADMIN', 'EXAM_AUTHORITY', 'AUDITOR', 'RELEASE_AUTHORITY']}><ExamDetail /></ProtectedRoute>} />
        <Route path="/security" element={<ProtectedRoute roles={['ADMIN', 'AUDITOR']}><Security /></ProtectedRoute>} />
        <Route path="/audit" element={<ProtectedRoute roles={['ADMIN', 'AUDITOR']}><Audit /></ProtectedRoute>} />
        <Route path="/database" element={<ProtectedRoute roles={['ADMIN', 'AUDITOR']}><DatabaseAnalytics /></ProtectedRoute>} />
        <Route path="/users" element={<ProtectedRoute roles={['ADMIN']}><Users /></ProtectedRoute>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
