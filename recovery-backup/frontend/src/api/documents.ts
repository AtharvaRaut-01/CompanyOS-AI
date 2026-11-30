import { apiRequest } from './client'
import type {
  DocumentDetail,
  DocumentChunkInspection,
  DocumentDeleteResponse,
  IngestionJob,
  DocumentListItem,
  DocumentUploadResponse,
} from '../types/documents'

export type {
  DocumentDetail,
  DocumentChunkInspection,
  DocumentDeleteResponse,
  IngestionJob,
  DocumentListItem,
  DocumentUploadResponse,
  DocumentVersion,
  DocumentVisibility,
} from '../types/documents'

export async function listDocuments(
  limit = 20,
  offset = 0,
): Promise<DocumentListItem[]> {
  const query = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  })
  return apiRequest<DocumentListItem[]>(`/api/documents?${query}`)
}

export function getDocument(documentId: string): Promise<DocumentDetail> {
  return apiRequest<DocumentDetail>(
    `/api/documents/${encodeURIComponent(documentId)}`,
  )
}

export function getDocumentChunk(
  documentId: string,
  versionId: string,
  chunkId: string,
): Promise<DocumentChunkInspection> {
  return apiRequest<DocumentChunkInspection>(
    `/api/documents/${encodeURIComponent(documentId)}/versions/${encodeURIComponent(versionId)}/chunks/${encodeURIComponent(chunkId)}`,
  )
}

export function uploadDocument(
  formData: FormData,
): Promise<DocumentUploadResponse> {
  return apiRequest<DocumentUploadResponse>('/api/documents', {
    method: 'POST',
    body: formData,
  })
}

export function updateDocumentVisibility(
  documentId: string,
  visibility: DocumentDetail['visibility'],
): Promise<DocumentDetail> {
  return apiRequest<DocumentDetail>(
    `/api/documents/${encodeURIComponent(documentId)}/visibility`,
    {
      method: 'PATCH',
      body: JSON.stringify({ visibility }),
    },
  )
}

export function deleteDocument(
  documentId: string,
): Promise<DocumentDeleteResponse> {
  return apiRequest<DocumentDeleteResponse>(
    `/api/documents/${encodeURIComponent(documentId)}`,
    { method: 'DELETE' },
  )
}

export function getIngestionJob(
  jobId: string,
  signal?: AbortSignal,
): Promise<IngestionJob> {
  return apiRequest<IngestionJob>(
    `/api/ingestion-jobs/${encodeURIComponent(jobId)}`,
    { signal },
  )
}
