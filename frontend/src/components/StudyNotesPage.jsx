import { useEffect, useRef, useState } from "react"
import { deleteStudyNotes, generateStudyNotes, getDocumentFileUrl, getStudyNotes, listStudyNotes } from "../api"
import GenerationJobStatus from "./GenerationJobStatus"

const headingStyle = { fontFamily: "var(--serif)", fontSize: 20, fontWeight: 800, margin: "24px 0 10px" }
const bodyStyle = { fontFamily: "var(--sans)", fontSize: 14, lineHeight: 1.6, color: "var(--ink-light)" }

function CitationLinks({ ids, citations }) {
  const items = (ids || []).map(id => citations?.find(source => source.chunk_id === id)).filter(Boolean)
  if (!items.length) return <span style={{ ...bodyStyle, color: "var(--wrong)" }}>Source citation unavailable</span>
  return <span style={{ display: "inline-flex", gap: 8, flexWrap: "wrap", marginTop: 5 }}>
    {items.map(source => {
      const label = `${source.document_name} · p.${source.page_number}`
      return /\.pdf$/i.test(source.document_name) ? (
        <a key={source.chunk_id} href={`${getDocumentFileUrl(source.document_id)}#page=${source.page_number}`} target="_blank" rel="noreferrer" title={`Source chunk ${source.chunk_id}`} style={bodyStyle}>{label}</a>
      ) : (
        <span key={source.chunk_id} title={`Source chunk ${source.chunk_id}`} style={bodyStyle}>{label}</span>
      )
    })}
  </span>
}

function GroundedItem({ item, citations }) {
  return <li style={{ ...bodyStyle, marginBottom: 10 }}>{item.text}<br /><CitationLinks ids={item.source_chunk_ids} citations={citations} /></li>
}

export default function StudyNotesPage({ documents, onBack, onTeacherReview }) {
  const [selectedIds, setSelectedIds] = useState(new Set())
  const [notes, setNotes] = useState([])
  const [activeNote, setActiveNote] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")
  const [activeJobId, setActiveJobId] = useState(null)
  const idempotencyKey = useRef(null)

  async function refreshNotes() {
    const result = await listStudyNotes()
    setNotes(result.notes || [])
  }

  useEffect(() => {
    let active = true
    listStudyNotes()
      .then(result => { if (active) setNotes(result.notes || []) })
      .catch(() => { if (active) setError("Saved notes could not be loaded.") })
    return () => { active = false }
  }, [])

  function toggleDocument(id) {
    setSelectedIds(prev => {
      const next = new Set(prev)
      next.has(id) ? next.delete(id) : next.add(id)
      return next
    })
  }

  async function handleGenerate() {
    if (!selectedIds.size || loading) return
    setLoading(true)
    setError("")
    try {
      if (!idempotencyKey.current) idempotencyKey.current = crypto.randomUUID()
      const job = await generateStudyNotes([...selectedIds], idempotencyKey.current)
      idempotencyKey.current = null
      setActiveJobId(job.id)
    } catch (err) {
      if (err.response?.status === 400 || err.response?.status === 422) idempotencyKey.current = null
      setError(err.response?.data?.detail || "Study notes could not be generated. Check that the model service is running and try again.")
    } finally {
      setLoading(false)
    }
  }

  async function openNote(noteId) {
    setError("")
    try {
      setActiveNote(await getStudyNotes(noteId))
    } catch {
      setError("These saved notes could not be opened.")
    }
  }

  async function removeNote(noteId) {
    try {
      await deleteStudyNotes(noteId)
      if (activeNote?.id === noteId) setActiveNote(null)
      await refreshNotes()
    } catch {
      setError("These notes could not be deleted.")
    }
  }

  const buttonStyle = {
    fontFamily: "var(--mono)", fontSize: 11, background: "var(--ink)", color: "white",
    border: "1px solid var(--ink)", padding: "9px 14px", cursor: "pointer", letterSpacing: "0.05em",
  }

  if (activeJobId) return <GenerationJobStatus
    jobId={activeJobId}
    onBack={() => setActiveJobId(null)}
    onOpenTeacher={onTeacherReview}
  />

  return <div className="fade-in">
    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", borderBottom: "2px solid var(--ink)", paddingBottom: 18, marginBottom: 24 }}>
      <div>
        <h1 style={{ fontFamily: "var(--serif)", fontSize: 34, fontWeight: 900, margin: 0 }}>Study Notes</h1>
        <p style={{ ...bodyStyle, margin: "7px 0 0" }}>Generate cited notes from all selected course documents.</p>
      </div>
      <button onClick={onBack} style={buttonStyle}>Back to library</button>
    </div>

    {error && <div role="alert" style={{ ...bodyStyle, background: "var(--wrong-bg)", border: "1px solid var(--wrong)", padding: 10, marginBottom: 16 }}>{error}</div>}

    <section style={{ border: "1px solid var(--rule-strong)", background: "white", padding: 18, marginBottom: 24 }}>
      <h2 style={{ ...headingStyle, marginTop: 0 }}>Choose course material</h2>
      {documents.length === 0 ? <p style={bodyStyle}>Upload a PDF or text file before generating notes.</p> : documents.map(doc => (
        <label key={doc.id} style={{ display: "flex", gap: 10, alignItems: "center", ...bodyStyle, padding: "7px 0" }}>
          <input type="checkbox" checked={selectedIds.has(doc.id)} onChange={() => toggleDocument(doc.id)} />
          <span>{doc.filename} <small>({doc.chunk_count} chunks)</small></span>
        </label>
      ))}
      <button onClick={handleGenerate} disabled={!selectedIds.size || loading} style={{ ...buttonStyle, marginTop: 12, opacity: !selectedIds.size || loading ? 0.55 : 1 }}>
        {loading ? "Analyzing course material…" : "Generate and save notes"}
      </button>
      <p style={{ ...bodyStyle, fontSize: 12, marginBottom: 0 }}>Long documents are analyzed in bounded retrieval batches so each indexed chunk is covered.</p>
    </section>

    <div style={{ display: "grid", gridTemplateColumns: "minmax(220px, 0.8fr) minmax(0, 1.8fr)", gap: 24, alignItems: "start" }}>
      <section>
        <h2 style={{ ...headingStyle, marginTop: 0 }}>Saved notes</h2>
        {notes.length === 0 ? <p style={bodyStyle}>No saved notes yet.</p> : notes.map(note => (
          <div key={note.id} style={{ display: "flex", gap: 6, alignItems: "stretch", border: "1px solid var(--rule-strong)", background: "white", marginBottom: 8 }}>
            <button onClick={() => openNote(note.id)} style={{ ...bodyStyle, textAlign: "left", border: 0, background: "transparent", padding: 10, flex: 1, cursor: "pointer" }}>
              <strong>{note.title}</strong><br /><small>{new Date(note.created_at).toLocaleString()}</small>
            </button>
            <button onClick={() => removeNote(note.id)} aria-label={`Delete ${note.title}`} style={{ border: 0, background: "transparent", padding: 10, cursor: "pointer", color: "var(--wrong)" }}>Delete</button>
          </div>
        ))}
      </section>

      {activeNote && <article style={{ border: "1px solid var(--rule-strong)", background: "white", padding: 20 }}>
        <h2 style={{ fontFamily: "var(--serif)", fontSize: 24, marginTop: 0 }}>{activeNote.title}</h2>
        <p style={{ ...bodyStyle, fontSize: 12 }}>Sources: {(activeNote.document_names || []).join(", ")}</p>
        <h3 style={headingStyle}>Summary</h3>
        <ul>{activeNote.content.summary.map((item, index) => <GroundedItem key={`s-${index}`} item={item} citations={activeNote.citations} />)}</ul>
        <h3 style={headingStyle}>Outline</h3>
        {activeNote.content.outline.map((section, index) => <section key={`o-${index}`} style={{ marginBottom: 14 }}>
          <h4 style={{ ...bodyStyle, fontWeight: 700 }}>{section.title}</h4>
          <ul>{section.points.map((item, pointIndex) => <GroundedItem key={`p-${index}-${pointIndex}`} item={item} citations={activeNote.citations} />)}</ul>
        </section>)}
        <h3 style={headingStyle}>Key concepts</h3>
        <ul>{activeNote.content.key_concepts.map((item, index) => <GroundedItem key={`k-${index}`} item={item} citations={activeNote.citations} />)}</ul>
        <h3 style={headingStyle}>Important terms</h3>
        <dl>{activeNote.content.terms.map((item, index) => <div key={`t-${index}`} style={{ marginBottom: 12 }}>
          <dt style={{ ...bodyStyle, fontWeight: 700 }}>{item.term}</dt>
          <dd style={{ ...bodyStyle, margin: "2px 0 0" }}>{item.definition}<br /><CitationLinks ids={item.source_chunk_ids} citations={activeNote.citations} /></dd>
        </div>)}</dl>
      </article>}
    </div>
  </div>
}
