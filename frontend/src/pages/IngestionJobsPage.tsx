import { useState, type FormEvent } from 'react'
import { ArrowRight, Timer } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export default function IngestionJobsPage() {
  const navigate = useNavigate()
  const [jobId, setJobId] = useState('')
  const [submitted, setSubmitted] = useState(false)

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitted(true)
    if (!UUID_PATTERN.test(jobId.trim())) return
    navigate(`/ingestion-jobs/${encodeURIComponent(jobId.trim())}`)
  }

  const invalid = submitted && !UUID_PATTERN.test(jobId.trim())

  return (
    <main className="workspace documents-workspace">
      <header className="workspace-header documents-page-header">
        <div>
          <div className="header-title">Ingestion Jobs</div>
          <div className="header-subtitle">Inspect processing state for a known job.</div>
        </div>
        <Link className="button-secondary" to="/documents">Browse documents <ArrowRight size={16} /></Link>
      </header>
      <section className="ingestion-landing-content">
        <div className="ingestion-lookup-card">
          <span className="ingestion-hero-icon"><Timer size={22} /></span>
          <h1>Look up an ingestion job</h1>
          <p>
            CompanyOS does not provide a global job list. Open the ingestion job
            from a successful upload notification, or paste its UUID below.
          </p>
          <form className="job-lookup-form" onSubmit={(event) => void handleSubmit(event)} noValidate>
            <label htmlFor="job-uuid">Ingestion job UUID</label>
            <div className="job-lookup-input-row">
              <input
                autoComplete="off"
                id="job-uuid"
                onChange={(event) => {
                  setJobId(event.target.value)
                  if (submitted) setSubmitted(false)
                }}
                placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
                spellCheck={false}
                value={jobId}
              />
              <button className="button-primary" type="submit">Inspect job <ArrowRight size={16} /></button>
            </div>
            {invalid && <span className="field-error" role="alert">Enter a valid UUID in the form xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx.</span>}
          </form>
          <div className="job-id-help">
            <strong>Where to find the ID</strong>
            <span>After an upload, use the “View ingestion job” link on the success notification. The job UUID is also included in the upload response.</span>
            <Link to="/documents">Go to Documents <ArrowRight size={14} /></Link>
          </div>
        </div>
      </section>
    </main>
  )
}
