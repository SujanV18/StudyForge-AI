import { useState, useRef, useEffect, useCallback } from "react"
import { getDocumentFileUrl } from "../api"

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

function formatDateTime(iso) {
  if (!iso) return "—"
  return `${formatDate(iso)} · ${formatTime(iso)}`
}

const TYPE_BADGE = {
  single_chunk:  { label: "Single-chunk",  color: "#1a4a8a", bg: "#e8f0fb" },
  multi_chunk:   { label: "Multi-chunk",   color: "#5a2d8a", bg: "#f0e8fb" },
  document_wide: { label: "Document-wide", color: "#7a5c00", bg: "#fdf6e3" },
  multi_select:  { label: "Multi-select",  color: "#1a5c3a", bg: "#edf7f1" },
}

const TYPE_LABELS = {
  single_chunk:  "Single-chunk",
  multi_chunk:   "Multi-chunk",
  document_wide: "Document-wide",
  multi_select:  "Multi-select",
}

function ScorePill({ score, total }) {
  if (score == null || total == null) return null
  const pct = Math.round((score / total) * 100)
  const color = pct >= 70 ? "var(--correct)" : pct >= 40 ? "#7a5c00" : "var(--wrong)"
  const bg = pct >= 70 ? "var(--correct-bg)" : pct >= 40 ? "#fef9e7" : "var(--wrong-bg)"
  return (
    <span style={{
      fontFamily: "var(--mono)",
      fontSize: 12,
      color,
      background: bg,
      border: `1px solid ${color}`,
      padding: "2px 10px",
      letterSpacing: "0.04em",
    }}>
      {score}/{total} · {pct}%
    </span>
  )
}

// ── Question card ─────────────────────────────────────────────────────────────

function QuestionCard({ q, index, showAnswers }) {
  const badge = TYPE_BADGE[q.question_type] ?? { label: q.question_type, color: "var(--ink-faint)", bg: "var(--paper-dark)" }
  const isMultiSelect = q.question_type === "multi_select"

  return (
    <div style={{
      border: "1.5px solid var(--ink)",
      background: "white",
      overflow: "hidden",
    }}>
      {/* Header */}
      <div style={{
        display: "flex",
        alignItems: "flex-start",
        justifyContent: "space-between",
        gap: 12,
        padding: "14px 20px",
      }}>
        <div style={{ flex: 1 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 6 }}>
            <span style={{
              fontFamily: "var(--mono)",
              fontSize: 10,
              color: "var(--ink-faint)",
              letterSpacing: "0.08em",
              textTransform: "uppercase",
            }}>
              Q{index + 1}
            </span>
            <span style={{
              fontFamily: "var(--mono)",
              fontSize: 9,
              letterSpacing: "0.08em",
              textTransform: "uppercase",
              padding: "2px 7px",
              background: badge.bg,
              color: badge.color,
              border: `1px solid ${badge.color}`,
              fontWeight: 600,
            }}>
              {badge.label}
            </span>
            {isMultiSelect && (
              <span style={{
                fontFamily: "var(--mono)",
                fontSize: 9,
                color: "var(--ink-faint)",
                letterSpacing: "0.06em",
              }}>
                select all that apply
              </span>
            )}
          </div>
          <p style={{
            fontFamily: "var(--sans)",
            fontSize: 15,
            fontWeight: 500,
            lineHeight: 1.5,
            color: "var(--ink)",
          }}>
            {q.question}
          </p>
        </div>
      </div>

      <div style={{ borderTop: "1px solid var(--rule)", padding: "10px 20px", background: "var(--paper-dark)" }}>
        <div style={{ fontFamily: "var(--mono)", fontSize: 10, color: q.review_status === "supported" ? "var(--correct)" : "var(--wrong)", textTransform: "uppercase" }}>
          {q.review_status === "supported" ? "Passed Accuracy Reviewer source check" : "Source review not recorded"}
        </div>
        {q.review_result?.reason && <p style={{ fontFamily: "var(--sans)", fontSize: 12, color: "var(--ink-light)" }}>{q.review_result.reason}</p>}
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          {(q.source_chunks || []).map(source => {
            const label = `${source.document_name} · p.${source.page_number}`
            return /\.pdf$/i.test(source.document_name) ? (
              <a key={source.chunk_id} href={`${getDocumentFileUrl(source.document_id)}#page=${source.page_number}`} target="_blank" rel="noreferrer" title={`Source chunk ${source.chunk_id}`} style={{ fontFamily: "var(--sans)", fontSize: 12 }}>{label}</a>
            ) : <span key={source.chunk_id} title={`Source chunk ${source.chunk_id}`} style={{ fontFamily: "var(--sans)", fontSize: 12 }}>{label}</span>
          })}
        </div>
      </div>

      {/* Options */}
      <div style={{
        borderTop: "1px solid var(--rule)",
        padding: "12px 20px",
        display: "flex",
        flexDirection: "column",
        gap: 7,
      }}>
        {Object.entries(q.options).map(([letter, text]) => {
          const isCorrect = showAnswers && q.correct_answers.includes(letter)
          return (
            <div
              key={letter}
              style={{
                display: "flex",
                alignItems: "flex-start",
                gap: 12,
                padding: "8px 12px",
                background: isCorrect ? "var(--correct-bg)" : "var(--paper-dark)",
                border: `1px solid ${isCorrect ? "var(--correct)" : "var(--rule)"}`,
              }}
            >
              <span style={{
                fontFamily: "var(--mono)",
                fontSize: 12,
                fontWeight: 600,
                color: isCorrect ? "var(--correct)" : "var(--ink-faint)",
                minWidth: 16,
                lineHeight: "1.55",
              }}>
                {letter}
              </span>
              <span style={{
                fontFamily: "var(--sans)",
                fontSize: 13,
                lineHeight: 1.55,
                color: isCorrect ? "var(--correct)" : "var(--ink)",
              }}>
                {text}
              </span>
              {isCorrect && (
                <span style={{
                  fontFamily: "var(--mono)",
                  fontSize: 11,
                  color: "var(--correct)",
                  marginLeft: "auto",
                  flexShrink: 0,
                }}>
                  ✓
                </span>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}

// ── Attempt row ───────────────────────────────────────────────────────────────

function AttemptRow({ attempt, index, questions }) {
  const [expanded, setExpanded] = useState(false)

  // Build a lookup from question_index → question for answer display
  const questionMap = Object.fromEntries(questions.map(q => [q.question_id, q]))

  return (
    <div style={{
      border: "1.5px solid var(--ink)",
      background: "white",
      overflow: "hidden",
    }}>
      {/* Summary row */}
      <button
        onClick={() => setExpanded(e => !e)}
        style={{
          width: "100%",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          padding: "12px 20px",
          background: "none",
          border: "none",
          cursor: "pointer",
          gap: 16,
          textAlign: "left",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          <span style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: "var(--ink-faint)",
            letterSpacing: "0.06em",
            textTransform: "uppercase",
          }}>
            Attempt {index + 1}
          </span>
          <ScorePill score={attempt.score} total={attempt.total} />
          <span style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: "var(--ink-faint)",
          }}>
            {formatDateTime(attempt.completed_at)}
          </span>
        </div>
        <span style={{
          fontFamily: "var(--mono)",
          fontSize: 12,
          color: "var(--ink-faint)",
          transition: "transform 0.15s",
          display: "inline-block",
          transform: expanded ? "rotate(180deg)" : "rotate(0deg)",
        }}>
          ▾
        </span>
      </button>

      {/* Per-question breakdown */}
      {expanded && attempt.answers && attempt.answers.length > 0 && (
        <div style={{ borderTop: "1px solid var(--rule)" }}>
          {attempt.answers.map((ans, i) => {
            const q = questionMap[ans.question_index]
            return (
              <div
                key={i}
                style={{
                  padding: "10px 20px",
                  borderBottom: "1px solid var(--rule)",
                  borderLeft: `3px solid ${ans.is_correct ? "var(--correct)" : "var(--wrong)"}`,
                  display: "flex",
                  alignItems: "flex-start",
                  gap: 12,
                }}
              >
                {/* Q index + correctness */}
                <div style={{ minWidth: 28, paddingTop: 2 }}>
                  <span style={{
                    fontFamily: "var(--mono)",
                    fontSize: 11,
                    color: ans.is_correct ? "var(--correct)" : "var(--wrong)",
                  }}>
                    {ans.is_correct ? "✓" : "✗"}
                  </span>
                </div>

                <div style={{ flex: 1, minWidth: 0 }}>
                  {/* Question text */}
                  <p style={{
                    fontFamily: "var(--sans)",
                    fontSize: 13,
                    fontWeight: 500,
                    color: "var(--ink)",
                    lineHeight: 1.4,
                    marginBottom: 6,
                  }}>
                    Q{ans.question_index + 1}. {ans.question}
                  </p>

                  {/* Answer pills */}
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    <span style={{
                      fontFamily: "var(--mono)",
                      fontSize: 11,
                      padding: "2px 8px",
                      background: ans.is_correct ? "var(--correct-bg)" : "var(--wrong-bg)",
                      color: ans.is_correct ? "var(--correct)" : "var(--wrong)",
                      border: `1px solid ${ans.is_correct ? "var(--correct)" : "var(--wrong)"}`,
                    }}>
                      Your answer{ans.user_answers.length > 1 ? "s" : ""}: {ans.user_answers.sort().join(", ")}
                      {q && " — " + ans.user_answers.sort().map(l => q.options[l] ?? l).join(", ")}
                    </span>
                    {!ans.is_correct && (
                      <span style={{
                        fontFamily: "var(--mono)",
                        fontSize: 11,
                        padding: "2px 8px",
                        background: "var(--correct-bg)",
                        color: "var(--correct)",
                        border: "1px solid var(--correct)",
                      }}>
                        Correct: {ans.correct_answers.sort().join(", ")}
                        {q && " — " + ans.correct_answers.sort().map(l => q.options[l] ?? l).join(", ")}
                      </span>
                    )}
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}

      {expanded && (!attempt.answers || attempt.answers.length === 0) && (
        <div style={{
          padding: "12px 20px",
          borderTop: "1px solid var(--rule)",
          fontFamily: "var(--mono)",
          fontSize: 12,
          color: "var(--ink-faint)",
          fontStyle: "italic",
        }}>
          No answer data available for this attempt.
        </div>
      )}
    </div>
  )
}

// ── Main page ─────────────────────────────────────────────────────────────────

export default function TestSetPage({ data, onRetake, onBack }) {
  const [showAnswers, setShowAnswers] = useState(false)
  const [activeTab, setActiveTab] = useState("questions")
  const [prevTab, setPrevTab] = useState(null)
  const [isAnimating, setIsAnimating] = useState(false)
  const animTimer = useRef(null)
  const { test_set, document: doc, questions, attempts, document_names } = data

  // Parse mix_config into human-readable rows, skipping zeroes
  const mixEntries = Object.entries(test_set.mix_config)
    .filter(([, v]) => v > 0)
    .map(([k, v]) => ({
      label: TYPE_LABELS[k] ?? k,
      count: Math.round(v * test_set.n_questions),
      color: TYPE_BADGE[k]?.color ?? "var(--ink-faint)",
    }))

  const sourceNames = document_names && document_names.length > 0
    ? document_names
    : doc ? [doc.filename] : []

  // Tab switch with animation
  const handleTabClick = useCallback((newTab) => {
    if (newTab === activeTab || isAnimating) return
    setPrevTab(activeTab)
    setActiveTab(newTab)
    setIsAnimating(true)

    if (animTimer.current) clearTimeout(animTimer.current)
    animTimer.current = setTimeout(() => {
      setIsAnimating(false)
      setPrevTab(null)
    }, 320)
  }, [activeTab, isAnimating])

  useEffect(() => {
    return () => { if (animTimer.current) clearTimeout(animTimer.current) }
  }, [])

  // Tab content renderers
  const questionsContent = (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, padding: 24 }}>
      {questions.map((q, i) => (
        <QuestionCard key={q.question_id} q={q} index={i} showAnswers={showAnswers} />
      ))}
    </div>
  )

  const attemptsContent = (
    <div style={{ padding: 24 }}>
      {attempts.length === 0 ? (
        <div style={{
          border: "1.5px dashed var(--rule-strong)",
          padding: "28px 20px",
          textAlign: "center",
          background: "white",
          fontFamily: "var(--mono)",
          fontSize: 12,
          color: "var(--ink-faint)",
          fontStyle: "italic",
        }}>
          No attempts yet. Take the quiz to see your history here.
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {attempts.map((attempt, i) => (
            <AttemptRow
              key={attempt.id}
              attempt={attempt}
              index={i}
              questions={questions}
            />
          ))}
        </div>
      )}
    </div>
  )

  const contentForTab = (tab) => tab === "questions" ? questionsContent : attemptsContent

  // Shared tab button style
  const tabStyle = (isActive) => ({
    fontFamily: "var(--mono)",
    fontSize: 11,
    letterSpacing: "0.08em",
    textTransform: "uppercase",
    padding: "8px 20px",
    cursor: isActive ? "default" : "pointer",
    background: isActive ? "white" : "var(--paper-dark)",
    border: "1.5px solid var(--ink)",
    borderBottom: isActive ? "1.5px solid white" : "1.5px solid var(--ink)",
    color: isActive ? "var(--ink)" : "var(--ink-faint)",
    fontWeight: isActive ? 500 : 400,
    position: "relative",
    zIndex: isActive ? 2 : 1,
    marginRight: -2,
    transition: "color 0.15s",
  })

  return (
    <div className="fade-in">
      {/* Page header */}
      <div style={{
        display: "flex",
        alignItems: "flex-end",
        justifyContent: "space-between",
        marginBottom: 32,
        paddingBottom: 20,
        borderBottom: "1.5px solid var(--ink)",
      }}>
        <h2 style={{
          fontFamily: "var(--serif)",
          fontSize: 22,
          fontWeight: 900,
          letterSpacing: "-0.03em",
          lineHeight: 1,
        }}>
          Test Set
        </h2>
      </div>

      {/* Two-column grid */}
      <div style={{
        display: "grid",
        gridTemplateColumns: "280px 1fr",
        gap: 32,
        alignItems: "start",
      }}>
        {/* ── Left card: metadata ──────────────────────────────────────────── */}
        <div style={{
          border: "1.5px solid var(--ink)",
          background: "white",
          padding: 24,
        }}>
          {/* Sources */}
          <div style={{ marginBottom: 16 }}>
            <div style={{
              fontFamily: "var(--mono)",
              fontSize: 9,
              color: "var(--ink-faint)",
              letterSpacing: "0.1em",
              textTransform: "uppercase",
              marginBottom: 4,
            }}>
              Sources
            </div>
            {sourceNames.map((name, i) => (
              <div
                key={i}
                title={name}
                style={{
                  fontFamily: "var(--mono)",
                  fontSize: 12,
                  color: "var(--ink)",
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                  lineHeight: 1.5,
                }}
              >
                {name}
              </div>
            ))}
          </div>

          {/* Questions count */}
          <div style={{ marginBottom: 16 }}>
            <div style={{
              fontFamily: "var(--mono)",
              fontSize: 9,
              color: "var(--ink-faint)",
              letterSpacing: "0.1em",
              textTransform: "uppercase",
              marginBottom: 4,
            }}>
              Questions
            </div>
            <div style={{ fontFamily: "var(--mono)", fontSize: 13, color: "var(--ink)" }}>
              {test_set.n_questions}
            </div>
          </div>

          {/* Created date */}
          <div style={{ marginBottom: 16 }}>
            <div style={{
              fontFamily: "var(--mono)",
              fontSize: 9,
              color: "var(--ink-faint)",
              letterSpacing: "0.1em",
              textTransform: "uppercase",
              marginBottom: 4,
            }}>
              Created
            </div>
            <div style={{ fontFamily: "var(--mono)", fontSize: 13, color: "var(--ink)" }}>
              {formatDate(test_set.created_at)}
            </div>
          </div>

          {/* Mix breakdown */}
          {mixEntries.length > 0 && (
            <div style={{ marginBottom: 20 }}>
              <div style={{
                fontFamily: "var(--mono)",
                fontSize: 9,
                color: "var(--ink-faint)",
                letterSpacing: "0.1em",
                textTransform: "uppercase",
                marginBottom: 6,
              }}>
                Mix
              </div>
              {mixEntries.map((entry, i) => (
                <div key={i} style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                  marginBottom: 4,
                }}>
                  <span style={{
                    width: 6,
                    height: 6,
                    borderRadius: "50%",
                    background: entry.color,
                    flexShrink: 0,
                  }} />
                  <span style={{
                    fontFamily: "var(--mono)",
                    fontSize: 12,
                    color: "var(--ink)",
                  }}>
                    {entry.label} · {entry.count}
                  </span>
                </div>
              ))}
            </div>
          )}

          {/* Divider + Retake */}
          <div style={{
            borderTop: "1px solid var(--rule)",
            paddingTop: 20,
          }}>
            <button
              onClick={onRetake}
              style={{
                width: "100%",
                fontFamily: "var(--mono)",
                fontSize: 11,
                background: "var(--ink)",
                border: "none",
                color: "white",
                padding: "10px 0",
                cursor: "pointer",
                letterSpacing: "0.06em",
                textTransform: "uppercase",
                fontWeight: 500,
                transition: "opacity 0.1s",
              }}
              onMouseEnter={e => e.currentTarget.style.opacity = "0.85"}
              onMouseLeave={e => e.currentTarget.style.opacity = "1"}
            >
              Retake
            </button>
          </div>
        </div>

        {/* ── Right: folder panel ──────────────────────────────────────────── */}
        <div>
          {/* Tab strip */}
          <div style={{
            display: "flex",
            alignItems: "flex-end",
          }}>
            <button
              onClick={() => handleTabClick("questions")}
              style={tabStyle(activeTab === "questions")}
              disabled={isAnimating}
            >
              Questions
            </button>
            <button
              onClick={() => handleTabClick("attempts")}
              style={tabStyle(activeTab === "attempts")}
              disabled={isAnimating}
            >
              Attempt History
            </button>

            {/* Reveal Answers — only on questions tab */}
            {activeTab === "questions" && (
              <button
                onClick={() => setShowAnswers(s => !s)}
                style={{
                  marginLeft: "auto",
                  fontFamily: "var(--mono)",
                  fontSize: 11,
                  background: showAnswers ? "var(--ink)" : "none",
                  border: "1px solid var(--rule-strong)",
                  color: showAnswers ? "white" : "var(--ink-light)",
                  padding: "7px 14px",
                  cursor: "pointer",
                  letterSpacing: "0.05em",
                  textTransform: "uppercase",
                  transition: "all 0.15s",
                  alignSelf: "center",
                }}
              >
                {showAnswers ? "Hide Answers" : "Reveal Answers"}
              </button>
            )}
          </div>

          {/* Folder content */}
          <div style={{
            border: "1.5px solid var(--ink)",
            background: "white",
            position: "relative",
            overflow: "hidden",
            marginTop: -2,
          }}>
            {/* Active panel — static position, defines container height */}
            <div
              key={activeTab}
              style={{
                position: "relative",
                zIndex: 2,
                transition: "transform 280ms ease-out, opacity 280ms ease-out",
                transform: isAnimating ? "translateY(0)" : "translateY(0)",
                opacity: 1,
                animation: isAnimating ? "folderSlideIn 280ms ease-out" : "none",
              }}
            >
              {contentForTab(activeTab)}
            </div>

            {/* Outgoing panel — absolute, fading out */}
            {isAnimating && prevTab && (
              <div style={{
                position: "absolute",
                top: 0,
                left: 0,
                right: 0,
                zIndex: 1,
                opacity: 0,
                transition: "opacity 200ms ease-in 80ms",
                pointerEvents: "none",
              }}>
                {contentForTab(prevTab)}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Animation keyframes */}
      <style>{`
        @keyframes folderSlideIn {
          from { transform: translateY(-30px); opacity: 0; }
          to   { transform: translateY(0); opacity: 1; }
        }
      `}</style>
    </div>
  )
}
