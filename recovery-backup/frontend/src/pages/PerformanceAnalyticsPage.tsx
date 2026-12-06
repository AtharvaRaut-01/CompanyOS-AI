import { useEffect, useState, type FormEvent } from 'react'
import { getAnalytics } from '../api/analytics'
import { ApiError } from '../api/client'
import type { Analytics } from '../types/analytics'
import './PerformanceAnalyticsPage.css'
import BenchmarkComparison from './BenchmarkComparison'

const format = (value: number | null, unit = '') => value === null ? 'Unknown' : `${value.toLocaleString(undefined, { maximumFractionDigits: 1 })}${unit}`
const day = (date: Date) => date.toISOString().slice(0, 10)

export default function PerformanceAnalyticsPage() {
  const [end, setEnd] = useState(() => day(new Date(Date.now() + 86400000)))
  const [start, setStart] = useState(() => day(new Date(Date.now() - 6 * 86400000)))
  const [mode, setMode] = useState('')
  const [filter, setFilter] = useState({ start, end, mode, refresh: 0 })
  const [data, setData] = useState<Analytics | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [validation, setValidation] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    void getAnalytics(filter.start, filter.end, filter.mode, controller.signal).then(result => {
      if (!controller.signal.aborted) { setData(result); setLoading(false) }
    }).catch((failure: unknown) => {
      if (controller.signal.aborted) return
      setError(failure instanceof ApiError && failure.status === 422 ? 'This range cannot be loaded. Choose a narrower date range.' : failure instanceof ApiError && failure.status === 403 ? 'Admin access is required to view analytics.' : 'Analytics could not be loaded. Please retry.')
      setLoading(false)
    })
    return () => controller.abort()
  }, [filter])
  function apply(event: FormEvent) {
    event.preventDefault()
    const days = (Date.parse(end) - Date.parse(start)) / 86400000
    if (!Number.isFinite(days) || days <= 0 || days > 31) { setValidation('Choose a range of 1–31 days.'); return }
    setValidation(''); setError(''); setData(null); setLoading(true)
    setFilter({ start, end, mode, refresh: filter.refresh + 1 })
  }
  const unavailable = data && Object.values(data).find(section => section.availability !== 'available')
  const maxLatency = Math.max(1, ...(data?.latency.daily.map(point => point.latency_ms.p95 ?? point.latency_ms.average ?? 0) ?? []))
  return <main className="performance-page">
    <header><p className="performance-eyebrow">ADMINISTRATION / OPERATIONS</p><h1>Performance Analytics</h1><p>AI chat HTTP attempts, response latency and provider usage. Other API traffic is not collected here.</p></header>
    <form className="performance-filters" onSubmit={apply}>
      <label>Start date (UTC)<input type="date" value={start} required onChange={e => setStart(e.target.value)} /></label>
      <label>End date (UTC, exclusive)<input type="date" value={end} required onChange={e => setEnd(e.target.value)} /></label>
      <label>Chat mode<select value={mode} onChange={e => setMode(e.target.value)}><option value="">All chat attempts</option><option value="general">General</option><option value="grounded">Company Documents</option></select></label>
      <button type="submit">Apply / refresh</button>
    </form>
    {validation && <p role="alert">{validation}</p>}
    {loading && <p role="status">Loading performance metrics…</p>}
    {error && <p role="alert">{error}</p>}
    {!loading && !error && unavailable && <section className="performance-panel" role="status"><h2>{unavailable.availability === 'disabled' ? 'Metrics collection is disabled' : 'Metrics are unavailable'}</h2><p>{unavailable.availability === 'disabled' ? 'Enable metrics persistence on the server to collect operational trends.' : 'The metrics store could not be read. Retry later.'}</p></section>}
    <BenchmarkComparison />
    {!loading && !error && data && !unavailable && <>
      <p className="performance-caption">{filter.start} to {filter.end} (exclusive), UTC · {filter.mode === 'grounded' ? 'Company Documents' : filter.mode === 'general' ? 'General' : 'All modes'}</p>
      {data.overview.requests === 0 && <p role="status">No metrics recorded for this period. Try a different range.</p>}
      <div className="performance-kpis">{[
        ['AI chat attempts', format(data.overview.requests)], ['HTTP 2xx/3xx rate', format(data.overview.success_rate === null ? null : data.overview.success_rate * 100, '%')],
        ['Average chat HTTP response', format(data.overview.latency_ms.average, ' ms')], ['P50 chat HTTP response', format(data.overview.latency_ms.p50, ' ms')], ['P95 chat HTTP response', format(data.overview.latency_ms.p95, ' ms')],
      ].map(([label, value]) => <section className="performance-panel" key={label}><h2>{label}</h2><strong>{value}</strong></section>)}</div>
      <p>{data.overview.successes} HTTP 2xx/3xx · {data.overview.client_errors} HTTP 4xx · {data.overview.server_errors} HTTP 5xx. Each stored row represents one observed POST /api/chat attempt, including validation and authentication failures.</p>
      <section className="performance-panel"><h2>Daily response latency</h2><p>Average and P95 in milliseconds. Days without observations are omitted.</p>
        {!data.latency.daily.length && <p>No latency observations.</p>}
        <div className="performance-trend">{data.latency.daily.map(point => <div key={point.date} className="performance-trend-row"><span>{point.date}</span><div><div className="performance-bar" style={{ width: `${(point.latency_ms.average ?? 0) / maxLatency * 100}%` }} /><small>Average {format(point.latency_ms.average, ' ms')} · P95 {format(point.latency_ms.p95, ' ms')} · {point.latency_ms.observed} observations</small></div></div>)}</div>
      </section>
      <section className="performance-panel"><h2>Stage performance</h2><p>Observations count stage invocations; a request may invoke a stage more than once. Stage latency uses only requests that reached that stage.</p><div className="performance-table"><table><thead><tr><th>Stage</th><th>Requests</th><th>Observations</th><th>Average (ms)</th><th>P95 (ms)</th></tr></thead><tbody>{data.latency.stages.map(item => <tr key={item.stage}><td>{item.stage.replaceAll('_', ' ')}</td><td>{item.requests}</td><td>{item.latency_ms.observed}</td><td>{format(item.latency_ms.average)}</td><td>{format(item.latency_ms.p95)}</td></tr>)}</tbody></table></div>{!data.latency.stages.length && <p>No stage measurements.</p>}</section>
      <section className="performance-panel"><h2>Provider token usage</h2><p>{data.tokens.generation_invocations} generation invocations. Unknown means no observed metadata. Categories overlap; do not add cached or reasoning tokens to provider totals.</p><div className="performance-kpis">{(['input_tokens', 'output_tokens', 'total_tokens', 'cached_tokens', 'reasoning_tokens'] as const).map(key => <div key={key}><h3>{key.replace('_', ' ')}</h3><strong>{format(data.tokens[key].total)}</strong><p>{data.tokens[key].observed} / {data.tokens.generation_invocations} invocations observed</p></div>)}</div></section>
      <section className="performance-panel"><h2>Retrieval & evidence</h2><p>{data.retrieval.not_attempted_requests} Company Documents requests have no retrieval attempt or results recorded.</p>{!data.retrieval.groups.length && <p>No Company Documents retrieval observations for this selection.</p>}{data.retrieval.groups.map((group, index) => <article className="performance-config" key={index}><h3>{group.configuration.strategy ?? 'Retrieval results recorded; strategy unavailable'}</h3><p>Top K: {format(group.configuration.top_k)} · Dimensions: {format(group.configuration.dimensions)} · Cutoff: {group.configuration.distance_cutoff ?? 'None recorded'}</p><p>Embedding model: {group.configuration.embedding_model ?? 'Unknown'} · {group.requests} requests</p><p>Retrieved: {format(group.retrieved_chunks.average)} average / {format(group.retrieved_chunks.p95)} P95 chunks ({group.retrieved_chunks.observed} observed)</p><p>Supplied: {format(group.supplied_chunks.average)} average / {format(group.supplied_chunks.p95)} P95 chunks ({group.supplied_chunks.observed} observed)</p></article>)}</section>
    </>}
  </main>
}
