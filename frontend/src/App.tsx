import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './auth/useAuth'
import ProtectedRoute from './components/ProtectedRoute'
import AuthenticatedLayout from './layouts/AuthenticatedLayout'
import ChatPage from './pages/ChatPage'
import DocumentDetailPage from './pages/DocumentDetailPage'
import DocumentsPage from './pages/DocumentsPage'
import IngestionJobPage from './pages/IngestionJobPage'
import IngestionJobsPage from './pages/IngestionJobsPage'
import LoginPage from './pages/LoginPage'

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
        <Route element={<AuthenticatedLayout />}>
          <Route path="/chat" element={<ChatPage />} />
          <Route path="/documents" element={<DocumentsPage />} />
          <Route path="/documents/:documentId" element={<DocumentDetailPage />} />
          <Route path="/ingestion-jobs" element={<IngestionJobsPage />} />
          <Route path="/ingestion-jobs/:jobId" element={<IngestionJobPage />} />
        </Route>
      </Route>
      <Route path="*" element={<RootRedirect />} />
    </Routes>
  )
}
