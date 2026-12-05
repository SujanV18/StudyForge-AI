<h1 align="center">📚 StudyForge AI</h1>

<p align="center"><strong>Turn course material into a smarter way to study.</strong><br />Upload course documents, create source-grounded notes and quizzes, and learn with an AI tutor that cites its sources. Teacher review keeps generated content private until approval.</p>

<p align="center">
  <a href="https://aa-hugger-cramrag.hf.space"><img src="https://img.shields.io/badge/Live%20Demo-Try%20StudyForge-5B5BD6?style=for-the-badge&logo=huggingface&logoColor=white" alt="Try the live StudyForge demo" /></a>
  <a href="https://github.com/SujanV18/StudyForge-AI"><img src="https://img.shields.io/badge/GitHub-StudyForge--AI-181717?style=for-the-badge&logo=github" alt="StudyForge AI on GitHub" /></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-FastAPI-3776AB?style=flat&logo=python&logoColor=white" alt="Python and FastAPI" />
  <img src="https://img.shields.io/badge/React-Vite-61DAFB?style=flat&logo=react&logoColor=black" alt="React and Vite" />
  <img src="https://img.shields.io/badge/RAG-Cited%20Answers-6B8E23?style=flat" alt="Retrieval augmented generation with citations" />
</p>

---

## 🧭 Contents

| Start here | Explore | Build and run |
|---|---|---|
| [Overview](#overview) · [Features](#key-features) · [Tech stack](#tech-stack) | [Architecture](#architecture) · [Retrieval](#retrieval-pipeline) · [Quizzes](#quiz-generation--grading) · [Study mode](#study-mode) | [Deployment](#deployment) · [Local setup](#local-setup-for-notes-and-a2a-review) · [n8n and teacher review](#n8n-generation-and-teacher-approval) |
| [Agent roles and A2A](#study-notes-agent-roles-and-a2a-reviewer) · [Design decisions](#design-decisions) · [Limitations](#known-limitations) | [Retrieval evaluation](#retrieval-pipeline-evaluation) · [RAGAS evaluation](#ragas-end-to-end-evaluation) | [States and migration](#states-and-migration) · [Troubleshooting](#troubleshooting) |

---

## ✨ Overview

StudyForge AI is a full-stack retrieval-augmented generation (RAG) application. It takes PDF and text documents, indexes their content, and brings notes, quizzes, and interactive study into one workspace.

- **Quiz mode** — create configurable, document-grounded quizzes, take them, and review graded results with explanations and source citations.
- **Study mode** — use a split-pane PDF reader and streaming AI tutor; citations jump to the page and highlight the supporting passage.
- **Teacher review** — inspect generated notes and quiz questions, reviewer findings, and citations before approving content for students.

The project was built with deliberate engineering rigour: retrieval was evaluated systematically with custom tooling, chunking parameters were tuned via failure analysis rather than guesswork, and the full eval arc (baseline → failure diagnosis → parameter tuning → final benchmark) is documented and reproducible.

---

## 🚀 Key Features

**Document management**
- Upload PDFs or plain text files
- Multi-document support — generate quizzes or start study sessions across multiple files
- Scanned PDF detection with user-facing warning (no OCR)

**Quiz mode**
- Four question types: single-chunk, multi-chunk, document-wide, and multi-select
- Configurable type mix and question count per quiz
- Shuffled answer options with A–D keyboard shortcuts
- Graded results with per-question LLM-generated explanations and collapsible source material
- Attempt history tracked per test set; retake from results screen

**Study mode**
- Split-pane: resizable PDF viewer (left) + streaming AI chat (right)
- Per-document tab strip for multi-document sessions (up to 3 documents)
- Citation pills in AI responses that scroll the PDF to the cited page and highlight the source passage with a canvas overlay
- Word-level bounding boxes computed at ingest time (PyMuPDF) and stored in ChromaDB metadata
- Persistent study chat sessions stored in SQLite; resumable across page reloads
- Markdown + syntax highlighting in chat responses (react-markdown, remark-gfm, react-syntax-highlighter, KaTeX for math)

**StudyForge AI study material workflow**
- Generate and save structured study notes from selected uploaded PDFs or text files. The Content Analyst processes every indexed chunk in bounded batches and supplements each batch with related RAG results.
- Summary points, outline points, concepts, and definitions carry source chunk IDs. PDF citations link to the cited page.
- Quiz generation uses the named Quiz Creator and sends every question to the separately addressable Accuracy Reviewer over A2A. Unsupported questions get up to two revisions by default; questions that still fail are rejected and excluded from saved quizzes.
- Saved quiz questions retain source references and the Accuracy Reviewer verdict. Reviewer outages fail closed, so an unreviewed quiz is not created.
- Generated notes and quizzes pass through n8n and remain private drafts until a configured teacher approves and n8n confirms persistence.

**Retrieval quality**
- RRF (Reciprocal Rank Fusion) combining dense and BM25 retrieval
- Cross-encoder reranking (ms-marco-MiniLM-L-6-v2)
- Query decomposition for multi-topic study queries
- HyDE (Hypothetical Document Embeddings) — env-gated, on in production
- Final Hit@5: **0.800**, MRR@5: **0.767** on single-topic eval set

---

## 🧰 Tech Stack

| Layer | Local | Production |
|---|---|---|
| LLM | Qwen3-8B via Ollama | Llama 3.3 70B via Groq API |
| Embeddings | Qwen3-Embedding via Ollama | BAAI/bge-small-en-v1.5 (sentence-transformers, in-process) |
| Vector store | ChromaDB PersistentClient | same |
| Reranker | ms-marco-MiniLM-L-6-v2 | same |
| Chunking | LangChain RecursiveCharacterTextSplitter | same |
| PDF parsing | PyMuPDF (fitz) | same |
| Backend | FastAPI (fully async) + aiosqlite | same |
| Database | SQLite | SQLite (mounted at /data) |
| Frontend | React + Vite | React + Vite (static build served by FastAPI) |
| Deployment | Local | HuggingFace Spaces (Docker) |

---

## 🏗️ Architecture

### System Overview

```text
┌─────────────────┐       ┌───────────────────────────────────────────────┐
│  React frontend │──────▶│ FastAPI                                       │
│  upload / study │       │ ingestion · RAG · agents · teacher review     │
└─────────────────┘       └──────────────┬────────────────────────────────┘
                                          │
                   ┌──────────────────────┴──────────────────────┐
                   ▼                                             ▼
          ┌──────────────────┐                         ┌──────────────────┐
          │ SQLite           │                         │ ChromaDB         │
          │ jobs · drafts ·  │                         │ embeddings ·    │
          │ audit · outputs  │                         │ PDF citations   │
          └──────────────────┘                         └──────────────────┘
                   ▲
                   │ authenticated callbacks
          ┌────────┴─────────┐
          │ n8n orchestration│────▶ generation and finalization
          └──────────────────┘
```

**Generation path:** request → durable job → n8n → backend RAG and agent pipeline → private draft → teacher decision → n8n finalization → student-facing output.

In production, FastAPI serves the compiled React build directly — there is no separate frontend server. All API calls from the browser use relative paths (no CORS required). Persistent data (SQLite + ChromaDB + uploaded PDFs) lives at `/data`, mounted as a HuggingFace storage bucket.

---

### Backend

**`backend/main.py`** — FastAPI application. Async lifespan initialises the database on startup. All routes are async; CPU-bound work (embedding, reranking, PDF parsing) runs in a thread pool via `asyncio.get_running_loop().run_in_executor(None, ...)` to avoid blocking the event loop.

Key routes:

| Method | Path | Purpose |
|---|---|---|
| POST | `/upload` | Ingest one or more PDFs/text files; returns document IDs |
| POST | `/generation-jobs` | Create an idempotent n8n generation job |
| GET | `/generation-jobs` | List recent job status and errors |
| GET | `/generation-jobs/{id}` | Read job status and retry details |
| POST | `/generation-jobs/{id}/retry` | Safely retry a failed job through n8n |
| POST | `/generate`, `/notes/generate` | Compatibility job-creation endpoints; these never generate directly |
| POST | `/internal/generation-jobs/{id}/run` | Authenticated n8n callback for the existing agent pipeline |
| POST | `/internal/generation-drafts/{id}/finalize` | Authenticated, idempotent n8n callback for an approved version |
| GET/POST | `/auth/*` | Teacher session, login, logout, and CSRF token |
| GET | `/teacher/review-queue` | Authenticated teacher review queue |
| GET | `/teacher/drafts/{id}` | Read one draft, citations, review results, and history |
| POST | `/teacher/drafts/{id}/decision` | Approve, reject, or request changes |
| POST | `/teacher/drafts/{id}/retry-finalization` | Retry persistence for an approved draft |
| GET | `/notes` | List saved study notes |
| GET | `/notes/{id}` | Open saved study notes with source citations |
| DELETE | `/notes/{id}` | Delete saved study notes |
| POST | `/grade` | Grade a quiz submission; persist attempt to SQLite |
| GET | `/documents` | List all documents |
| GET | `/documents/{id}/file` | Serve raw PDF bytes for the study-mode viewer |
| GET | `/documents/{id}/test-sets` | List test sets for a document |
| POST | `/study/chats` | Create a new persistent study session |
| POST | `/study/chats/{id}/message` | Stream a reply via SSE; persist both turns |
| GET | `/study/chats/{id}` | Hydrate a study session (messages + alias maps) |
| DELETE | `/study/chats/{id}` | Delete a study session |

**`backend/src/ingest.py`** — full ingestion pipeline:
1. PDF text extraction via PyMuPDF, page-tagged
2. Scanned PDF detection (text length < 100 chars → reject)
3. Chunking with `RecursiveCharacterTextSplitter` (1200 chars, 480 overlap)
4. Word-level bounding box extraction per chunk (8-word anchor phrase, progressive fallback for short/repeated text, empty token filtering)
5. Embedding via `embed()` (Ollama locally, sentence-transformers in prod)
6. Store to ChromaDB with bbox JSON in metadata
7. Store chunk records to SQLite
8. Save raw PDF bytes to `/data/uploads/{document_id}.pdf`

**`backend/src/llm_client.py`** — LLM abstraction layer. Branches on `LLM_PROVIDER` env var: `ollama` uses the native `/api/chat` streaming format; `groq` uses OpenAI-compatible SSE. The `embed()` function branches on `EMBEDDING_PROVIDER`: `ollama` calls local Ollama; `sentence_transformers` runs `BAAI/bge-small-en-v1.5` in-process (lazy-loaded, singleton).

**`backend/config.py`** — Pydantic Settings. All configuration is env-var driven; `.env` file for local dev. Key settings:

```
LLM_PROVIDER          = ollama | groq
GROQ_API_KEY          = ...
GROQ_MODEL            = llama-3.3-70b-versatile
EMBEDDING_PROVIDER    = ollama | sentence_transformers
CHUNK_SIZE            = 1200
CHUNK_OVERLAP         = 480
ENABLE_HYDE           = false (local) | true (prod)
ENABLE_RRF            = true
ENABLE_CROSS_ENCODER  = true
DATA_DIR              = ./data (local) | /data (prod)  [via os.getenv, not in config.py]
```

---

### Database Schema

SQLite with WAL mode and foreign key enforcement. All async access via `aiosqlite`.

```
documents
  id           TEXT PK
  filename     TEXT
  upload_time  TEXT
  chunk_count  INTEGER
  doc_preview  TEXT          ← first 500 chars of extracted text

chunks
  id           TEXT PK
  document_id  TEXT → documents.id
  chunk_index  INTEGER
  page_number  INTEGER
  text         TEXT

test_sets
  id           TEXT PK
  document_id  TEXT → documents.id
  document_ids TEXT          ← JSON list (multi-doc support)
  quiz_id      TEXT → quizzes.id
  created_at   TEXT
  n_questions  INTEGER
  mix_config   TEXT          ← JSON {"single_chunk": 0.4, ...}

questions
  id              INTEGER PK AUTOINCREMENT
  test_set_id     TEXT → test_sets.id
  question_index  INTEGER
  question_type   TEXT
  question_text   TEXT
  options         TEXT       ← JSON {"A": "...", "B": "...", ...}
  correct_answers TEXT       ← JSON list (supports multi-select)
  source_chunk_ids TEXT      ← JSON list; attached at generation time

attempts
  id           TEXT PK
  test_set_id  TEXT → test_sets.id
  started_at   TEXT
  completed_at TEXT
  score        INTEGER
  total        INTEGER

attempt_answers
  id           INTEGER PK AUTOINCREMENT
  attempt_id   TEXT → attempts.id
  question_id  INTEGER → questions.id
  user_answers TEXT       ← JSON list
  is_correct   INTEGER

quizzes
  id           TEXT PK
  document_ids TEXT       ← JSON list (canonical sort key)
  name         TEXT
  created_at   TEXT

study_chats
  id           TEXT PK
  created_at   TEXT
  updated_at   TEXT

study_chat_documents
  chat_id      TEXT → study_chats.id  (CASCADE DELETE)
  document_id  TEXT → documents.id
  PRIMARY KEY (chat_id, document_id)

study_messages
  id           INTEGER PK AUTOINCREMENT
  chat_id      TEXT → study_chats.id  (CASCADE DELETE)
  role         TEXT  CHECK(role IN ('user','assistant'))
  content      TEXT
  alias_map    TEXT  ← JSON; stores c0→chunk_id+page+bbox mapping per assistant turn
  created_at   TEXT
```

**Generation and approval tables:**

| Table | Purpose |
|---|---|
| `generation_jobs` | Durable request, selected documents, state, attempts, and error details |
| `generation_drafts` | Versioned notes and quiz output kept private pending teacher review |
| `draft_events` | Teacher decisions and system events with actor, version, timestamp, and comment |
| `finalized_outputs` | Unique record of successfully published artifacts for idempotent finalization |

The `source_chunk_ids` on `questions` and `alias_map` on `study_messages` eliminate second-pass retrieval at grading and citation-hydration time. Drafts use their own versioned records and are only published to student-facing tables after approval.

---

### Frontend

React + Vite, single-page application.

**Main screens and components:**

```
App.jsx                     ← app navigation and screen state
  ├── Header.jsx             ← top navigation bar
  ├── Library.jsx            ← document grid + quiz list; entry point
  │     ├── BookShelf.jsx    ← visual bookshelf document selector with hover/select states
  │     └── QuizList.jsx     ← list of saved quizzes with rename/delete
  ├── UploadPanel.jsx        ← drag-and-drop multi-file upload with progress stages
  ├── QuizConfig.jsx         ← question count + type mix sliders (additive display, no auto-correct)
  ├── GenerationJobStatus.jsx ← n8n job progress, errors, and safe retry
  ├── GenerationJobList.jsx  ← recent generation jobs
  ├── TeacherReviewPage.jsx  ← authenticated draft review and approval
  ├── QuizPanel.jsx          ← shuffled questions, A–D keyboard shortcuts, progress bar
  ├── ResultsPanel.jsx       ← score, per-question cards with type badge + collapsible source
  ├── TestSetPage.jsx        ← two-column: metadata card + folder-tab panel (Questions / Attempt History)
  ├── StudyPage.jsx          ← split-pane: react-pdf viewer + StudyChat, resizable divider
  │     └── StudyChat.jsx    ← SSE streaming, citation pills, canvas highlight overlay
  ├── StudyHistory.jsx       ← list of past study sessions; resume or delete
  └── LoadingIndicator.jsx   ← shimmer bar with rotating stage labels
```

**Generation and approval flow:**
```
Library ──→ Configure notes or quiz ──→ Job status ──→ Private draft
                                                   └──→ Teacher Review
                                                         ├── Request changes ──→ New draft version
                                                         ├── Reject
                                                         └── Approve ──→ Finalize ──→ Student library
```

Study sessions remain available from the library and Study History; completed quizzes open from the existing quiz list.

**API client (`api.js`):** Axios instance with `VITE_API_URL` base (empty string in prod → relative paths; `http://localhost:8000` in dev). 600s timeout for long ingest operations.

---

## 🔎 Retrieval Pipeline

### Ingestion

```
PDF bytes
  └─► PyMuPDF text extraction (page-tagged, page numbers 1-indexed)
        └─► _clean_page(): strip lone page numbers, collapse blank lines
              └─► RecursiveCharacterTextSplitter (1200 chars, 480 overlap)
                    └─► bbox extraction: 8-word anchor → PyMuPDF word search → JSON stored in ChromaDB metadata
                          └─► embed() → ChromaDB upsert
                                └─► SQLite insert (document + chunks)
                                      └─► PDF saved to /data/uploads/{id}.pdf
```

Chunking uses `RecursiveCharacterTextSplitter` with separators `["\n\n", "\n", ".", " ", ""]` — tries paragraph breaks first, then line breaks, then sentence boundaries, then character-level. 40% overlap (480/1200) ensures boundary-spanning content appears fully in at least one chunk; this was the single highest-impact parameter change in the eval (+26.6pp Hit@5).

### Query Processing

Before retrieval, queries optionally pass through two preprocessing steps:

**Query decomposition** (`_decompose_query`): The LLM detects if a query spans multiple distinct topics and splits it into sub-queries. Each sub-query gets its own retrieval pass; results are unioned with deduplication. This is the only mechanism capable of surfacing both relevant chunks for cross-document multi-topic queries.

**HyDE** (`generate_hypothetical_answer`): The LLM generates a short hypothetical passage that would answer the query. The hypothetical is embedded instead of the raw query, improving recall for narrow technical queries by matching vocabulary to the document's language. Env-gated (`ENABLE_HYDE`); off locally (too slow with Qwen3-8B), on in production (Groq is fast enough).

### Retrieval & Reranking

```
query (or sub-queries)
  └─► embed() → ChromaDB query (n_results=8 quiz / 15 study)
        └─► distance filter (threshold=0.65; fallback to closest chunk if all filtered)
              └─► BM25 score on candidate pool (rank_bm25)
                    └─► RRF fusion: combined_score = 1/(k+dense_rank) + 1/(k+bm25_rank)
                          └─► cross-encoder rerank (ms-marco-MiniLM-L-6-v2)
                                └─► top-K chunks returned
```

Different configs for quiz vs study: both use the same distance threshold (0.65), but quiz retrieves a smaller candidate pool (n_results=8) while study uses a larger pool (n_results=15) to support wider exploratory queries.

Per-document retrieval with deduplication by `chunk_id` ensures multi-document queries don't return duplicate chunks when the same passage appears in multiple collections.

---

## 📝 Quiz Generation & Grading

**Generation** (`backend/src/generate.py`):

Four question types, each with a distinct chunk sampling strategy:

| Type | Sampling | Tests |
|---|---|---|
| `single_chunk` | One random chunk | Focused recall from a single passage |
| `multi_chunk` | Anchor chunk + similar chunks via retrieval | Synthesis across adjacent content |
| `document_wide` | 5 evenly-spaced chunks across document | High-level understanding |
| `multi_select` | Anchor chunk + similar chunks via retrieval | Multi-correct MCQ (select all that apply) |

The `mix` parameter (e.g. `{"single_chunk": 0.4, "multi_chunk": 0.3, "document_wide": 0.2, "multi_select": 0.1}`) is validated server-side (must sum to 1.0). Questions are generated sequentially via `run_in_executor` (each LLM call runs in a thread pool but is awaited individually). A noise filter removes chunks that are mostly navigation text, figure captions, citations, or numeric-heavy content before sampling.

**Source attachment at generation time:** The retrieved source chunks are carried on the private draft and, after approval, stored directly on the `questions` row (`source_chunk_ids`). Grading reads those persisted sources rather than re-querying ChromaDB, avoiding source drift and an extra retrieval hop.

**Grading** (`backend/src/grade.py`):

Each question is graded by the LLM with access to the original source chunks. The grader returns:
- `is_correct` — boolean (supports partial credit for multi-select in future)
- `explanation` — explains why the correct answer is correct
- `citations` — specific lines from the source text supporting the answer

For multi-select questions, correctness requires exact match on the set of correct answers.

---

## 📖 Study Mode

Study sessions are persistent: each session has a UUID, is linked to 1–3 documents via a junction table, and all messages (user + assistant) are stored in SQLite with their alias maps. Sessions can be resumed from the Study History page; the split-pane hydrates from the database on mount.

**SSE streaming protocol:**

The study chat endpoint (`POST /study/chats/{id}/message`) streams Server-Sent Events:

```
data: {"type": "chunks", "chunks": [...], "alias_map": {"c0": {...}, "c1": {...}}}
data: "Here is the explanation..."
data: " The key point <cite id=\"c0\" /> is..."
data: [DONE]
```

The frontend processes the `chunks` event first, building the canvas highlight map, then streams text tokens into the chat bubble. Citation markers (`<cite id="c0" />`, `[c0]`, `<c0 />`) are preprocessed to markdown hash links before rendering, which work correctly inside all inline contexts (bold, italic, etc.).

**PDF highlighting:**

Bounding boxes are extracted at ingest time per chunk using an 8-word anchor phrase. At study time, the alias map in the SSE `chunks` event maps each alias (`c0`, `c1`, ...) to `{chunk_id, page, bbox}`. When the user hovers or clicks a citation pill:
1. The PDF viewer scrolls to the cited page
2. A canvas overlay draws a yellow highlight rectangle over the bounding box (1500ms lock, 300ms fade)
3. Cross-document citations use a `pendingHighlight` state resolved on `onRenderSuccess`

---

## 🚢 Deployment

Single Dockerfile, two-stage build:

1. **Node stage** — `npm install` + `vite build` → `dist/`
2. **Python stage** — installs CPU-only torch (2.5.1+cpu), sentence-transformers, and all other deps; pre-downloads `BAAI/bge-small-en-v1.5` into the image layer; copies backend source and React `dist/` into `backend/static/`

FastAPI mounts `static/assets` as a `StaticFiles` route and serves `index.html` for all unmatched paths (SPA fallback). The pdf.js worker (`pdf.worker.min.mjs`) is copied from `node_modules/pdfjs-dist/build/` into `frontend/public/` at dev time, ensuring it lands in `dist/` and is served as a static asset.

**HuggingFace Spaces configuration:**
- SDK: Docker, `app_port: 7860`
- Storage bucket mounted at `/data` (Read & Write) — persists SQLite, ChromaDB, and uploaded PDFs across restarts
- `GROQ_API_KEY` stored as a Space secret
- Environment variables set at container level: `ENVIRONMENT=production`, `LLM_PROVIDER=groq`, `EMBEDDING_PROVIDER=sentence_transformers`, `ENABLE_HYDE=true`, `ENABLE_RRF=true`, `ENABLE_CROSS_ENCODER=true`

**Local dev setup:**

```bash
# Backend
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# Frontend
cd frontend
npm install
cp node_modules/pdfjs-dist/build/pdf.worker.min.mjs public/
npm run dev
```

Requires Ollama running locally with `qwen3:8b` and `qwen3-embedding` pulled.

---

## 📊 Retrieval Pipeline Evaluation

### Overview

The retrieval pipeline was evaluated systematically across four stages: initial benchmark, failure analysis, parameter tuning, and final benchmark. All eval code lives in `backend/eval/` and is fully reproducible.

### Eval Set Construction

**Single-topic eval set (30 queries):** Ground-truth (query, chunk_id) pairs. Sources: existing quiz questions mined from the database (questions carry their source chunk ID at generation time), plus synthetic pairs generated by prompting the LLM with a chunk. Duplicates by chunk ID were removed.

**Multi-topic eval set (20 queries):** Each pair was generated by sampling two chunks from different documents and asking the LLM to write a question requiring both passages. Each pair carries two ground-truth chunk IDs.

**Limitations:** 30 queries means each query is worth 3.3pp of Hit@5. Results are directionally reliable; absolute numbers carry ±5–10pp uncertainty.

### Metrics

- **Hit@K** — did the relevant chunk appear in the top-K results? Primary metric.
- **MRR@K** — mean reciprocal rank; captures ranking quality within successful retrievals.
- **Precision@K** — fraction of top-K results that were relevant.
- **Hit@K (strict/partial)** — for multi-topic queries: both chunks present (strict) vs at least one (partial).

All evals: K=5, candidate pool N=15.

### Configurations Benchmarked

| Config | Pipeline |
|---|---|
| `baseline` | Dense (ChromaDB cosine) → distance filter → BM25 rerank |
| `decomp` | Query decomposition + baseline per sub-query |
| `rrf` | Dense → distance filter → RRF (dense rank + BM25 rank) |
| `decomp_rrf` | Query decomposition + RRF per sub-query |
| `cross_encoder` | Dense → RRF → cross-encoder rerank (ms-marco-MiniLM-L-6-v2) |
| `decomp_cross_encoder` | Query decomposition + cross-encoder |

### Stage 1 — Initial Benchmark (overlap = 240 chars, 20%)

#### Single-topic results

| Config | Hit@5 | MRR@5 | P@5 |
|---|---|---|---|
| baseline | 0.467 | 0.444 | 0.093 |
| decomp | 0.467 | 0.444 | 0.093 |
| rrf | **0.500** | 0.436 | 0.100 |
| decomp_rrf | 0.500 | 0.436 | 0.100 |
| cross_encoder | 0.467 | **0.450** | 0.093 |
| decomp_cross_encoder | 0.467 | 0.433 | 0.093 |

#### Multi-topic results

| Config | Hit@5 (strict) | Hit@5 (partial) | MRR@5 |
|---|---|---|---|
| baseline | 0.000 | 0.850 | 0.000 |
| decomp | ~0.100–0.300* | 0.850 | ~0.050–0.150* |
| rrf | 0.000 | 0.850 | 0.000 |
| cross_encoder | 0.000 | 0.850 | 0.000 |

*High variance due to LLM non-determinism in query decomposition.

**Findings:** RRF gave +3.3pp by allowing BM25 to act as an independent retriever rather than a reranker. The cross-encoder improved MRR (reranker, not retriever — can only reorder what earlier stages found). Decomposition showed no effect on single-topic queries, as expected.

### Stage 2 — Failure Analysis

A dedicated script (`backend/eval/diagnose_failures.py`) characterised why each failing query failed via three checks:

- **Check A — Direct distance:** embed query, fetch ground-truth chunk's stored embedding, compute cosine distance directly. High distance = vocabulary mismatch.
- **Check B — Full corpus rank:** query ChromaDB with n_results = full collection size. If the ground-truth chunk ranked within the fetch window, the distance filter was the culprit. If deep (>25), the embedding model failed.
- **Check C — Neighbour check:** if an adjacent chunk (index ±1) appeared in results instead, the answer spans a chunk boundary.

#### Failure breakdown (16 failing queries at baseline)

| Hypothesis | Count | % |
|---|---|---|
| Chunk boundary | 7 | 43.8% |
| Vocabulary mismatch | 4 | 25.0% |
| Deep miss | 2 | 12.5% |
| Distance threshold filtered | 2 | 12.5% |
| Outside fetch window | 1 | 6.2% |

**Key finding:** Chunk boundary was the dominant failure mode (43.8%), not embedding quality. 62.5% of failing queries had their ground-truth chunk in the top 15 of 441 total — the embedding model was finding them, but the answer content was split across a chunk seam. Increasing K and N produced zero improvement, confirming the bottleneck preceded all ranking stages.

### Stage 3 — Parameter Tuning

**Distance threshold sweep (0.55 → 0.60 → 0.65):** No improvement. Chunk boundary failures cannot be rescued by threshold relaxation.

**Chunk overlap increase (240 → 480 chars, 20% → 40%):** With 40% overlap, each chunk shares 480 chars with its neighbour — boundary-spanning content up to that length is guaranteed to appear fully in at least one chunk. All documents were re-ingested.

### Stage 4 — Final Benchmark (overlap = 480 chars, 40%)

| Config | Hit@5 | Hit@10 | MRR@5 | P@5 |
|---|---|---|---|---|
| baseline | 0.733 | 0.733 | 0.717 | 0.147 |
| threshold_0.65 | **0.800** | **0.800** | 0.717 | 0.160 |
| rrf | 0.767 | 0.767 | 0.742 | 0.153 |
| cross_encoder | 0.767 | 0.767 | **0.767** | 0.153 |

Chunk boundary failures dropped from 7 to 1. The remaining failure spans an unusually wide content region that 40% overlap cannot fully contain.

### Full Improvement Arc

| Intervention | Hit@5 | Delta | Layer |
|---|---|---|---|
| Dense baseline (overlap=240) | 0.467 | — | Retrieval |
| + RRF fusion | 0.500 | +3.3pp | Retrieval fusion |
| + Overlap=480 | 0.733 | +26.6pp | Chunking |
| + Threshold=0.65 | 0.800 | +6.7pp | Distance filtering |
| Cross-encoder (MRR) | 0.767 MRR | best ranking | Reranking |

**Total: +33.3pp Hit@5 (0.467 → 0.800)**

The most impactful change was a chunking parameter, not a retrieval algorithm. The failure analysis was necessary to discover this — without it, tuning would have continued at the retrieval and reranking layers with diminishing returns.

### Production Configuration

```
chunk_size          = 1200 chars
chunk_overlap       = 480 chars (40%)
distance_threshold  = 0.65
n_results           = 8 (quiz) / 15 (study)
enable_rrf          = true
enable_cross_encoder = true  (ms-marco-MiniLM-L-6-v2)
enable_hyde         = true   (production only)
```

### A Note on Query Decomposition

Decomposition showed zero lift on single-topic queries and slightly negative results on the final single-topic benchmark. This is correct behaviour — it was never designed for focused single-topic queries. Its purpose is cross-document retrieval for multi-topic study chat queries ("how does X in doc A relate to Y in doc B?"). On the multi-topic eval set, decomposition provided the only meaningful strict Hit@5 improvement (baseline 0.000 → ~0.100–0.300) by issuing separate retrieval passes per sub-query and unioning results. RRF and decomposition address orthogonal failure modes and are complementary.

---

## 🧪 RAGAS End-to-End Evaluation

Beyond retrieval metrics, the full RAG pipeline (retrieval → LLM response) was evaluated using RAGAS-inspired metrics across 30 hand-written QA pairs spanning three subject domains (IT Ethics, Machine Learning, Databases).

**Evaluation was performed manually**, with Claude Sonnet as judge, because the automated RAGAS library's LLM-based evaluation is itself subject to judge model limitations. Manual scoring with explicit rubrics provides more interpretable, stable results for a 30-case set.

**Date:** 2026-05-21 | **Config:** HyDE=off, RRF=off, CrossEncoder=off (baseline pipeline)

| Metric | Score | Status |
|---|---|---|
| Context Precision | 0.73 | ⚠️ Needs attention |
| Context Recall | 0.90 | ✅ Strong |
| Faithfulness | 0.88 | ✅ Strong |
| Answer Relevancy | 0.90 | ✅ Strong |

**Interpretation:**

**Context Recall (0.90)** is the most important metric for this use case — when the relevant content exists in the corpus, the retriever finds it 90% of the time. The 10% misses are either retrieval failures (content genuinely not found) or boundary cases where the LLM correctly refuses to answer rather than hallucinating, which is the desired behaviour.

**Faithfulness (0.88)** reflects strong LLM grounding. The main failure mode was format corruption on several ML questions (questions 13–16), where the response content was accurate but the output format was broken. This is a prompting issue, not a retrieval issue.

**Context Precision (0.73)** is the weakest metric and reflects a genuine retrieval weakness: cross-document noise. In a mixed-domain corpus (10 documents across IT Ethics, ML, Databases), retrieval sometimes surfaces off-topic chunks that dilute the context window. The 2 complete retrieval failures (questions 5 and 23) were caused by the relevant chunk being outcompeted by off-topic chunks from other documents.

**Answer Relevancy (0.90)** confirms that when retrieval works, the LLM produces useful responses.

---

## 💡 Design Decisions

**Source attachment at generation time.** Source chunks are stored on the `questions` row at generation, not re-retrieved at grading time. This prevents source drift (a second retrieval pass could return different chunks than the ones the question was generated from) and eliminates a ChromaDB round-trip per question during grading. The alias map in study messages serves the same purpose for citation hydration.

**No escape hatches.** During development, fallback paths were deliberately removed — no alternative embedding model fallback, no alternative PDF parser. This enforced architectural integrity and prevented shortcuts that would mask real failure modes.

**Scanned PDF detection is a hard stop.** Rather than silently returning garbage results from a scanned PDF with no text layer, ingest detects and rejects them with a user-facing warning. OCR is explicitly out of scope for v1.

**QuizConfig sliders validate but do not auto-correct.** The type mix sliders display an additive sum (e.g. "2+2+1=5 questions") and warn if the mix is invalid, but do not auto-redistribute values when the user adjusts one slider. Auto-correcting UI elements that override user intent are a poor UX pattern.

**Embedding model switch at deployment.** Qwen3-Embedding (4B parameters) cannot run on HuggingFace Spaces free CPU tier. Rather than requiring a paid API for embeddings, the production build uses `BAAI/bge-small-en-v1.5` (~130MB, in-process via sentence-transformers). The retrieval eval confirmed that chunking parameters dominate retrieval quality — the embedding model switch is an acceptable trade-off. Any existing ChromaDB data is incompatible with a different embedding model; the Space starts with a clean vector store.

**Persistent study chats.** Study sessions are stored in SQLite rather than being ephemeral. The decision preserves long study sessions across page reloads and enables the Study History page. Backend owns the message history — the frontend sends only the new message, not the full history, and the backend reconstructs the conversation from SQLite before each LLM call.

---

## ⚠️ Known Limitations

**Eval set size.** 30 single-topic queries means each query is worth 3.3pp. Results are directionally reliable but absolute numbers carry ±5–10pp uncertainty. A larger eval set (100+ queries) would tighten confidence intervals significantly.

**Context precision on mixed-domain corpora.** When many documents from different domains are uploaded, retrieval can return off-topic chunks that dilute the context window. This manifests as low context precision and occasional wrong explanations where the LLM fills gaps with world knowledge rather than the source. A per-document distance threshold or query-time domain filter would help.

**Groq rate limits.** The free Groq API tier has tokens-per-minute limits. Generating a large quiz (10+ questions) can trigger 429 errors as multiple LLM calls fire concurrently. Mitigation: add per-request retry with backoff, or switch to sequential generation for large quizzes.

**Abnormal ChromaDB distances.** Several queries during eval showed `distance_at_rank` values above 1.0, which should be impossible for unit-normalised cosine distance. This suggests some stored embeddings may not be unit-normalised. Re-normalisation at ingest time is warranted.

**Multi-topic eval variance.** Query decomposition results vary significantly across runs (~10–30pp swing on strict Hit@5) because LLM sub-query generation is non-deterministic. Temperature=0 or a deterministic rule-based decomposition strategy would stabilise these numbers.

**Chunk overlap tradeoff.** 40% overlap increased total chunk count by ~25%, adding storage, embedding cost, and LLM context window pressure. At current document sizes this is worthwhile; at very large document sets the tradeoff should be re-evaluated.

**Study mode limited to 3 documents.** This is a UX cap, not a technical one. ChromaDB handles arbitrary numbers of collections; the 3-document limit keeps the tab strip readable. Removable if needed.

**Plain text documents have no PDF viewer.** Study mode PDF viewer only activates for PDF uploads. Text files show a placeholder. A simple text viewer would be a straightforward addition.

---

## 🤖 Study Notes, Agent Roles, and A2A Reviewer

`backend/src/agents.py` defines validated inputs and outputs for three distinct roles:

- **Content Analyst** turns bounded course evidence into cited summary points, outline sections, key concepts, and definitions.
- **Quiz Creator** creates questions and revises them using Accuracy Reviewer feedback.
- **Accuracy Reviewer** checks each question and correct answer against the supplied evidence. Its dedicated A2A server is `backend/src/a2a_reviewer.py`.

The reviewer publishes its A2A 1.0 Agent Card at `/.well-known/agent-card.json` and accepts A2A JSON-RPC requests. The main app discovers the card from `A2A_REVIEWER_URL`; the service URL, optional API key, timeout, and revision limit are environment settings. This integration follows the [A2A specification](https://a2a-protocol.org/latest/specification/agent-card/) and uses the [official Python SDK](https://github.com/a2aproject/a2a-python).

Study-note generation reads every SQLite chunk in groups of four, adds up to four related ChromaDB retrieval results per group, and asks the Content Analyst to cite exact chunk IDs. This keeps long documents within the model context while covering every original chunk. Notes are saved as JSON in the `study_notes` SQLite table. On startup, `init_db()` creates that table if missing and adds only the review columns if absent; existing documents, chunks, quizzes, questions, attempts, and chats are retained. Re-running startup is safe.

## 🛠️ Local Setup for Notes and A2A Review

From `backend`, create a virtual environment, install the requirements, and copy `.env.example` to `.env`. Configure the existing Ollama or Groq model settings and embeddings as needed.

Start the reviewer in one terminal:

```bash
cd backend
uvicorn src.a2a_reviewer:app --host 127.0.0.1 --port 9999
```

Start the main API in another terminal:

```bash
cd backend
uvicorn main:app --reload --port 8000
```

From `frontend`, copy `.env.example` to `.env`, install packages with `npm install`, and start Vite with `npm run dev`. The app calls the main API at `http://localhost:8000`. Verify the reviewer card at `http://127.0.0.1:9999/.well-known/agent-card.json`.

Set `A2A_REVIEWER_API_KEY` to the same non-empty value for both processes to protect card discovery and A2A requests with `X-API-Key`. Leave it blank for local development. For separate containers or hosts, set `A2A_REVIEWER_URL` to the reviewer address reachable by the main API and `A2A_REVIEWER_PUBLIC_URL` to the URL advertised in its Agent Card. The Docker image starts the reviewer on port 9999 alongside the main API on port 7860.

## 🔐 n8n Generation and Teacher Approval

New notes and quiz requests create a durable `generation_jobs` record and call the configured n8n generation webhook. The request sent to n8n contains only the job ID. n8n calls the authenticated backend run endpoint; prompts, RAG retrieval, Content Analyst/Quiz Creator logic, and A2A Accuracy Reviewer calls stay in FastAPI. The backend stores successful results as versioned JSON in `generation_drafts`; n8n never reads course files or writes to SQLite. The browser polls job status and can safely retry failed jobs using the same job ID. Repeated webhook delivery is guarded by an atomic queued-to-running claim and attempt fencing.

Drafts are not returned by student-facing notes or quiz endpoints. The single configured teacher account uses an Argon2 password hash, signed HTTP-only session cookie, and CSRF token for state-changing review requests. There is no public registration or client-side role flag. The teacher queue displays notes, question-level reviewer verdicts and source links, rejected questions, and revision/audit history. Approval is blocked for stale versions, rejected questions, unsupported or unreviewed quiz questions, and missing reviewer evidence. Requesting changes creates a new draft version and reruns generation and review. A previous version's approval cannot be reused.

Approval moves the exact current version to finalization and triggers the protected n8n finalization webhook. n8n calls the backend finalizer with only the draft ID and version. The backend rechecks teacher-approved state and reviewer results, writes final notes/quizzes inside one SQLite transaction, and records a unique finalized-output row. Duplicate callbacks return the original artifact IDs. Failed dispatch or persistence leaves the draft approved and retryable; it is not exposed as finalized. Audit events include teacher identity, action, time, version, and comment.

### Setup

1. Copy `backend/.env.example` to `backend/.env`. Configure the existing LLM and embedding settings, `N8N_GENERATION_WEBHOOK_URL`, `N8N_FINALIZATION_WEBHOOK_URL`, `N8N_WEBHOOK_TOKEN`, and `STUDYFORGE_SERVICE_TOKEN`. Use separate random secrets for the two tokens. Generate values with Python, for example `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Do not commit `.env`.
2. Configure the teacher account: set `TEACHER_USERNAME`, set `TEACHER_PASSWORD_HASH` to an Argon2 hash from `python -c "from getpass import getpass; from argon2 import PasswordHasher; print(PasswordHasher().hash(getpass('Teacher password: ')))"`, and set `TEACHER_SESSION_SECRET` to a stable random secret. The application never accepts a plain-text teacher password in configuration. `ENVIRONMENT=production` requires a session secret and always marks the cookie Secure; terminate HTTPS in front of the app. Use `TEACHER_COOKIE_SECURE=true` for HTTPS development if desired.
3. Start the backend, A2A reviewer, and frontend as described above. Install the updated backend requirements, including `argon2-cffi` and `itsdangerous`.
4. Start n8n locally (`npx n8n`) or self-host it. For Docker, preserve `/home/node/.n8n` in a named volume and set a stable `N8N_ENCRYPTION_KEY`; n8n stores its database, workflows, credentials, and encryption key under that data directory. See [n8n Docker setup](https://docs.n8n.io/hosting/installation/docker/) and [backup and restore](https://docs.n8n.io/deploy/host-n8n/keep-n8n-running/backup-and-restore/).
5. Import `n8n/studyforge-generation-and-finalization.json`. In n8n create two HTTP Header Auth credentials: (a) `Authorization: Bearer <N8N_WEBHOOK_TOKEN>` and assign it to both Webhook nodes; (b) `Authorization: Bearer <STUDYFORGE_SERVICE_TOKEN>` and assign it to both HTTP Request nodes. Workflow exports intentionally contain no credentials or secret values. n8n's Webhook node validates Header Auth before the workflow runs; do not activate either trigger without assigning the credential.
6. Update each HTTP Request node's backend base URL if `http://host.docker.internal:8000` cannot reach your backend (for example, use your Compose service name on a shared network). Activate the workflow, copy the production URLs for `studyforge/generate` and `studyforge/finalize`, and set them as the two backend webhook URL variables. Restart the backend after changing environment values.
7. Open **Teacher Review** in the app and sign in with the configured teacher credentials. Jobs created before n8n is configured remain visible as failed and can be retried after setup.

The n8n webhook responds immediately and then runs the backend callback. The backend has a configurable outbound webhook timeout; the exported n8n generation callback has a 15-minute request timeout and one safe retry. The backend uses a one-hour generation lease by default to recover interrupted runs; tune `GENERATION_LEASE_SECONDS` above the expected maximum generation duration. Finalization callback retries are idempotent.

### States and migration

- Jobs: `queued` → `running` → `awaiting_teacher_review`; errors become `failed` and can be retried. Teacher decisions move them through `changes_requested`, `rejected`, `finalizing`, and `finalized` as appropriate.
- Draft versions: `awaiting_teacher_review`, `changes_requested`, `rejected`, `approved`, `finalizing`, `finalized`. Every regeneration creates a new immutable version and new reviewer results.
- `init_db()` creates the job, draft, audit-event, and finalized-output tables and adds a missing draft error column idempotently. Existing documents, uploads, chunks, study chats, quizzes, notes, and attempts are preserved. Existing records are not assigned teacher identities or marked teacher-approved by migration; only new versions created through the job flow use this approval gate.
- Finalized output is saved into the existing `study_notes` and quiz tables so existing student views and grading continue to work. Draft JSON remains in separate tables and is only available through teacher-authenticated routes.

### Troubleshooting

- **Job fails immediately:** confirm both webhook URLs and `N8N_WEBHOOK_TOKEN`; the backend deliberately does not fall back to direct generation.
- **n8n returns 401:** check the Header Auth credential on each Webhook trigger and the bearer credential on each HTTP Request node. Keep the n8n webhook token and backend service token separate.
- **n8n cannot reach FastAPI:** change the HTTP Request node's backend URL to an address reachable from the n8n process/container; `localhost` inside a container points to that container.
- **Generation shows failed after a timeout:** retry the same job from its status page. Duplicate deliveries and attempt fencing prevent stale workers from saving a second draft.
- **Approval is blocked:** inspect rejected items and sources, then request changes. A fresh version must pass reviewer checks before approval.
- **Finalization did not complete:** keep the approved draft open and use **Retry finalization through n8n**. Do not manually write to SQLite or change draft status.
- **Teacher login is unavailable:** configure the username, Argon2 password hash, and stable session secret, then restart FastAPI. In production, serve the app over HTTPS so the Secure session cookie is sent.

The workflow uses n8n Webhook and HTTP Request nodes with credentials configured in n8n rather than embedded secrets. See the [Webhook node docs](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.webhook/) and [HTTP Request node docs](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.httprequest/).
