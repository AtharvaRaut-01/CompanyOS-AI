import { useEffect, useState } from 'react'
import { ApiError } from '../api/client'
import { compareRuns, listRuns, type Comparison, type Role, type RunSummary } from '../api/benchmarks'

const number = (value: number) => value.toLocaleString(undefined, { maximumFractionDigits: 2 })

export default function BenchmarkComparison() {
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [baseline, setBaseline] = useState('')
  const [candidate, setCandidate] = useState('')
  const [size, setSize] = useState(1000)
  const [role, setRole] = useState<Role>('employee')
  const [comparison, setComparison] = useState<Comparison | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    void listRuns(controller.signal).then(result => {
      if (controller.signal.aborted) return
      if (!Array.isArray(result.items)) throw new Error('Invalid benchmark response')
      setRuns(result.items)
      setBaseline(result.items.find(item => item.strategy === 'exact_vector')?.id ?? result.items[0]?.id ?? '')
      setLoading(false)
    }).catch((failure: unknown) => {
      if (controller.signal.aborted) return
      setError(failure instanceof ApiError && failure.status === 503 ? 'Benchmark storage is unavailable.' : 'Benchmark runs could not be loaded.')
      setLoading(false)
    })
    return () => controller.abort()
  }, [])
  useEffect(() => {
    if (!baseline || !candidate || baseline === candidate) return
    const controller = new AbortController()
    void compareRuns(baseline, candidate, size, role, controller.signal).then(result => { if (!controller.signal.aborted) { setComparison(result); setError(''); setLoading(false) } }).catch(() => { if (!controller.signal.aborted) { setError('Comparison could not be loaded.'); setLoading(false) } })
    return () => controller.abort()
  }, [baseline, candidate, size, role])
  const selected = comparison?.observations.find(item => item.corpus_size === size && item.role === role)
  function chooseBaseline(id: string) { setBaseline(id); setComparison(null); setLoading(Boolean(id && candidate && id !== candidate)) }
  function chooseCandidate(id: string) { setCandidate(id); setComparison(null); setLoading(Boolean(id && baseline && id !== baseline)) }
  return <section className="performance-panel" aria-label="Benchmark Comparison">
    <h2>Benchmark Comparison</h2><p>Historical synthetic retrieval measurements. Comparisons require matching workload, permissions and hardware metadata.</p>
    {loading && <p role="status">Loading benchmark runs…</p>}{error && <p role="alert">{error}</p>}
    {!loading && !error && runs.length === 0 && <p role="status">No benchmark runs imported. Import the baseline to begin.</p>}
    {runs.length > 0 && <div className="performance-filters">
      <label>Baseline run<select value={baseline} onChange={e => chooseBaseline(e.target.value)}><option value="">Select baseline</option>{runs.map(run => <option key={run.id} value={run.id}>{run.strategy} · {new Date(run.timestamp).toLocaleDateString()} · v{run.artifact_version}</option>)}</select></label>
      <label>Comparison run<select value={candidate} onChange={e => chooseCandidate(e.target.value)}><option value="">Select comparison</option>{runs.filter(run => run.id !== baseline).map(run => <option key={run.id} value={run.id}>{run.strategy} · {new Date(run.timestamp).toLocaleDateString()} · v{run.artifact_version}</option>)}</select></label>
      <label>Corpus size<select value={size} onChange={e => setSize(Number(e.target.value))}>{[1000,10000,100000].map(count => <option key={count} value={count}>{count/1000}K chunks</option>)}</select></label>
      <label>Role<select value={role} onChange={e => setRole(e.target.value as Role)}><option value="employee">Employee</option><option value="hr">HR</option><option value="admin">Admin</option></select></label>
    </div>}
    {!loading && runs.length === 1 && <p role="status">Baseline imported. No optimized benchmark is available yet.</p>}
    {!loading && runs.length > 1 && !candidate && <p role="status">Select a comparison run to view measured differences.</p>}
    {!loading && comparison && <>
      {comparison.status !== 'compatible' && <p role="status">Controlled comparison {comparison.status}. {comparison.missing_metadata.length > 0 && <>Missing metadata: {comparison.missing_metadata.join(', ')}. </>}{comparison.mismatched_metadata.length > 0 && <>Mismatched: {comparison.mismatched_metadata.join(', ')}.</>} Percentage change is withheld.</p>}
      {!selected && <p role="status">No matching observation for this corpus and role.</p>}
      {selected && <div className="performance-table"><table><thead><tr><th>Latency</th><th>Baseline (ms)</th><th>Comparison (ms)</th><th>Change</th></tr></thead><tbody>{(['mean_ms','p50_ms','p95_ms'] as const).map(key => { const metric = selected.metrics[key]; return <tr key={key}><td>{key === 'mean_ms' ? 'Mean' : key === 'p50_ms' ? 'P50' : 'P95'}</td><td>{number(metric.baseline)}</td><td>{number(metric.comparison)}</td><td>{metric.improvement_percent === null ? 'Not comparable' : `${metric.improvement_percent > 0 ? '+' : ''}${number(metric.improvement_percent)}%`}</td></tr> })}</tbody></table></div>}
      {selected && comparison.status === 'compatible' && <div className="performance-compare-bars" aria-label="Measured latency comparison">{(['mean_ms','p50_ms','p95_ms'] as const).map(key => { const metric = selected.metrics[key]; const maximum = Math.max(metric.baseline, metric.comparison, 1); return <div key={key}><strong>{key.replace('_ms','').toUpperCase()}</strong><div className="performance-bar" style={{ width: `${metric.baseline/maximum*100}%` }} title={`Baseline ${number(metric.baseline)} ms`} /><div className="performance-bar performance-bar-new" style={{ width: `${metric.comparison/maximum*100}%` }} title={`Comparison ${number(metric.comparison)} ms`} /></div> })}</div>}
    </>}
  </section>
}
