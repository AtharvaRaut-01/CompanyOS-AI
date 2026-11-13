import { useCallback, useEffect, useState } from 'react'
import { FileText, LoaderCircle, RefreshCw, Timer } from 'lucide-react'
import { Link } from 'react-router-dom'
import { listAdminIngestionJobs } from '../api/admin'
import type { AdminIngestionJob } from '../types/admin'

const PAGE_SIZE = 25

function formatTimestamp(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString()
}

export default function IngestionJobsPage() {
  const [jobs, setJobs] = useState<AdminIngestionJob[]>([])
  const [total, setTotal] = useState(0)
  const [status, setStatus] = useState('')
  const [offset, setOffset] = useState(0)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const loadJobs = useCallback(async () => {
    setIsLoading(true)
    setError(null)
    try {
      const result = await listAdminIngestionJobs({
        status: status || undefined,
        limit: PAGE_SIZE,
        offset,
      })
      setJobs(result.items)
      setTotal(result.total)
    } catch (loadError) {
      setJobs([])
      setError(loadError instanceof Error ? loadError.message : 'Ingestion jobs could not be loaded.')
    } finally {
      setIsLoading(false)
    }
  }, [offset, status])

  useEffect(() => {
    const timer = window.setTimeout(() => void loadJobs(), 0)
    return () => window.clearTimeout(timer)
  }, [loadJobs])

  return (
    <main className="workspace documents-workspace">
      <header className="workspace-header documents-page-header">
        <div><div className="header-title">Ingestion monitoring</div><div className="header-subtitle">Review document processing across the organization.</div></div>
        <div className="page-actions">
          <Link className="button-secondary" to="/documents"><FileText size={16} /> Documents</Link>
          <button className="button-secondary" disabled={isLoading} onClick={() => void loadJobs()} type="button"><RefreshCw className={isLoading ? 'spinner' : ''} size={16} /> Refresh</button>
        </div>
      </header>
      <section className="documents-content">
        <div className="admin-toolbar ingestion-toolbar">
          <div><strong>{total} jobs</strong><span>Read-only monitoring; retry and cancellation are not available.</span></div>
          <select aria-label="Filter ingestion jobs by status" onChange={(event) => { setOffset(0); setStatus(event.target.value) }} value={status}>
            <option value="">All statuses</option><option value="pending">Pending</option><option value="running">Running</option><option value="complete">Complete</option><option value="failed">Failed</option><option value="needs_ocr">Needs OCR</option>
          </select>
        </div>
        {error && <div className="error-message" role="alert">{error}</div>}
        <div className="document-table-wrap">
          <table className="document-table ingestion-table">
            <thead><tr><th>Document</th><th>Status</th><th>Version</th><th>Attempts</th><th>Created</th><th>Error</th><th><span className="visually-hidden">Actions</span></th></tr></thead>
            <tbody>
              {isLoading ? <tr><td className="table-state" colSpan={7}><LoaderCircle className="spinner" size={16} /> Loading ingestion jobs…</td></tr> : jobs.length ? jobs.map((job) => (
                <tr key={job.id}>
                  <td><Link className="document-title-link" to={`/documents/${encodeURIComponent(job.document_id)}`}>{job.document_title}</Link><small className="admin-user-email">{job.id}</small></td>
                  <td><span className={`job-status-pill status-tone-${job.status}`}>{job.status.replace('_', ' ')}</span></td>
                  <td>Version {job.version_number}</td><td>{job.attempt_count}</td><td>{formatTimestamp(job.created_at)}</td>
                  <td>{job.error_message ? <span className="job-error" title={job.error_code ?? undefined}>{job.error_message}</span> : <span className="muted-value">—</span>}</td>
                  <td><Link className="table-action-link" to={`/ingestion-jobs/${encodeURIComponent(job.id)}`}>Details</Link></td>
                </tr>
              )) : <tr><td className="table-state" colSpan={7}><Timer size={22} /> No ingestion jobs match this filter.</td></tr>}
            </tbody>
          </table>
        </div>
        <nav aria-label="Ingestion job pages" className="pagination">
          <button className="button-secondary" disabled={offset === 0 || isLoading} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))} type="button">Previous</button>
          <span>Page {Math.floor(offset / PAGE_SIZE) + 1}</span>
          <button className="button-secondary" disabled={isLoading || offset + PAGE_SIZE >= total} onClick={() => setOffset(offset + PAGE_SIZE)} type="button">Next</button>
        </nav>
      </section>
    </main>
  )
}
