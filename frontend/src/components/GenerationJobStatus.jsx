import { useEffect, useState } from "react"
import { getGenerationJob, retryGenerationJob } from "../api"

const activeStates = new Set(["queued", "running", "finalizing"])
const labels = {
  queued: "Waiting for n8n to start",
  running: "Generating and reviewing course material",
  awaiting_teacher_review: "Draft is waiting for teacher review",
  failed: "Generation needs attention",
  approved: "Teacher approved; waiting for n8n finalization",
  finalizing: "Saving approved output",
  finalized: "Approved output is ready",
  rejected: "Draft was rejected",
  changes_requested: "Changes requested; a new draft is being prepared",
}

const textStyle = { fontFamily: "var(--sans)", fontSize: 14, lineHeight: 1.55, color: "var(--ink-light)" }
const buttonStyle = { fontFamily: "var(--mono)", fontSize: 11, background: "var(--ink)", color: "white", border: 0, padding: "10px 16px", cursor: "pointer" }

export default function GenerationJobStatus({ jobId, onBack, onOpenTeacher }) {
  const [job, setJob] = useState(null)
  const [error, setError] = useState("")
  const [retrying, setRetrying] = useState(false)

  useEffect(() => {
    let active = true
    let timer
    const refresh = async () => {
      try {
        const result = await getGenerationJob(jobId)
        if (!active) return
        setJob(result)
        if (activeStates.has(result.status)) timer = setTimeout(refresh, 2500)
      } catch (err) {
        if (active) {
          setError(err.response?.data?.detail || "Could not load the generation status.")
          timer = setTimeout(refresh, 5000)
        }
      }
    }
    refresh()
    return () => { active = false; clearTimeout(timer) }
  }, [jobId])

  async function retry() {
    setRetrying(true)
    setError("")
    try {
      setJob(await retryGenerationJob(jobId))
    } catch (err) {
      setError(err.response?.data?.detail || "This job could not be retried.")
    } finally {
      setRetrying(false)
    }
  }

  return <section className="fade-in" style={{ maxWidth: 680, margin: "0 auto", border: "1px solid var(--rule-strong)", background: "white", padding: 24 }}>
    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", borderBottom: "2px solid var(--ink)", paddingBottom: 14, marginBottom: 18 }}>
      <div>
        <h1 style={{ fontFamily: "var(--serif)", fontSize: 28, margin: 0 }}>Generation status</h1>
        <p style={{ ...textStyle, fontSize: 12, margin: "5px 0 0" }}>Job {jobId}</p>
      </div>
      <button onClick={onBack} style={{ ...buttonStyle, background: "white", color: "var(--ink)", border: "1px solid var(--ink)" }}>Back</button>
    </div>

    {!job && <p style={textStyle}>Loading job status…</p>}
    {job && <>
      <p style={{ ...textStyle, fontSize: 18, fontWeight: 700 }}>{labels[job.status] || job.status}</p>
      <p style={textStyle}>Attempt {job.attempt_count || 0} · Updated {job.updated_at ? new Date(job.updated_at).toLocaleString() : "—"}</p>
      {job.error && <div role="alert" style={{ ...textStyle, padding: 12, margin: "14px 0", border: "1px solid var(--wrong)", background: "var(--wrong-bg)" }}>{job.error}</div>}
      {error && <div role="alert" style={{ ...textStyle, padding: 12, margin: "14px 0", border: "1px solid var(--wrong)", background: "var(--wrong-bg)" }}>{error}</div>}
      {job.status === "failed" && <button onClick={retry} disabled={retrying} style={buttonStyle}>{retrying ? "Retrying…" : "Retry through n8n"}</button>}
      {job.status === "awaiting_teacher_review" && <button onClick={onOpenTeacher} style={buttonStyle}>Open teacher review queue</button>}
      {job.status === "approved" && <button onClick={onOpenTeacher} style={buttonStyle}>Retry finalization in teacher review</button>}
      {job.status === "finalized" && <p style={{ ...textStyle, color: "var(--correct)" }}>Finalization completed and the output is now available in the library.</p>}
    </>}
  </section>
}
