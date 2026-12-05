import { useState, useRef, useEffect, useCallback } from "react"
import { Document, Page } from "react-pdf"
import "react-pdf/dist/Page/AnnotationLayer.css"
import "react-pdf/dist/Page/TextLayer.css"
import { getDocumentFileUrl, getStudyChat } from "../api"
import StudyChat from "./StudyChat"
import Header from "./Header"

const MOBILE_BREAKPOINT = 768
const HIGHLIGHT_LOCK_MS = 3000
const FADE_MS = 1500

export default function StudyPage({ chatId, documents, onExit }) {
  const [documentIds, setDocumentIds] = useState([])
  const [initialMessages, setInitialMessages] = useState(null)  // null = loading
  const [activeDocId, setActiveDocId] = useState(null)
  const [hydrationLoading, setHydrationLoading] = useState(true)
  const [numPages, setNumPages] = useState(null)
  const [pdfError, setPdfError] = useState(null)
  const [scrollToPage, setScrollToPage] = useState(null)
  const [leftWidth, setLeftWidth] = useState(() => window.innerWidth * 0.55)
  const [isMobile, setIsMobile] = useState(() => window.innerWidth < MOBILE_BREAKPOINT)
  const [mobilePanel, setMobilePanel] = useState("chat")
  const [pdfContainerWidth, setPdfContainerWidth] = useState(600)
  const pageRefs = useRef({})
  const containerRef = useRef(null)
  const rootRef = useRef(null)
  const isDragging = useRef(false)
  const highlightState = useRef(null)   // { chunkId, bboxes, lockedUntil }
  const canvasRefs = useRef({})          // pageNum → <canvas> element
  const fadeTimers = useRef({})          // pageNum → setTimeout id
  const lockTimer = useRef(null)
  const pdfScrollRef = useRef(null)      // the scrollable PDF pane div
  const pendingHighlight = useRef(null)  // bboxes to draw once page renders
  const pendingCentre = useRef(null)     // bboxes to centre-scroll on (cross-doc), cleared after use
  const pendingScrollPage = useRef(null) // fallback page number (cross-doc, no-bbox)

  // Hydrate chat data from server on mount
  useEffect(() => {
    async function hydrate() {
      try {
        const data = await getStudyChat(chatId)
        setDocumentIds(data.document_ids)
        setActiveDocId(data.document_ids[0])
        const hydrated = data.messages.map(m => ({
          role: m.role,
          content: m.content,
          aliasDataMap: m.alias_map ? JSON.parse(m.alias_map) : {}
        }))
        setInitialMessages(hydrated)
      } catch (err) {
        console.error("Failed to load chat:", err)
      } finally {
        setHydrationLoading(false)
      }
    }
    hydrate()
  }, [chatId])

  const activeDoc = documents.find(d => d.id === activeDocId)
  const fileUrl = activeDocId ? getDocumentFileUrl(activeDocId) : null

  // Track window resize for mobile breakpoint
  useEffect(() => {
    const handleResize = () => setIsMobile(window.innerWidth < MOBILE_BREAKPOINT)
    window.addEventListener("resize", handleResize)
    return () => window.removeEventListener("resize", handleResize)
  }, [])

  // Track PDF container width with ResizeObserver for responsive page rendering
  useEffect(() => {
    if (!containerRef.current) return
    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        setPdfContainerWidth(entry.contentRect.width)
      }
    })
    observer.observe(containerRef.current)
    return () => observer.disconnect()
  }, [])

  // Preload all PDFs on mount for instant switching
  useEffect(() => {
    documentIds.forEach(docId => {
      const url = getDocumentFileUrl(docId)
      fetch(url).catch(err => console.warn(`Failed to preload ${docId}:`, err))
    })
  }, [documentIds])

  function onDocumentLoadSuccess({ numPages: n }) {
    setNumPages(n)
    setPdfError(null)
  }

  function onDocumentLoadError(err) {
    setPdfError("Failed to load PDF: " + err.message)
    setNumPages(null)
  }

  // Scroll to page when citation is clicked — poll until page element exists
  useEffect(() => {
    if (!scrollToPage) return

    const attemptScroll = () => {
      if (pageRefs.current[scrollToPage]) {
        pageRefs.current[scrollToPage].scrollIntoView({ behavior: "smooth", block: "start" })
        setScrollToPage(null)
        return true
      }
      return false
    }

    if (attemptScroll()) return

    let attempts = 0
    const interval = setInterval(() => {
      attempts++
      if (attemptScroll() || attempts >= 20) {
        clearInterval(interval)
      }
    }, 100)

    return () => clearInterval(interval)
  }, [scrollToPage])

  const drawHighlights = useCallback((bboxes) => {
    if (!bboxes?.length) { console.log("[drawHighlights] no bboxes"); return }
    console.log("[drawHighlights] drawing", bboxes)
    for (const { page, rects } of bboxes) {
      const canvas = canvasRefs.current[page]
      if (!canvas) { console.warn(`[drawHighlights] no canvas for page ${page}`); continue }
      if (fadeTimers.current[page]) {
        clearTimeout(fadeTimers.current[page])
        fadeTimers.current[page] = null
      }
      const ctx = canvas.getContext("2d")
      const pdfPointWidth = parseFloat(canvas.dataset.pdfPointWidth || "0")
      const scale = pdfPointWidth > 0 ? canvas.width / pdfPointWidth : 1
      console.log(`[drawHighlights] page ${page}: canvas=${canvas.width}x${canvas.height} pdfPtW=${pdfPointWidth} scale=${scale.toFixed(3)} rects=${rects.length}`)
      ctx.clearRect(0, 0, canvas.width, canvas.height)
      ctx.fillStyle = "rgba(255, 220, 0, 0.35)"
      ctx.strokeStyle = "rgba(200, 160, 0, 0.5)"
      ctx.lineWidth = 1
      for (const [x0, y0, x1, y1] of rects) {
        ctx.fillRect(x0 * scale, y0 * scale, (x1 - x0) * scale, (y1 - y0) * scale)
        ctx.strokeRect(x0 * scale, y0 * scale, (x1 - x0) * scale, (y1 - y0) * scale)
      }
      canvas.style.transition = "none"
      canvas.style.opacity = "1"
    }
  }, [])

  const clearHighlights = useCallback((bboxes) => {
    if (!bboxes?.length) return
    pendingHighlight.current = null
    for (const { page } of bboxes) {
      const canvas = canvasRefs.current[page]
      if (!canvas) continue
      canvas.style.transition = `opacity ${FADE_MS}ms ease`
      canvas.style.opacity = "0"
      fadeTimers.current[page] = setTimeout(() => {
        const ctx = canvas.getContext("2d")
        ctx.clearRect(0, 0, canvas.width, canvas.height)
        fadeTimers.current[page] = null
      }, FADE_MS)
    }
  }, [])

  const centreScrollOnBboxes = useCallback((bboxes) => {
    if (!bboxes?.length) return
    const scrollEl = pdfScrollRef.current
    if (!scrollEl) return
    const firstEntry = bboxes[0]
    if (!firstEntry?.rects?.length) return
    const pageEl = pageRefs.current[firstEntry.page]
    if (!pageEl) {
      // Page element not rendered yet — fall back to scrollToPage
      setScrollToPage(firstEntry.page)
      return
    }
    const canvas = canvasRefs.current[firstEntry.page]
    const pdfPointWidth = parseFloat(canvas?.dataset?.pdfPointWidth || "0")
    const scale = (pdfPointWidth > 0 && canvas) ? canvas.width / pdfPointWidth : 1
    // Centre on the vertical midpoint of ALL rects across bbox entries
    const allY = bboxes.flatMap(entry =>
      (entry.rects || []).flatMap(([, y0, , y1]) => [y0 * scale, y1 * scale])
    )
    if (!allY.length) {
      setScrollToPage(firstEntry.page)
      return
    }
    const midY = (Math.min(...allY) + Math.max(...allY)) / 2
    // Use getBoundingClientRect to get page position relative to scroll container
    // (pageEl.offsetTop is relative to nearest positioned parent, not scrollEl)
    const pageRect = pageEl.getBoundingClientRect()
    const containerRect = scrollEl.getBoundingClientRect()
    const pageTopInContainer = pageRect.top - containerRect.top + scrollEl.scrollTop
    scrollEl.scrollTo({ top: pageTopInContainer + midY - scrollEl.clientHeight / 2, behavior: "smooth" })
  }, [])

  const handleCitationClick = useCallback((chunkId, page, bbox, eventType) => {
    const targetDocId = documentIds.find(id => chunkId.startsWith(id))
    // Use the bbox's actual page when available; fall back to citation page
    const hasBbox = bbox?.length > 0
    const bboxPage = hasBbox ? bbox[0].page : null
    const scrollPage = bboxPage ?? page

    if (eventType === "hover") {
      if (targetDocId && targetDocId !== activeDocId) return  // skip — wrong doc visible
      highlightState.current = { chunkId, bboxes: bbox, lockedUntil: null }
      drawHighlights(bbox)
      return
    }

    if (eventType === "hover-end") {
      const state = highlightState.current
      if (!state || state.chunkId !== chunkId) return
      if (state.lockedUntil && Date.now() < state.lockedUntil) return  // still locked
      highlightState.current = null
      clearHighlights(bbox)
      return
    }

    if (eventType === "click") {
      if (lockTimer.current) { clearTimeout(lockTimer.current); lockTimer.current = null }
      const lockedUntil = Date.now() + HIGHLIGHT_LOCK_MS
      highlightState.current = { chunkId, bboxes: bbox, lockedUntil }

      if (targetDocId && targetDocId !== activeDocId) {
        // Cross-doc: trigger doc switch, then let onRenderSuccess handle highlight/scroll
        setActiveDocId(targetDocId)
        if (hasBbox) {
          pendingHighlight.current = bbox
          pendingCentre.current = bbox
        } else {
          pendingScrollPage.current = scrollPage
        }
      } else {
        // Same-doc: immediate scroll and draw (no timeout needed)
        if (hasBbox) {
          pendingHighlight.current = bbox  // safety fallback for any unrendered pages
          centreScrollOnBboxes(bbox)
          drawHighlights(bbox)
        } else {
          setScrollToPage(scrollPage)
        }
      }

      if (isMobile) setMobilePanel("pdf")

      lockTimer.current = setTimeout(() => {
        const state = highlightState.current
        if (state?.chunkId === chunkId) {
          highlightState.current = null
          clearHighlights(bbox)
        }
        lockTimer.current = null
      }, HIGHLIGHT_LOCK_MS)
    }
  }, [activeDocId, documentIds, isMobile, drawHighlights, clearHighlights])

  // Reset state when switching documents
  useEffect(() => {
    setNumPages(null)
    setPdfError(null)
    pageRefs.current = {}
    canvasRefs.current = {}
    highlightState.current = null
  }, [activeDocId])

  // Drag-to-resize handlers (desktop only)
  const handleMouseDown = useCallback((e) => {
    e.preventDefault()
    isDragging.current = true
    if (rootRef.current) rootRef.current.style.userSelect = "none"
  }, [])

  useEffect(() => {
    const handleMouseMove = (e) => {
      if (!isDragging.current || !rootRef.current) return
      const containerWidth = rootRef.current.clientWidth
      const clamped = Math.max(300, Math.min(e.clientX, containerWidth - 300))
      setLeftWidth(clamped)
    }

    const handleMouseUp = () => {
      if (!isDragging.current) return
      isDragging.current = false
      if (rootRef.current) rootRef.current.style.userSelect = ""
    }

    window.addEventListener("mousemove", handleMouseMove)
    window.addEventListener("mouseup", handleMouseUp)
    return () => {
      window.removeEventListener("mousemove", handleMouseMove)
      window.removeEventListener("mouseup", handleMouseUp)
    }
  }, [])

  function handleDocTabClick(docId) {
    setActiveDocId(docId)
    if (isMobile) setMobilePanel("pdf")
  }

  const pageWidth = Math.max(pdfContainerWidth - 32, 200)

  return (
    <div ref={rootRef} style={{
      position: "fixed",
      top: 0,
      left: 0,
      right: 0,
      bottom: 0,
      display: "flex",
      flexDirection: "column",
      background: "var(--paper)",
      zIndex: 200,
    }}>
      <Header
        onBack={onExit}
        rightContent={
          isMobile && mobilePanel === "pdf" ? (
            <button
              onClick={() => setMobilePanel("chat")}
              style={{
                fontFamily: "var(--mono)",
                fontSize: 12,
                background: "none",
                border: "1px solid rgba(255,255,255,0.3)",
                color: "rgba(255,255,255,0.8)",
                padding: "5px 14px",
                cursor: "pointer",
                letterSpacing: "0.05em",
                transition: "opacity 0.1s",
              }}
              onMouseEnter={e => e.currentTarget.style.opacity = "0.7"}
              onMouseLeave={e => e.currentTarget.style.opacity = "1"}
            >
              Chat
            </button>
          ) : null
        }
      >
        {/* Document tabs */}
        <div style={{
          display: "flex",
          gap: 0,
          flex: 1,
          overflow: "auto",
          borderLeft: "1px solid rgba(255,255,255,0.15)",
        }}>
          {documentIds.map(docId => {
            const doc = documents.find(d => d.id === docId)
            const isActive = docId === activeDocId && (!isMobile || mobilePanel === "pdf")
            return (
              <button
                key={docId}
                onClick={() => handleDocTabClick(docId)}
                style={{
                  background: "none",
                  border: "none",
                  borderBottom: isActive ? "2px solid white" : "2px solid transparent",
                  color: isActive ? "white" : "rgba(255,255,255,0.45)",
                  fontFamily: "var(--mono)",
                  fontSize: 11,
                  padding: "8px 16px",
                  cursor: "pointer",
                  whiteSpace: "nowrap",
                  letterSpacing: "0.06em",
                  textTransform: "uppercase",
                  fontWeight: isActive ? 500 : 400,
                  transition: "color 0.1s",
                }}
              >
                {doc ? doc.filename : docId.slice(0, 8)}
              </button>
            )
          })}
        </div>
      </Header>

      {/* Content — single layout, CSS toggles visibility */}
      <div style={{
        display: "flex",
        flexDirection: "row",
        flex: 1,
        minHeight: 0,
        overflow: "hidden",
      }}>
        {/* PDF pane */}
        <div
          ref={el => { containerRef.current = el; pdfScrollRef.current = el }}
          style={{
            ...(isMobile
              ? { display: mobilePanel === "pdf" ? "block" : "none", flex: 1 }
              : { width: leftWidth, flexShrink: 0 }
            ),
            overflow: "auto",
            background: "var(--paper-dark)",
            padding: 16,
          }}
        >
          {pdfError ? (
            <div style={{
              fontFamily: "var(--mono)",
              fontSize: 12,
              color: "var(--wrong)",
              padding: 24,
              textAlign: "center",
            }}>
              {pdfError}
            </div>
          ) : activeDoc && !activeDoc.filename.toLowerCase().endsWith(".pdf") ? (
            <div style={{
              fontFamily: "var(--mono)",
              fontSize: 12,
              color: "var(--ink-faint)",
              padding: 24,
              textAlign: "center",
            }}>
              PDF preview is only available for PDF documents.
            </div>
          ) : (
            <Document
              file={fileUrl}
              onLoadSuccess={onDocumentLoadSuccess}
              onLoadError={onDocumentLoadError}
              loading={
                <div style={{
                  fontFamily: "var(--mono)",
                  fontSize: 12,
                  color: "var(--ink-faint)",
                  padding: 24,
                  textAlign: "center",
                }}>
                  Loading PDF...
                </div>
              }
            >
              {numPages && Array.from({ length: numPages }, (_, i) => {
                const pageNumber = i + 1
                return (
                  <div
                    key={pageNumber}
                    ref={el => { pageRefs.current[pageNumber] = el }}
                    style={{ position: "relative", marginBottom: 12, display: "inline-block" }}
                  >
                    <Page
                      pageNumber={pageNumber}
                      width={pageWidth}
                      renderTextLayer={true}
                      renderAnnotationLayer={true}
                      onRenderSuccess={(page) => {
                        const canvas = canvasRefs.current[pageNumber]
                        if (!canvas) return
                        if (page.originalWidth) {
                          canvas.dataset.pdfPointWidth = String(page.originalWidth)
                        }
                        // Match canvas to actual rendered page size
                        if (page.originalWidth && page.originalHeight) {
                          const ratio = page.originalHeight / page.originalWidth
                          const h = Math.round(pageWidth * ratio)
                          canvas.width = pageWidth
                          canvas.height = h
                          canvas.style.height = h + "px"
                        }
                        // Scroll-centre for cross-doc (only once, then clear)
                        const centre = pendingCentre.current
                        if (centre?.some(b => b.page === pageNumber)) {
                          pendingCentre.current = null
                          setTimeout(() => centreScrollOnBboxes(centre), 50)
                        }
                        // No-bbox fallback scroll for cross-doc
                        if (pendingScrollPage.current === pageNumber) {
                          pendingScrollPage.current = null
                          setTimeout(() => setScrollToPage(pageNumber), 50)
                        }
                        // Draw any pending highlight for this page
                        const pending = pendingHighlight.current
                        if (pending?.some(b => b.page === pageNumber)) {
                          setTimeout(() => drawHighlights(pending), 50)
                        }
                      }}
                    />
                    <canvas
                      ref={el => {
                        if (el && !canvasRefs.current[pageNumber]) {
                          canvasRefs.current[pageNumber] = el
                          el.width = pageWidth
                          el.height = Math.round(pageWidth * 1.414)  // placeholder; corrected in onRenderSuccess
                        }
                      }}
                      style={{
                        position: "absolute",
                        top: 0,
                        left: 0,
                        width: pageWidth,
                        pointerEvents: "none",
                        opacity: 0,
                      }}
                    />
                    <div style={{
                      fontFamily: "var(--mono)",
                      fontSize: 10,
                      color: "var(--ink-faint)",
                      textAlign: "center",
                      padding: "4px 0",
                      letterSpacing: "0.06em",
                    }}>
                      Page {pageNumber} of {numPages}
                    </div>
                  </div>
                )
              })}
            </Document>
          )}
        </div>

        {/* Drag handle — desktop only */}
        {!isMobile && (
          <div
            onMouseDown={handleMouseDown}
            style={{
              width: 4,
              flexShrink: 0,
              cursor: "col-resize",
              background: "var(--rule-strong)",
              transition: "background 0.1s",
            }}
            onMouseEnter={e => e.currentTarget.style.background = "var(--ink)"}
            onMouseLeave={e => { if (!isDragging.current) e.currentTarget.style.background = "var(--rule-strong)" }}
          />
        )}

        {/* Chat pane — always mounted, hidden via CSS on mobile */}
        <div style={{
          ...(isMobile
            ? { display: mobilePanel === "chat" ? "flex" : "none" }
            : { display: "flex" }
          ),
          flex: 1,
          minHeight: 0,
        }}>
          {initialMessages !== null && (
            <StudyChat
              chatId={chatId}
              initialMessages={initialMessages}
              onCitationClick={handleCitationClick}
            />
          )}
          {initialMessages === null && (
            <div style={{ padding: "20px", color: "var(--ink-faint)" }}>
              Loading chat...
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
