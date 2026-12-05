import React, { useState, useRef, useEffect, useCallback } from "react"
import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"
import { Light as SyntaxHighlighter } from "react-syntax-highlighter"
import { docco } from "react-syntax-highlighter/dist/esm/styles/hljs"
import python from "react-syntax-highlighter/dist/esm/languages/hljs/python"
import javascript from "react-syntax-highlighter/dist/esm/languages/hljs/javascript"
import bash from "react-syntax-highlighter/dist/esm/languages/hljs/bash"
import json from "react-syntax-highlighter/dist/esm/languages/hljs/json"
import css from "react-syntax-highlighter/dist/esm/languages/hljs/css"
import sql from "react-syntax-highlighter/dist/esm/languages/hljs/sql"
import java from "react-syntax-highlighter/dist/esm/languages/hljs/java"
import cpp from "react-syntax-highlighter/dist/esm/languages/hljs/cpp"
import typescript from "react-syntax-highlighter/dist/esm/languages/hljs/typescript"

SyntaxHighlighter.registerLanguage("python", python)
SyntaxHighlighter.registerLanguage("javascript", javascript)
SyntaxHighlighter.registerLanguage("js", javascript)
SyntaxHighlighter.registerLanguage("bash", bash)
SyntaxHighlighter.registerLanguage("sh", bash)
SyntaxHighlighter.registerLanguage("json", json)
SyntaxHighlighter.registerLanguage("css", css)
SyntaxHighlighter.registerLanguage("sql", sql)
SyntaxHighlighter.registerLanguage("java", java)
SyntaxHighlighter.registerLanguage("cpp", cpp)
SyntaxHighlighter.registerLanguage("c++", cpp)
SyntaxHighlighter.registerLanguage("typescript", typescript)
SyntaxHighlighter.registerLanguage("ts", typescript)
import remarkMath from "remark-math"
import rehypeKatex from "rehype-katex"
import "katex/dist/katex.min.css"
import { sendStudyMessage } from "../api"

// Convert cite tags to markdown links [§](#cite-alias).
// Uses hash-based URLs which are valid for all markdown parsers.
// Links render correctly inside all inline contexts (bold, italic, etc.)
// Handles all LLM output variants:
//   <cite id="c1" />   — intended format
//   <c1 />             — LLM shortcut
//   <cite id="c1"/>    — no space before />
//   [c1]               — bracket format (qwen3 shortcut)
function preprocessContent(content) {
  return content
    .replace(/<cite\s+id="(c\d+)"\s*\/>/g, (_, alias) => `[§](#cite-${alias})`)
    .replace(/<(c\d+)\s*\/>/g, (_, alias) => `[§](#cite-${alias})`)
    .replace(/\[(c\d+)\](?!\()/g, (_, alias) => `[§](#cite-${alias})`)
}

// Copy button for code blocks — self-contained with "Copied" feedback
function CopyButton({ text }) {
  const [copied, setCopied] = useState(false)
  const handleCopy = () => {
    navigator.clipboard.writeText(text)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }
  return (
    <button
      onClick={handleCopy}
      style={{
        background: "none",
        border: "none",
        color: copied ? "var(--correct)" : "var(--ink-faint)",
        fontFamily: "var(--mono)",
        fontSize: 11,
        cursor: "pointer",
        padding: "0 2px",
      }}
    >
      {copied ? "Copied" : "Copy"}
    </button>
  )
}

export default function StudyChat({ chatId, initialMessages, onCitationClick }) {
  const [messages, setMessages] = useState(initialMessages ?? [])
  const [input, setInput] = useState("")
  const [streaming, setStreaming] = useState(false)
  const [waitingForFirst, setWaitingForFirst] = useState(false)
  const [showScrollBtn, setShowScrollBtn] = useState(false)
  const messagesEndRef = useRef(null)
  const messagesContainerRef = useRef(null)
  const textareaRef = useRef(null)
  const abortControllerRef = useRef(null)
  const isNearBottom = useRef(true)

  // Focus textarea on mount
  useEffect(() => {
    textareaRef.current?.focus()
  }, [])

  // Smart auto-scroll — only scroll if user is near bottom
  useEffect(() => {
    if (isNearBottom.current) {
      messagesEndRef.current?.scrollIntoView({ behavior: "smooth" })
    }
  }, [messages])

  // Track scroll position to determine if user is near bottom
  const handleScroll = useCallback(() => {
    const el = messagesContainerRef.current
    if (!el) return
    const nearBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 100
    isNearBottom.current = nearBottom
    setShowScrollBtn(!nearBottom)
  }, [])

  const scrollToBottom = useCallback(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" })
    setShowScrollBtn(false)
    isNearBottom.current = true
  }, [])

  // Auto-resize textarea
  const handleTextareaInput = useCallback((e) => {
    const el = e.target
    el.style.height = "auto"
    el.style.height = Math.min(el.scrollHeight, 120) + "px"
  }, [])

  const resetTextareaHeight = useCallback(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto"
    }
  }, [])

  async function handleSend() {
    const text = input.trim()
    if (!text || streaming) return

    const userMsg = { role: "user", content: text }
    setMessages(prev => [...prev, userMsg, { role: "assistant", content: "", aliasDataMap: {} }])
    setInput("")
    resetTextareaHeight()
    setStreaming(true)
    setWaitingForFirst(true)

    // Scroll to bottom on send
    isNearBottom.current = true
    setTimeout(() => messagesEndRef.current?.scrollIntoView({ behavior: "smooth" }), 50)

    const controller = new AbortController()
    abortControllerRef.current = controller

    try {
      const res = await sendStudyMessage(chatId, text, controller.signal)
      if (!res.ok) {
        const errText = await res.text()
        setMessages(prev => {
          const next = [...prev]
          next[next.length - 1] = { role: "assistant", content: `Error: ${errText}` }
          return next
        })
        setStreaming(false)
        setWaitingForFirst(false)
        textareaRef.current?.focus()
        return
      }

      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ""

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split("\n")
        buffer = lines.pop()
        for (const line of lines) {
          if (line.startsWith("data: ")) {
            const data = line.slice(6)
            if (data === "[DONE]") {
              setStreaming(false)
              setWaitingForFirst(false)
              textareaRef.current?.focus()
              return
            }
            const parsed = JSON.parse(data)
            if (parsed?.type === "chunks" && Array.isArray(parsed.chunks)) {
              // Build alias → { chunk_id, page, bbox } map
              const aMap = parsed.alias_map || {}
              const chunkById = {}
              for (const c of parsed.chunks) {
                chunkById[c.chunk_id] = c
              }
              const newAliasData = {}
              for (const [alias, info] of Object.entries(aMap)) {
                const chunk = chunkById[info.chunk_id]
                newAliasData[alias] = {
                  chunk_id: info.chunk_id,
                  page: info.page,
                  bbox: chunk?.bbox ?? [],
                }
              }
              // Store alias data in the last assistant message
              setMessages(prev => {
                const next = [...prev]
                const last = next[next.length - 1]
                if (last && last.role === "assistant") {
                  next[next.length - 1] = {
                    ...last,
                    aliasDataMap: { ...last.aliasDataMap, ...newAliasData }
                  }
                }
                return next
              })
              // Debug: log alias → bbox mapping
              console.group("[StudyChat] alias bbox data")
              for (const [alias, data] of Object.entries(newAliasData)) {
                const bb = data.bbox
                const rectCount = bb.reduce((n, e) => n + (e.rects?.length || 0), 0)
                console.log(
                  `${alias} → ${data.chunk_id} (page ${data.page}):`,
                  bb.length === 0 ? "NO BBOX" : `${rectCount} rects`
                )
              }
              console.groupEnd()
              continue
            }
            setWaitingForFirst(false)
            setMessages(prev => {
              const next = [...prev]
              const last = next[next.length - 1]
              next[next.length - 1] = { ...last, content: last.content + parsed }
              return next
            })
          }
        }
      }
    } catch (err) {
      if (err.name === "AbortError") {
        // User cancelled — keep partial content, don't show error
        setStreaming(false)
        setWaitingForFirst(false)
        textareaRef.current?.focus()
        return
      }
      setMessages(prev => {
        const next = [...prev]
        next[next.length - 1] = { role: "assistant", content: `Error: ${err.message}` }
        return next
      })
    }
    setStreaming(false)
    setWaitingForFirst(false)
    textareaRef.current?.focus()
  }

  function handleStop() {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort()
      abortControllerRef.current = null
    }
  }

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  const citePillStyle = {
    display: "inline-block",
    fontFamily: "var(--mono)",
    fontSize: 10,
    background: "var(--paper-dark)",
    border: "1px solid var(--rule-strong)",
    color: "var(--ink)",
    padding: "1px 6px",
    cursor: "pointer",
    verticalAlign: "super",
    lineHeight: 1,
    marginLeft: 2,
    borderRadius: "var(--radius)",
  }

  const createMarkdownComponents = (messageAliasDataMap) => ({
    code({ node, inline, className, children, ...props }) {
      const match = /language-(\w+)/.exec(className || "")
      if (!inline && match) {
        const codeString = String(children).replace(/\n$/, "")
        const lang = match[1]
        return (
          <div style={{
            border: "1px solid var(--rule-strong)",
            marginBottom: 8,
            background: "var(--paper-dark)",
          }}>
            <div style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              padding: "4px 12px",
              borderBottom: "1px solid var(--rule)",
              fontFamily: "var(--mono)",
              fontSize: 11,
              color: "var(--ink-faint)",
            }}>
              <span>{lang}</span>
              <CopyButton text={codeString} />
            </div>
            <SyntaxHighlighter
              style={docco}
              language={lang}
              PreTag="div"
              customStyle={{
                fontSize: 12,
                fontFamily: "var(--mono)",
                margin: 0,
                border: "none",
                background: "var(--paper-dark)",
                padding: "8px 12px",
              }}
              {...props}
            >
              {codeString}
            </SyntaxHighlighter>
          </div>
        )
      }
      return (
        <code style={{
          fontFamily: "var(--mono)",
          fontSize: 12,
          background: "var(--paper-dark)",
          padding: "1px 5px",
          border: "1px solid var(--rule)",
        }} {...props}>{children}</code>
      )
    },
    pre({ children }) {
      return <>{children}</>
    },
    p({ children }) {
      return <p style={{ margin: "0 0 12px 0", lineHeight: 1.6 }}>
        {children}
      </p>
    },
    li({ children }) {
      return <li style={{ lineHeight: 1.6, marginBottom: 4 }}>
        {children}
      </li>
    },
    h1({ children }) {
      return <h1 style={{ fontSize: 18, fontWeight: 700, margin: "12px 0 6px" }}>{children}</h1>
    },
    h2({ children }) {
      return <h2 style={{ fontSize: 16, fontWeight: 700, margin: "10px 0 4px" }}>{children}</h2>
    },
    h3({ children }) {
      return <h3 style={{ fontSize: 14, fontWeight: 700, margin: "8px 0 4px" }}>{children}</h3>
    },
    ul({ children }) {
      return <ul style={{ margin: "4px 0", paddingLeft: 20 }}>{children}</ul>
    },
    ol({ children }) {
      return <ol style={{ margin: "4px 0", paddingLeft: 20 }}>{children}</ol>
    },
    blockquote({ children }) {
      return <blockquote style={{
        margin: "8px 0",
        paddingLeft: 12,
        borderLeft: "3px solid var(--rule-strong)",
        color: "var(--ink-faint)",
      }}>{children}</blockquote>
    },
    a({ href, children }) {
      // Handle citation links (#cite-alias)
      if (href?.startsWith("#cite-")) {
        const alias = href.slice(6) // Remove "#cite-" prefix
        const info = messageAliasDataMap?.[alias]
        if (!info) {
          return <span style={{ color: "var(--ink-faint)", fontSize: 11 }}>{children}</span>
        }
        const { chunk_id: chunkId, page: pageNum, bbox } = info
        return (
          <button
            style={citePillStyle}
            title={`Chunk: ${chunkId}`}
            onClick={() => onCitationClick(chunkId, pageNum, bbox, "click")}
            onMouseEnter={() => onCitationClick(chunkId, pageNum, bbox, "hover")}
            onMouseLeave={() => onCitationClick(chunkId, pageNum, bbox, "hover-end")}
          >
            p.{pageNum}
          </button>
        )
      }
      // Regular link
      return <a href={href} target="_blank" rel="noopener noreferrer" style={{
        color: "var(--ink)",
        textDecoration: "underline",
        textDecorationColor: "var(--rule-strong)",
        textUnderlineOffset: 2,
      }}>{children}</a>
    },
    table({ children }) {
      return <div style={{ overflowX: "auto", marginBottom: 8 }}>
        <table style={{
          borderCollapse: "collapse",
          fontFamily: "var(--sans)",
          fontSize: 13,
          width: "100%",
        }}>{children}</table>
      </div>
    },
    thead({ children }) {
      return <thead style={{ background: "var(--paper-dark)" }}>{children}</thead>
    },
    th({ children }) {
      return <th style={{
        border: "1px solid var(--rule-strong)",
        padding: "6px 10px",
        fontWeight: 700,
        textAlign: "left",
        fontSize: 12,
      }}>
        {children}
      </th>
    },
    td({ children }) {
      return <td style={{
        border: "1px solid var(--rule)",
        padding: "6px 10px",
        fontSize: 13,
      }}>
        {children}
      </td>
    },
    hr() {
      return <hr style={{
        border: "none",
        borderTop: "1px solid var(--rule-strong)",
        margin: "12px 0",
      }} />
    },
  })

  function renderMessage(msg, idx) {
    const isUser = msg.role === "user"
    const isLastAssistant = !isUser && idx === messages.length - 1
    const messageAliasDataMap = msg.aliasDataMap || {}

    if (isUser) {
      return (
        <div key={idx} style={{
          display: "flex",
          justifyContent: "flex-end",
          marginBottom: 12,
        }}>
          <div style={{
            background: "var(--paper-dark)",
            border: "1px solid var(--rule)",
            padding: "10px 14px",
            maxWidth: "85%",
            fontFamily: "var(--sans)",
            fontSize: 14,
            lineHeight: 1.5,
            whiteSpace: "pre-wrap",
          }}>
            {msg.content}
          </div>
        </div>
      )
    }

    // Assistant message — render markdown with inline citations
    return (
      <div key={idx} style={{
        display: "flex",
        justifyContent: "flex-start",
        marginBottom: 12,
      }}>
        <div style={{
          background: "white",
          border: "1px solid var(--rule)",
          padding: "10px 14px",
          maxWidth: "95%",
          fontFamily: "var(--sans)",
          fontSize: 14,
        }}>
          {/* Thinking dots — shown before first token arrives */}
          {isLastAssistant && waitingForFirst && (
            <div style={{
              display: "flex",
              gap: 4,
              padding: "4px 0",
            }}>
              <span className="thinking-dot" style={{ animationDelay: "0s" }} />
              <span className="thinking-dot" style={{ animationDelay: "0.2s" }} />
              <span className="thinking-dot" style={{ animationDelay: "0.4s" }} />
            </div>
          )}
          {msg.content && (
            <ReactMarkdown
              remarkPlugins={[remarkGfm, remarkMath]}
              rehypePlugins={[rehypeKatex]}
              components={createMarkdownComponents(messageAliasDataMap)}
            >
              {preprocessContent(msg.content)}
            </ReactMarkdown>
          )}
          {streaming && isLastAssistant && !waitingForFirst && (
            <span style={{
              display: "inline-block",
              width: 6,
              height: 14,
              background: "var(--ink)",
              marginLeft: 2,
              animation: "blink 1s step-end infinite",
              verticalAlign: "text-bottom",
            }} />
          )}
        </div>
      </div>
    )
  }

  return (
    <div style={{
      display: "flex",
      flexDirection: "column",
      height: "100%",
      overflow: "hidden",
      backgroundColor: "var(--paper)",
      backgroundImage: "linear-gradient(var(--rule) 1px, transparent 1px), linear-gradient(90deg, var(--rule) 1px, transparent 1px)",
      backgroundSize: "28px 28px",
      flex: 1,
    }}>
      {/* Messages */}
      <div
        ref={messagesContainerRef}
        onScroll={handleScroll}
        style={{
          flex: 1,
          minHeight: 0,
          overflow: "auto",
          padding: "20px 16px",
          position: "relative",
        }}
      >
        {messages.length === 0 && (
          <div style={{
            textAlign: "center",
            padding: "60px 20px",
            fontFamily: "var(--mono)",
            fontSize: 12,
            color: "var(--ink-faint)",
            letterSpacing: "0.05em",
          }}>
            Ask a question about your documents.
            <br />
            Citations will link to the relevant page.
          </div>
        )}
        {messages.map(renderMessage)}
        <div ref={messagesEndRef} />
      </div>

      {/* Scroll-to-bottom button */}
      {showScrollBtn && (
        <button
          onClick={scrollToBottom}
          style={{
            position: "absolute",
            bottom: 80,
            right: 24,
            width: 32,
            height: 32,
            borderRadius: "50%",
            background: "var(--ink)",
            color: "white",
            border: "none",
            cursor: "pointer",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontSize: 14,
            boxShadow: "0 2px 8px rgba(0,0,0,0.2)",
            zIndex: 10,
          }}
          title="Scroll to bottom"
        >
          ↓
        </button>
      )}

      {/* Input */}
      <div style={{
        borderTop: "1px solid var(--rule-strong)",
        padding: "12px 16px",
        display: "flex",
        gap: 8,
        background: "var(--paper-dark)",
        flexShrink: 0,
      }}>
        <textarea
          ref={textareaRef}
          value={input}
          onChange={e => setInput(e.target.value)}
          onInput={handleTextareaInput}
          onKeyDown={handleKeyDown}
          placeholder="Ask about your documents..."
          rows={1}
          disabled={streaming}
          style={{
            flex: 1,
            resize: "none",
            fontFamily: "var(--sans)",
            fontSize: 14,
            padding: "8px 12px",
            border: "1.5px solid var(--ink)",
            background: "white",
            color: "var(--ink)",
            outline: "none",
            lineHeight: 1.4,
            maxHeight: 120,
            overflow: "auto",
          }}
        />
        {streaming ? (
          <button
            onClick={handleStop}
            style={{
              fontFamily: "var(--mono)",
              fontSize: 11,
              background: "var(--wrong)",
              border: "1px solid var(--wrong)",
              color: "white",
              padding: "0 20px",
              cursor: "pointer",
              letterSpacing: "0.05em",
              textTransform: "uppercase",
              alignSelf: "stretch",
              transition: "opacity 0.1s",
            }}
            onMouseEnter={e => e.currentTarget.style.opacity = "0.85"}
            onMouseLeave={e => e.currentTarget.style.opacity = "1"}
          >
            Stop
          </button>
        ) : (
          <button
            onClick={handleSend}
            disabled={!input.trim()}
            style={{
              fontFamily: "var(--mono)",
              fontSize: 11,
              background: !input.trim() ? "var(--ink-faint)" : "var(--ink)",
              border: "none",
              color: "white",
              padding: "0 20px",
              cursor: !input.trim() ? "not-allowed" : "pointer",
              letterSpacing: "0.05em",
              textTransform: "uppercase",
              alignSelf: "stretch",
              transition: "opacity 0.1s",
            }}
            onMouseEnter={e => { if (input.trim()) e.currentTarget.style.opacity = "0.85" }}
            onMouseLeave={e => e.currentTarget.style.opacity = "1"}
          >
            Send
          </button>
        )}
      </div>

      <style>{`
        @keyframes blink {
          50% { opacity: 0; }
        }
        @keyframes thinking {
          0%, 80%, 100% { opacity: 0.2; transform: scale(0.8); }
          40% { opacity: 1; transform: scale(1); }
        }
        .thinking-dot {
          display: inline-block;
          width: 6px;
          height: 6px;
          border-radius: 50%;
          background: var(--ink-faint);
          animation: thinking 1.4s infinite ease-in-out;
        }
        li > p {
          margin-bottom: 0;
        }
      `}</style>
    </div>
  )
}
