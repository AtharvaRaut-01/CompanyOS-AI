import { useState, type FormEvent } from 'react'
import { KeyRound } from 'lucide-react'
import { Navigate, useNavigate } from 'react-router-dom'
import { ApiError } from '../api/client'
import { useAuth } from '../auth/useAuth'

export default function ChangePasswordPage() {
  const { user, changePassword, logout } = useAuth()
  const navigate = useNavigate()
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (!user?.must_change_password) {
    return <Navigate to="/chat" replace />
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    if (newPassword !== confirmation) {
      setError('The new password and confirmation do not match.')
      return
    }
    setIsSubmitting(true)
    try {
      await changePassword(currentPassword, newPassword)
      navigate('/chat', { replace: true })
    } catch (changeError) {
      setError(
        changeError instanceof TypeError
          ? 'Could not reach the backend. Make sure the API server is running.'
          : changeError instanceof ApiError
            ? changeError.message
            : 'Your password could not be changed.',
      )
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <main className="login-shell">
      <section className="login-card" aria-labelledby="change-password-title">
        <div className="login-brand">
          <span className="brand-mark" aria-hidden="true">
            <KeyRound size={18} strokeWidth={2.2} />
          </span>
          <div>
            <div className="brand-name">CompanyOS</div>
            <div className="brand-subtitle">Secure account setup</div>
          </div>
        </div>
        <p className="eyebrow">PASSWORD CHANGE REQUIRED</p>
        <h1 id="change-password-title">Choose your permanent password</h1>
        <p className="login-description">
          Replace the temporary password before accessing company resources.
          Your new password must contain 12 to 128 characters.
        </p>
        {error && <div className="error-message" role="alert">{error}</div>}
        <form className="login-form" onSubmit={(event) => void handleSubmit(event)}>
          <label htmlFor="current-password">Temporary password</label>
          <input
            autoComplete="current-password"
            id="current-password"
            maxLength={128}
            onChange={(event) => setCurrentPassword(event.target.value)}
            required
            type="password"
            value={currentPassword}
          />
          <label htmlFor="new-password">New password</label>
          <input
            autoComplete="new-password"
            id="new-password"
            maxLength={128}
            minLength={12}
            onChange={(event) => setNewPassword(event.target.value)}
            required
            type="password"
            value={newPassword}
          />
          <label htmlFor="confirm-password">Confirm new password</label>
          <input
            autoComplete="new-password"
            id="confirm-password"
            maxLength={128}
            minLength={12}
            onChange={(event) => setConfirmation(event.target.value)}
            required
            type="password"
            value={confirmation}
          />
          <button className="login-button" disabled={isSubmitting} type="submit">
            {isSubmitting ? 'Changing password…' : 'Change password'}
          </button>
          <button className="button-secondary" onClick={logout} type="button">
            Sign out
          </button>
        </form>
      </section>
    </main>
  )
}
