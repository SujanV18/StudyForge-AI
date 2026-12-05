import { useState, useEffect } from "react"

export default function LoadingIndicator({ stages, intervalMs = 3500 }) {
  const [current, setCurrent] = useState(0)
  const [dots, setDots] = useState("")

  // Advance through stages
  useEffect(() => {
    if (current >= stages.length - 1) return
    const timer = setTimeout(() => setCurrent(c => c + 1), intervalMs)
    return () => clearTimeout(timer)
  }, [current, stages.length, intervalMs])

  // Animate ellipsis dots independently
  useEffect(() => {
    const timer = setInterval(() => {
      setDots(d => d.length >= 3 ? "" : d + ".")
    }, 400)
    return () => clearInterval(timer)
  }, [])

  const progress = ((current + 1) / stages.length) * 100

  return (
    <div style={{ width: "100%", padding: "8px 0" }}>
      {/* Stage label */}
      <div style={{
        fontFamily: "var(--mono)",
        fontSize: 12,
        color: "var(--ink-light)",
        letterSpacing: "0.05em",
        marginBottom: 10,
        minHeight: 18,
      }}>
        {stages[current]}{dots}
      </div>

      {/* Progress bar track */}
      <div style={{
        width: "100%",
        height: 3,
        background: "var(--rule)",
        position: "relative",
        overflow: "hidden",
      }}>
        {/* Fill */}
        <div style={{
          position: "absolute",
          left: 0,
          top: 0,
          height: "100%",
          width: `${progress}%`,
          background: "var(--ink)",
          transition: `width ${intervalMs * 0.8}ms ease`,
        }} />
        {/* Shimmer overlay */}
        <div style={{
          position: "absolute",
          top: 0,
          left: 0,
          height: "100%",
          width: "100%",
          background: "linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.4) 50%, transparent 100%)",
          animation: "shimmer 1.8s infinite",
        }} />
      </div>

      {/* Step counter */}
      <div style={{
        fontFamily: "var(--mono)",
        fontSize: 10,
        color: "var(--ink-faint)",
        letterSpacing: "0.06em",
        marginTop: 7,
        textAlign: "right",
      }}>
        {current + 1} / {stages.length}
      </div>
    </div>
  )
}
