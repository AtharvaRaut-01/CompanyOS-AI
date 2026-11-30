import { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  Check,
  Clipboard,
  Clock3,
  FileText,
  RefreshCw,
  Timer,
  X,
} from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { ApiError, AuthorizationError } from '../api/client'
import { getIngestionJob } from '../api/documents'
import type { IngestionJob } from '../types/documents'

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const POLL_INTERVAL_MS = 5000

const pipelineReference = [
  'Upload received',
  'Extraction',
  'Chunk generation',
  'Embedding generation',
  'Persistence and activation',
  'Completion',
]

type StatusPresentation = {
  label: string
  description: string
  tone: 'pending' | 'running' | 'complete' | 'failed' | 'needs-ocr' | 'unknown'
}

function getStatusPresentation(status: string): StatusPresentation {
  switch (status) {
    case 'pending':
      return { label: 'Pending', description: 'Waiting for the ingestion worker.', tone: 'pending' }
    case 'running':
      return { label: 'Running', description: 'The ingestion worker is processing this job.', tone: 'running' }
    case 'complete':
      return { label: 'Completed', description: 'The ingestion worker marked this job complete.', tone: 'complete' }
    case 'failed':
      return { label: 'Failed', description: 'Processing stopped with an error.', tone: 'failed' }
    case 'needs_ocr':
      return { label: 'Needs OCR', description: 'The document requires OCR; this pipeline does not currently complete OCR processing.', tone: 'needs-ocr' }
    default:
      return { label: status, description: 'The backend returned an unrecognized job status.', tone: 'unknown' }
  }
}

function formatTimestamp(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString()
}

function isActive(status: string | null): boolean {
  return status === 'pending' || status === 'running'
}

function errorText(error: unknown): string {
  if (error instanceof AuthorizationError) return error.message
  if (error instanceof ApiError) {
    if (error.status === 404) {
      return 'This job was not found or is not available to your account.'
    }
    return error.message
  }
  if (error instanceof Error) return error.message
  return 'The job status could not be refreshed.'
}

function safeBackendErrorMessage(message: string): string {
  if (/traceback \(most recent call last\)|\bat\s+[\w.-]+ \(/i.test(message)) {
    return 'The backend reported an error. Detailed diagnostic output is not available here.'
  }
  return message
}

export default function IngestionJobPage() {
  const { jobId = '' } = useParams()
  const validJobId = UUID_PATTERN.test(jobId)
  const [job, setJob] = useState<IngestionJob | null>(null)
  const [loadedJobId, setLoadedJobId] = useState<string | null>(null)
  const [lastUpdated, setLastUpdated] = useState<string | null>(null)
  const [refreshError, setRefreshError] = useState<string | null>(null)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [isRequesting, setIsRequesting] = useState(false)
  const [refreshCounter, setRefreshCounter] = useState(0)
  const [copiedField, setCopiedField] = useState<string | null>(null)
  const [copyError, setCopyError] = useState<string | null>(null)
  const jobRef = useRef<IngestionJob | null>(job)
  const loadedJobIdRef = useRef<string | null>(loadedJobId)
  const loading = validJobId && (!job || loadedJobId !== jobId)

  useEffect(() => {
    jobRef.current = job
    loadedJobIdRef.current = loadedJobId
  }, [job, loadedJobId])

  useEffect(() => {
    if (!validJobId) return

    let active = true
    let inFlight = false
    let timeout: number | undefined
    const controller = new AbortController()
    let latestStatus =
      loadedJobIdRef.current === jobId && jobRef.current ? jobRef.current.status : null

    async function retrieveJob(manual: boolean) {
      if (inFlight) return
      inFlight = true
      if (active) setIsRequesting(true)
      if (manual) setIsRefreshing(true)
      try {
        const result = await getIngestionJob(jobId, controller.signal)
        if (!active) return
        latestStatus = result.status
        setJob(result)
        setLoadedJobId(jobId)
        setLastUpdated(new Date().toISOString())
        setRefreshError(null)
      } catch (requestError) {
        if (active && !(requestError instanceof DOMException && requestError.name === 'AbortError')) {
          setRefreshError(errorText(requestError))
        }
      } finally {
        inFlight = false
        if (active) {
          setIsRequesting(false)
          setIsRefreshing(false)
          if (isActive(latestStatus)) {
            timeout = window.setTimeout(() => {
              void retrieveJob(false)
            }, POLL_INTERVAL_MS)
          }
        }
      }
    }

    void retrieveJob(refreshCounter > 0)
    return () => {
      active = false
      controller.abort()
      if (timeout !== undefined) window.clearTimeout(timeout)
    }
  }, [jobId, validJobId, refreshCounter])

  async function copyValue(field: string, value: string) {
    setCopyError(null)
    try {
      await navigator.clipboard.writeText(value)
      setCopiedField(field)
      window.setTimeout(() => {
        setCopiedField((current) => current === field ? null : current)
      }, 1500)
    } catch {
      setCopyError('Could not copy to clipboard. Select and copy the ID manually.')
    }
  }

  const status = job && loadedJobId === jobId
    ? getStatusPresentation(job.status)
    : null
  const currentJob = loadedJobId === jobId ? job : null
  const errorDetailsAvailable = currentJob?.status === 'failed' || currentJob?.status === 'needs_ocr'

  return (
    <main className="workspace documents-workspace">
      <header className="workspace-header documents-page-header">
        <div>
          <div className="header-title">Ingestion job</div>
          <div className="header-subtitle">Job state and backend-reported error details.</div>
        </div>
        <div className="page-actions">
          <Link className="button-secondary" to="/ingestion-jobs"><ArrowLeft size={16} /> Job lookup</Link>
          <Link className="button-secondary" to="/documents"><FileText size={16} /> Documents</Link>
          <button
            aria-label="Refresh job status"
            className="button-secondary refresh-button"
            disabled={!validJobId || isRequesting}
            onClick={() => {
              setIsRefreshing(true)
              setRefreshCounter((count) => count + 1)
            }}
            type="button"
          >
            <RefreshCw className={isRefreshing ? 'spinner' : ''} size={16} />
            <span>Refresh</span>
          </button>
        </div>
      </header>

      <section className="job-detail-content">
        {!validJobId ? (
          <div className="detail-state detail-error" role="alert">
            <X size={25} />
            <h1>Invalid job UUID</h1>
            <p>The job ID in this URL is not a valid UUID.</p>
            <Link className="button-primary" to="/ingestion-jobs">Enter a job ID</Link>
          </div>
        ) : loading ? (
          <div className="detail-state" role="status"><RefreshCw className="spinner" size={18} /> Loading ingestion job…</div>
        ) : refreshError && !currentJob ? (
          <div className="detail-state detail-error" role="alert">
            <X size={25} />
            <h1>Job unavailable</h1>
            <p>{refreshError}</p>
            <button
              className="button-secondary"
              onClick={() => {
                setIsRefreshing(true)
                setRefreshCounter((count) => count + 1)
              }}
              type="button"
            >
              Try again
            </button>
          </div>
        ) : currentJob && status ? (
          <>
            <section className={`job-status-banner status-tone-${status.tone}`} aria-live="polite">
              <span className="job-status-icon">
                {status.tone === 'complete' ? <Check size={19} /> :
                  status.tone === 'failed' || status.tone === 'needs-ocr' ? <X size={19} /> :
                    status.tone === 'running' ? <RefreshCw className="spinner" size={19} /> :
                      <Clock3 size={19} />}
              </span>
              <div className="job-status-copy">
                <span className="eyebrow">CURRENT JOB STATUS</span>
                <strong>{status.label}</strong>
                <span>{status.description}</span>
              </div>
              {isActive(currentJob.status) && (
                <span className="polling-indicator"><span className="polling-dot" /> Auto-refreshing every 5 seconds</span>
              )}
            </section>

            {refreshError && (
              <div className="error-message job-refresh-error" role="status">
                Could not refresh; showing the last retrieved status. {refreshError}
              </div>
            )}

            <section aria-labelledby="job-information-heading" className="detail-card">
              <div className="detail-card-title-row">
                <h2 id="job-information-heading">Job information</h2>
                {lastUpdated && <span className="last-updated">Last checked {formatTimestamp(lastUpdated)}</span>}
              </div>
              <dl className="detail-grid job-information-grid">
                <div>
                  <dt>Job ID</dt>
                  <dd className="copyable-id"><code>{currentJob.id}</code><button aria-label="Copy job ID" onClick={() => void copyValue('job', currentJob.id)} type="button">{copiedField === 'job' ? <Check size={14} /> : <Clipboard size={14} />}</button></dd>
                </div>
                <div><dt>Status</dt><dd><span className={`job-status-pill status-tone-${status.tone}`}>{status.label}</span></dd></div>
                <div><dt>Attempt count</dt><dd>{currentJob.attempt_count}</dd></div>
                <div><dt>Created</dt><dd>{formatTimestamp(currentJob.created_at)}</dd></div>
                <div>
                  <dt>Document version ID</dt>
                  <dd className="copyable-id"><code>{currentJob.document_version_id}</code><button aria-label="Copy document version ID" onClick={() => void copyValue('version', currentJob.document_version_id)} type="button">{copiedField === 'version' ? <Check size={14} /> : <Clipboard size={14} />}</button></dd>
                </div>
              </dl>
              {copyError && <p className="field-error" role="alert">{copyError}</p>}
              <p className="job-document-note">
                The job response exposes a document version ID, not a document ID. A document link cannot be derived safely.
                Use <Link to="/documents">Documents</Link> to find documents you can access.
              </p>
            </section>

            {errorDetailsAvailable && (currentJob.error_code || currentJob.error_message) && (
              <section aria-labelledby="job-error-heading" className="detail-card job-error-card">
                <h2 id="job-error-heading">{currentJob.status === 'needs_ocr' ? 'Processing requirement' : 'Processing error'}</h2>
                {currentJob.error_code && <div className="job-error-field"><span>Error code</span><code>{currentJob.error_code}</code></div>}
                {currentJob.error_message && <p>{safeBackendErrorMessage(currentJob.error_message)}</p>}
              </section>
            )}

            <section aria-labelledby="pipeline-heading" className="detail-card pipeline-reference-card">
              <div className="detail-card-title-row">
                <div>
                  <h2 id="pipeline-heading">Ingestion lifecycle reference</h2>
                  <span className="pipeline-reference-note">Explanatory pipeline — not live stage data</span>
                </div>
                <Timer size={18} aria-hidden="true" />
              </div>
              <ol className="pipeline-reference">
                {pipelineReference.map((stage, index) => (
                  <li key={stage}>
                    <span className="pipeline-step-number">{index + 1}</span>
                    <span>{stage}</span>
                  </li>
                ))}
              </ol>
              <p className="pipeline-disclaimer">The job endpoint reports overall job status only. It does not expose progress for individual stages.</p>
            </section>
          </>
        ) : null}
      </section>
    </main>
  )
}
