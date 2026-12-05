import { getDocumentFileUrl } from "../api"

const cardStyle = { border: "1px solid var(--rule-strong)", background: "white", padding: 16, marginBottom: 10 }
const textStyle = { fontFamily: "var(--sans)", fontSize: 14, lineHeight: 1.55, color: "var(--ink-light)" }

function SourceLinks({ sources = [] }) {
  if (!sources.length) return <span style={textStyle}>No source links were returned.</span>
  return <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 8 }}>
    {sources.map(source => {
      const label = `${source.document_name} · p.${source.page_number}`
      return /\.pdf$/i.test(source.document_name) ? (
        <a key={source.chunk_id} href={`${getDocumentFileUrl(source.document_id)}#page=${source.page_number}`} target="_blank" rel="noreferrer" title={`Source chunk ${source.chunk_id}`} style={textStyle}>{label}</a>
      ) : <span key={source.chunk_id} title={`Source chunk ${source.chunk_id}`} style={textStyle}>{label}</span>
    })}
  </div>
}

export default function QuizReviewPanel({ result, onStart, onBack }) {
  const accepted = result.questions || []
  const rejected = result.rejected_questions || []
  return <div className="fade-in">
    <div style={{ borderBottom: "2px solid var(--ink)", paddingBottom: 18, marginBottom: 20 }}>
      <h1 style={{ fontFamily: "var(--serif)", fontSize: 34, fontWeight: 900, margin: 0 }}>Source review</h1>
      <p style={textStyle}>{accepted.length} question{accepted.length === 1 ? "" : "s"} passed review and are available to use. {rejected.length} rejected after the revision limit.</p>
    </div>

    {accepted.map((question, index) => <article key={question.question_id} style={cardStyle}>
      <div style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--correct)", textTransform: "uppercase", marginBottom: 8 }}>Supported · Q{index + 1}</div>
      <p style={{ ...textStyle, fontWeight: 600 }}>{question.question}</p>
      <p style={textStyle}>{question.review_result?.reason}</p>
      <SourceLinks sources={question.source_chunks} />
    </article>)}

    {rejected.length > 0 && <section style={{ marginTop: 24 }}>
      <h2 style={{ fontFamily: "var(--serif)", fontSize: 22 }}>Rejected questions</h2>
      {rejected.map(question => <article key={question.question_id} style={{ ...cardStyle, borderColor: "var(--wrong)" }}>
        <div style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--wrong)", textTransform: "uppercase", marginBottom: 8 }}>Rejected · not included in quiz</div>
        <p style={{ ...textStyle, fontWeight: 600 }}>{question.question}</p>
        <p style={textStyle}>{question.reason}</p>
      </article>)}
    </section>}

    <div style={{ display: "flex", gap: 10, marginTop: 24 }}>
      <button onClick={onBack} style={{ fontFamily: "var(--mono)", fontSize: 11, background: "white", border: "1px solid var(--ink)", padding: "10px 16px", cursor: "pointer" }}>Back</button>
      <button onClick={onStart} disabled={!accepted.length || !result.test_set_id} style={{ fontFamily: "var(--mono)", fontSize: 11, background: "var(--ink)", color: "white", border: 0, padding: "10px 16px", cursor: accepted.length ? "pointer" : "not-allowed", opacity: accepted.length ? 1 : 0.5 }}>
        Start reviewed quiz ({accepted.length})
      </button>
    </div>
    <p style={{ ...textStyle, fontSize: 12, marginTop: 10 }}>Source review is automated. This content has not received teacher approval or been finalized.</p>
  </div>
}
