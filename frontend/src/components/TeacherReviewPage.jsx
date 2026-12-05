import { useEffect, useState } from "react"
import {
  getDocumentFileUrl,
  getTeacherDraft,
  getTeacherQueue,
  getTeacherSession,
  loginTeacher,
  logoutTeacher,
  retryGenerationJob,
  retryTeacherFinalization,
  submitTeacherDecision,
} from "../api"

const textStyle = { fontFamily: "var(--sans)", fontSize: 14, lineHeight: 1.55, color: "var(--ink-light)" }
const buttonStyle = { fontFamily: "var(--mono)", fontSize: 11, background: "var(--ink)", color: "white", border: "1px solid var(--ink)", padding: "9px 13px", cursor: "pointer" }
const cardStyle = { border: "1px solid var(--rule-strong)", background: "white", padding: 15, marginBottom: 10 }

function SourceLinks({ sources = [] }) {
  if (!sources.length) return <p style={textStyle}>No source references recorded.</p>
  return <div style={{ display: "flex", gap: 9, flexWrap: "wrap", marginTop: 8 }}>
    {sources.map(source => {
      const label = `${source.document_name || source.document_id} · p.${source.page_number || 1}`
      return /\.pdf$/i.test(source.document_name || "") ? (
        <a key={source.chunk_id} href={`${getDocumentFileUrl(source.document_id)}#page=${source.page_number || 1}`} target="_blank" rel="noreferrer" title={`Source chunk ${source.chunk_id}`} style={textStyle}>{label}</a>
      ) : <span key={source.chunk_id} title={`Source chunk ${source.chunk_id}`} style={textStyle}>{label}</span>
    })}
  </div>
}

function NoteContent({ notes }) {
  if (!notes) return null
  const citations = notes.citations || []
  const citeIds = ids => <SourceLinks sources={(ids || []).map(id => citations.find(source => source.chunk_id === id)).filter(Boolean)} />
  return <section>
    <h2 style={{ fontFamily: "var(--serif)" }}>{notes.title}</h2>
    <h3 style={{ fontFamily: "var(--serif)" }}>Summary</h3>
    <ul>{(notes.content?.summary || []).map((point, i) => <li key={`s-${i}`} style={{ ...textStyle, marginBottom: 8 }}>{point.text}{citeIds(point.source_chunk_ids)}</li>)}</ul>
    <h3 style={{ fontFamily: "var(--serif)" }}>Outline</h3>
    {(notes.content?.outline || []).map((section, i) => <section key={`o-${i}`}>
      <h4 style={textStyle}>{section.title}</h4>
      <ul>{section.points.map((point, j) => <li key={`p-${i}-${j}`} style={textStyle}>{point.text}{citeIds(point.source_chunk_ids)}</li>)}</ul>
    </section>)}
    <h3 style={{ fontFamily: "var(--serif)" }}>Key concepts and terms</h3>
    <ul>{(notes.content?.key_concepts || []).map((point, i) => <li key={`k-${i}`} style={textStyle}>{point.text}{citeIds(point.source_chunk_ids)}</li>)}</ul>
    <dl>{(notes.content?.terms || []).map((term, i) => <div key={`t-${i}`} style={{ marginBottom: 8 }}><dt style={{ ...textStyle, fontWeight: 700 }}>{term.term}</dt><dd style={textStyle}>{term.definition}{citeIds(term.source_chunk_ids)}</dd></div>)}</dl>
  </section>
}

function QuizContent({ quiz }) {
  if (!quiz) return null
  return <section>
    <h2 style={{ fontFamily: "var(--serif)" }}>Quiz draft</h2>
    {(quiz.questions || []).map((question, i) => <article key={question.question_id} style={cardStyle}>
      <strong style={textStyle}>Q{i + 1} · {question.review_status} · Answer: {(question.correct_answers || []).join(", ")}</strong>
      <p style={textStyle}>{question.question}</p>
      <ol type="A">{Object.entries(question.options || {}).map(([letter, option]) => <li key={letter} style={textStyle}>{option}</li>)}</ol>
      <p style={textStyle}><strong>Accuracy Reviewer:</strong> {question.review_result?.verdict || "missing"} — {question.review_result?.reason || "No review reason recorded"}</p>
      <SourceLinks sources={question.source_chunks || []} />
      {!!question.revision_history?.length && <details style={{ marginTop: 10 }}>
        <summary style={textStyle}>Question revision history ({question.revision_history.length} review attempts)</summary>
        {question.revision_history.map((revision, j) => <div key={`r-${j}`} style={{ borderTop: "1px solid var(--rule)", padding: "8px 0" }}>
          <strong style={textStyle}>Attempt {revision.attempt} · {revision.verdict}</strong>
          <p style={textStyle}>{revision.question}</p>
          <p style={textStyle}>Correct answer(s): {(revision.correct_answers || []).join(", ")}</p>
          <p style={textStyle}>{revision.reason}</p>
          <small style={textStyle}>Evidence refs: {(revision.evidence_refs || []).join(", ") || "none"}</small>
        </div>)}
      </details>}
    </article>)}
    {!!quiz.rejected_questions?.length && <section style={{ border: "1px solid var(--wrong)", background: "var(--wrong-bg)", padding: 14, marginTop: 14 }}>
      <h3 style={{ color: "var(--wrong)" }}>Unsupported questions requiring changes</h3>
      {quiz.rejected_questions.map((item, i) => <article key={`${item.question_id}-${i}`} style={{ ...cardStyle, borderColor: "var(--wrong)" }}>
        <p style={textStyle}>{item.question}</p><p style={textStyle}>{item.reason}</p>
        {(item.revision_history || []).map((revision, j) => <div key={`reject-r-${i}-${j}`} style={{ borderTop: "1px solid var(--rule)", padding: "6px 0" }}><strong style={textStyle}>Attempt {revision.attempt} · {revision.verdict}</strong><p style={textStyle}>{revision.reason}</p><small style={textStyle}>Evidence refs: {(revision.evidence_refs || []).join(", ") || "none"}</small></div>)}
      </article>)}
      <p style={textStyle}>This draft cannot be approved while any question remains rejected.</p>
    </section>}
  </section>
}

export default function TeacherReviewPage({ onBack }) {
  const [authenticated, setAuthenticated] = useState(false)
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [teacher, setTeacher] = useState("")
  const [queue, setQueue] = useState([])
  const [selected, setSelected] = useState(null)
  const [comment, setComment] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  async function refreshQueue() {
    const result = await getTeacherQueue()
    setQueue(result.drafts || [])
  }

  async function openDraft(draftId) {
    setError("")
    try { setSelected(await getTeacherDraft(draftId)) }
    catch (err) { setError(err.response?.data?.detail || "Could not load this draft.") }
  }

  useEffect(() => {
    let active = true
    getTeacherSession().then(session => {
      if (!active || !session.authenticated) return
      setAuthenticated(true)
      setTeacher(session.username)
      return getTeacherQueue().then(result => { if (active) setQueue(result.drafts || []) })
    }).catch(() => {})
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!authenticated) return undefined
    const timer = setInterval(() => {
      refreshQueue().catch(() => {})
      if (selected?.id) openDraft(selected.id)
    }, 4000)
    return () => clearInterval(timer)
  }, [authenticated, selected?.id])

  async function handleLogin(event) {
    event.preventDefault()
    setBusy(true)
    setError("")
    try {
      const result = await loginTeacher(username, password)
      setAuthenticated(true)
      setTeacher(result.username)
      setPassword("")
      await refreshQueue()
    } catch (err) {
      setError(err.response?.data?.detail || "Teacher sign-in failed. Check the configured credentials.")
    } finally { setBusy(false) }
  }

  async function handleLogout() {
    try { await logoutTeacher() } catch { /* session may already have expired */ }
    setAuthenticated(false)
    setTeacher("")
    setSelected(null)
    setQueue([])
  }

  async function decide(action) {
    if (!selected) return
    setBusy(true)
    setError("")
    try {
      const updated = await submitTeacherDecision(selected.id, action, selected.version, comment)
      setSelected(updated)
      setComment("")
      await refreshQueue()
    } catch (err) {
      setError(err.response?.data?.detail || "The teacher action could not be saved.")
    } finally { setBusy(false) }
  }

  async function retryFinalization() {
    if (!selected) return
    setBusy(true)
    setError("")
    try { setSelected(await retryTeacherFinalization(selected.id)) }
    catch (err) { setError(err.response?.data?.detail || "Finalization retry failed.") }
    finally { setBusy(false) }
  }

  async function retryRequestedChanges() {
    if (!selected) return
    setBusy(true)
    setError("")
    try {
      await retryGenerationJob(selected.job_id)
      setSelected(await getTeacherDraft(selected.id))
      await refreshQueue()
    } catch (err) {
      setError(err.response?.data?.detail || "The requested revision could not be retried.")
    } finally { setBusy(false) }
  }

  return <div className="fade-in">
    <div style={{ display: "flex", alignItems: "flex-end", justifyContent: "space-between", borderBottom: "2px solid var(--ink)", paddingBottom: 16, marginBottom: 20 }}>
      <div><h1 style={{ fontFamily: "var(--serif)", fontSize: 32, fontWeight: 900, margin: 0 }}>Teacher review</h1><p style={textStyle}>Review source-grounded drafts before they become available to students.</p></div>
      <div style={{ display: "flex", gap: 8 }}>
        {authenticated && <button onClick={handleLogout} style={{ ...buttonStyle, background: "white", color: "var(--ink)" }}>Sign out {teacher}</button>}
        <button onClick={onBack} style={{ ...buttonStyle, background: "white", color: "var(--ink)" }}>Back</button>
      </div>
    </div>

    {error && <div role="alert" style={{ ...textStyle, padding: 12, marginBottom: 14, border: "1px solid var(--wrong)", background: "var(--wrong-bg)" }}>{error}</div>}

    {!authenticated ? <form onSubmit={handleLogin} style={{ ...cardStyle, maxWidth: 420 }}>
      <h2 style={{ fontFamily: "var(--serif)" }}>Teacher sign-in</h2>
      <p style={textStyle}>Teacher access is configured by the application administrator. There is no public registration.</p>
      <label style={{ ...textStyle, display: "block", marginBottom: 8 }}>Username<input autoComplete="username" value={username} onChange={e => setUsername(e.target.value)} required style={{ display: "block", width: "100%", padding: 9, marginTop: 4 }} /></label>
      <label style={{ ...textStyle, display: "block", marginBottom: 12 }}>Password<input type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} required style={{ display: "block", width: "100%", padding: 9, marginTop: 4 }} /></label>
      <button disabled={busy} style={buttonStyle}>{busy ? "Signing in…" : "Sign in"}</button>
    </form> : <div style={{ display: "grid", gridTemplateColumns: "minmax(230px, 0.8fr) minmax(0, 1.8fr)", gap: 20, alignItems: "start" }}>
      <section><h2 style={{ fontFamily: "var(--serif)" }}>Review queue</h2>
        {queue.length === 0 && <p style={textStyle}>No drafts are waiting for review.</p>}
        {queue.map(item => <button key={item.id} onClick={() => openDraft(item.id)} style={{ ...cardStyle, display: "block", width: "100%", textAlign: "left", cursor: "pointer", borderColor: selected?.id === item.id ? "var(--ink)" : "var(--rule-strong)" }}>
          <strong style={textStyle}>{item.request?.output_types?.join(" + ") || "Study material"}</strong><br />
          <span style={textStyle}>Draft v{item.version} · {item.status}</span><br />
          <small style={textStyle}>{item.document_ids?.length || 0} document(s) · {new Date(item.created_at).toLocaleString()}</small>
        </button>)}
      </section>

      {selected && <section style={{ minWidth: 0 }}>
        <article style={cardStyle}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h2 style={{ fontFamily: "var(--serif)", marginTop: 0 }}>Draft version {selected.version}</h2>
            <span style={{ ...textStyle, fontWeight: 700, textTransform: "uppercase" }}>{selected.status}</span>
          </div>
          {(selected.error || selected.job_error) && <p role="alert" style={{ ...textStyle, color: "var(--wrong)" }}>{selected.error || selected.job_error}</p>}
          <p style={textStyle}>Job {selected.job_id} · Created {new Date(selected.created_at).toLocaleString()}</p>
          {selected.status === "changes_requested" && selected.job_status === "failed" && <button disabled={busy} onClick={retryRequestedChanges} style={buttonStyle}>Retry requested changes through n8n</button>}
          <NoteContent notes={selected.output?.notes} />
          <QuizContent quiz={selected.output?.quiz} />
        </article>

        {selected.status === "awaiting_teacher_review" && <section style={cardStyle}>
          <label style={{ ...textStyle, display: "block", marginBottom: 10 }}>Teacher comment / reason
            <textarea value={comment} onChange={e => setComment(e.target.value)} rows={3} style={{ display: "block", width: "100%", boxSizing: "border-box", padding: 9, marginTop: 5 }} placeholder="Required for rejection or requested changes" />
          </label>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            <button disabled={busy} onClick={() => decide("approve")} style={buttonStyle}>Approve and finalize</button>
            <button disabled={busy || !comment.trim()} onClick={() => decide("request_changes")} style={{ ...buttonStyle, background: "#735900" }}>Request changes and regenerate</button>
            <button disabled={busy || !comment.trim()} onClick={() => decide("reject")} style={{ ...buttonStyle, background: "var(--wrong)" }}>Reject draft</button>
          </div>
          <p style={{ ...textStyle, fontSize: 12 }}>Approval is blocked if any quiz question is rejected, unreviewed, or lacks source evidence.</p>
        </section>}

        {(selected.status === "approved" || selected.status === "finalizing") && <section style={cardStyle}>
          <p style={textStyle}>This approved version is being persisted through n8n. It remains hidden from student views until persistence succeeds. Retrying is safe if the workflow response was interrupted.</p>
          <button disabled={busy} onClick={retryFinalization} style={buttonStyle}>Retry finalization through n8n</button>
        </section>}
        {selected.status === "finalized" && <p style={{ ...textStyle, color: "var(--correct)", fontWeight: 700 }}>Final output is now available in the existing student-facing library.</p>}
        {selected.status === "rejected" && <p style={{ ...textStyle, color: "var(--wrong)" }}>This draft was rejected and will not be finalized.</p>}

        <section style={{ marginTop: 20 }}><h3 style={{ fontFamily: "var(--serif)" }}>Revision and audit history</h3>
          {(selected.history || []).map((event, i) => <article key={`${event.action}-${i}`} style={{ ...cardStyle, padding: 10 }}>
            <strong style={textStyle}>{event.action}</strong><span style={textStyle}> · {event.actor} · {new Date(event.created_at).toLocaleString()} · v{event.version}</span>
            {event.comment && <p style={textStyle}>{event.comment}</p>}
          </article>)}
        </section>
      </section>}
    </div>}
  </div>
}
