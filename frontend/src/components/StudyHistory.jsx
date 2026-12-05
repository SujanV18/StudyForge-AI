import { useEffect, useState } from "react"
import { listStudyChats, deleteStudyChat } from "../api"

export default function StudyHistory({ documents, onResume, onBack }) {
  const [chats, setChats] = useState([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadChats()
  }, [])

  async function loadChats() {
    try {
      const data = await listStudyChats()
      setChats(data)
    } catch (err) {
      console.error("Failed to load study chats:", err)
    } finally {
      setLoading(false)
    }
  }

  async function handleDelete(chatId, e) {
    e.stopPropagation()
    if (!window.confirm("Delete this study session?")) return
    try {
      await deleteStudyChat(chatId)
      setChats(prev => prev.filter(c => c.chat_id !== chatId))
    } catch (err) {
      console.error("Failed to delete chat:", err)
    }
  }

  function getDocumentNames(docIds) {
    if (!docIds || docIds.length === 0) return "Unknown"
    return docIds
      .slice(0, 2)
      .map(id => {
        const doc = documents.find(d => d.id === id)
        return doc ? doc.filename.replace(/\.pdf$/i, "") : id
      })
      .join(", ") + (docIds.length > 2 ? "..." : "")
  }

  function formatRelativeTime(isoString) {
    const date = new Date(isoString)
    const now = new Date()
    const seconds = Math.floor((now - date) / 1000)

    if (seconds < 60) return "just now"
    if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
    if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
    if (seconds < 604800) return `${Math.floor(seconds / 86400)}d ago`
    return date.toLocaleDateString()
  }

  if (loading) {
    return (
      <div style={{ padding: "20px", textAlign: "center" }}>
        <p>Loading study sessions...</p>
      </div>
    )
  }

  return (
    <>
        <h2 style={{
          fontFamily: "var(--serif)",
          fontSize: 22,
          fontWeight: 900,
          marginBottom: 20,
        }}>
          Study Sessions
        </h2>

        {chats.length === 0 ? (
          <div style={{
            color: "var(--ink-faint)",
            fontFamily: "var(--sans)",
            fontSize: 14,
            lineHeight: 1.6,
          }}>
            <p>No study sessions yet.</p>
            <p>Go to the Library, select documents, and click Study to start.</p>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            {chats.map(chat => (
              <div
                key={chat.chat_id}
                onClick={() => onResume(chat.chat_id)}
                style={{
                  padding: "12px 14px",
                  border: "1px solid var(--rule)",
                  backgroundColor: "white",
                  cursor: "pointer",
                  transition: "background-color 0.15s",
                  borderRadius: "var(--radius)",
                }}
                onMouseEnter={e => e.currentTarget.style.backgroundColor = "var(--paper-dark)"}
                onMouseLeave={e => e.currentTarget.style.backgroundColor = "white"}
              >
                <div style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "flex-start",
                  marginBottom: 8,
                }}>
                  <div style={{
                    fontFamily: "var(--mono)",
                    fontSize: 12,
                    fontWeight: 700,
                    color: "var(--ink)",
                  }}>
                    {getDocumentNames(chat.document_ids)}
                  </div>
                  <div style={{
                    fontFamily: "var(--mono)",
                    fontSize: 11,
                    color: "var(--ink-faint)",
                  }}>
                    {formatRelativeTime(chat.updated_at)}
                  </div>
                </div>
                <div style={{
                  fontFamily: "var(--sans)",
                  fontSize: 13,
                  color: "var(--ink-faint)",
                  marginBottom: 8,
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}>
                  "{chat.preview}"
                </div>
                <button
                  onClick={e => handleDelete(chat.chat_id, e)}
                  style={{
                    fontFamily: "var(--mono)",
                    fontSize: 12,
                    background: "transparent",
                    border: "1px solid var(--rule)",
                    padding: "4px 8px",
                    cursor: "pointer",
                    color: "var(--ink)",
                    borderRadius: "var(--radius)",
                  }}
                >
                  Delete
                </button>
              </div>
            ))}
          </div>
        )}
    </>
  )
}
