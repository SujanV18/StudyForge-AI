import { useState } from "react"

const TYPE_BADGE = {
  single_chunk:  { label: "Single-chunk",  color: "#1a4a8a", bg: "#e8f0fb" },
  multi_chunk:   { label: "Multi-chunk",   color: "#5a2d8a", bg: "#f0e8fb" },
  document_wide: { label: "Document-wide", color: "#7a5c00", bg: "#fdf6e3" },
  multi_select:  { label: "Multi-select",  color: "#1a5c3a", bg: "#edf7f1" },
}

/**
 * Format an answer for display in the results card.
 * answers: string[]  e.g. ["A"] or ["A", "C"]
 * options: { A: "...", B: "...", ... }
 */
function formatAnswers(answers, options) {
  if (!answers || answers.length === 0) return "(no answer)"
  return answers
    .slice()
    .sort()
    .map(l => `${l} — ${options[l] ?? "?"}`)
    .join(", ")
}

function QuestionCard({ r, i }) {
  const [sourceOpen, setSourceOpen] = useState(false)

  const badge = TYPE_BADGE[r.question_type] ?? {
    label: r.question_type,
    color: "var(--ink-faint)",
    bg: "var(--paper-dark)",
  }

  const isMultiSelect = r.question_type === "multi_select"

  // Normalise to arrays — handles both old single-answer shape and new list shape
  const userAnswers    = r.user_answers    ?? (r.user_answer    ? [r.user_answer]    : [])
  const correctAnswers = r.correct_answers ?? (r.correct_answer ? [r.correct_answer] : [])

  return (
    <div style={{
      border: "1.5px solid var(--ink)",
      background: "white",
      overflow: "hidden",
    }}>
      {/* Question header bar */}
      <div style={{
        display: "flex",
        alignItems: "flex-start",
        justifyContent: "space-between",
        gap: 16,
        padding: "16px 20px",
        borderLeft: `4px solid ${r.is_correct ? "var(--correct)" : "var(--wrong)"}`,
      }}>
        <div style={{ flex: 1 }}>
          <div style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            marginBottom: 6,
          }}>
            <div style={{
              fontFamily: "var(--mono)",
              fontSize: 10,
              color: "var(--ink-faint)",
              letterSpacing: "0.08em",
              textTransform: "uppercase",
            }}>
              Q{i + 1}
            </div>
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
          </div>
          <p style={{
            fontFamily: "var(--sans)",
            fontSize: 15,
            fontWeight: 500,
            lineHeight: 1.45,
            color: "var(--ink)",
          }}>
            {r.question}
          </p>
        </div>
        <span style={{
          fontFamily: "var(--mono)",
          fontSize: 16,
          flexShrink: 0,
          color: r.is_correct ? "var(--correct)" : "var(--wrong)",
          marginTop: 18,
        }}>
          {r.is_correct ? "✓" : "✗"}
        </span>
      </div>

      {/* Answer row */}
      <div style={{
        padding: "10px 20px 10px 24px",
        background: "var(--paper-dark)",
        borderTop: "1px solid var(--rule)",
        display: "flex",
        flexDirection: "column",
        gap: 8,
      }}>
        {/* Multi-select: show required count hint */}
        {isMultiSelect && (
          <div style={{
            fontFamily: "var(--mono)",
            fontSize: 10,
            color: "var(--ink-faint)",
            letterSpacing: "0.06em",
            textTransform: "uppercase",
            marginBottom: 2,
          }}>
            Required: all {correctAnswers.length} correct answers (exact match)
          </div>
        )}

        {/* User's answer */}
        <span style={{
          fontFamily: "var(--mono)",
          fontSize: 12,
          padding: "4px 10px",
          background: r.is_correct ? "var(--correct-bg)" : "var(--wrong-bg)",
          color: r.is_correct ? "var(--correct)" : "var(--wrong)",
          border: `1px solid ${r.is_correct ? "var(--correct)" : "var(--wrong)"}`,
          display: "inline-block",
        }}>
          Your answer{userAnswers.length > 1 ? "s" : ""}: {formatAnswers(userAnswers, r.options)}
        </span>

        {/* Correct answer — only shown when wrong */}
        {!r.is_correct && (
          <span style={{
            fontFamily: "var(--mono)",
            fontSize: 12,
            padding: "4px 10px",
            background: "var(--correct-bg)",
            color: "var(--correct)",
            border: "1px solid var(--correct)",
            display: "inline-block",
          }}>
            Correct answer{correctAnswers.length > 1 ? "s" : ""}: {formatAnswers(correctAnswers, r.options)}
          </span>
        )}
      </div>

      {/* Explanation */}
      <div style={{
        padding: "14px 20px 14px 24px",
        borderTop: "1px solid var(--rule)",
      }}>
        <div style={{
          fontFamily: "var(--mono)",
          fontSize: 10,
          letterSpacing: "0.1em",
          textTransform: "uppercase",
          color: "var(--ink-faint)",
          marginBottom: 6,
        }}>
          Explanation
        </div>
        <p style={{
          fontFamily: "var(--sans)",
          fontSize: 14,
          lineHeight: 1.6,
          color: "var(--ink)",
        }}>
          {r.explanation}
        </p>
      </div>

      {/* Citations */}
      {r.citations && r.citations.length > 0 && (
        <div style={{
          padding: "10px 20px 14px 24px",
          borderTop: "1px solid var(--rule)",
          background: "var(--paper-dark)",
        }}>
          <div style={{
            fontFamily: "var(--mono)",
            fontSize: 10,
            letterSpacing: "0.1em",
            textTransform: "uppercase",
            color: "var(--ink-faint)",
            marginBottom: 8,
          }}>
            Source
          </div>
          {r.citations.map((c, ci) => (
            <div
              key={ci}
              style={{
                borderLeft: "3px solid var(--rule-strong)",
                paddingLeft: 12,
                fontFamily: "var(--mono)",
                fontSize: 12,
                color: "var(--ink-light)",
                fontStyle: "italic",
                lineHeight: 1.55,
                marginBottom: 6,
              }}
            >
              "{c.supporting_text}"
            </div>
          ))}
        </div>
      )}

      {/* Source material — collapsible */}
      {r.source_chunks && r.source_chunks.length > 0 && (
        <div style={{ borderTop: "1px solid var(--rule)" }}>
          <button
            onClick={() => setSourceOpen(o => !o)}
            style={{
              width: "100%",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              padding: "10px 20px 10px 24px",
              background: "none",
              border: "none",
              cursor: "pointer",
              fontFamily: "var(--mono)",
              fontSize: 10,
              letterSpacing: "0.1em",
              textTransform: "uppercase",
              color: "var(--ink-faint)",
            }}
          >
            <span>
              Source Material · {r.source_chunks.length} chunk{r.source_chunks.length > 1 ? "s" : ""}
            </span>
            <span style={{
              fontSize: 12,
              transition: "transform 0.15s",
              display: "inline-block",
              transform: sourceOpen ? "rotate(180deg)" : "rotate(0deg)",
            }}>
              ▾
            </span>
          </button>

          {sourceOpen && (
            <div style={{
              padding: "0 20px 16px 24px",
              display: "flex",
              flexDirection: "column",
              gap: 10,
            }}>
              {r.source_chunks.map((chunk, ci) => (
                <div key={chunk.chunk_id}>
                  <div style={{
                    fontFamily: "var(--mono)",
                    fontSize: 9,
                    letterSpacing: "0.08em",
                    textTransform: "uppercase",
                    color: "var(--ink-faint)",
                    marginBottom: 4,
                  }}>
                    Chunk {ci + 1} · {chunk.chunk_id}
                  </div>
                  <div style={{
                    fontFamily: "var(--mono)",
                    fontSize: 12,
                    lineHeight: 1.6,
                    color: "var(--ink-light)",
                    background: "var(--paper-dark)",
                    border: "1px solid var(--rule)",
                    padding: "10px 12px",
                    whiteSpace: "pre-wrap",
                  }}>
                    {chunk.text}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export default function ResultsPanel({ result, onRestart, onNewQuiz, onRetake }) {
  const { score, total, percentage, results } = result

  const grade =
    percentage >= 90 ? { label: "Distinction", color: "var(--correct)" } :
    percentage >= 70 ? { label: "Pass",         color: "#1a4a8a" } :
    percentage >= 50 ? { label: "Borderline",   color: "#7a5c00" } :
                       { label: "Fail",          color: "var(--wrong)" }

  return (
    <div className="fade-in">
      {/* Score header */}
      <div style={{
        border: "1.5px solid var(--ink)",
        background: "white",
        padding: "36px 40px",
        marginBottom: 20,
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        gap: 24,
        flexWrap: "wrap",
      }}>
        <div>
          <p style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: "var(--ink-faint)",
            letterSpacing: "0.1em",
            textTransform: "uppercase",
            marginBottom: 8,
          }}>
            Final Score
          </p>
          <div style={{ display: "flex", alignItems: "baseline", gap: 16 }}>
            <span style={{
              fontFamily: "var(--serif)",
              fontSize: 72,
              fontWeight: 900,
              lineHeight: 1,
              color: grade.color,
              letterSpacing: "-0.03em",
            }}>
              {percentage}%
            </span>
            <div>
              <div style={{
                fontFamily: "var(--mono)",
                fontSize: 13,
                color: "var(--ink)",
                marginBottom: 4,
              }}>
                {score} / {total} correct
              </div>
              <div style={{
                fontFamily: "var(--mono)",
                fontSize: 11,
                color: grade.color,
                letterSpacing: "0.08em",
                textTransform: "uppercase",
                fontWeight: 500,
              }}>
                {grade.label}
              </div>
            </div>
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <button
            onClick={onNewQuiz}
            style={{
              fontFamily: "var(--mono)",
              fontSize: 12,
              padding: "10px 20px",
              background: "var(--ink)",
              color: "white",
              border: "none",
              cursor: "pointer",
              letterSpacing: "0.06em",
              textTransform: "uppercase",
              whiteSpace: "nowrap",
            }}
          >
            New Quiz from Same Doc
          </button>
          <button
            onClick={onRetake}
            style={{
              fontFamily: "var(--mono)",
              fontSize: 12,
              padding: "10px 20px",
              background: "none",
              color: "var(--ink-light)",
              border: "1px solid var(--rule-strong)",
              cursor: "pointer",
              letterSpacing: "0.06em",
              textTransform: "uppercase",
              whiteSpace: "nowrap",
            }}
          >
            Retake This Quiz
          </button>
          <button
            onClick={onRestart}
            style={{
              fontFamily: "var(--mono)",
              fontSize: 12,
              padding: "10px 20px",
              background: "none",
              color: "var(--ink-light)",
              border: "1px solid var(--rule-strong)",
              cursor: "pointer",
              letterSpacing: "0.06em",
              textTransform: "uppercase",
            }}
          >
            ← Back to Library
          </button>
        </div>
      </div>

      {/* Per-question breakdown */}
      <div style={{
        fontFamily: "var(--mono)",
        fontSize: 11,
        color: "var(--ink-faint)",
        letterSpacing: "0.1em",
        textTransform: "uppercase",
        marginBottom: 12,
        paddingLeft: 4,
      }}>
        Question Breakdown
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {results.map((r, i) => (
          <QuestionCard key={r.question_id} r={r} i={i} />
        ))}
      </div>
    </div>
  )
}
