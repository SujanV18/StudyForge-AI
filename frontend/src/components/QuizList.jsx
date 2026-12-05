import { useState } from "react"
import { renameQuiz } from "../api"

function formatDate(iso) {
  if (!iso) return "\u2014"
  const d = new Date(iso)
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })
}

function formatTime(iso) {
  if (!iso) return ""
  const d = new Date(iso)
  return d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })
}

function ScorePill({ score, total }) {
  if (score == null || total == null) return (
    <span style={{
      fontFamily: "var(--mono)",
      fontSize: 11,
      color: "var(--ink-faint)",
      background: "var(--paper-dark)",
      border: "1px solid var(--rule)",
      padding: "1px 7px",
      letterSpacing: "0.04em",
    }}>
      \u2014
    </span>
  )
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

function QuizCard({ quiz, onSelectTestSet, onRetake }) {
  const [expanded, setExpanded] = useState(false)
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState(quiz.name)
  const [editValue, setEditValue] = useState(quiz.name)

  async function handleRenameCommit() {
    const trimmed = editValue.trim()
    if (trimmed && trimmed !== name) {
      try {
        await renameQuiz(quiz.id, trimmed)
        setName(trimmed)
      } catch {
        // revert on error
      }
    }
    setEditing(false)
  }

  function handleKeyDown(e) {
    if (e.key === "Enter") {
      e.target.blur()
    } else if (e.key === "Escape") {
      setEditValue(name)
      setEditing(false)
    }
  }

  const testSets = quiz.test_sets || []
  const lastActivity = testSets.length > 0 ? testSets[0].created_at : quiz.created_at

  return (
    <div className="fade-in" style={{
      border: "1.5px solid var(--rule-strong)",
      background: "white",
      marginBottom: 12,
    }}>
      {/* Header */}
      <div
        onClick={() => !editing && setExpanded(e => !e)}
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          padding: "14px 20px",
          cursor: "pointer",
        }}
      >
        <div style={{ flex: 1, minWidth: 0 }}>
          {editing ? (
            <input
              autoFocus
              value={editValue}
              onChange={e => setEditValue(e.target.value)}
              onBlur={handleRenameCommit}
              onKeyDown={handleKeyDown}
              onClick={e => e.stopPropagation()}
              style={{
                fontFamily: "var(--mono)",
                fontSize: 14,
                fontWeight: 500,
                color: "var(--ink)",
                border: "none",
                borderBottom: "1px solid var(--ink)",
                outline: "none",
                background: "transparent",
                padding: 0,
                width: "100%",
                maxWidth: 360,
              }}
            />
          ) : (
            <span
              onDoubleClick={(e) => {
                e.stopPropagation()
                setEditValue(name)
                setEditing(true)
              }}
              style={{
                fontFamily: "var(--mono)",
                fontSize: 14,
                fontWeight: 500,
                color: "var(--ink)",
                cursor: "text",
              }}
            >
              {name}
            </span>
          )}
          <div style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: "var(--ink-faint)",
            marginTop: 3,
            letterSpacing: "0.04em",
          }}>
            {testSets.length} test set{testSets.length !== 1 ? "s" : ""} · last activity {formatDate(lastActivity)}
          </div>
        </div>
        <span style={{
          fontFamily: "var(--mono)",
          fontSize: 14,
          color: "var(--ink-faint)",
          transition: "transform 0.15s",
          display: "inline-block",
          transform: expanded ? "rotate(90deg)" : "rotate(0deg)",
          flexShrink: 0,
          marginLeft: 12,
        }}>
          &#9656;
        </span>
      </div>

      {/* Expanded body */}
      {expanded && (
        <div>
          {testSets.length === 0 ? (
            <div style={{
              borderTop: "1px solid var(--rule)",
              padding: "14px 20px 14px 36px",
              fontFamily: "var(--mono)",
              fontSize: 12,
              color: "var(--ink-faint)",
              fontStyle: "italic",
            }}>
              No test sets yet.
            </div>
          ) : (
            testSets.map(ts => (
              <div key={ts.id} style={{
                borderTop: "1px solid var(--rule)",
                padding: "10px 20px 10px 36px",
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
                    {formatDate(ts.created_at)} · {formatTime(ts.created_at)}
                  </span>
                  {quiz.doc_names && (
                    <div style={{
                      fontFamily: "var(--mono)",
                      fontSize: 10,
                      color: "var(--ink-faint)",
                      marginTop: 2,
                      letterSpacing: "0.04em",
                    }}>
                      Docs: {quiz.doc_names.join(", ")}
                    </div>
                  )}
                </div>
                <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                  <ScorePill
                    score={ts.best_attempt?.score}
                    total={ts.best_attempt?.total}
                  />
                  <button
                    onClick={(e) => { e.stopPropagation(); onSelectTestSet(ts.id) }}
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
                    View
                  </button>
                  <button
                    onClick={(e) => { e.stopPropagation(); onRetake(ts.id) }}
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
                    Retake
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  )
}

export default function QuizList({ quizzes, loading, onSelectTestSet, onRetake, onNewQuiz }) {
  if (loading) {
    return (
      <div>
        {[0, 1, 2].map(i => (
          <div key={i} style={{
            height: 60,
            background: "var(--paper-dark)",
            border: "1.5px solid var(--rule)",
            marginBottom: 12,
            animation: "pulse 1.5s ease-in-out infinite",
            animationDelay: `${i * 0.15}s`,
          }} />
        ))}
        <style>{`@keyframes pulse { 0%, 100% { opacity: 0.4; } 50% { opacity: 0.7; } }`}</style>
      </div>
    )
  }

  if (quizzes.length === 0) {
    return (
      <div style={{
        border: "1.5px dashed var(--rule-strong)",
        padding: "48px 24px",
        textAlign: "center",
        background: "white",
      }}>
        <p style={{
          fontFamily: "var(--mono)",
          fontSize: 12,
          color: "var(--ink-faint)",
          letterSpacing: "0.04em",
          marginBottom: 16,
        }}>
          No quizzes yet — generate your first quiz to see it here.
        </p>
        <button
          onClick={onNewQuiz}
          style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            background: "var(--ink)",
            border: "none",
            color: "white",
            padding: "8px 18px",
            cursor: "pointer",
            letterSpacing: "0.06em",
            textTransform: "uppercase",
          }}
        >
          Generate Quiz
        </button>
      </div>
    )
  }

  return (
    <div>
      {quizzes.map(quiz => (
        <QuizCard
          key={quiz.id}
          quiz={quiz}
          onSelectTestSet={onSelectTestSet}
          onRetake={onRetake}
        />
      ))}
    </div>
  )
}
