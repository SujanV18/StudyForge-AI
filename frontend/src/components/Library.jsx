import { useState } from "react"
import { getDocumentTestSets } from "../api"

function formatDate(iso) {
  if (!iso) return "—"
  const d = new Date(iso)
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })
}

function formatTime(iso) {
  if (!iso) return ""
  const d = new Date(iso)
  return d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })
}

function ScorePill({ score, total }) {
  if (score == null || total == null) return null
  const pct = Math.round((score / total) * 100)
  const color = pct >= 70 ? "var(--correct)" : pct >= 40 ? "#7a5c00" : "var(--wrong)"
  const bg = pct >= 70 ? "var(--correct-bg)" : pct >= 40 ? "#fef9e7" : "var(--wrong-bg)"
  return (
    <span style={{
      fontFamily: "var(--mono)",
      fontSize: 11,
      color,
      background: bg,
      border: `1px solid ${color}`,
      padding: "1px 7px",
      letterSpacing: "0.04em",
    }}>
      {pct}%
    </span>
  )
}

function DocumentCard({ doc, onSelect, onRetake, onSelectTestSet }) {
  const [expanded, setExpanded] = useState(false)
  const [testSets, setTestSets] = useState(null)
  const [loading, setLoading] = useState(false)

  async function loadTestSets() {
    if (testSets !== null) { setExpanded(e => !e); return }
    setLoading(true)
    try {
      const data = await getDocumentTestSets(doc.id)
      setTestSets(data)
      setExpanded(true)
    } catch {
      setTestSets({ test_sets: [], attempts: {} })
      setExpanded(true)
    } finally {
      setLoading(false)
    }
  }

  const hasHistory = testSets && testSets.test_sets && testSets.test_sets.length > 0

  return (
    <div className="fade-in" style={{
      border: "1.5px solid var(--ink)",
      background: "white",
      marginBottom: 12,
    }}>
      {/* Card header */}
      <div style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        padding: "16px 20px",
        gap: 16,
      }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: "flex", alignItems: "baseline", gap: 12, flexWrap: "wrap" }}>
            <span style={{
              fontFamily: "var(--mono)",
              fontSize: 14,
              fontWeight: 500,
              color: "var(--ink)",
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
              maxWidth: 360,
            }}>
              {doc.filename}
            </span>
            <span style={{
              fontFamily: "var(--mono)",
              fontSize: 11,
              color: "var(--ink-faint)",
              letterSpacing: "0.04em",
              flexShrink: 0,
            }}>
              {doc.chunk_count} chunks
            </span>
          </div>
          <div style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: "var(--ink-faint)",
            marginTop: 4,
          }}>
            Uploaded {formatDate(doc.upload_time)} · {formatTime(doc.upload_time)}
          </div>
        </div>

        <div style={{ display: "flex", gap: 8, flexShrink: 0 }}>
          <button
            onClick={loadTestSets}
            style={{
              fontFamily: "var(--mono)",
              fontSize: 11,
              background: "none",
              border: "1px solid var(--rule-strong)",
              color: "var(--ink-light)",
              padding: "5px 12px",
              cursor: "pointer",
              letterSpacing: "0.05em",
              textTransform: "uppercase",
              transition: "all 0.1s",
            }}
            onMouseEnter={e => { e.target.style.borderColor = "var(--ink)"; e.target.style.color = "var(--ink)" }}
            onMouseLeave={e => { e.target.style.borderColor = "var(--rule-strong)"; e.target.style.color = "var(--ink-light)" }}
          >
            {loading ? "..." : expanded ? "▲ History" : "▼ History"}
          </button>

          <button
            onClick={() => onSelect(doc)}
            style={{
              fontFamily: "var(--mono)",
              fontSize: 11,
              background: "var(--ink)",
              border: "1px solid var(--ink)",
              color: "white",
              padding: "5px 14px",
              cursor: "pointer",
              letterSpacing: "0.05em",
              textTransform: "uppercase",
              transition: "opacity 0.1s",
            }}
            onMouseEnter={e => e.target.style.opacity = "0.85"}
            onMouseLeave={e => e.target.style.opacity = "1"}
          >
            New Quiz →
          </button>
        </div>
      </div>

      {/* History panel */}
      {expanded && testSets && (
        <div style={{
          borderTop: "1px solid var(--rule)",
          background: "var(--paper-dark)",
        }}>
          {!hasHistory ? (
            <div style={{
              padding: "14px 20px",
              fontFamily: "var(--mono)",
              fontSize: 12,
              color: "var(--ink-faint)",
              fontStyle: "italic",
            }}>
              No quizzes taken yet.
            </div>
          ) : (
            <div>
              {testSets.test_sets.map(ts => {
                const attempts = testSets.attempts[ts.id] || []
                const bestAttempt = attempts.reduce((best, a) => {
                  if (!best || (a.score != null && a.score > best.score)) return a
                  return best
                }, null)

                return (
                  <div key={ts.id} style={{
                    padding: "10px 20px",
                    borderBottom: "1px solid var(--rule)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 12,
                    flexWrap: "wrap",
                  }}>
                    <div>
                      <span style={{
                        fontFamily: "var(--mono)",
                        fontSize: 12,
                        color: "var(--ink)",
                      }}>
                        {ts.n_questions}Q · {formatDate(ts.created_at)}
                      </span>
                      {attempts.length > 0 && (
                        <span style={{
                          fontFamily: "var(--mono)",
                          fontSize: 11,
                          color: "var(--ink-faint)",
                          marginLeft: 12,
                        }}>
                          {attempts.length} attempt{attempts.length !== 1 ? "s" : ""}
                        </span>
                      )}
                    </div>
                    <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                      {bestAttempt && (
                        <span style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--ink-faint)" }}>
                          Best:
                        </span>
                      )}
                      {bestAttempt && (
                        <ScorePill score={bestAttempt.score} total={bestAttempt.total} />
                      )}
                      {attempts
                        .filter(a => a.id !== bestAttempt?.id)
                        .slice(0, 3)
                        .map(a => (
                          <ScorePill key={a.id} score={a.score} total={a.total} />
                        ))}
                      {attempts.length > 4 && (
                        <span style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--ink-faint)" }}>
                          +{attempts.length - 4} more
                        </span>
                      )}
                      <button
                        onClick={() => onSelectTestSet(ts.id, doc)}
                        style={{
                          fontFamily: "var(--mono)",
                          fontSize: 11,
                          background: "none",
                          border: "1px solid var(--rule-strong)",
                          color: "var(--ink-light)",
                          padding: "3px 10px",
                          cursor: "pointer",
                          letterSpacing: "0.05em",
                          textTransform: "uppercase",
                          transition: "all 0.1s",
                          marginLeft: 4,
                        }}
                        onMouseEnter={e => { e.target.style.borderColor = "var(--ink)"; e.target.style.color = "var(--ink)" }}
                        onMouseLeave={e => { e.target.style.borderColor = "var(--rule-strong)"; e.target.style.color = "var(--ink-light)" }}
                      >
                        View →
                      </button>
                      <button
                        onClick={() => onRetake(ts.id)}
                        style={{
                          fontFamily: "var(--mono)",
                          fontSize: 11,
                          background: "none",
                          border: "1px solid var(--rule-strong)",
                          color: "var(--ink-light)",
                          padding: "3px 10px",
                          cursor: "pointer",
                          letterSpacing: "0.05em",
                          textTransform: "uppercase",
                          transition: "all 0.1s",
                        }}
                        onMouseEnter={e => { e.target.style.borderColor = "var(--ink)"; e.target.style.color = "var(--ink)" }}
                        onMouseLeave={e => { e.target.style.borderColor = "var(--rule-strong)"; e.target.style.color = "var(--ink-light)" }}
                      >
                        Retake →
                      </button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export default function Library({ documents, loading, onSelectDoc, onUpload, onRetake, onSelectTestSet }) {
  return (
    <div className="fade-in">
      {/* Page header */}
      <div style={{
        display: "flex",
        alignItems: "flex-end",
        justifyContent: "space-between",
        marginBottom: 32,
        paddingBottom: 20,
        borderBottom: "2px solid var(--ink)",
      }}>
        <div>
          <h1 style={{
            fontFamily: "var(--serif)",
            fontSize: 36,
            fontWeight: 900,
            letterSpacing: "-0.03em",
            lineHeight: 1,
            marginBottom: 6,
          }}>
            Document Library
          </h1>
          <p style={{
            fontFamily: "var(--mono)",
            fontSize: 12,
            color: "var(--ink-faint)",
            letterSpacing: "0.04em",
          }}>
            {loading ? "Loading..." : `${documents.length} document${documents.length !== 1 ? "s" : ""} indexed`}
          </p>
        </div>

        <button
          onClick={onUpload}
          style={{
            fontFamily: "var(--mono)",
            fontSize: 12,
            background: "var(--ink)",
            border: "2px solid var(--ink)",
            color: "white",
            padding: "10px 20px",
            cursor: "pointer",
            letterSpacing: "0.06em",
            textTransform: "uppercase",
            fontWeight: 500,
            transition: "opacity 0.1s",
          }}
          onMouseEnter={e => e.target.style.opacity = "0.85"}
          onMouseLeave={e => e.target.style.opacity = "1"}
        >
          + Upload Document
        </button>
      </div>

      {/* Document list */}
      {loading ? (
        <div style={{
          fontFamily: "var(--mono)",
          fontSize: 13,
          color: "var(--ink-faint)",
          textAlign: "center",
          padding: "60px 0",
          letterSpacing: "0.04em",
        }}>
          Loading library...
        </div>
      ) : documents.length === 0 ? (
        <div style={{
          border: "1.5px dashed var(--rule-strong)",
          padding: "60px 40px",
          textAlign: "center",
          background: "white",
        }}>
          <p style={{
            fontFamily: "var(--serif)",
            fontSize: 22,
            fontWeight: 700,
            marginBottom: 10,
            color: "var(--ink)",
          }}>
            No documents yet
          </p>
          <p style={{
            fontFamily: "var(--mono)",
            fontSize: 12,
            color: "var(--ink-faint)",
            marginBottom: 24,
            letterSpacing: "0.04em",
          }}>
            Upload a PDF or text file to generate quizzes from it.
          </p>
          <button
            onClick={onUpload}
            style={{
              fontFamily: "var(--mono)",
              fontSize: 12,
              background: "var(--ink)",
              border: "none",
              color: "white",
              padding: "10px 24px",
              cursor: "pointer",
              letterSpacing: "0.06em",
              textTransform: "uppercase",
            }}
          >
            Upload your first document
          </button>
        </div>
      ) : (
        <div>
          {documents.map(doc => (
            <DocumentCard
              key={doc.id}
              doc={doc}
              onSelect={onSelectDoc}
              onRetake={onRetake}
              onSelectTestSet={onSelectTestSet}
            />
          ))}
        </div>
      )}
    </div>
  )
}
