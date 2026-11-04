import { useEffect, useRef, useState, type DragEvent, type FormEvent } from 'react'
import { FileUp, X } from 'lucide-react'
import { ApiError, AuthorizationError } from '../api/client'
import { uploadDocument } from '../api/documents'
import type { DocumentUploadResponse, DocumentVisibility } from '../types/documents'
import type { User } from '../types/auth'

const supportedExtensions = ['.pdf', '.docx', '.txt']

type Props = {
  user: User
  onClose: () => void
  onUploaded: (result: DocumentUploadResponse) => void
}

export default function DocumentUploadDialog({ user, onClose, onUploaded }: Props) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [visibility, setVisibility] = useState<DocumentVisibility>('COMPANY')
  const [isDragging, setIsDragging] = useState(false)
  const [isUploading, setIsUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    fileInputRef.current?.focus()
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape' && !isUploading) onClose()
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [isUploading, onClose])

  function chooseFile(candidate: File | undefined) {
    setError(null)
    if (!candidate) return
    const extension = candidate.name.slice(candidate.name.lastIndexOf('.')).toLowerCase()
    if (!supportedExtensions.includes(extension)) {
      setFile(null)
      setError('Choose a PDF, DOCX, or TXT file.')
      return
    }
    if (candidate.size === 0) {
      setFile(null)
      setError('The selected file is empty.')
      return
    }
    setFile(candidate)
  }

  function handleDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault()
    setIsDragging(false)
    chooseFile(event.dataTransfer.files[0])
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file) {
      setError('Select a file to upload.')
      return
    }
    if (title.trim().length > 255) {
      setError('The title cannot exceed 255 characters.')
      return
    }

    const formData = new FormData()
    formData.append('file', file)
    if (title.trim()) formData.append('title', title.trim())
    formData.append('visibility', visibility)
    setError(null)
    setIsUploading(true)
    try {
      const result = await uploadDocument(formData)
      onUploaded(result)
    } catch (uploadError) {
      setError(
        uploadError instanceof AuthorizationError
          ? uploadError.message
          : uploadError instanceof ApiError
            ? uploadError.message
            : uploadError instanceof Error
              ? uploadError.message
              : 'The document could not be uploaded.',
      )
    } finally {
      setIsUploading(false)
    }
  }

  return (
    <div
      className="dialog-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !isUploading) onClose()
      }}
    >
      <section
        aria-labelledby="upload-dialog-title"
        aria-modal="true"
        className="document-dialog"
        role="dialog"
      >
        <header className="document-dialog-header">
          <div>
            <p className="eyebrow">DOCUMENT LIBRARY</p>
            <h2 id="upload-dialog-title">Upload a document</h2>
          </div>
          <button
            aria-label="Close upload dialog"
            className="icon-button"
            disabled={isUploading}
            onClick={onClose}
            type="button"
          >
            <X size={18} />
          </button>
        </header>
        <form className="document-form" onSubmit={(event) => void handleSubmit(event)}>
          <label className={`file-dropzone${isDragging ? ' is-dragging' : ''}`}
            onDragEnter={(event) => {
              event.preventDefault()
              setIsDragging(true)
            }}
            onDragOver={(event) => event.preventDefault()}
            onDragLeave={(event) => {
              if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
                setIsDragging(false)
              }
            }}
            onDrop={handleDrop}
          >
            <input
              accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
              className="visually-hidden"
              onChange={(event) => chooseFile(event.currentTarget.files?.[0])}
              ref={fileInputRef}
              type="file"
            />
            <span className="file-drop-icon"><FileUp size={21} /></span>
            <strong>{file ? file.name : 'Drop a file here, or browse'}</strong>
            <span>{file ? `${(file.size / 1024).toFixed(1)} KB` : 'PDF, DOCX, or TXT'}</span>
          </label>

          <div className="document-form-field">
            <label htmlFor="document-title">Document title <span>(optional)</span></label>
            <input
              id="document-title"
              maxLength={255}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="Defaults to the file name"
              value={title}
            />
          </div>
          <div className="document-form-field">
            <label htmlFor="document-visibility">Visibility</label>
            <select
              id="document-visibility"
              onChange={(event) => setVisibility(event.target.value as DocumentVisibility)}
              value={visibility}
            >
              <option value="COMPANY">COMPANY — available to the company</option>
              <option value="PRIVATE">PRIVATE — available to you and authorized readers</option>
              {user.role.name === 'hr' && (
                <option value="HR_ONLY">HR_ONLY — restricted to HR</option>
              )}
            </select>
            {user.role.name !== 'hr' && (
              <span className="field-hint">HR_ONLY uploads are available to HR users only.</span>
            )}
          </div>
          {error && <div className="error-message" role="alert">{error}</div>}
          <footer className="document-dialog-actions">
            <button className="button-secondary" disabled={isUploading} onClick={onClose} type="button">
              Cancel
            </button>
            <button className="button-primary" disabled={isUploading || !file} type="submit">
              {isUploading ? 'Uploading…' : 'Upload document'}
            </button>
          </footer>
        </form>
      </section>
    </div>
  )
}
