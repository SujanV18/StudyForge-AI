export default function Header({ onBack, showBack = true, children, rightContent }) {
  const headerBtnStyle = {
    fontFamily: "var(--mono)",
    fontSize: 12,
    background: "none",
    border: "1px solid rgba(255,255,255,0.3)",
    color: "rgba(255,255,255,0.8)",
    padding: "5px 14px",
    cursor: "pointer",
    letterSpacing: "0.05em",
    transition: "opacity 0.1s",
  }

  function handleHoverIn(e) { e.currentTarget.style.opacity = "0.7" }
  function handleHoverOut(e) { e.currentTarget.style.opacity = "1" }

  return (
    <header style={{
      display: "flex",
      alignItems: "center",
      justifyContent: "space-between",
      height: 56,
      padding: "0 40px",
      borderBottom: "2px solid var(--ink)",
      background: "var(--ink)",
      color: "white",
      flexShrink: 0,
    }}>
      {/* Logo — always on the left, clickable */}
      <button
        onClick={onBack}
        style={{
          background: "none",
          border: "none",
          color: "white",
          cursor: "pointer",
          padding: 0,
          flexShrink: 0,
          display: "flex",
          alignItems: "center",
          gap: 8,
        }}
      >
        <img
          src="/CramRAG.svg"
          alt=""
          style={{ width: 24, height: 24 }}
        />
        <span style={{
          fontFamily: "var(--serif)",
          fontSize: 20,
          fontWeight: 700,
          letterSpacing: "-0.02em",
        }}>
          Study Material and Quiz Generator
        </span>
      </button>

      {/* Center slot — doc tabs, breadcrumbs, etc. */}
      {children && (
        <div style={{ flex: 1, minWidth: 0, marginLeft: 16 }}>
          {children}
        </div>
      )}

      {/* Right side — back button + any extra content */}
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
        {rightContent}
        {showBack && (
          <button
            onClick={onBack}
            style={headerBtnStyle}
            onMouseEnter={handleHoverIn}
            onMouseLeave={handleHoverOut}
          >
            &larr; Library
          </button>
        )}
      </div>
    </header>
  )
}
