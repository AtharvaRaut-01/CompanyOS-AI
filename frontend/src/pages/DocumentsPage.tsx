import { useCallback, useEffect, useMemo, useState } from 'react'
import { FileText, Plus, RefreshCw, Search } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { ApiError, AuthorizationError } from '../api/client'
import { listDocuments } from '../api/documents'
import { useAuth } from '../auth/useAuth'
import DocumentUploadDialog from '../components/DocumentUploadDialog'
import type { DocumentListItem, DocumentUploadResponse } from '../types/documents'

const PAGE_SIZE = 20

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? '—'
    : date.toLocaleString(undefined, {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
      })
}

function getErrorMessage(error: unknown): string {
  if (error instanceof AuthorizationError) return error.message
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return 'Documents could not be loaded.'
}

export default function DocumentsPage() {
  const { user } = useAuth()
  const isAdmin = user?.role.name.toLowerCase() === 'admin'
  const location = useLocation()
  const [documents, setDocuments] = useState<DocumentListItem[]>([])
  const [offset, setOffset] = useState(0)
  const [search, setSearch] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [isUploadOpen, setIsUploadOpen] = useState(false)
  const [uploadResult, setUploadResult] = useState<DocumentUploadResponse | null>(null)
  const [notice, setNotice] = useState(
    typeof location.state?.notice === 'string' ? location.state.notice : null,
  )

  const loadDocuments = useCallback(async (pageOffset: number, showLoader: boolean) => {
    if (showLoader) setIsLoading(true)
    setError(null)
    try {
      setDocuments(await listDocuments(PAGE_SIZE, pageOffset))
    } catch (loadError) {
      setError(getErrorMessage(loadError))
      setDocuments([])
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    void listDocuments(PAGE_SIZE, offset)
      .then((result) => {
        if (active) {
          setDocuments(result)
          setError(null)
        }
      })
      .catch((loadError: unknown) => {
        if (active) {
          setError(getErrorMessage(loadError))
          setDocuments([])
        }
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })
    return () => {
      active = false
    }
  }, [offset])

  const visibleDocuments = useMemo(() => {
    const query = search.trim().toLocaleLowerCase()
    if (!query) return documents
    return documents.filter((document) =>
      `${document.title} ${document.original_filename}`.toLocaleLowerCase().includes(query),
    )
  }, [documents, search])

  async function handleUploadComplete(result: DocumentUploadResponse) {
    setUploadResult(result)
    setNotice(null)
    setIsUploadOpen(false)
    if (offset === 0) await loadDocuments(0, false)
  }

  return (
    <main className="workspace documents-workspace">
      <header className="workspace-header documents-page-header">
        <div>
          <div className="header-title">Documents</div>
          <div className="header-subtitle">Browse and manage the documents available to you.</div>
        </div>
        <div className="page-actions">
          <button
            aria-label="Refresh documents"
            className="button-secondary refresh-button"
            disabled={isLoading}
            onClick={() => void loadDocuments(offset, true)}
            type="button"
          >
            <RefreshCw size={16} className={isLoading ? 'spinner' : ''} />
            <span>Refresh</span>
          </button>
          {isAdmin && (
            <button className="button-primary" onClick={() => setIsUploadOpen(true)} type="button">
              <Plus size={17} />
              Upload document
            </button>
          )}
        </div>
      </header>

      <section className="documents-content">
        {notice && (
          <div className="success-message" role="status">
            <span>{notice}</span>
            <button aria-label="Dismiss notification" onClick={() => setNotice(null)} type="button">×</button>
          </div>
        )}
        {uploadResult && (
          <div className="upload-success" role="status">
            <div className="upload-success-copy">
              <strong>Document uploaded successfully</strong>
              <span>Ingestion status: {uploadResult.status}</span>
              <span className="upload-ids">Document ID: {uploadResult.document_id} · Job ID: {uploadResult.job_id}</span>
            </div>
            <div className="upload-success-actions">
              <Link className="button-secondary" to={`/documents/${encodeURIComponent(uploadResult.document_id)}`}>
                View document
              </Link>
              <Link className="button-secondary" to={`/ingestion-jobs/${encodeURIComponent(uploadResult.job_id)}`}>
                View ingestion job
              </Link>
              <button aria-label="Dismiss notification" onClick={() => setUploadResult(null)} type="button">×</button>
            </div>
          </div>
        )}

        <div className="documents-toolbar">
          <label className="document-search">
            <Search size={16} aria-hidden="true" />
            <input
              aria-label="Search current page by title or filename"
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search title or filename on this page"
              type="search"
              value={search}
            />
          </label>
          <span className="page-count">
            {isLoading ? 'Loading documents…' : `${visibleDocuments.length} shown on this page`}
          </span>
        </div>

        {error && (
          <div className="error-message documents-error" role="alert">
            <span>{error}</span>
            <button className="button-secondary" onClick={() => void loadDocuments(offset, true)} type="button">
              Try again
            </button>
          </div>
        )}

        <div className="document-table-wrap">
          <table className="document-table">
            <thead>
              <tr>
                <th scope="col">Document</th>
                <th scope="col">Visibility</th>
                <th scope="col">Active version</th>
                <th scope="col">Created</th>
                <th scope="col">Updated</th>
                <th scope="col"><span className="visually-hidden">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {isLoading ? (
                <tr><td className="table-state" colSpan={6}><RefreshCw size={17} className="spinner" /> Loading documents…</td></tr>
              ) : error ? (
                <tr><td className="table-state" colSpan={6}>Documents could not be loaded. Use Refresh to try again.</td></tr>
              ) : visibleDocuments.length ? (
                visibleDocuments.map((document) => (
                  <tr key={document.id}>
                    <td>
                      <div className="document-name-cell">
                        <span className="document-file-icon"><FileText size={17} /></span>
                        <span className="document-name-details">
                          <Link className="document-title-link" to={`/documents/${encodeURIComponent(document.id)}`}>
                            {document.title}
                          </Link>
                          <span title={document.original_filename}>{document.original_filename}</span>
                        </span>
                      </div>
                    </td>
                    <td><span className={`visibility-badge visibility-${document.visibility.toLowerCase()}`}>{document.visibility}</span></td>
                    <td>{document.active_version_id ? <span className="version-id" title={document.active_version_id}>{document.active_version_id.slice(0, 8)}</span> : <span className="muted-value">Not active</span>}</td>
                    <td>{formatDate(document.created_at)}</td>
                    <td>{formatDate(document.updated_at)}</td>
                    <td><Link className="table-action-link" to={`/documents/${encodeURIComponent(document.id)}`}>Details</Link></td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td className="table-state empty-documents" colSpan={6}>
                    <FileText size={24} />
                    <strong>{search.trim() ? 'No matches on this page' : 'No documents found'}</strong>
                    <span>{search.trim() ? 'Try another title or filename. Search covers only the currently loaded page.' : isAdmin ? 'Upload a document to get started.' : 'No documents are available to you yet.'}</span>
                    {!search.trim() && isAdmin && <button className="button-primary" onClick={() => setIsUploadOpen(true)} type="button"><Plus size={16} /> Upload document</button>}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <nav aria-label="Document pages" className="pagination">
          <button
            className="button-secondary"
            disabled={offset === 0 || isLoading}
            onClick={() => {
              setIsLoading(true)
              setOffset(Math.max(0, offset - PAGE_SIZE))
            }}
            type="button"
          >
            Previous
          </button>
          <span>Page {Math.floor(offset / PAGE_SIZE) + 1}</span>
          <button
            className="button-secondary"
            disabled={isLoading || documents.length < PAGE_SIZE}
            onClick={() => {
              setIsLoading(true)
              setOffset(offset + PAGE_SIZE)
            }}
            type="button"
          >
            Next
          </button>
        </nav>
      </section>

      {isUploadOpen && isAdmin && user && (
        <DocumentUploadDialog
          onClose={() => setIsUploadOpen(false)}
          onUploaded={(result) => void handleUploadComplete(result)}
          user={user}
        />
      )}
    </main>
  )
}
