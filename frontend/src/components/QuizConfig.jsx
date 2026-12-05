import { useState, useEffect, useRef } from "react"
import { generateQuiz } from "../api"

const GENERATE_STAGES = [
  "Sending generation job to n8n",
  "Waiting for source-grounded generation",
  "Preparing teacher-review draft",
]

const TYPE_LABELS = {
  single_chunk:  { label: "Single-chunk",   desc: "Fact recall from one section" },
  multi_chunk:   { label: "Multi-chunk",    desc: "Synthesis across related sections" },
  document_wide: { label: "Document-wide",  desc: "High-level themes and conclusions" },
  multi_select:  { label: "Multi-select",   desc: "Select all correct answers" },
}

const DEFAULT_MIX = { single_chunk: 2, multi_chunk: 2, document_wide: 1, multi_select: 0 }

export default function QuizConfig({ allDocuments, preSelectedIds, onComplete }) {
  const [checkedIds, setCheckedIds] = useState(new Set(preSelectedIds || []))
  const [nQuestions, setNQuestions] = useState(5)
  const [mix, setMix] = useState(DEFAULT_MIX)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [loadingStage, setLoadingStage] = useState(0)
  const [dots, setDots] = useState("")
  const idempotencyKey = useRef(null)

  const mixTotal = Object.values(mix).reduce((a, b) => a + b, 0)
  const mixValid = mixTotal === nQuestions

  // Compute total chunks from checked documents
  const totalChunks = allDocuments
    .filter(d => checkedIds.has(d.id))
    .reduce((sum, d) => sum + (d.chunk_count || 0), 0)
  const maxQuestions = Math.min(totalChunks, 20)

  // Clamp nQuestions when maxQuestions changes
  useEffect(() => {
    if (maxQuestions > 0 && nQuestions > maxQuestions) {
      setNQuestions(maxQuestions)
    }
  }, [maxQuestions])

  // Rescale mix proportionally when nQuestions changes
  useEffect(() => {
    const total = Object.values(mix).reduce((a, b) => a + b, 0)
    if (total > 0) {
      const factor = nQuestions / total
      const scaled = Object.fromEntries(
        Object.entries(mix).map(([k, v]) => [k, Math.round(v * factor)])
      )
      const scaledTotal = Object.values(scaled).reduce((a, b) => a + b, 0)
      const drift = nQuestions - scaledTotal
      if (drift !== 0) {
        const largest = Object.entries(scaled).reduce((a, b) => b[1] > a[1] ? b : a)[0]
        scaled[largest] += drift
      }
      setMix(scaled)
    } else {
      const base = Math.floor(nQuestions / 3)
      const remainder = nQuestions % 3
      setMix({
        single_chunk:  base + (remainder > 0 ? 1 : 0),
        multi_chunk:   base + (remainder > 1 ? 1 : 0),
        document_wide: base,
        multi_select:  0,
      })
    }
  }, [nQuestions])

  // Cycle through loading stages
  useEffect(() => {
    if (!loading) { setLoadingStage(0); return }
    if (loadingStage >= GENERATE_STAGES.length - 1) return
    const t = setTimeout(() => setLoadingStage(s => s + 1), 60000)
    return () => clearTimeout(t)
  }, [loading, loadingStage])

  // Animate ellipsis dots
  useEffect(() => {
    if (!loading) { setDots(""); return }
    const t = setInterval(() => setDots(d => d.length >= 3 ? "" : d + "."), 400)
    return () => clearInterval(t)
  }, [loading])

  function handleToggleDoc(id) {
    setCheckedIds(prev => {
      const next = new Set(prev)
      next.has(id) ? next.delete(id) : next.add(id)
      return next
    })
  }

  function handleMixChange(key, value) {
    setMix(prev => ({ ...prev, [key]: Number(value) }))
  }

  async function handleGenerate() {
    if (!mixValid || checkedIds.size === 0) return
    setLoading(true)
    setError(null)
    try {
      if (!idempotencyKey.current) idempotencyKey.current = crypto.randomUUID()
      const mixFractions = Object.fromEntries(
        Object.entries(mix).map(([k, v]) => [k, v / nQuestions])
      )
      const result = await generateQuiz([...checkedIds], nQuestions, mixFractions, idempotencyKey.current)
      idempotencyKey.current = null
      onComplete(result)
    } catch (err) {
      if (err.response?.status === 400 || err.response?.status === 422) idempotencyKey.current = null
      setError(err.response?.data?.detail || "Generation failed.")
      setLoading(false)
    }
  }

  const mixSumStr = Object.values(mix).join("+") + "=" + mixTotal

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
            Configure Quiz
          </h1>
          <p style={{
            fontFamily: "var(--mono)",
            fontSize: 12,
            color: "var(--ink-faint)",
            letterSpacing: "0.04em",
          }}>
            {checkedIds.size} document{checkedIds.size !== 1 ? "s" : ""} selected · {totalChunks} chunks available
          </p>
        </div>
      </div>

      <div style={{
        border: "1.5px solid var(--ink)",
        background: "white",
        padding: "32px 36px",
        marginBottom: 24,
      }}>
        {/* Document selector */}
        <div style={{ marginBottom: 36 }}>
          <label style={{
            display: "block",
            fontFamily: "var(--mono)",
            fontSize: 11,
            letterSpacing: "0.1em",
            textTransform: "uppercase",
            fontWeight: 500,
            marginBottom: 12,
          }}>
            Documents
          </label>

          {checkedIds.size === 0 && (
            <div style={{
              background: "var(--wrong-bg)",
              border: "1px solid var(--wrong)",
              padding: "8px 12px",
              marginBottom: 12,
              fontFamily: "var(--mono)",
              fontSize: 11,
              color: "var(--wrong)",
            }}>
              Select at least one document to generate a quiz.
            </div>
          )}

          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            {allDocuments.map(doc => (
              <label
                key={doc.id}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 10,
                  padding: "6px 10px",
                  background: checkedIds.has(doc.id) ? "var(--paper-dark)" : "transparent",
                  border: `1px solid ${checkedIds.has(doc.id) ? "var(--rule-strong)" : "var(--rule)"}`,
                  cursor: "pointer",
                  transition: "all 0.1s",
                }}
              >
                <input
                  type="checkbox"
                  checked={checkedIds.has(doc.id)}
                  onChange={() => handleToggleDoc(doc.id)}
                  style={{ accentColor: "var(--ink)" }}
                />
                <span style={{
                  fontFamily: "var(--mono)",
                  fontSize: 13,
                  color: "var(--ink)",
                  flex: 1,
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}>
                  {doc.filename}
                </span>
                <span style={{
                  fontFamily: "var(--mono)",
                  fontSize: 11,
                  color: "var(--ink-faint)",
                  flexShrink: 0,
                }}>
                  ({doc.chunk_count} chunks)
                </span>
              </label>
            ))}
          </div>
        </div>

        {/* Total questions */}
        <div style={{ marginBottom: 36 }}>
          <label style={{
            display: "block",
            fontFamily: "var(--mono)",
            fontSize: 11,
            letterSpacing: "0.1em",
            textTransform: "uppercase",
            fontWeight: 500,
            marginBottom: 12,
          }}>
            Total Questions
          </label>
          <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
            <input
              type="range"
              min={1}
              max={maxQuestions || 1}
              value={nQuestions}
              onChange={e => setNQuestions(Number(e.target.value))}
              disabled={checkedIds.size === 0}
              style={{ flex: 1, accentColor: "var(--ink)" }}
            />
            <span style={{
              fontFamily: "var(--mono)",
              fontSize: 20,
              fontWeight: 500,
              minWidth: 28,
              textAlign: "right",
            }}>
              {nQuestions}
            </span>
          </div>
        </div>

        {/* Question type mix */}
        <div>
          <label style={{
            display: "block",
            fontFamily: "var(--mono)",
            fontSize: 11,
            letterSpacing: "0.1em",
            textTransform: "uppercase",
            fontWeight: 500,
            marginBottom: 20,
          }}>
            Question Type Mix
          </label>

          {Object.entries(TYPE_LABELS).map(([key, { label, desc }]) => (
            <div key={key} style={{ marginBottom: 22 }}>
              <div style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "baseline",
                marginBottom: 6,
              }}>
                <div>
                  <span style={{
                    fontFamily: "var(--sans)",
                    fontSize: 14,
                    fontWeight: 500,
                  }}>
                    {label}
                  </span>
                  <span style={{
                    fontFamily: "var(--mono)",
                    fontSize: 11,
                    color: "var(--ink-faint)",
                    marginLeft: 10,
                  }}>
                    {desc}
                  </span>
                </div>
                <span style={{
                  fontFamily: "var(--mono)",
                  fontSize: 13,
                  fontWeight: 500,
                  color: mix[key] === 0 ? "var(--ink-faint)" : "var(--ink)",
                  minWidth: 36,
                  textAlign: "right",
                }}>
                  {mix[key]}
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={nQuestions}
                value={mix[key]}
                onChange={e => handleMixChange(key, e.target.value)}
                style={{ width: "100%", accentColor: "var(--ink)" }}
              />
            </div>
          ))}

          {/* Total indicator */}
          <div style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            padding: "10px 14px",
            background: mixValid ? "var(--correct-bg)" : "var(--wrong-bg)",
            border: `1px solid ${mixValid ? "var(--correct)" : "var(--wrong)"}`,
            fontFamily: "var(--mono)",
            fontSize: 12,
          }}>
            <span style={{ color: "var(--ink-faint)", letterSpacing: "0.04em" }}>TOTAL</span>
            <span style={{
              fontWeight: 500,
              color: mixValid ? "var(--correct)" : "var(--wrong)",
            }}>
              {mixValid
                ? `${mixSumStr} \u2713`
                : `${mixSumStr} \u2014 must equal ${nQuestions}`}
            </span>
          </div>
        </div>
      </div>

      {error && (
        <div style={{
          fontFamily: "var(--mono)",
          fontSize: 12,
          color: "var(--wrong)",
          background: "var(--wrong-bg)",
          border: "1px solid var(--wrong)",
          padding: "10px 14px",
          marginBottom: 16,
        }}>
          {error}
        </div>
      )}

      <button
        onClick={handleGenerate}
        disabled={!mixValid || loading || checkedIds.size === 0}
        style={{
          width: "100%",
          padding: "14px 0",
          position: "relative",
          overflow: "hidden",
          background: mixValid && checkedIds.size > 0 ? "var(--ink)" : "var(--rule-strong)",
          color: "white",
          border: "none",
          fontFamily: "var(--mono)",
          fontSize: 13,
          letterSpacing: "0.1em",
          textTransform: "uppercase",
          cursor: mixValid && !loading && checkedIds.size > 0 ? "pointer" : "not-allowed",
        }}
      >
        {loading && (
          <div style={{
            position: "absolute",
            left: 0,
            top: 0,
            height: "100%",
            width: `${((loadingStage + 1) / GENERATE_STAGES.length) * 100}%`,
            background: "rgba(255,255,255,0.15)",
            transition: "width 48000ms ease",
          }} />
        )}
        <span style={{ position: "relative" }}>
          {loading ? `${GENERATE_STAGES[loadingStage]}${dots}` : "Generate Quiz"}
        </span>
      </button>
    </div>
  )
}
