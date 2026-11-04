import { useState, type FormEvent } from 'react'
import { Building2 } from 'lucide-react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { ApiError } from '../api/client'
import { useAuth } from '../auth/useAuth'

export default function LoginPage() {
  const { isAuthenticated, isLoading, login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (isLoading) {
    return <main className="route-loading" role="status">Restoring your session…</main>
  }
  if (isAuthenticated) {
    return <Navigate to="/chat" replace />
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setIsSubmitting(true)
    try {
      await login(email, password)
      const destination =
        typeof location.state === 'object' &&
        location.state !== null &&
        'from' in location.state &&
        typeof location.state.from === 'object' &&
        location.state.from !== null &&
        'pathname' in location.state.from &&
        typeof location.state.from.pathname === 'string'
          ? location.state.from.pathname
          : '/chat'
      navigate(destination, { replace: true })
    } catch (loginError) {
      setError(
        loginError instanceof TypeError
          ? 'Could not reach the backend. Make sure the API server is running.'
          : loginError instanceof ApiError
            ? loginError.message
            : loginError instanceof Error
              ? loginError.message
              : 'Sign in could not be completed.',
      )
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <main className="login-shell">
      <section className="login-card" aria-labelledby="login-title">
        <div className="login-brand">
          <span className="brand-mark" aria-hidden="true">
            <Building2 size={18} strokeWidth={2.2} />
          </span>
          <div>
            <div className="brand-name">CompanyOS</div>
            <div className="brand-subtitle">Enterprise AI Workspace</div>
          </div>
        </div>
        <p className="eyebrow">WELCOME BACK</p>
        <h1 id="login-title">Sign in to your workspace</h1>
        <p className="login-description">
          Use your CompanyOS account to continue to your secure AI workspace.
        </p>
        {error && <div className="error-message" role="alert">{error}</div>}
        <form className="login-form" onSubmit={(event) => void handleSubmit(event)}>
          <label htmlFor="login-email">Work email</label>
          <input
            autoComplete="username"
            id="login-email"
            onChange={(event) => setEmail(event.target.value)}
            required
            type="email"
            value={email}
          />
          <label htmlFor="login-password">Password</label>
          <input
            autoComplete="current-password"
            id="login-password"
            onChange={(event) => setPassword(event.target.value)}
            required
            type="password"
            value={password}
          />
          <button className="login-button" disabled={isSubmitting} type="submit">
            {isSubmitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
        <p className="login-security-note">
          Your session ends when this browser tab is closed.
        </p>
      </section>
    </main>
  )
}
