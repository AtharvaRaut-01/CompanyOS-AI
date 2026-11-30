import { apiRequest } from './client'
export type Role = 'employee' | 'hr' | 'admin'
export interface RunSummary { id: string; strategy: string; timestamp: string; corpus_sizes: number[]; artifact_version: number; fingerprint: string }
export interface MetricComparison { baseline: number; comparison: number; improvement_percent: number | null }
export interface Comparison { status: 'compatible' | 'unverified' | 'incompatible'; missing_metadata: string[]; mismatched_metadata: string[]; observations: { corpus_size: number; role: Role; metrics: Record<'mean_ms' | 'p50_ms' | 'p95_ms', MetricComparison> }[] }
export const listRuns = (signal: AbortSignal) => apiRequest<{ items: RunSummary[]; total: number }>('/api/admin/analytics/benchmarks?limit=100', { signal })
export const compareRuns = (baseline: string, candidate: string, size: number, role: Role, signal: AbortSignal) => apiRequest<Comparison>(`/api/admin/analytics/benchmarks/compare?${new URLSearchParams({ baseline_id: baseline, comparison_id: candidate, corpus_size: String(size), role })}`, { signal })
