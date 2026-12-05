const textStyle = { fontFamily: "var(--sans)", fontSize: 13, lineHeight: 1.45, color: "var(--ink-light)" }

export default function GenerationJobList({ jobs = [], onOpen }) {
  if (!jobs.length) return null
  return <section style={{ marginTop: 32 }}>
    <h2 style={{ fontFamily: "var(--serif)", fontSize: 22, fontWeight: 900 }}>Recent generation jobs</h2>
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 10 }}>
      {jobs.map(job => <button key={job.id} onClick={() => onOpen(job.id)} style={{ textAlign: "left", border: "1px solid var(--rule-strong)", background: "white", padding: 13, cursor: "pointer" }}>
        <strong style={textStyle}>{job.request?.output_types?.join(" + ") || "Study material"} · {job.status}</strong>
        <div style={textStyle}>Attempt {job.attempt_count || 0} · {new Date(job.updated_at).toLocaleString()}</div>
        {job.error && <div style={{ ...textStyle, color: "var(--wrong)", marginTop: 5 }}>{job.error}</div>}
      </button>)}
    </div>
  </section>
}
