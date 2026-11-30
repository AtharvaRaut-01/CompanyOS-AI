import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, FileText, RefreshCw, Trash2 } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { ApiError, AuthorizationError } from '../api/client'
import { deleteDocument, getDocument, updateDocumentVisibility } from '../api/documents'
import { useAuth } from '../auth/useAuth'
import type { DocumentDetail, DocumentVisibility } from '../types/documents'

function formatTimestamp(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString()
}

function errorText(error: unknown): string {
  if (error instanceof AuthorizationError) return error.message
  if (error instanceof ApiError) return error.message
  if (error instanceof Error) return error.message
  return 'Document details could not be loaded.'
}

export default function DocumentDetailPage() {
  const { documentId = '' } = useParams()
  const { user } = useAuth()
  const isAdmin = user?.role.name.toLowerCase() === 'admin'
  const [document, setDocument] = useState<DocumentDetail | null>(null)
  const [selectedVisibility, setSelectedVisibility] = useState<DocumentVisibility | null>(null)
  const [loadedDocumentId, setLoadedDocumentId] = useState<string | null>(null)
  const [isRefreshing, setIsRefreshing] = useState(false)
  const [isDeleting, setIsDeleting] = useState(false)
  const [isSavingVisibility, setIsSavingVisibility] = useState(false)
  const [isConfirmingDelete, setIsConfirmingDelete] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)
  const [visibilityError, setVisibilityError] = useState<string | null>(null)
  const [deleted, setDeleted] = useState(false)

  const loadDocument = useCallback(async () => {
    setIsRefreshing(true)
    setError(null)
    try {
      const loadedDocument = await getDocument(documentId)
      setDocument(loadedDocument)
      setSelectedVisibility(loadedDocument.visibility)
    } catch (loadError) {
      setDocument(null)
      setError(errorText(loadError))
    } finally {
      setLoadedDocumentId(documentId)
      setIsRefreshing(false)
    }
  }, [documentId])

  const isLoading = isRefreshing || loadedDocumentId !== documentId

  useEffect(() => {
    let active = true
    void getDocument(documentId)
      .then((result) => {
        if (active) {
          setDocument(result)
          setSelectedVisibility(result.visibility)
          setError(null)
          setLoadedDocumentId(documentId)
        }
      })
      .catch((loadError: unknown) => {
        if (active) {
          setDocument(null)
          setError(errorText(loadError))
          setLoadedDocumentId(documentId)
        }
      })
    return () => {
      active = false
    }
  }, [documentId])

  const activeVersion = document?.versions.find(
    (version) => version.id === document.active_version_id,
  )

  async function handleDelete() {
    setIsDeleting(true)
    setDeleteError(null)
    try {
      await deleteDocument(documentId)
      setIsConfirmingDelete(false)
      setDeleted(true)
    } catch (deleteFailure) {
      if (deleteFailure instanceof ApiError && deleteFailure.status === 404) {
        setDeleteError('This document is unavailable or you do not have permission to manage it.')
      } else {
        setDeleteError(errorText(deleteFailure))
      }
    } finally {
      setIsDeleting(false)
    }
  }

  async function handleVisibilitySave() {
    if (!isAdmin || !selectedVisibility) return
    setIsSavingVisibility(true)
    setVisibilityError(null)
    try {
      const updatedDocument = await updateDocumentVisibility(
        documentId,
        selectedVisibility,
      )
      setDocument(updatedDocument)
      setSelectedVisibility(updatedDocument.visibility)
    } catch (saveError) {
      setVisibilityError(errorText(saveError))
    } finally {
      setIsSavingVisibility(false)
    }
  }

  return (
    <main className="workspace documents-workspace">
      <header className="workspace-header documents-page-header">
        <div>
          <div className="header-title">Document details</div>
          <div className="header-subtitle">Document information and ingestion status.</div>
        </div>
        <div className="page-actions">
          <Link className="button-secondary" to="/documents"><ArrowLeft size={16} /> Back to documents</Link>
          <button
            aria-label="Refresh document details"
            className="button-secondary refresh-button"
            disabled={isLoading || deleted}
            onClick={() => void loadDocument()}
            type="button"
          >
            <RefreshCw className={isLoading ? 'spinner' : ''} size={16} />
            <span>Refresh</span>
          </button>
          {isAdmin && document && !deleted && (
            <button className="button-danger" onClick={() => setIsConfirmingDelete(true)} type="button">
              <Trash2 size={16} /> Delete
            </button>
          )}
        </div>
      </header>

      <section className="document-detail-content">
        {isLoading ? (
          <div className="detail-state" role="status"><RefreshCw className="spinner" size={18} /> Loading document details…</div>
        ) : deleted ? (
          <div className="detail-state detail-success" role="status">
            <FileText size={25} />
            <h1>Document deleted</h1>
            <p>The document is no longer available.</p>
            <Link className="button-primary" to="/documents">Back to documents</Link>
          </div>
        ) : error ? (
          <div className="detail-state detail-error" role="alert">
            <FileText size={25} />
            <h1>Document unavailable</h1>
            <p>{error}</p>
            <Link className="button-secondary" to="/documents">Back to documents</Link>
          </div>
        ) : document ? (
          <>
            <div className="document-detail-heading">
              <span className="document-file-icon large"><FileText size={21} /></span>
              <div>
                <h1>{document.title}</h1>
                <p>{document.original_filename}</p>
              </div>
              <span className={`visibility-badge visibility-${document.visibility.toLowerCase()}`}>{document.visibility}</span>
            </div>

            {deleteError && <div className="error-message" role="alert">{deleteError}</div>}

            <section aria-labelledby="document-info-heading" className="detail-card">
              <h2 id="document-info-heading">Document information</h2>
              <dl className="detail-grid">
                <div><dt>Filename</dt><dd>{document.original_filename}</dd></div>
                <div>
                  <dt>Visibility</dt>
                  <dd>
                    {isAdmin ? (
                      <div className="document-form-field">
                        <select
                          aria-label="Document visibility"
                          onChange={(event) => setSelectedVisibility(event.target.value as DocumentVisibility)}
                          value={selectedVisibility ?? document.visibility}
                        >
                          <option value="COMPANY">COMPANY</option>
                          <option value="HR_ONLY">HR_ONLY</option>
                          <option value="PRIVATE">PRIVATE</option>
                        </select>
                        <button
                          className="button-secondary"
                          disabled={isSavingVisibility || selectedVisibility === document.visibility}
                          onClick={() => void handleVisibilitySave()}
                          type="button"
                        >
                          {isSavingVisibility ? 'Saving…' : 'Save classification'}
                        </button>
                      </div>
                    ) : document.visibility}
                  </dd>
                </div>
                <div><dt>Created</dt><dd>{formatTimestamp(document.created_at)}</dd></div>
                <div><dt>Last updated</dt><dd>{formatTimestamp(document.updated_at)}</dd></div>
                <div><dt>Active version ID</dt><dd className="detail-id">{document.active_version_id ?? 'No active version'}</dd></div>
                <div><dt>Active version number</dt><dd>{activeVersion ? `Version ${activeVersion.version_number}` : '—'}</dd></div>
              </dl>
            </section>

            {visibilityError && <div className="error-message" role="alert">{visibilityError}</div>}
            <section aria-labelledby="versions-heading" className="detail-card">
              <h2 id="versions-heading">Versions</h2>
              {document.versions.length ? (
                <div className="version-list">
                  {document.versions.map((version) => (
                    <article className={`version-row${version.id === document.active_version_id ? ' active-version' : ''}`} key={version.id}>
                      <div className="version-main">
                        <strong>Version {version.version_number}</strong>
                        {version.id === document.active_version_id && <span className="active-version-badge">Active</span>}
                        <span className="version-id" title={version.id}>{version.id}</span>
                      </div>
                      <div className="version-statuses">
                        <span><span className="status-label">Extraction</span><span className="status-value">{version.extraction_status}</span></span>
                        <span><span className="status-label">Embedding</span><span className="status-value">{version.embedding_status}</span></span>
                        <time>{formatTimestamp(version.created_at)}</time>
                      </div>
                    </article>
                  ))}
                </div>
              ) : (
                <p className="muted-value">No version information is available.</p>
              )}
            </section>
          </>
        ) : null}
      </section>

      {isAdmin && isConfirmingDelete && (
        <div className="dialog-backdrop">
          <section aria-labelledby="delete-dialog-title" aria-modal="true" className="document-dialog confirm-dialog" role="alertdialog">
            <h2 id="delete-dialog-title">Delete this document?</h2>
            <p>This will remove the document from the library. You may only delete documents you own or are authorized to manage.</p>
            <div className="document-dialog-actions">
              <button className="button-secondary" disabled={isDeleting} onClick={() => setIsConfirmingDelete(false)} type="button">Cancel</button>
              <button className="button-danger" disabled={isDeleting} onClick={() => void handleDelete()} type="button">
                <Trash2 size={16} /> {isDeleting ? 'Deleting…' : 'Delete document'}
              </button>
            </div>
          </section>
        </div>
      )}
    </main>
  )
}
