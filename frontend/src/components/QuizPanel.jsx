import { useState, useEffect } from "react"
import { gradeQuiz } from "../api"

const TYPE_BADGE_COLORS = {
  single_chunk:  { bg: "#f5f5f5",  color: "#666" },
  multi_chunk:   { bg: "#f0f4ff",  color: "#334" },
  document_wide: { bg: "#fff8f0",  color: "#442" },
  multi_select:  { bg: "#f0fff4",  color: "#1a5c3a" },
}

const TYPE_LABELS = {
  single_chunk:  "Single-chunk",
  multi_chunk:   "Multi-chunk",
  document_wide: "Document-wide",
  multi_select:  "Multi-select",
}

export default function QuizPanel({ testSetId, questions: rawQuestions, onComplete }) {
  const [questions] = useState(() => [...rawQuestions].sort(() => Math.random() - 0.5))
  const [current, setCurrent] = useState(0)
  // answers: { [question_id]: string[] }  — always arrays
  const [answers, setAnswers] = useState({})
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [showUnansweredWarning, setShowUnansweredWarning] = useState(false)
  const [gradingDots, setGradingDots] = useState("")

  const question      = questions[current]
  const totalQuestions = questions.length
  const isLast        = current === totalQuestions - 1
  const isMultiSelect = question.question_type === "multi_select"

  // Current selections for this question (array)
  const currentSelections = answers[question.question_id] ?? []

  // A question is "answered" when:
  //   single-answer: at least 1 selection
  //   multi-select:  at least 2 selections
  function isAnswered(q) {
    const sel = answers[q.question_id] ?? []
    return q.question_type === "multi_select" ? sel.length >= 2 : sel.length >= 1
  }

  const answeredCount  = questions.filter(isAnswered).length
  const progressPct    = (answeredCount / totalQuestions) * 100
  const currentAnswered = isAnswered(question)
  const allAnswered = questions.every(q => (answers[q.question_id] ?? []).length > 0)

  // ── Selection handlers ──────────────────────────────────────────────────────

  function handleSelect(letter) {
    if (isMultiSelect) {
      // Toggle
      setAnswers(prev => {
        const current = prev[question.question_id] ?? []
        const next = current.includes(letter)
          ? current.filter(l => l !== letter)
          : [...current, letter]
        return { ...prev, [question.question_id]: next }
      })
    } else {
      // Replace
      setAnswers(prev => ({ ...prev, [question.question_id]: [letter] }))
    }
    setShowUnansweredWarning(false)
  }

  function handleNext() {
    if (current < totalQuestions - 1) setCurrent(c => c + 1)
  }

  function handleBack() {
    if (current > 0) setCurrent(c => c - 1)
  }

  // ── Keyboard shortcuts ──────────────────────────────────────────────────────

  useEffect(() => {
    function onKey(e) {
      if (e.key === "ArrowRight") { handleNext(); return }
      if (e.key === "ArrowLeft")  { handleBack(); return }

      const letters = ["a", "b", "c", "d"]
      const idx = letters.indexOf(e.key.toLowerCase())
      if (idx !== -1) {
        const letter = ["A", "B", "C", "D"][idx]
        if (Object.keys(question.options).includes(letter)) handleSelect(letter)
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [current, question, answers])

  // ── Grading dots animation ──────────────────────────────────────────────────
  useEffect(() => {
    if (!loading) { setGradingDots(""); return }
    const t = setInterval(() => setGradingDots(d => d.length >= 3 ? "" : d + "."), 400)
    return () => clearInterval(t)
  }, [loading])

  // ── Submit ──────────────────────────────────────────────────────────────────

  async function handleSubmit() {
    if (!allAnswered) {
      setShowUnansweredWarning(true)
      const firstUnanswered = questions.find(q => (answers[q.question_id] ?? []).length === 0)
      if (firstUnanswered) {
        const el = document.getElementById(`question-${firstUnanswered.question_id}`)
        if (el) el.scrollIntoView({ behavior: "smooth", block: "center" })
      }
      return
    }
    setShowUnansweredWarning(false)
    setLoading(true)
    setError(null)
    const formattedAnswers = questions.map(q => ({
      question_id:  q.question_id,
      user_answers: answers[q.question_id] ?? (
        // Unanswered fallback: send first option so backend doesn't reject
        // This mirrors prior behaviour of defaulting to "A"
        [Object.keys(q.options)[0]]
      ),
    }))
    try {
      const result = await gradeQuiz(testSetId, formattedAnswers)
      onComplete(result)
    } catch (err) {
      setError(err.response?.data?.detail || "Grading failed.")
      setLoading(false)
    }
  }

  // ── Render ──────────────────────────────────────────────────────────────────

  const badgeStyle = TYPE_BADGE_COLORS[question.question_type] ?? { bg: "#f5f5f5", color: "#666" }

  return (
    <div className="fade-in">
      {/* Progress bar */}
      <div style={{
        height: 3,
        background: "var(--rule)",
        marginBottom: 32,
        position: "relative",
      }}>
        <div style={{
          position: "absolute",
          left: 0, top: 0, bottom: 0,
          width: `${progressPct}%`,
          background: "var(--ink)",
          transition: "width 0.3s ease",
        }} />
      </div>

      {/* Question counter */}
      <div style={{
        display: "flex",
        justifyContent: "space-between",
        alignItems: "center",
        marginBottom: 24,
      }}>
        <span style={{
          fontFamily: "var(--mono)",
          fontSize: 12,
          color: "var(--ink-faint)",
          letterSpacing: "0.06em",
        }}>
          {current + 1} / {totalQuestions}
        </span>

        {/* Type badge */}
        <span style={{
          fontFamily: "var(--mono)",
          fontSize: 10,
          letterSpacing: "0.08em",
          textTransform: "uppercase",
          padding: "3px 8px",
          background: badgeStyle.bg,
          color: badgeStyle.color,
          border: `1px solid ${badgeStyle.color}30`,
        }}>
          {TYPE_LABELS[question.question_type] ?? question.question_type}
        </span>
      </div>

      {/* Question card */}
      <div
        id={`question-${question.question_id}`}
        style={{
          border: "1.5px solid var(--ink)",
          background: "white",
          padding: "32px 36px",
          marginBottom: 20,
        }}
      >
        {/* Multi-select instruction */}
        {isMultiSelect && (
          <div style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: "#1a5c3a",
            background: "#f0fff4",
            border: "1px solid #1a5c3a40",
            padding: "6px 10px",
            marginBottom: 20,
            letterSpacing: "0.06em",
            textTransform: "uppercase",
          }}>
            Select all that apply
          </div>
        )}

        {/* Question text */}
        <p style={{
          fontFamily: "var(--sans)",
          fontSize: 17,
          lineHeight: 1.6,
          fontWeight: 500,
          marginBottom: 28,
          color: "var(--ink)",
        }}>
          {question.question}
        </p>

        {/* Options */}
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {Object.entries(question.options).map(([letter, text]) => {
            const isSelected = currentSelections.includes(letter)
            return (
              <button
                key={letter}
                onClick={() => handleSelect(letter)}
                style={{
                  display: "flex",
                  alignItems: "flex-start",
                  gap: 14,
                  padding: "12px 16px",
                  background: isSelected ? "var(--ink)" : "var(--paper)",
                  border: isSelected
                    ? "1.5px solid var(--ink)"
                    : "1.5px solid var(--rule-strong)",
                  cursor: "pointer",
                  textAlign: "left",
                  transition: "all 0.1s ease",
                  width: "100%",
                }}
              >
                {/* Letter indicator — checkbox style for multi-select, plain for single */}
                <span style={{
                  fontFamily: "var(--mono)",
                  fontSize: 12,
                  fontWeight: 600,
                  color: isSelected ? "white" : "var(--ink-faint)",
                  minWidth: 20,
                  lineHeight: "1.6",
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                }}>
                  {isMultiSelect && (
                    <span style={{
                      display: "inline-block",
                      width: 14,
                      height: 14,
                      border: `1.5px solid ${isSelected ? "white" : "var(--ink-faint)"}`,
                      background: isSelected ? "white" : "transparent",
                      flexShrink: 0,
                      position: "relative",
                      top: 1,
                    }}>
                      {isSelected && (
                        <span style={{
                          position: "absolute",
                          inset: 0,
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "center",
                          fontSize: 10,
                          color: "var(--ink)",
                          fontWeight: 700,
                          lineHeight: 1,
                        }}>✓</span>
                      )}
                    </span>
                  )}
                  {letter}
                </span>

                <span style={{
                  fontFamily: "var(--sans)",
                  fontSize: 14,
                  lineHeight: 1.5,
                  color: isSelected ? "white" : "var(--ink)",
                }}>
                  {text}
                </span>
              </button>
            )
          })}
        </div>

        {/* Multi-select selection count hint */}
        {isMultiSelect && (
          <div style={{
            marginTop: 14,
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: currentSelections.length >= 2 ? "var(--correct)" : "var(--ink-faint)",
            letterSpacing: "0.04em",
          }}>
            {currentSelections.length === 0
              ? "No selections"
              : `${currentSelections.length} selected: ${currentSelections.sort().join(", ")}`}
          </div>
        )}
      </div>

      {showUnansweredWarning && (
        <div style={{
          border: "1px solid var(--wrong)",
          background: "var(--wrong-bg)",
          padding: "10px 14px",
          marginBottom: 12,
          fontFamily: "var(--mono)",
          fontSize: 12,
          color: "var(--wrong)",
          letterSpacing: "0.03em",
        }}>
          Answer all questions before submitting.
        </div>
      )}

      {/* Navigation */}
      <div style={{
        display: "flex",
        justifyContent: "space-between",
        alignItems: "center",
        gap: 12,
      }}>
        <button
          onClick={handleBack}
          disabled={current === 0}
          style={{
            fontFamily: "var(--mono)",
            fontSize: 12,
            padding: "10px 20px",
            background: "none",
            border: "1.5px solid var(--rule-strong)",
            color: current === 0 ? "var(--rule-strong)" : "var(--ink)",
            cursor: current === 0 ? "not-allowed" : "pointer",
            letterSpacing: "0.06em",
            textTransform: "uppercase",
          }}
        >
          ← Back
        </button>

        <span style={{
          fontFamily: "var(--mono)",
          fontSize: 11,
          color: "var(--ink-faint)",
          letterSpacing: "0.04em",
        }}>
          {answeredCount}/{totalQuestions} answered
        </span>

        {isLast ? (
          <button
            onClick={handleSubmit}
            disabled={loading || !allAnswered}
            style={{
              fontFamily: "var(--mono)",
              fontSize: 12,
              padding: "10px 24px",
              background: loading || !allAnswered ? "var(--rule-strong)" : "var(--ink)",
              color: "white",
              border: "none",
              cursor: loading || !allAnswered ? "not-allowed" : "pointer",
              letterSpacing: "0.06em",
              textTransform: "uppercase",
            }}
          >
            {loading ? `Grading${gradingDots}` : "Submit Quiz"}
          </button>
        ) : (
          <button
            onClick={handleNext}
            style={{
              fontFamily: "var(--mono)",
              fontSize: 12,
              padding: "10px 20px",
              background: "none",
              border: "1.5px solid var(--rule-strong)",
              color: "var(--ink)",
              cursor: "pointer",
              letterSpacing: "0.06em",
              textTransform: "uppercase",
            }}
          >
            Next →
          </button>
        )}
      </div>

      {error && (
        <div style={{
          marginTop: 16,
          fontFamily: "var(--mono)",
          fontSize: 12,
          color: "var(--wrong)",
          background: "var(--wrong-bg)",
          border: "1px solid var(--wrong)",
          padding: "10px 14px",
        }}>
          {error}
        </div>
      )}
    </div>
  )
}
