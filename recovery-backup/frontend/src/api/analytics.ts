import { apiRequest } from './client'
import type { Analytics, Overview, Latency, Tokens, Retrieval } from '../types/analytics'

export async function getAnalytics(start: string, end: string, mode: string, signal: AbortSignal): Promise<Analytics> {
  const query = new URLSearchParams({ start: new Date(start + 'T00:00:00Z').toISOString(), end: new Date(end + 'T00:00:00Z').toISOString() })
  if (mode) query.set('mode', mode)
  const path = (name: string) => `/api/admin/analytics/${name}?${query}`
  const [overview, latency, tokens, retrieval] = await Promise.all([
    apiRequest<Overview>(path('overview'), { signal }), apiRequest<Latency>(path('latency'), { signal }),
    apiRequest<Tokens>(path('tokens'), { signal }), apiRequest<Retrieval>(path('retrieval'), { signal }),
  ])
  return { overview, latency, tokens, retrieval }
}
