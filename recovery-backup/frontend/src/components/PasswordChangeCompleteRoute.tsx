import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'

export default function PasswordChangeCompleteRoute() {
  const { user } = useAuth()
  return user?.must_change_password
    ? <Navigate to="/change-password" replace />
    : <Outlet />
}
