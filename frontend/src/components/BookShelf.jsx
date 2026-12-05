import { useState } from "react"

const BOOK_COLORS = [
  "#2a2a2a", "#3d3d3d", "#4f4f4f", "#626262",
  "#767676", "#8a8a8a", "#9e9e9e", "#b2b2b2",
]

const BOOKS_PER_SHELF = 6

export default function BookShelf({ documents, selectedIds, onToggle, loading }) {
  const [hoveredId, setHoveredId] = useState(null)
  const [tooltip, setTooltip] = useState({ x: 0, y: 0, text: "" })

  function handleMouseMove(e, filename) {
    setTooltip({ x: e.clientX, y: e.clientY, text: filename })
  }

  // Chunk documents into shelf rows
  const shelves = []
  for (let i = 0; i < documents.length; i += BOOKS_PER_SHELF) {
    shelves.push(documents.slice(i, i + BOOKS_PER_SHELF))
  }

  if (loading) {
    return (
      <div>
        <div style={{
          display: "flex",
          alignItems: "flex-end",
          gap: 6,
          padding: "16px 8px 0 8px",
        }}>
          {[0, 1, 2].map(i => (
            <div key={i} style={{
              width: 42,
              height: 120,
              background: "#ddd",
              animation: "pulse 1.5s ease-in-out infinite",
              animationDelay: `${i * 0.2}s`,
            }} />
          ))}
        </div>
        <div style={{
          borderBottom: "2px solid var(--ink)",
          boxShadow: "0 4px 0 rgba(0,0,0,0.15)",
        }} />
        <style>{`@keyframes pulse { 0%, 100% { opacity: 0.4; } 50% { opacity: 0.7; } }`}</style>
      </div>
    )
  }

  if (documents.length === 0) {
    return (
      <div>
        <div style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          padding: "40px 8px 12px 8px",
          minHeight: 120,
        }}>
          <span style={{
            fontFamily: "var(--mono)",
            fontSize: 12,
            color: "var(--ink-faint)",
            letterSpacing: "0.04em",
          }}>
            No documents yet
          </span>
        </div>
        <div style={{
          borderBottom: "2px dashed var(--rule-strong)",
        }} />
      </div>
    )
  }

  return (
    <div>
      {shelves.map((shelf, si) => (
        <div key={si}>
          <div style={{
            display: "flex",
            alignItems: "flex-end",
            gap: 6,
            padding: "16px 8px 0 8px",
          }}>
            {shelf.map((doc, di) => {
              const globalIndex = si * BOOKS_PER_SHELF + di
              const color = BOOK_COLORS[globalIndex % BOOK_COLORS.length]
              const isSelected = selectedIds.has(doc.id)
              const isHovered = hoveredId === doc.id

              let boxShadow = "none"
              if (isSelected && isHovered) {
                boxShadow = "0 0 0 2px white, 0 0 0 4px var(--ink), 0 8px 20px rgba(0,0,0,0.3)"
              } else if (isSelected) {
                boxShadow = "0 0 0 2px white, 0 0 0 4px var(--ink)"
              } else if (isHovered) {
                boxShadow = "0 8px 20px rgba(0,0,0,0.3)"
              }

              return (
                <div
                  key={doc.id}
                  onClick={() => onToggle(doc.id)}
                  onMouseEnter={() => setHoveredId(doc.id)}
                  onMouseLeave={() => setHoveredId(null)}
                  onMouseMove={(e) => handleMouseMove(e, doc.filename)}
                  style={{
                    width: 42,
                    height: 120,
                    background: color,
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    overflow: "hidden",
                    padding: "8px 4px",
                    transition: "transform 0.15s ease, box-shadow 0.15s ease",
                    transform: isHovered ? "translateY(-8px)" : "translateY(0)",
                    boxShadow,
                  }}
                >
                  <span style={{
                    writingMode: "vertical-rl",
                    textOrientation: "mixed",
                    transform: "rotate(180deg)",
                    fontFamily: "var(--mono)",
                    fontSize: 11,
                    color: "white",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                    maxHeight: 104,
                  }}>
                    {doc.filename}
                  </span>
                </div>
              )
            })}
          </div>
          <div style={{
            borderBottom: "2px solid var(--ink)",
            boxShadow: "0 4px 0 rgba(0,0,0,0.15)",
          }} />
        </div>
      ))}

      {/* Tooltip */}
      {hoveredId && (
        <div style={{
          position: "fixed",
          left: tooltip.x + 14,
          top: tooltip.y - 10,
          zIndex: 1000,
          background: "white",
          border: "1px solid var(--ink)",
          fontFamily: "var(--mono)",
          fontSize: 12,
          padding: "4px 10px",
          pointerEvents: "none",
          whiteSpace: "nowrap",
        }}>
          {tooltip.text}
        </div>
      )}

      {/* Selection label */}
      <div style={{
        fontFamily: "var(--mono)",
        fontSize: 11,
        color: "var(--ink-faint)",
        marginTop: 12,
        letterSpacing: "0.04em",
        minHeight: 18,
      }}>
        {selectedIds.size > 0 ? (
          <>
            Selected: {[...selectedIds].map(id => documents.find(d => d.id === id)?.filename ?? id).join(", ")}
            {" "}
            <span
              onClick={() => selectedIds.forEach(id => onToggle(id))}
              style={{
                color: "var(--ink)",
                cursor: "pointer",
                textDecoration: "underline",
                transition: "opacity 0.15s",
              }}
              onMouseEnter={e => e.currentTarget.style.opacity = "0.6"}
              onMouseLeave={e => e.currentTarget.style.opacity = "1"}
            >
              Clear
            </span>
          </>
        ) : (
          "~ Click on a book to select it for Study or a New Quiz"
        )}
      </div>
    </div>
  )
}
