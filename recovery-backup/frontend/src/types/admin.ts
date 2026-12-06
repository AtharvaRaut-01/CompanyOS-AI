import type { User } from './auth'

export type AdminCountBreakdown = {
  total: number
  counts: Record<string, number>
}

export type AdminOverview = {
  users: AdminCountBreakdown
  user_status: AdminCountBreakdown
  documents: AdminCountBreakdown
  ingestion_jobs: AdminCountBreakdown
}

export type AdminUserList = {
  items: User[]
  total: number
  limit: number
  offset: number
}

export type AdminUserCreateResponse = {
  user: User
  temporary_password: string
}

export type AdminIngestionJob = {
  id: string
  document_id: string
  document_title: string
  document_version_id: string
  version_number: number
  status: 'pending' | 'running' | 'complete' | 'failed' | 'needs_ocr'
  attempt_count: number
  error_code: string | null
  error_message: string | null
  created_at: string
}

export type AdminIngestionJobList = {
  items: AdminIngestionJob[]
  total: number
  limit: number
  offset: number
}
