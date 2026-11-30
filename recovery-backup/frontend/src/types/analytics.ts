export interface Stats { observed: number; total: number | null; average: number | null; p50: number | null; p95: number | null }
export interface Envelope { availability: 'available' | 'disabled' | 'unavailable'; start: string; end: string; mode: 'general' | 'grounded' | null; requests: number }
export interface Overview extends Envelope { successes: number; failures: number; client_errors: number; server_errors: number; success_rate: number | null; latency_ms: Stats }
export interface Latency extends Envelope { daily: { date: string; latency_ms: Stats }[]; stages: { stage: string; requests: number; latency_ms: Stats }[] }
export interface Tokens extends Envelope { generation_invocations: number; input_tokens: Stats; output_tokens: Stats; total_tokens: Stats; cached_tokens: Stats; reasoning_tokens: Stats }
export interface Retrieval extends Envelope { not_attempted_requests: number; groups: { configuration: { strategy: string | null; top_k: number | null; embedding_model: string | null; dimensions: number | null; distance_cutoff: number | null }; requests: number; retrieved_chunks: Stats; supplied_chunks: Stats }[] }
export interface Analytics { overview: Overview; latency: Latency; tokens: Tokens; retrieval: Retrieval }
