import shutil
import os
import json
import asyncio
import secrets
import logging
import uuid as _uuid
from typing import List
from pathlib import Path
from datetime import datetime, timezone
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Header, Request
from fastapi.responses import StreamingResponse, FileResponse
from starlette.background import BackgroundTask
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator, model_validator
from contextlib import asynccontextmanager

from database import (
    init_db, get_db,
    list_documents, get_document,
    get_test_sets_for_document, get_attempts_for_test_set, get_attempts_for_test_sets,
    get_questions_for_test_set, get_attempt_answers_for_attempts,
    list_quizzes, get_quiz, rename_quiz,
    insert_study_chat, get_study_chat, get_study_messages, insert_study_message,
    touch_study_chat, delete_study_chat, list_study_chats,
    list_study_notes, get_study_note, delete_study_note,
)
from src.ingest import ingest, retrieve_chunks, reset_chroma
from src.llm_client import chat_stream, generate_hypothetical_answer
from src.query_utils import decompose_query
from src.grade import grade
from config import get_settings
from src.security import csrf_token_for, require_csrf, require_service_token, require_teacher, verify_teacher_password
from src.orchestration import (
    create_job, dispatch_generation, finalize_approved_draft, generation_job_status,
    process_generation_job, record_finalization_failure, record_teacher_decision,
    recent_generation_jobs, retry_finalization, retry_job, teacher_draft, teacher_queue,
)
from starlette.middleware.sessions import SessionMiddleware

settings = get_settings()
logger = logging.getLogger(__name__)


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Study Material and Quiz Generator backend starting up...")
    # -------- DATA WIPE ON STARTUP (for development) ---------
    # Wipe all data on startup to force clean re-ingest
    # data_dir = os.getenv("DATA_DIR", "./data")
    # shutil.rmtree(data_dir + "/chroma", ignore_errors=True)
    # shutil.rmtree(data_dir + "/uploads", ignore_errors=True)
    # db_path = data_dir + "/quiz.db"
    # if os.path.exists(db_path):
    #     os.remove(db_path)
    # print("Data wiped (chroma, uploads, quiz.db).")
    # reset_chroma()
    # ------------------------------------------------------
    await init_db()
    print("Database initialised.")
    print(f"Features enabled: HyDE={ENABLE_HYDE}, RRF={ENABLE_RRF}, CrossEncoder={ENABLE_CROSS_ENCODER}")
    yield
    print("Study Material and Quiz Generator backend shutting down...")

app = FastAPI(title="Study Material and Quiz Generator", lifespan=lifespan)
if os.getenv("ENVIRONMENT") == "production" and not settings.teacher_session_secret:
    raise RuntimeError("TEACHER_SESSION_SECRET must be configured in production")
for secret_name in ("teacher_session_secret", "n8n_webhook_token", "studyforge_service_token"):
    secret_value = getattr(settings, secret_name)
    if secret_value and len(secret_value) < 32:
        raise RuntimeError(f"{secret_name.upper()} must contain at least 32 characters")
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.teacher_session_secret or secrets.token_urlsafe(32),
    session_cookie="studyforge_teacher_session",
    max_age=settings.teacher_session_hours * 60 * 60,
    same_site="lax",
    https_only=settings.teacher_cookie_secure or os.getenv("ENVIRONMENT") == "production",
)


# ── CORS ──────────────────────────────────────────────────────────────────────

_ORIGINS = ["http://localhost:5173"]
if os.getenv("ENVIRONMENT") != "production":
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


# ── Request / Response models ─────────────────────────────────────────────────

class MixModel(BaseModel):
    single_chunk:   float
    multi_chunk:    float
    document_wide:  float
    multi_select:   float = 0.0   # optional; defaults to 0 for backwards compat

    @field_validator("single_chunk", "multi_chunk", "document_wide", "multi_select")
    @classmethod
    def must_be_non_negative(cls, v):
        if v < 0:
            raise ValueError("Mix values must be non-negative")
        return v


class GenerateRequest(BaseModel):
    document_ids: list[str]
    n_questions: int
    mix: MixModel

    @field_validator("document_ids")
    @classmethod
    def must_have_at_least_one(cls, v):
        if not v:
            raise ValueError("document_ids must contain at least one document ID")
        return v

    @field_validator("n_questions")
    @classmethod
    def must_be_positive(cls, value):
        if value < 1:
            raise ValueError("n_questions must be at least 1")
        if value > settings.max_questions:
            raise ValueError(f"n_questions cannot exceed {settings.max_questions}")
        return value


class StudyNotesRequest(BaseModel):
    document_ids: list[str]

    @field_validator("document_ids")
    @classmethod
    def require_unique_documents(cls, value):
        if not value or any(not doc_id.strip() for doc_id in value):
            raise ValueError("Select at least one uploaded course document")
        if len(set(value)) != len(value):
            raise ValueError("Duplicate document IDs are not allowed")
        return value



class GenerationJobRequest(BaseModel):
    document_ids: list[str]
    output_types: list[str]
    n_questions: int | None = None
    mix: MixModel | None = None

    @field_validator("document_ids")
    @classmethod
    def validate_documents(cls, value):
        if not value or any(not item.strip() for item in value):
            raise ValueError("Select at least one uploaded course document")
        if len(set(value)) != len(value):
            raise ValueError("Duplicate document IDs are not allowed")
        return value

    @field_validator("output_types")
    @classmethod
    def validate_output_types(cls, value):
        if not value or len(set(value)) != len(value) or not set(value).issubset({"notes", "quiz"}):
            raise ValueError("Select one or more unique output types: notes, quiz")
        return value

    @model_validator(mode="after")
    def validate_quiz_options(self):
        if "quiz" in self.output_types:
            if self.n_questions is None or self.n_questions < 1 or self.n_questions > settings.max_questions:
                raise ValueError(f"Quiz requests require n_questions from 1 to {settings.max_questions}")
            if self.mix is None or abs(sum(self.mix.model_dump().values()) - 1.0) > 0.01:
                raise ValueError("Quiz requests require a question mix that sums to 1.0")
        return self


class TeacherLoginRequest(BaseModel):
    username: str
    password: str


class TeacherDecisionRequest(BaseModel):
    action: str
    version: int
    comment: str = ""

    @field_validator("action")
    @classmethod
    def validate_action(cls, value):
        if value not in {"approve", "reject", "request_changes"}:
            raise ValueError("Action must be approve, reject, or request_changes")
        return value


class FinalizeDraftRequest(BaseModel):
    draft_version: int


class RenameQuizRequest(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def must_not_be_empty(cls, v):
        if not v.strip():
            raise ValueError("Quiz name must not be empty")
        return v.strip()


class AnswerModel(BaseModel):
    question_id:  int
    user_answers: list[str]   # always a list; single-answer sends ["A"]

    @field_validator("user_answers")
    @classmethod
    def must_be_valid(cls, v):
        if not v:
            raise ValueError("user_answers must not be empty")
        valid = {"A", "B", "C", "D"}
        for letter in v:
            if letter.upper() not in valid:
                raise ValueError(f"user_answers contains invalid letter '{letter}'")
        seen = set()
        result = []
        for letter in v:
            upper = letter.upper()
            if upper not in seen:
                seen.add(upper)
                result.append(upper)
        return result


class GradeRequest(BaseModel):
    test_set_id: str
    answers: list[AnswerModel]


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/upload")
async def upload(files: List[UploadFile] = File(...)):
    async def process_file(file):
        if not file.filename.lower().endswith((".pdf", ".txt")):
            return {
                "filename": file.filename,
                "document_id": None,
                "n_chunks": 0,
                "doc_preview": "",
                "warning": "Unsupported file type. Please upload a PDF or plain text file.",
                "reused": False,
            }

        try:
            file_bytes = await file.read()
            result = await ingest(file_bytes, file.filename)
            result["filename"] = file.filename
            return result
        except Exception as e:
            return {
                "filename": file.filename,
                "document_id": None,
                "n_chunks": 0,
                "doc_preview": "",
                "warning": str(e),
                "reused": False,
            }

    # Process all files concurrently
    results_list = await asyncio.gather(*[process_file(f) for f in files])
    return {"results": results_list}


async def _create_generation_job(request: GenerationJobRequest, idempotency_key: str | None = None):
    data = request.model_dump()
    if data.get("mix") is not None:
        data["mix"] = request.mix.model_dump()
    job_request = {
        "output_types": data["output_types"],
        "n_questions": data.get("n_questions"),
        "mix": data.get("mix"),
    }
    try:
        job, created = await create_job(request.document_ids, job_request, idempotency_key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {**job, "created": created}


@app.post("/generation-jobs", status_code=202)
async def create_generation_job_route(request: GenerationJobRequest, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
    return await _create_generation_job(request, idempotency_key)


@app.get("/generation-jobs/{job_id}")
async def get_generation_job_route(job_id: str):
    job = await generation_job_status(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Generation job not found")
    return job


@app.get("/generation-jobs")
async def list_generation_jobs_route():
    return {"jobs": await recent_generation_jobs()}


@app.post("/generation-jobs/{job_id}/retry", status_code=202)
async def retry_generation_job_route(job_id: str):
    try:
        return await retry_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/generate", status_code=202)
async def generate_quiz(request: GenerateRequest, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
    # Compatibility endpoint: creation still enters n8n and never generates directly.
    return await _create_generation_job(
        GenerationJobRequest(document_ids=request.document_ids, output_types=["quiz"], n_questions=request.n_questions, mix=request.mix),
        idempotency_key,
    )


@app.post("/notes/generate", status_code=202)
async def generate_study_notes(request: StudyNotesRequest, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
    return await _create_generation_job(
        GenerationJobRequest(document_ids=request.document_ids, output_types=["notes"]),
        idempotency_key,
    )


@app.post("/internal/generation-jobs/{job_id}/run")
async def run_generation_job_route(job_id: str, _service=Depends(require_service_token)):
    try:
        return await process_generation_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Generation failed. The job can be retried safely.") from exc


@app.post("/internal/generation-drafts/{draft_id}/finalize")
async def finalize_generation_draft_route(draft_id: str, request: FinalizeDraftRequest, _service=Depends(require_service_token)):
    try:
        return await finalize_approved_draft(draft_id, request.draft_version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Finalization failed for draft %s", draft_id)
        await record_finalization_failure(draft_id, "Finalization could not persist the approved draft. Retry from teacher review.")
        raise HTTPException(status_code=500, detail="Finalization failed. The approved draft remains retryable.") from exc


@app.get("/auth/csrf")
async def get_csrf_token(request: Request):
    return {"csrf_token": csrf_token_for(request)}


@app.get("/auth/me")
async def teacher_session(request: Request):
    teacher = request.session.get("teacher_username")
    return {"authenticated": bool(teacher and teacher == settings.teacher_username), "username": teacher if teacher == settings.teacher_username else None}


@app.post("/auth/login")
async def teacher_login(request: Request, body: TeacherLoginRequest, _csrf=Depends(require_csrf)):
    if not verify_teacher_password(body.username, body.password):
        raise HTTPException(status_code=401, detail="Invalid teacher username or password")
    request.session.clear()
    request.session["teacher_username"] = settings.teacher_username
    token = csrf_token_for(request)
    return {"authenticated": True, "username": settings.teacher_username, "csrf_token": token}


@app.post("/auth/logout")
async def teacher_logout(request: Request, _teacher=Depends(require_teacher), _csrf=Depends(require_csrf)):
    request.session.clear()
    return {"authenticated": False}


@app.get("/teacher/review-queue")
async def teacher_review_queue_route(_teacher=Depends(require_teacher)):
    return {"drafts": await teacher_queue()}


@app.get("/teacher/drafts/{draft_id}")
async def teacher_draft_route(draft_id: str, _teacher=Depends(require_teacher)):
    draft = await teacher_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")
    return draft


@app.post("/teacher/drafts/{draft_id}/decision")
async def teacher_draft_decision_route(draft_id: str, body: TeacherDecisionRequest, teacher=Depends(require_teacher), _csrf=Depends(require_csrf)):
    try:
        return await record_teacher_decision(draft_id, teacher, body.action, body.comment, body.version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/teacher/drafts/{draft_id}/retry-finalization")
async def teacher_retry_finalization_route(draft_id: str, teacher=Depends(require_teacher), _csrf=Depends(require_csrf)):
    try:
        return await retry_finalization(draft_id, teacher)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/notes")
async def list_saved_study_notes():
    async with get_db() as db:
        return {"notes": await list_study_notes(db)}


@app.get("/notes/{note_id}")
async def get_saved_study_note(note_id: str):
    async with get_db() as db:
        note = await get_study_note(db, note_id)
    if not note:
        raise HTTPException(status_code=404, detail="Study notes not found")
    return note


@app.delete("/notes/{note_id}")
async def delete_saved_study_note(note_id: str):
    async with get_db() as db:
        deleted = await delete_study_note(db, note_id)
        await db.commit()
    if not deleted:
        raise HTTPException(status_code=404, detail="Study notes not found")
    return {"deleted": True}


@app.post("/grade")
async def grade_quiz(request: GradeRequest):
    try:
        result = await grade(
            test_set_id=request.test_set_id,
            answers=[a.model_dump() for a in request.answers],
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return result


@app.get("/documents")
async def list_docs():
    try:
        async with get_db() as db:
            docs = await list_documents(db)
        return {"documents": docs}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# DEPRECATED — kept for backward compatibility during transition
@app.get("/documents/{document_id}/test-sets")
async def get_test_sets(document_id: str):
    try:
        async with get_db() as db:
            doc = await get_document(db, document_id)
            if not doc:
                raise HTTPException(status_code=404, detail="Document not found.")
            test_sets = await get_test_sets_for_document(db, document_id)
            attempts_by_test_set = await get_attempts_for_test_sets(db, [ts["id"] for ts in test_sets])
        return {"document": doc, "test_sets": test_sets, "attempts": attempts_by_test_set}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/test-sets/{test_set_id}/questions")
async def get_test_set_questions(test_set_id: str):
    """
    Fetch sanitised questions for an existing test set.
    Used by the retake flow — loads questions without regenerating.
    """
    try:
        async with get_db() as db:
            questions = await get_questions_for_test_set(db, test_set_id)
        if not questions:
            raise HTTPException(status_code=404, detail="Test set not found.")
        sanitised = [
            {
                "question_id":   q["question_id"],
                "question_type": q["question_type"],
                "question":      q["question"],
                "options":       q["options"],
            }
            for q in questions
        ]
        return {"test_set_id": test_set_id, "questions": sanitised}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/test-sets/{test_set_id}")
async def get_test_set_detail(test_set_id: str):
    """
    Full test set detail page data.
    Returns: test set metadata, questions with correct_answers included,
    and all attempts with per-question answer breakdowns.
    """
    try:
        async with get_db() as db:
            # Fetch test set row
            cursor = await db.execute(
                "SELECT * FROM test_sets WHERE id = ?", (test_set_id,)
            )
            ts_row = await cursor.fetchone()
            if not ts_row:
                raise HTTPException(status_code=404, detail="Test set not found.")
            ts = dict(ts_row)

            # Fetch parent document(s) for display
            doc = await get_document(db, ts["document_id"])
            document_names = []
            if ts.get("document_ids"):
                doc_ids = json.loads(ts["document_ids"])
                for did in doc_ids:
                    d = await get_document(db, did)
                    document_names.append(d["filename"] if d else did)
            elif doc:
                document_names = [doc["filename"]]

            # Fetch questions — include correct_answers for review purposes
            questions_full = await get_questions_for_test_set(db, test_set_id)
            questions = [
                {
                    "question_id":    q["question_id"],
                    "question_type":  q["question_type"],
                    "question":       q["question"],
                    "options":        q["options"],
                    "correct_answers": q["correct_answers"],
                    "review_status":  q.get("review_status", "unverified"),
                    "review_result":  q.get("review_result"),
                    "source_chunks":  q.get("source_chunks", []),
                }
                for q in questions_full
            ]

            # Fetch attempts with per-question breakdowns
            attempts_raw = await get_attempts_for_test_set(db, test_set_id)
            answers_by_attempt = await get_attempt_answers_for_attempts(
                db, [a["id"] for a in attempts_raw]
            )
            attempts = [
                {
                    "id":           attempt["id"],
                    "started_at":   attempt["started_at"],
                    "completed_at": attempt["completed_at"],
                    "score":        attempt["score"],
                    "total":        attempt["total"],
                    "answers":      answers_by_attempt.get(attempt["id"], []),
                }
                for attempt in attempts_raw
            ]

        return {
            "test_set": {
                "id":         ts["id"],
                "created_at": ts["created_at"],
                "n_questions": ts["n_questions"],
                "mix_config": json.loads(ts["mix_config"]),
            },
            "document":  {"id": doc["id"], "filename": doc["filename"]} if doc else None,
            "document_names": document_names,
            "questions": questions,
            "attempts":  attempts,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Quiz routes ──────────────────────────────────────────────────────────────

@app.get("/quizzes")
async def list_quizzes_route():
    async with get_db() as db:
        quizzes = await list_quizzes(db)
    return {"quizzes": quizzes}


@app.get("/quizzes/{quiz_id}")
async def get_quiz_route(quiz_id: str):
    async with get_db() as db:
        quiz = await get_quiz(db, quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    return quiz


@app.patch("/quizzes/{quiz_id}")
async def rename_quiz_route(quiz_id: str, body: RenameQuizRequest):
    async with get_db() as db:
        await rename_quiz(db, quiz_id, body.name)
        await db.commit()
    return {"ok": True}


# ── Imports needed for inline JSON parse ──────────────────────────────────────
import json
import asyncio


# ── Study mode routes ────────────────────────────────────────────────────────

class StudyChatRequest(BaseModel):
    document_ids: list[str]   # 1–3 items
    message: str
    history: list[dict]       # {"role": "user"|"assistant", "content": str}

    @field_validator("document_ids")
    @classmethod
    def must_have_1_to_3(cls, v):
        if not v or len(v) > 3:
            raise ValueError("document_ids must contain 1–3 document IDs")
        return v


class CreateStudyChatRequest(BaseModel):
    document_ids: list[str]

    @field_validator("document_ids")
    @classmethod
    def must_have_1_to_3(cls, v):
        if not v or len(v) > 3:
            raise ValueError("document_ids must contain 1–3 document IDs")
        return v


class StudyMessageRequest(BaseModel):
    message: str


_STUDY_SYSTEM_PROMPT = """You are a study assistant. Follow these rules:

RULE 1 — CITE ONCE PER PARAGRAPH: Place ONE citation at the end of each paragraph or bullet point.
Use EXACTLY this XML format: <cite id="c0" /> (replace c0 with the actual id like c1, c2, etc.)
DO NOT use [c0] bracket format. ONLY use <cite id="c0" /> XML tags.
Do NOT cite every sentence — one cite per paragraph or bullet is enough. Only cite IDs that appear in the excerpts below.

RULE 2 — SOURCE ONLY: Answer using ONLY the source excerpts below. Do not use outside knowledge. Do not invent or guess citations.

RULE 3 — IF NOT FOUND: If the answer is not in the excerpts, say: "I couldn't find information about that in the selected documents."

Example:
"Edge caching stores data near users, reducing latency for real-time applications. <cite id="c0" />"

Source excerpts:
{formatted_chunks}"""

from config import get_settings as _get_settings
_settings = _get_settings()
ENABLE_HYDE = _settings.enable_hyde
ENABLE_RRF = _settings.enable_rrf
ENABLE_CROSS_ENCODER = _settings.enable_cross_encoder

_STUDY_DISTANCE_THRESHOLD = 0.65
_STUDY_N_RESULTS = 15
_STUDY_CHUNKS_PER_DOC = 5


# ── Study chat helpers ───────────────────────────────────────────────────────────

def get_study_chunks_helper(message: str, doc_ids: list[str]) -> list[dict]:
    """Retrieve chunks for study chat: decompose → HyDE → retrieve → dedup."""
    from concurrent.futures import ThreadPoolExecutor

    # Step 1: Query decomposition (sequential — need sub-queries first)
    sub_queries = decompose_query(message)

    # Step 2: HyDE + retrieval in parallel across all (sub_query, doc_id) pairs
    def fetch_for_pair(sub_query, doc_id):
        if ENABLE_HYDE:
            search_query = generate_hypothetical_answer(sub_query)
        else:
            search_query = sub_query
        return retrieve_chunks(
            [doc_id],
            search_query,
            n_results=_STUDY_N_RESULTS,
            distance_threshold=_STUDY_DISTANCE_THRESHOLD,
            use_rrf=ENABLE_RRF,
            use_cross_encoder=ENABLE_CROSS_ENCODER,
        )

    pairs = [(sq, did) for sq in sub_queries for did in doc_ids]

    with ThreadPoolExecutor(max_workers=len(pairs)) as pool:
        results = list(pool.map(lambda p: fetch_for_pair(*p), pairs))

    # Step 3: Deduplicate, preserving order and per-doc cap
    all_chunks: list[dict] = []
    seen_ids: set[str] = set()
    for doc_chunks in results:
        added = 0
        for chunk in doc_chunks:
            if chunk["chunk_id"] not in seen_ids and added < _STUDY_CHUNKS_PER_DOC:
                seen_ids.add(chunk["chunk_id"])
                all_chunks.append(chunk)
                added += 1

    return all_chunks


def build_alias_map(chunks: list[dict]) -> tuple[dict, str, list[dict], str]:
    """Build alias_map, formatted string, chunks_payload, and alias_map_with_bbox for storage.

    Returns:
        (alias_map, formatted_str, chunks_payload, alias_map_json_with_bbox)
    """
    alias_map = {}
    formatted_parts = []
    chunk_by_id = {c["chunk_id"]: c for c in chunks}

    for i, c in enumerate(chunks):
        alias = f"c{i}"
        page = c.get("page_number", 1)
        alias_map[alias] = {"chunk_id": c["chunk_id"], "page": page}
        formatted_parts.append(f'[{alias} | page {page}]\n{c["text"]}')

    formatted = "\n\n".join(formatted_parts)

    # Build chunks_payload for frontend (with bbox)
    chunks_payload = [
        {
            "chunk_id": c["chunk_id"],
            "page_number": c.get("page_number", 1),
            "bbox": c.get("bbox", []),
        }
        for c in chunks
    ]

    # Build alias_map_with_bbox for storage (includes bbox from chunks)
    alias_map_with_bbox = {
        alias: {
            "chunk_id": info["chunk_id"],
            "page": info["page"],
            "bbox": chunk_by_id.get(info["chunk_id"], {}).get("bbox", []),
        }
        for alias, info in alias_map.items()
    }

    return alias_map, formatted, chunks_payload, json.dumps(alias_map_with_bbox)


# ── New persistent study chat routes ────────────────────────────────────────────

@app.post("/study/chats")
async def create_study_chat(request: CreateStudyChatRequest):
    """Create a new persistent study chat session."""
    # Validate that all document IDs exist
    async with get_db() as db:
        for doc_id in request.document_ids:
            doc = await get_document(db, doc_id)
            if not doc:
                raise HTTPException(status_code=404, detail=f"Document {doc_id} not found")

        chat_id = str(_uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        await insert_study_chat(db, chat_id, request.document_ids, now)
        await db.commit()

    return {"chat_id": chat_id}


@app.post("/study/chats/{chat_id}/message")
async def send_study_message(chat_id: str, request: StudyMessageRequest):
    """Stream a reply to a persistent study chat and save both turns."""
    # Load chat and history
    async with get_db() as db:
        chat = await get_study_chat(db, chat_id)
        if not chat:
            raise HTTPException(status_code=404, detail="Chat not found")

        doc_ids = chat["document_ids"]
        history_rows = await get_study_messages(db, chat_id)

        # Insert user message immediately
        now = datetime.now(timezone.utc).isoformat()
        await insert_study_message(db, chat_id, "user", request.message, now)
        await db.commit()

    # Build history for LLM (reconstruct messages)
    history = [{"role": r["role"], "content": r["content"]} for r in history_rows]

    # Retrieve chunks
    chunks = await asyncio.get_running_loop().run_in_executor(
        None, get_study_chunks_helper, request.message, doc_ids
    )

    # Build alias maps and formatting
    alias_map, formatted, chunks_payload, alias_map_json = build_alias_map(chunks)
    system = _STUDY_SYSTEM_PROMPT.format(formatted_chunks=formatted)
    llm_messages = history + [{"role": "user", "content": request.message}]

    # Collect response for storage
    collected = []

    def generate_sse():
        yield f"data: {json.dumps({'type': 'chunks', 'chunks': chunks_payload, 'alias_map': alias_map})}\n\n"
        for delta in chat_stream(system, llm_messages):
            collected.append(delta)
            yield f"data: {json.dumps(delta)}\n\n"
        yield "data: [DONE]\n\n"

    async def save_assistant():
        """Background task to save assistant response after SSE completes."""
        content = "".join(collected)
        now2 = datetime.now(timezone.utc).isoformat()
        async with get_db() as db:
            await insert_study_message(db, chat_id, "assistant", content, now2, alias_map_json)
            await touch_study_chat(db, chat_id, now2)
            await db.commit()

    return StreamingResponse(
        generate_sse(),
        media_type="text/event-stream",
        background=BackgroundTask(save_assistant)
    )


@app.get("/study/chats")
async def list_study_chats_route():
    """List all study chat sessions."""
    async with get_db() as db:
        chats = await list_study_chats(db)
    return chats


@app.get("/study/chats/{chat_id}")
async def get_study_chat_route(chat_id: str):
    """Get a specific chat with all its messages."""
    async with get_db() as db:
        chat = await get_study_chat(db, chat_id)
        if not chat:
            raise HTTPException(status_code=404, detail="Chat not found")
        messages = await get_study_messages(db, chat_id)

    return {**chat, "messages": [dict(m) for m in messages]}


@app.delete("/study/chats/{chat_id}")
async def delete_study_chat_route(chat_id: str):
    """Delete a study chat session."""
    async with get_db() as db:
        await delete_study_chat(db, chat_id)
        await db.commit()

    return {"ok": True}


@app.get("/documents/{document_id}/file")
async def get_document_file(document_id: str):
    async with get_db() as db:
        doc = await get_document(db, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    data_dir = os.getenv("DATA_DIR", "./data")
    file_path = Path(data_dir) / "uploads" / f"{document_id}.pdf"
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="PDF file not found on disk.")

    return FileResponse(
        path=str(file_path),
        media_type="application/pdf",
        filename=doc["filename"],
        headers={"Cache-Control": "public, max-age=31536000"},  # Cache for 1 year
    )


# ── Static files (production) ─────────────────────────────────────────────────

_STATIC_DIR = Path(__file__).parent / "static"
if _STATIC_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(_STATIC_DIR / "assets")), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        # First, check if the requested path is an actual file in the static directory
        file_path = _STATIC_DIR / full_path
        if file_path.is_file():
            return FileResponse(str(file_path))

        # Otherwise, serve index.html for SPA routing
        index = _STATIC_DIR / "index.html"
        if index.exists():
            return FileResponse(str(index))
        raise HTTPException(status_code=404, detail="Not found")
