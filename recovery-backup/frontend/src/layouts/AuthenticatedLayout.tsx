import { Building2, FileText, LayoutDashboard, LogOut, MessageSquareText, Timer } from 'lucide-react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'

export default function AuthenticatedLayout() {
  const { user, logout } = useAuth()
  const isAdmin = user?.role.name.toLowerCase() === 'admin'
  const navigate = useNavigate()
  const location = useLocation()
  const isChatRoute = location.pathname === '/chat'

  function handleLogout() {
    logout()
    navigate('/login', { replace: true })
  }

  const initials = user?.name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0].toUpperCase())
    .join('')

  return (
    <div className={`app-shell${isChatRoute ? ' app-shell-chat' : ''}`}>
      <aside className="sidebar app-sidebar">
        <div className="sidebar-header">
          <div className="brand-row">
            <span className="brand-mark" aria-hidden="true">
              <Building2 size={18} strokeWidth={2.2} />
            </span>
            <div>
              <div className="brand-name">CompanyOS</div>
              <div className="brand-subtitle">Enterprise AI Workspace</div>
            </div>
          </div>
        </div>
        <nav className="app-navigation" aria-label="Main navigation">
          <NavLink to="/chat" className={({ isActive }) => `app-nav-link${isActive ? ' active' : ''}`}>
            <MessageSquareText size={17} />
            AI Assistant
          </NavLink>
          <NavLink to="/documents" className={({ isActive }) => `app-nav-link${isActive ? ' active' : ''}`}>
            <FileText size={17} />
            Documents
          </NavLink>
          {isAdmin && (
            <>
              <NavLink to="/admin" end className={({ isActive }) => `app-nav-link${isActive ? ' active' : ''}`}>
                <LayoutDashboard size={17} />
                Administration
              </NavLink>
              <NavLink to="/admin/performance" className={({ isActive }) => `app-nav-link${isActive ? ' active' : ''}`}>
                <Timer size={17} />Performance Analytics
              </NavLink>
              <NavLink
                to="/ingestion-jobs"
                className={({ isActive }) => `app-nav-link${isActive ? ' active' : ''}`}
              >
                <Timer size={17} />
                Ingestion Jobs
              </NavLink>
            </>
          )}
        </nav>
        {isChatRoute && <div id="chat-history-slot" className="chat-history-slot" />}
        <div className="sidebar-footer">
          <div className="profile-card">
            <div className="avatar">{initials || 'U'}</div>
            <div className="profile-meta">
              <span className="profile-name">{user?.name ?? 'CompanyOS user'}</span>
              <span className="profile-role">{user?.role.name ?? 'employee'}</span>
            </div>
            <button
              className="profile-toggle"
              onClick={handleLogout}
              type="button"
              aria-label="Log out"
              title="Log out"
            >
              <LogOut size={15} />
            </button>
          </div>
        </div>
      </aside>
      <div className="authenticated-content">
        <Outlet />
      </div>
    </div>
  )
}
