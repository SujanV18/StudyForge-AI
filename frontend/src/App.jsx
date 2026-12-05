import { useState, useEffect } from "react"
import BookShelf from "./components/BookShelf"
import QuizList from "./components/QuizList"
import UploadPanel from "./components/UploadPanel"
import QuizConfig from "./components/QuizConfig"
import QuizPanel from "./components/QuizPanel"
import ResultsPanel from "./components/ResultsPanel"
import TestSetPage from "./components/TestSetPage"
import StudyPage from "./components/StudyPage"
import StudyHistory from "./components/StudyHistory"
import StudyNotesPage from "./components/StudyNotesPage"
import QuizReviewPanel from "./components/QuizReviewPanel"
import GenerationJobStatus from "./components/GenerationJobStatus"
import TeacherReviewPage from "./components/TeacherReviewPage"
import GenerationJobList from "./components/GenerationJobList"
import Header from "./components/Header"
import { listDocuments, listQuizzes, listGenerationJobs, getTestSetQuestions, getTestSet, createStudyChat } from "./api"

const STAGES = {
  LIBRARY:        "library",
  UPLOAD:         "upload",
  CONFIG:         "config",
  QUIZ:           "quiz",
  RESULTS:        "results",
  TEST_SET:       "test_set",
  STUDY:          "study",
  STUDY_HISTORY:  "study_history",
  STUDY_NOTES:    "study_notes",
  QUIZ_REVIEW:    "quiz_review",
  GENERATION_JOB: "generation_job",
  TEACHER_REVIEW: "teacher_review",
}

export default function App() {
  const [stage, setStage] = useState(STAGES.LIBRARY)
  const [documents, setDocuments] = useState([])
  const [docsLoading, setDocsLoading] = useState(true)
  const [selectedDocIds, setSelectedDocIds] = useState(new Set())
  const [quizzes, setQuizzes] = useState([])
  const [quizzesLoading, setQuizzesLoading] = useState(true)
  const [testSetId, setTestSetId] = useState(null)
  const [questions, setQuestions] = useState([])
  const [reviewReport, setReviewReport] = useState(null)
  const [gradingResult, setGradingResult] = useState(null)
  const [testSetDetail, setTestSetDetail] = useState(null)
  const [studyError, setStudyError] = useState(null)
  const [currentChatId, setCurrentChatId] = useState(null)
  const [generationJobId, setGenerationJobId] = useState(null)
  const [generationJobs, setGenerationJobs] = useState([])

  async function refreshDocs() {
    try {
      setDocsLoading(true)
      const data = await listDocuments()
      setDocuments(data.documents || [])
    } catch {
      setDocuments([])
    } finally {
      setDocsLoading(false)
    }
  }

  async function refreshQuizzes() {
    try {
      setQuizzesLoading(true)
      const data = await listQuizzes()
      setQuizzes(data.quizzes || [])
    } catch {
      setQuizzes([])
    } finally {
      setQuizzesLoading(false)
    }
  }

  async function refreshGenerationJobs() {
    try {
      const data = await listGenerationJobs()
      setGenerationJobs(data.jobs || [])
    } catch {
      setGenerationJobs([])
    }
  }

  useEffect(() => {
    refreshDocs()
    refreshQuizzes()
    refreshGenerationJobs()
  }, [])

  function handleUploadComplete(results) {
    refreshDocs()
    setStage(STAGES.LIBRARY)
  }

  function handleToggleDoc(id) {
    setSelectedDocIds(prev => {
      const next = new Set(prev)
      next.has(id) ? next.delete(id) : next.add(id)
      return next
    })
  }

  function handleNewQuiz() {
    setTestSetId(null)
    setQuestions([])
    setGradingResult(null)
    setReviewReport(null)
    setStage(STAGES.CONFIG)
  }

  function handleQuestionsReady(result) {
    setGenerationJobId(result.id)
    setStage(STAGES.GENERATION_JOB)
  }

  function handleGradingComplete(result) {
    setGradingResult(result)
    setStage(STAGES.RESULTS)
    refreshQuizzes()
  }

  function handleBackToLibrary() {
    setStage(STAGES.LIBRARY)
    setTestSetId(null)
    setQuestions([])
    setGradingResult(null)
    setTestSetDetail(null)
    setReviewReport(null)
    setGenerationJobId(null)
    refreshDocs()
    refreshQuizzes()
    refreshGenerationJobs()
  }

  async function handleRetake(tsId) {
    try {
      const data = await getTestSetQuestions(tsId)
      setTestSetId(tsId)
      setQuestions(data.questions)
      setGradingResult(null)
      setTestSetDetail(null)
      setStage(STAGES.QUIZ)
    } catch (err) {
      console.error("Retake failed:", err)
    }
  }

  async function handleSelectTestSet(tsId) {
    try {
      const data = await getTestSet(tsId)
      setTestSetDetail(data)
      setStage(STAGES.TEST_SET)
    } catch (err) {
      console.error("Failed to load test set:", err)
    }
  }

  const btnStyle = {
    fontFamily: "var(--mono)",
    fontSize: 11,
    background: "var(--ink)",
    border: "1px solid var(--ink)",
    color: "white",
    padding: "7px 16px",
    cursor: "pointer",
    letterSpacing: "0.05em",
    textTransform: "uppercase",
    transition: "opacity 0.1s",
  }

  const iconBtnStyle = {
    fontFamily: "var(--mono)",
    fontSize: 16,
    background: "none",
    border: "1.5px solid var(--ink)",
    color: "var(--ink)",
    width: 32,
    height: 32,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    cursor: "pointer",
    padding: 0,
    lineHeight: 1,
    transition: "all 0.1s",
  }

  return (
    <div style={{ minHeight: "100vh" }}>
      <div style={{ position: "sticky", top: 0, zIndex: 100 }}>
        <Header
          onBack={handleBackToLibrary}
          showBack={stage !== STAGES.LIBRARY && stage !== STAGES.UPLOAD}
        />
      </div>

      {/* Breadcrumb for quiz flow */}
      {(stage === STAGES.CONFIG || stage === STAGES.QUIZ || stage === STAGES.RESULTS) && (
        <div style={{
          borderBottom: "1px solid var(--rule-strong)",
          background: "var(--paper-dark)",
          padding: "8px 40px",
          display: "flex",
          gap: 6,
          alignItems: "center",
          fontFamily: "var(--mono)",
          fontSize: 11,
          color: "var(--ink-faint)",
          letterSpacing: "0.08em",
          textTransform: "uppercase",
        }}>
          {["CONFIG", "QUIZ", "RESULTS"].map((s, i) => {
            const stageKey = [STAGES.CONFIG, STAGES.QUIZ, STAGES.RESULTS][i]
            const isActive = stage === stageKey
            const isDone = (
              (stageKey === STAGES.CONFIG && (stage === STAGES.QUIZ || stage === STAGES.RESULTS)) ||
              (stageKey === STAGES.QUIZ && stage === STAGES.RESULTS)
            )
            return (
              <span key={s} style={{ display: "flex", alignItems: "center", gap: 6 }}>
                {i > 0 && <span style={{ color: "var(--rule-strong)" }}>&rsaquo;</span>}
                <span style={{
                  color: isActive ? "var(--ink)" : isDone ? "var(--ink-faint)" : "var(--rule-strong)",
                  fontWeight: isActive ? "500" : "400",
                  borderBottom: isActive ? "1px solid var(--ink)" : "none",
                  paddingBottom: isActive ? 1 : 0,
                }}>
                  {s}
                </span>
              </span>
            )
          })}
        </div>
      )}

      {/* Main content */}
      <main style={{
        maxWidth: (stage === STAGES.LIBRARY || stage === STAGES.TEST_SET) ? 1100 : 860,
        margin: "0 auto",
        padding: "40px 24px",
      }}>
        {stage === STAGES.LIBRARY && (
          <div style={{
            display: "grid",
            gridTemplateColumns: "1fr 1.6fr",
            gap: 48,
            alignItems: "start",
          }}>
            {/* LEFT — Document Library */}
            <div>
              <div style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                marginBottom: 20,
              }}>
                <h2 style={{
                  fontFamily: "var(--serif)",
                  fontSize: 22,
                  fontWeight: 900,
                }}>
                  Document Library
                </h2>
                <div style={{ display: "flex", gap: 8 }}>
                  <button
                    onClick={() => setStage(STAGES.TEACHER_REVIEW)}
                    style={btnStyle}
                    onMouseEnter={e => e.target.style.opacity = "0.85"}
                    onMouseLeave={e => e.target.style.opacity = "1"}
                  >
                    Teacher Review
                  </button>
                  <button
                    onClick={async () => {
                      setStudyError(null)
                      if (selectedDocIds.size === 0) {
                        setStage(STAGES.STUDY_HISTORY)
                        return
                      }
                      if (selectedDocIds.size > 3) {
                        setStudyError("Study mode supports a maximum of 3 documents.")
                        return
                      }
                      try {
                        const { chat_id } = await createStudyChat([...selectedDocIds])
                        setCurrentChatId(chat_id)
                        setStage(STAGES.STUDY)
                      } catch (err) {
                        setStudyError("Failed to create study session.")
                        console.error(err)
                      }
                    }}
                    style={btnStyle}
                    onMouseEnter={e => e.target.style.opacity = "0.85"}
                    onMouseLeave={e => e.target.style.opacity = "1"}
                  >
                    Study
                  </button>
                  <button
                    onClick={() => setStage(STAGES.STUDY_NOTES)}
                    style={btnStyle}
                    onMouseEnter={e => e.target.style.opacity = "0.85"}
                    onMouseLeave={e => e.target.style.opacity = "1"}
                  >
                    Notes
                  </button>
                  <button
                    onClick={() => setStage(STAGES.UPLOAD)}
                    style={iconBtnStyle}
                    onMouseEnter={e => { e.currentTarget.style.background = "var(--ink)"; e.currentTarget.style.color = "white" }}
                    onMouseLeave={e => { e.currentTarget.style.background = "none"; e.currentTarget.style.color = "var(--ink)" }}
                  >
                    +
                  </button>
                </div>
              </div>
              <BookShelf
                documents={documents}
                selectedIds={selectedDocIds}
                onToggle={handleToggleDoc}
                loading={docsLoading}
              />
              {studyError && (
                <div style={{
                  fontFamily: "var(--mono)",
                  fontSize: 11,
                  color: "var(--wrong)",
                  marginTop: 8,
                  padding: "6px 10px",
                  background: "var(--wrong-bg)",
                  border: "1px solid var(--wrong)",
                }}>
                  {studyError}
                </div>
              )}
            </div>

            {/* RIGHT — Quizzes */}
            <div>
              <div style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                marginBottom: 20,
              }}>
                <h2 style={{
                  fontFamily: "var(--serif)",
                  fontSize: 22,
                  fontWeight: 900,
                }}>
                  Quizzes
                </h2>
                <button
                  onClick={handleNewQuiz}
                  style={btnStyle}
                  onMouseEnter={e => e.target.style.opacity = "0.85"}
                  onMouseLeave={e => e.target.style.opacity = "1"}
                >
                  New Quiz
                </button>
              </div>
              <QuizList
                quizzes={quizzes}
                loading={quizzesLoading}
                onSelectTestSet={handleSelectTestSet}
                onRetake={handleRetake}
                onNewQuiz={handleNewQuiz}
              />
            </div>
          </div>
        )}

        {stage === STAGES.LIBRARY && (
          <GenerationJobList
            jobs={generationJobs}
            onOpen={jobId => { setGenerationJobId(jobId); setStage(STAGES.GENERATION_JOB) }}
          />
        )}

        {stage === STAGES.UPLOAD && (
          <UploadPanel
            onComplete={handleUploadComplete}
            onBack={() => setStage(STAGES.LIBRARY)}
          />
        )}

        {stage === STAGES.CONFIG && (
          <QuizConfig
            allDocuments={documents}
            preSelectedIds={[...selectedDocIds]}
            onComplete={handleQuestionsReady}
          />
        )}

        {stage === STAGES.QUIZ_REVIEW && reviewReport && (
          <QuizReviewPanel
            result={reviewReport}
            onBack={() => setStage(STAGES.CONFIG)}
            onStart={() => setStage(STAGES.QUIZ)}
          />
        )}

        {stage === STAGES.QUIZ && (
          <QuizPanel
            testSetId={testSetId}
            questions={questions}
            onComplete={handleGradingComplete}
          />
        )}

        {stage === STAGES.RESULTS && (
          <ResultsPanel
            result={gradingResult}
            onRestart={handleBackToLibrary}
            onNewQuiz={handleNewQuiz}
            onRetake={() => handleRetake(testSetId)}
          />
        )}

        {stage === STAGES.TEST_SET && testSetDetail && (
          <TestSetPage
            data={testSetDetail}
            onRetake={() => handleRetake(testSetDetail.test_set.id)}
            onBack={handleBackToLibrary}
          />
        )}

        {stage === STAGES.STUDY_HISTORY && (
          <StudyHistory
            documents={documents}
            onResume={(chatId) => {
              setCurrentChatId(chatId)
              setStage(STAGES.STUDY)
            }}
            onBack={handleBackToLibrary}
          />
        )}

        {stage === STAGES.STUDY_NOTES && (
          <StudyNotesPage documents={documents} onBack={handleBackToLibrary} onTeacherReview={() => setStage(STAGES.TEACHER_REVIEW)} />
        )}

        {stage === STAGES.GENERATION_JOB && generationJobId && (
          <GenerationJobStatus
            jobId={generationJobId}
            onBack={handleBackToLibrary}
            onOpenTeacher={() => setStage(STAGES.TEACHER_REVIEW)}
          />
        )}

        {stage === STAGES.TEACHER_REVIEW && (
          <TeacherReviewPage onBack={handleBackToLibrary} />
        )}
      </main>

      {stage === STAGES.STUDY && currentChatId && (
        <StudyPage
          chatId={currentChatId}
          documents={documents}
          onExit={() => {
            setCurrentChatId(null)
            setStage(STAGES.LIBRARY)
          }}
        />
      )}
    </div>
  )
}
