import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  Check,
  Clipboard,
  FileText,
  LoaderCircle,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Timer,
  Users,
  X,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import {
  createAdminUser,
  deactivateAdminUser,
  getAdminOverview,
  listAdminUsers,
} from '../api/admin'
import { ApiError } from '../api/client'
import { useAuth } from '../auth/useAuth'
import type { AdminOverview, AdminUserCreateResponse } from '../types/admin'
import type { User } from '../types/auth'

const PAGE_SIZE = 25

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleDateString()
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback
}

export default function AdminDashboardPage() {
  const { user: currentUser } = useAuth()
  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const [users, setUsers] = useState<User[]>([])
  const [totalUsers, setTotalUsers] = useState(0)
  const [offset, setOffset] = useState(0)
  const [searchDraft, setSearchDraft] = useState('')
  const [search, setSearch] = useState('')
  const [role, setRole] = useState('')
  const [accountStatus, setAccountStatus] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [isCreateOpen, setIsCreateOpen] = useState(false)
  const [createdAccount, setCreatedAccount] = useState<AdminUserCreateResponse | null>(null)
  const [deactivationTarget, setDeactivationTarget] = useState<User | null>(null)
  const [isDeactivating, setIsDeactivating] = useState(false)

  const loadOverview = useCallback(async () => {
    setOverview(await getAdminOverview())
  }, [])

  const loadUsers = useCallback(async () => {
    const result = await listAdminUsers({
      search: search || undefined,
      role: role || undefined,
      accountStatus: accountStatus || undefined,
      limit: PAGE_SIZE,
      offset,
    })
    setUsers(result.items)
    setTotalUsers(result.total)
  }, [accountStatus, offset, role, search])

  const refresh = useCallback(async () => {
    setIsLoading(true)
    setError(null)
    try {
      await Promise.all([loadOverview(), loadUsers()])
    } catch (loadError) {
      setError(errorMessage(loadError, 'Administration data could not be loaded.'))
    } finally {
      setIsLoading(false)
    }
  }, [loadOverview, loadUsers])

  useEffect(() => {
    const timer = window.setTimeout(() => void refresh(), 0)
    return () => window.clearTimeout(timer)
  }, [refresh])

  async function handleDeactivate() {
    if (!deactivationTarget) return
    setIsDeactivating(true)
    setError(null)
    try {
      await deactivateAdminUser(deactivationTarget.id)
      setDeactivationTarget(null)
      await Promise.all([loadOverview(), loadUsers()])
    } catch (deactivateError) {
      setError(errorMessage(deactivateError, 'The account could not be deactivated.'))
    } finally {
      setIsDeactivating(false)
    }
  }

  function applySearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setOffset(0)
    setSearch(searchDraft.trim())
  }

  return (
    <main className="workspace admin-workspace">
      <header className="workspace-header documents-page-header">
        <div>
          <div className="header-title">Administration</div>
          <div className="header-subtitle">Company accounts, documents, and processing health.</div>
        </div>
        <div className="page-actions">
          <button className="button-secondary" disabled={isLoading} onClick={() => void refresh()} type="button">
            <RefreshCw className={isLoading ? 'spinner' : ''} size={16} /> Refresh
          </button>
          <button className="button-primary" onClick={() => setIsCreateOpen(true)} type="button">
            <Plus size={16} /> Create account
          </button>
        </div>
      </header>

      <section className="admin-content">
        {error && <div className="error-message" role="alert">{error}</div>}
        <div className="admin-metric-grid" aria-label="System overview">
          <article className="admin-metric-card">
            <span><Users size={18} /></span><strong>{overview?.users.total ?? '—'}</strong><p>Total users</p>
            <small>{overview ? `${overview.users.counts.employee ?? 0} employees · ${overview.users.counts.hr ?? 0} HR · ${overview.users.counts.admin ?? 0} admins` : 'Loading role counts'}</small>
          </article>
          <article className="admin-metric-card">
            <span><ShieldCheck size={18} /></span><strong>{overview?.user_status.counts.active ?? '—'}</strong><p>Active accounts</p>
            <small>{overview ? `${overview.user_status.counts.inactive ?? 0} inactive` : 'Loading account status'}</small>
          </article>
          <article className="admin-metric-card">
            <span><FileText size={18} /></span><strong>{overview?.documents.total ?? '—'}</strong><p>Documents</p>
            <small>{overview ? `${overview.documents.counts.COMPANY ?? 0} company · ${overview.documents.counts.HR_ONLY ?? 0} HR · ${overview.documents.counts.PRIVATE ?? 0} private` : 'Loading classifications'}</small>
          </article>
          <article className="admin-metric-card">
            <span><Timer size={18} /></span><strong>{overview?.ingestion_jobs.total ?? '—'}</strong><p>Ingestion jobs</p>
            <small>{overview ? `${overview.ingestion_jobs.counts.running ?? 0} running · ${overview.ingestion_jobs.counts.failed ?? 0} failed` : 'Loading job status'}</small>
          </article>
        </div>

        <div className="admin-shortcuts">
          <Link to="/documents"><FileText size={17} /><span><strong>Document administration</strong><small>Upload, classify, inspect versions, and delete documents.</small></span></Link>
          <Link to="/ingestion-jobs"><Timer size={17} /><span><strong>Ingestion monitoring</strong><small>Review pending, running, completed, and failed jobs.</small></span></Link>
        </div>

        <section className="admin-panel" aria-labelledby="user-management-title">
          <div className="admin-panel-header">
            <div><h1 id="user-management-title">User management</h1><p>{totalUsers} matching accounts</p></div>
          </div>
          <div className="admin-toolbar">
            <form className="admin-search" onSubmit={applySearch}>
              <Search size={15} />
              <input aria-label="Search users" onChange={(event) => setSearchDraft(event.target.value)} placeholder="Search name or email" type="search" value={searchDraft} />
              <button className="button-secondary" type="submit">Search</button>
            </form>
            <select aria-label="Filter users by role" onChange={(event) => { setOffset(0); setRole(event.target.value) }} value={role}>
              <option value="">All roles</option><option value="employee">Employee</option><option value="hr">HR</option><option value="admin">Administrator</option>
            </select>
            <select aria-label="Filter users by account status" onChange={(event) => { setOffset(0); setAccountStatus(event.target.value) }} value={accountStatus}>
              <option value="">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option>
            </select>
          </div>
          <div className="document-table-wrap">
            <table className="document-table admin-user-table">
              <thead><tr><th>User</th><th>Role</th><th>Status</th><th>Password</th><th>Created</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
              <tbody>
                {isLoading ? (
                  <tr><td className="table-state" colSpan={6}><LoaderCircle className="spinner" size={16} /> Loading accounts…</td></tr>
                ) : users.length ? users.map((account) => (
                  <tr key={account.id}>
                    <td><strong>{account.name}</strong><small className="admin-user-email">{account.email}</small></td>
                    <td><span className="role-badge">{account.role.name}</span></td>
                    <td><span className={`account-status account-${account.is_active ? 'active' : 'inactive'}`}>{account.is_active ? 'Active' : 'Inactive'}</span></td>
                    <td>{account.must_change_password ? <span className="password-pending">Change required</span> : <span className="muted-value">{account.password_changed_at ? `Changed ${formatDate(account.password_changed_at)}` : 'Configured'}</span>}</td>
                    <td>{formatDate(account.created_at)}</td>
                    <td>{account.is_active && account.id !== currentUser?.id ? <button className="table-action-danger" onClick={() => setDeactivationTarget(account)} type="button">Deactivate</button> : <span className="muted-value">—</span>}</td>
                  </tr>
                )) : <tr><td className="table-state" colSpan={6}>No users match these filters.</td></tr>}
              </tbody>
            </table>
          </div>
          <nav aria-label="User pages" className="pagination">
            <button className="button-secondary" disabled={offset === 0 || isLoading} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))} type="button">Previous</button>
            <span>Page {Math.floor(offset / PAGE_SIZE) + 1}</span>
            <button className="button-secondary" disabled={isLoading || offset + PAGE_SIZE >= totalUsers} onClick={() => setOffset(offset + PAGE_SIZE)} type="button">Next</button>
          </nav>
        </section>
      </section>

      {isCreateOpen && (
        <CreateAccountDialog
          onClose={() => setIsCreateOpen(false)}
          onCreated={(result) => {
            setCreatedAccount(result)
            setIsCreateOpen(false)
            void Promise.all([loadOverview(), loadUsers()])
          }}
        />
      )}
      {createdAccount && <TemporaryPasswordDialog account={createdAccount} onClose={() => setCreatedAccount(null)} />}
      {deactivationTarget && (
        <div className="dialog-backdrop">
          <section aria-modal="true" className="document-dialog confirm-dialog" role="alertdialog">
            <h2>Deactivate {deactivationTarget.name}?</h2>
            <p>The account will be unable to sign in and existing access tokens will stop working. Historical conversations remain stored.</p>
            <div className="document-dialog-actions">
              <button className="button-secondary" disabled={isDeactivating} onClick={() => setDeactivationTarget(null)} type="button">Cancel</button>
              <button className="button-danger" disabled={isDeactivating} onClick={() => void handleDeactivate()} type="button">{isDeactivating ? 'Deactivating…' : 'Deactivate account'}</button>
            </div>
          </section>
        </div>
      )}
    </main>
  )
}

function CreateAccountDialog({ onClose, onCreated }: { onClose: () => void; onCreated: (result: AdminUserCreateResponse) => void }) {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<'employee' | 'hr'>('employee')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setIsSubmitting(true)
    setError(null)
    try {
      onCreated(await createAdminUser({ name: name.trim(), email: email.trim(), role }))
    } catch (createError) {
      setError(createError instanceof ApiError ? createError.message : 'The account could not be created.')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="dialog-backdrop">
      <section aria-modal="true" className="document-dialog admin-account-dialog" role="dialog">
        <div className="document-dialog-header"><div><p className="eyebrow">ADMIN PROVISIONING</p><h2>Create account</h2></div><button aria-label="Close" onClick={onClose} type="button"><X size={18} /></button></div>
        <form onSubmit={(event) => void submit(event)}>
          <label className="document-form-field"><span>Name</span><input maxLength={255} onChange={(event) => setName(event.target.value)} required value={name} /></label>
          <label className="document-form-field"><span>Email</span><input maxLength={320} onChange={(event) => setEmail(event.target.value)} required type="email" value={email} /></label>
          <label className="document-form-field"><span>Role</span><select onChange={(event) => setRole(event.target.value as 'employee' | 'hr')} value={role}><option value="employee">Employee</option><option value="hr">HR</option></select></label>
          {error && <div className="error-message" role="alert">{error}</div>}
          <div className="document-dialog-actions"><button className="button-secondary" disabled={isSubmitting} onClick={onClose} type="button">Cancel</button><button className="button-primary" disabled={isSubmitting || !name.trim() || !email.trim()} type="submit">{isSubmitting ? 'Creating…' : 'Create account'}</button></div>
        </form>
      </section>
    </div>
  )
}

function TemporaryPasswordDialog({ account, onClose }: { account: AdminUserCreateResponse; onClose: () => void }) {
  const [copied, setCopied] = useState(false)
  async function copyPassword() {
    await navigator.clipboard.writeText(account.temporary_password)
    setCopied(true)
  }
  return (
    <div className="dialog-backdrop">
      <section aria-modal="true" className="document-dialog temporary-password-dialog" role="dialog">
        <span className="temporary-success-icon"><Check size={20} /></span>
        <h2>Account created</h2>
        <p>Share this temporary password securely with {account.user.name}. It will not be shown again, and the user must change it at first sign-in.</p>
        <div className="temporary-password"><code>{account.temporary_password}</code><button aria-label="Copy temporary password" onClick={() => void copyPassword()} type="button">{copied ? <Check size={16} /> : <Clipboard size={16} />}</button></div>
        <div className="document-dialog-actions"><button className="button-primary" onClick={onClose} type="button">Done</button></div>
      </section>
    </div>
  )
}
