import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './auth/useAuth'
import ProtectedRoute from './components/ProtectedRoute'
import AdminRoute from './components/AdminRoute'
import AuthenticatedLayout from './layouts/AuthenticatedLayout'
import ChatPage from './pages/ChatPage'
import DocumentDetailPage from './pages/DocumentDetailPage'
import DocumentsPage from './pages/DocumentsPage'
import IngestionJobPage from './pages/IngestionJobPage'
import IngestionJobsPage from './pages/IngestionJobsPage'
import LoginPage from './pages/LoginPage'
import AdminDashboardPage from './pages/AdminDashboardPage'
import PerformanceAnalyticsPage from './pages/PerformanceAnalyticsPage'
import ChangePasswordPage from './pages/ChangePasswordPage'
import PasswordChangeCompleteRoute from './components/PasswordChangeCompleteRoute'

function RootRedirect() {
  const { isAuthenticated, isLoading } = useAuth()
  if (isLoading) {
    return <main className="route-loading" role="status">Restoring your session…</main>
  }
  return <Navigate to={isAuthenticated ? '/chat' : '/login'} replace />
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<RootRedirect />} />
      <Route path="/login" element={<LoginPage />} />
      <Route element={<ProtectedRoute />}>
        <Route path="/change-password" element={<ChangePasswordPage />} />
        <Route element={<PasswordChangeCompleteRoute />}>
          <Route element={<AuthenticatedLayout />}>
            <Route path="/chat" element={<ChatPage />} />
            <Route path="/documents" element={<DocumentsPage />} />
            <Route path="/documents/:documentId" element={<DocumentDetailPage />} />
            <Route element={<AdminRoute />}>
              <Route path="/admin" element={<AdminDashboardPage />} />
              <Route path="/admin/performance" element={<PerformanceAnalyticsPage />} />
              <Route path="/ingestion-jobs" element={<IngestionJobsPage />} />
              <Route path="/ingestion-jobs/:jobId" element={<IngestionJobPage />} />
            </Route>
          </Route>
        </Route>
      </Route>
      <Route path="*" element={<RootRedirect />} />
    </Routes>
  )
}
