export type DocumentVisibility = 'COMPANY' | 'HR_ONLY' | 'PRIVATE'

export type DocumentUploadResponse = {
  document_id: string
  version_id: string
  job_id: string
  status: string
}

export type DocumentListItem = {
  id: string
  title: string
  original_filename: string
  visibility: DocumentVisibility
  active_version_id: string | null
  created_at: string
  updated_at: string
}

export type DocumentVersion = {
  id: string
  version_number: number
  extraction_status: string
  embedding_status: string
  created_at: string
}

export type DocumentDetail = DocumentListItem & {
  versions: DocumentVersion[]
}

export type DocumentDeleteResponse = {
  document_id: string
  status: string
}

export type IngestionJob = {
  id: string
  document_version_id: string
  status: string
  attempt_count: number
  error_code: string | null
  error_message: string | null
  created_at: string
}
