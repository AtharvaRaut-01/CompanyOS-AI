import { apiRequest } from './client'
import type { User } from '../types/auth'
import type {
  AdminIngestionJobList,
  AdminOverview,
  AdminUserCreateResponse,
  AdminUserList,
} from '../types/admin'

export function getAdminOverview(): Promise<AdminOverview> {
  return apiRequest<AdminOverview>('/api/admin/overview')
}

export function listAdminUsers(options: {
  search?: string
  role?: string
  accountStatus?: string
  limit?: number
  offset?: number
} = {}): Promise<AdminUserList> {
  const query = new URLSearchParams()
  if (options.search) query.set('search', options.search)
  if (options.role) query.set('role', options.role)
  if (options.accountStatus) query.set('account_status', options.accountStatus)
  query.set('limit', String(options.limit ?? 25))
  query.set('offset', String(options.offset ?? 0))
  return apiRequest<AdminUserList>(`/api/admin/users?${query}`)
}

export function createAdminUser(payload: {
  name: string
  email: string
  role: 'employee' | 'hr'
}): Promise<AdminUserCreateResponse> {
  return apiRequest<AdminUserCreateResponse>('/api/admin/users', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function deactivateAdminUser(userId: string): Promise<User> {
  return apiRequest<User>(
    `/api/admin/users/${encodeURIComponent(userId)}/deactivate`,
    { method: 'POST' },
  )
}

export function listAdminIngestionJobs(options: {
  status?: string
  limit?: number
  offset?: number
} = {}): Promise<AdminIngestionJobList> {
  const query = new URLSearchParams()
  if (options.status) query.set('status', options.status)
  query.set('limit', String(options.limit ?? 25))
  query.set('offset', String(options.offset ?? 0))
  return apiRequest<AdminIngestionJobList>(`/api/admin/ingestion-jobs?${query}`)
}
