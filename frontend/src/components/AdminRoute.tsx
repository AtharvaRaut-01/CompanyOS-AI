import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'

export default function AdminRoute() {
  const { user } = useAuth()
  return user?.role.name.toLowerCase() === 'admin'
    ? <Outlet />
    : <Navigate to="/chat" replace />
}
