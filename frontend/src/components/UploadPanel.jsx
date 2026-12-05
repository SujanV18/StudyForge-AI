import { useState } from "react"
import { uploadDocuments } from "../api"
import LoadingIndicator from "./LoadingIndicator"

const UPLOAD_STAGES = [
  "Reading document",
  "Splitting into chunks",
  "Embedding chunks",
  "Saving to library",
]

export default function UploadPanel({ onComplete, onBack }) {
  const [dragging, setDragging] = useState(false)
  const [loading, setLoading] = useState(false)
  const [errors, setErrors] = useState([])
  const [files, setFiles] = useState([])

  function handleDragOver(e) {
    e.preventDefault()
    setDragging(true)
  }

  function handleDragLeave() {
    setDragging(false)
  }

  function handleDrop(e) {
    e.preventDefault()
    setDragging(false)
    const dropped = Array.from(e.dataTransfer.files)
    if (dropped.length > 0) setFiles(dropped)
  }

  function handleFileChange(e) {
    const selected = Array.from(e.target.files)
    if (selected.length > 0) setFiles(selected)
  }

  async function handleUpload() {
    if (files.length === 0) return
    setLoading(true)
    setErrors([])

    try {
      const data = await uploadDocuments(files)
      const results = data.results || []

      // Collect warnings
      const warns = results
        .filter(r => r.warning)
        .map(r => `${r.filename}: ${r.warning}`)

      if (warns.length > 0) {
        setErrors(warns)
      }

      // If at least one succeeded, call onComplete
      const successes = results.filter(r => r.document_id)
      if (successes.length > 0) {
        onComplete(results)
      } else {
        setLoading(false)
      }
    } catch (err) {
      setErrors([err.response?.data?.detail || "Upload failed. Is the backend running?"])
      setLoading(false)
    }
  }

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
            Upload Documents
          </h1>
          <p style={{
            fontFamily: "var(--mono)",
            fontSize: 12,
            color: "var(--ink-faint)",
            letterSpacing: "0.04em",
          }}>
            PDF or plain text · select multiple files · previously uploaded files load instantly
          </p>
        </div>
        <button
          onClick={onBack}
          style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            background: "none",
            border: "1px solid var(--rule-strong)",
            color: "var(--ink-light)",
            padding: "7px 14px",
            cursor: "pointer",
            letterSpacing: "0.05em",
            textTransform: "uppercase",
          }}
        >
          &larr; Back
        </button>
      </div>

      {loading ? (
        <div style={{
          border: "1.5px solid var(--ink)",
          background: "white",
          padding: "32px 36px",
        }}>
          <div style={{
            fontFamily: "var(--serif)",
            fontSize: 18,
            fontWeight: 700,
            marginBottom: 20,
            letterSpacing: "-0.01em",
          }}>
            Processing{" "}
            <span style={{ color: "var(--ink-faint)", fontWeight: 400, fontSize: 14 }}>
              {files.length > 1 ? `${files.length} files` : files[0]?.name}
            </span>
          </div>
          <LoadingIndicator stages={UPLOAD_STAGES} intervalMs={45000} />
          <div style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: "var(--ink-faint)",
            marginTop: 16,
            letterSpacing: "0.04em",
          }}>
            Embedding can take several minutes for large documents.
          </div>
        </div>
      ) : (
        <>
          {/* Drop zone */}
          <div
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            style={{
              border: `2px dashed ${dragging ? "var(--ink)" : "var(--rule-strong)"}`,
              background: dragging ? "var(--paper-dark)" : "white",
              padding: "48px 40px",
              textAlign: "center",
              transition: "all 0.15s",
              marginBottom: 16,
              cursor: "default",
            }}
          >
            {files.length > 0 ? (
              <div>
                <div style={{
                  fontFamily: "var(--mono)",
                  fontSize: 13,
                  color: "var(--ink)",
                  marginBottom: 8,
                }}>
                  <span style={{ color: "var(--ink-faint)" }}>selected: </span>
                  <strong>{files.length} file{files.length !== 1 ? "s" : ""}</strong>
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: 4, alignItems: "center" }}>
                  {files.map((f, i) => (
                    <span key={i} style={{
                      fontFamily: "var(--mono)",
                      fontSize: 11,
                      color: "var(--ink-faint)",
                    }}>
                      {f.name} ({(f.size / 1024).toFixed(0)} KB)
                    </span>
                  ))}
                </div>
              </div>
            ) : (
              <>
                <p style={{
                  fontFamily: "var(--mono)",
                  fontSize: 13,
                  color: "var(--ink-light)",
                  marginBottom: 6,
                  letterSpacing: "0.03em",
                }}>
                  Drop files here
                </p>
                <p style={{
                  fontFamily: "var(--mono)",
                  fontSize: 11,
                  color: "var(--ink-faint)",
                  marginBottom: 20,
                }}>
                  or
                </p>
              </>
            )}

            <label style={{ display: "inline-block", marginTop: files.length > 0 ? 16 : 0 }}>
              <input
                type="file"
                accept=".pdf,.txt"
                multiple
                onChange={handleFileChange}
                style={{ display: "none" }}
              />
              <span style={{
                display: "inline-block",
                fontFamily: "var(--mono)",
                fontSize: 11,
                padding: "7px 18px",
                background: files.length > 0 ? "none" : "var(--ink)",
                color: files.length > 0 ? "var(--ink-light)" : "white",
                border: files.length > 0 ? "1px solid var(--rule-strong)" : "1px solid var(--ink)",
                cursor: "pointer",
                letterSpacing: "0.06em",
                textTransform: "uppercase",
              }}>
                {files.length > 0 ? "Change files" : "Browse files"}
              </span>
            </label>
          </div>

          {errors.length > 0 && (
            <div style={{
              border: "1px solid var(--wrong)",
              background: "var(--wrong-bg)",
              padding: "10px 14px",
              marginBottom: 16,
              fontFamily: "var(--mono)",
              fontSize: 12,
              color: "var(--wrong)",
            }}>
              {errors.map((err, i) => (
                <div key={i}>{err}</div>
              ))}
            </div>
          )}

          <button
            onClick={handleUpload}
            disabled={files.length === 0}
            style={{
              width: "100%",
              padding: "14px",
              background: files.length === 0 ? "var(--rule)" : "var(--ink)",
              color: files.length === 0 ? "var(--ink-faint)" : "white",
              border: "none",
              fontFamily: "var(--mono)",
              fontSize: 13,
              letterSpacing: "0.06em",
              textTransform: "uppercase",
              cursor: files.length === 0 ? "not-allowed" : "pointer",
              transition: "all 0.15s",
            }}
          >
            {`Process ${files.length || ""} Document${files.length !== 1 ? "s" : ""}`}
          </button>
        </>
      )}
    </div>
  )
}
