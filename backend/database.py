import aiosqlite
import json
import uuid as _uuid
from datetime import datetime, timezone
from pathlib import Path
from contextlib import asynccontextmanager
import os

DB_PATH = Path(os.getenv("DATA_DIR", "./data")) / "quiz.db"


@asynccontextmanager
async def get_db():
    """
    Async context manager that yields a configured database connection.
    Usage: async with get_db() as db:
    """
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("PRAGMA foreign_keys=ON")
    try:
        yield db
    finally:
        await db.close()


async def init_db() -> None:
    """Create tables if they don't already exist. Data persists across restarts."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA foreign_keys=ON")

        await db.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id          TEXT PRIMARY KEY,
                filename    TEXT NOT NULL,
                upload_time TEXT NOT NULL,
                chunk_count INTEGER NOT NULL,
                doc_preview TEXT
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS chunks (
                id          TEXT PRIMARY KEY,
                document_id TEXT NOT NULL REFERENCES documents(id),
                chunk_index INTEGER NOT NULL,
                page_number INTEGER NOT NULL DEFAULT 1,
                text        TEXT NOT NULL
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS test_sets (
                id           TEXT PRIMARY KEY,
                document_id  TEXT NOT NULL REFERENCES documents(id),
                document_ids TEXT,
                quiz_id      TEXT,
                created_at   TEXT NOT NULL,
                n_questions  INTEGER NOT NULL,
                mix_config   TEXT NOT NULL
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS questions (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                test_set_id     TEXT NOT NULL REFERENCES test_sets(id),
                question_index  INTEGER NOT NULL,
                question_type   TEXT NOT NULL,
                question_text   TEXT NOT NULL,
                options         TEXT NOT NULL,
                correct_answers TEXT NOT NULL,
                source_chunk_ids TEXT NOT NULL,
                review_status TEXT NOT NULL DEFAULT 'unverified',
                review_result TEXT
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS attempts (
                id          TEXT PRIMARY KEY,
                test_set_id TEXT NOT NULL REFERENCES test_sets(id),
                started_at  TEXT NOT NULL,
                completed_at TEXT,
                score       INTEGER,
                total       INTEGER
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS attempt_answers (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                attempt_id  TEXT NOT NULL REFERENCES attempts(id),
                question_id INTEGER NOT NULL REFERENCES questions(id),
                user_answers TEXT NOT NULL,
                is_correct  INTEGER NOT NULL
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS quizzes (
                id           TEXT PRIMARY KEY,
                document_ids TEXT NOT NULL,
                name         TEXT NOT NULL,
                created_at   TEXT NOT NULL
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS study_chats (
                id         TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS study_chat_documents (
                chat_id      TEXT NOT NULL REFERENCES study_chats(id) ON DELETE CASCADE,
                document_id  TEXT NOT NULL REFERENCES documents(id),
                PRIMARY KEY (chat_id, document_id)
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS study_messages (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id    TEXT NOT NULL REFERENCES study_chats(id) ON DELETE CASCADE,
                role       TEXT NOT NULL CHECK(role IN ('user','assistant')),
                content    TEXT NOT NULL,
                alias_map  TEXT,
                created_at TEXT NOT NULL
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS study_notes (
                id           TEXT PRIMARY KEY,
                title        TEXT NOT NULL,
                document_ids TEXT NOT NULL,
                content      TEXT NOT NULL,
                created_at   TEXT NOT NULL,
                updated_at   TEXT NOT NULL
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS generation_jobs (
                id TEXT PRIMARY KEY,
                idempotency_key TEXT UNIQUE,
                document_ids TEXT NOT NULL,
                request_json TEXT NOT NULL,
                status TEXT NOT NULL,
                attempt_count INTEGER NOT NULL DEFAULT 0,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT,
                current_draft_id TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS generation_drafts (
                id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL REFERENCES generation_jobs(id),
                version INTEGER NOT NULL,
                status TEXT NOT NULL,
                output_json TEXT NOT NULL,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(job_id, version)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS draft_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                draft_id TEXT NOT NULL REFERENCES generation_drafts(id),
                version INTEGER NOT NULL,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                comment TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS finalized_outputs (
                draft_id TEXT PRIMARY KEY REFERENCES generation_drafts(id),
                artifact_json TEXT NOT NULL,
                finalized_at TEXT NOT NULL
            )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_generation_jobs_created ON generation_jobs(created_at DESC)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_generation_drafts_status ON generation_drafts(status, created_at DESC)")
        draft_columns = await (await db.execute("PRAGMA table_info(generation_drafts)")).fetchall()
        if "error" not in {row[1] for row in draft_columns}:
            await db.execute("ALTER TABLE generation_drafts ADD COLUMN error TEXT")

        # Idempotent migration for databases created before question review.
        question_columns = await (await db.execute("PRAGMA table_info(questions)")).fetchall()
        existing_question_columns = {row[1] for row in question_columns}
        if "review_status" not in existing_question_columns:
            await db.execute(
                "ALTER TABLE questions ADD COLUMN review_status TEXT NOT NULL DEFAULT 'unverified'"
            )
        if "review_result" not in existing_question_columns:
            await db.execute("ALTER TABLE questions ADD COLUMN review_result TEXT")

        await db.commit()


# ── Document helpers ──────────────────────────────────────────────────────────

async def insert_document(db, document_id: str, filename: str, upload_time: str, chunk_count: int, doc_preview: str) -> None:
    await db.execute(
        "INSERT INTO documents (id, filename, upload_time, chunk_count, doc_preview) VALUES (?, ?, ?, ?, ?)",
        (document_id, filename, upload_time, chunk_count, doc_preview),
    )


async def get_document(db, document_id: str) -> dict | None:
    cursor = await db.execute(
        "SELECT * FROM documents WHERE id = ?", (document_id,)
    )
    row = await cursor.fetchone()
    return dict(row) if row else None


async def list_documents(db) -> list[dict]:
    cursor = await db.execute(
        "SELECT * FROM documents ORDER BY upload_time DESC"
    )
    rows = await cursor.fetchall()
    return [dict(row) for row in rows]


# ── Chunk helpers ─────────────────────────────────────────────────────────────

async def insert_chunks(db, document_id: str, chunks: list[dict]) -> None:
    await db.executemany(
        "INSERT INTO chunks (id, document_id, chunk_index, page_number, text) VALUES (?, ?, ?, ?, ?)",
        [
            (chunk["chunk_id"], document_id, chunk.get("chunk_index", i), chunk.get("page_number", 1), chunk["text"])
            for i, chunk in enumerate(chunks)
        ],
    )


async def get_chunks_for_document(db, document_id: str) -> list[dict]:
    cursor = await db.execute(
        "SELECT id as chunk_id, page_number, text FROM chunks WHERE document_id = ? ORDER BY chunk_index",
        (document_id,),
    )
    rows = await cursor.fetchall()
    return [dict(row) for row in rows]


# ── Test set helpers ──────────────────────────────────────────────────────────

async def insert_test_set(db, test_set_id: str, document_ids: list[str], quiz_id: str, created_at: str, n_questions: int, mix_config: dict) -> None:
    sorted_ids = sorted(document_ids)
    await db.execute(
        "INSERT INTO test_sets (id, document_id, document_ids, quiz_id, created_at, n_questions, mix_config) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (test_set_id, sorted_ids[0], json.dumps(sorted_ids), quiz_id, created_at, n_questions, json.dumps(mix_config)),
    )


async def get_test_sets_for_document(db, document_id: str) -> list[dict]:
    cursor = await db.execute(
        'SELECT * FROM test_sets WHERE document_ids LIKE ? ORDER BY created_at DESC',
        (f'%"{document_id}"%',),
    )
    rows = await cursor.fetchall()
    return [dict(row) for row in rows]


# ── Question helpers ──────────────────────────────────────────────────────────

async def insert_questions(db, test_set_id: str, questions: list[dict]) -> None:
    """
    Insert question objects into the DB.
    correct_answers, options, source_chunk_ids are serialised as JSON.
    """
    await db.executemany(
        """INSERT INTO questions
           (test_set_id, question_index, question_type, question_text, options, correct_answers,
            source_chunk_ids, review_status, review_result)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (
                test_set_id,
                q["question_id"],
                q["question_type"],
                q["question"],
                json.dumps(q["options"]),
                json.dumps(
                    q["correct_answers"] if "correct_answers" in q
                    else [q["correct_answer"]]          # normalise legacy single-answer
                ),
                json.dumps([c["chunk_id"] for c in q["source_chunks"]]),
                q.get("review_status", "unverified"),
                json.dumps(q["review_result"]) if q.get("review_result") is not None else None,
            )
            for q in questions
        ],
    )


async def get_questions_for_test_set(db, test_set_id: str) -> list[dict]:
    """
    Retrieve full question objects for a test set, with source chunks rehydrated.
    """
    cursor = await db.execute(
        "SELECT * FROM questions WHERE test_set_id = ? ORDER BY question_index",
        (test_set_id,),
    )
    rows = await cursor.fetchall()
    row_dicts = [dict(row) for row in rows]

    # Collect every chunk_id needed across all questions, then fetch in one query
    per_question_chunk_ids = [json.loads(r["source_chunk_ids"]) for r in row_dicts]
    all_chunk_ids = list(dict.fromkeys(cid for ids in per_question_chunk_ids for cid in ids))

    chunks_by_id = {}
    if all_chunk_ids:
        placeholders = ",".join("?" * len(all_chunk_ids))
        chunk_cursor = await db.execute(
            f"""SELECT c.id as chunk_id, c.document_id, d.filename as document_name,
                       c.page_number, c.text
                FROM chunks c JOIN documents d ON d.id = c.document_id
                WHERE c.id IN ({placeholders})""",
            all_chunk_ids,
        )
        chunks_by_id = {r["chunk_id"]: dict(r) for r in await chunk_cursor.fetchall()}

    questions = []
    for row_dict, chunk_ids in zip(row_dicts, per_question_chunk_ids):
        source_chunks = [chunks_by_id[cid] for cid in chunk_ids if cid in chunks_by_id]
        correct_answers = json.loads(row_dict["correct_answers"])
        questions.append({
            "question_id":    row_dict["question_index"],
            "question_type":  row_dict["question_type"],
            "question":       row_dict["question_text"],
            "options":        json.loads(row_dict["options"]),
            "correct_answers": correct_answers,
            "correct_answer": correct_answers[0],  # legacy compat
            "source_chunks":  source_chunks,
            "review_status":  row_dict.get("review_status", "unverified"),
            "review_result":  json.loads(row_dict["review_result"]) if row_dict.get("review_result") else None,
            "db_id":          row_dict["id"],
        })

    return questions


# ── Saved study notes ────────────────────────────────────────────────────────

async def insert_study_note(db, note_id: str, title: str, document_ids: list[str], content: dict, now: str) -> None:
    await db.execute(
        "INSERT INTO study_notes (id, title, document_ids, content, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        (note_id, title, json.dumps(document_ids), json.dumps(content), now, now),
    )


async def list_study_notes(db) -> list[dict]:
    cursor = await db.execute(
        "SELECT id, title, document_ids, created_at, updated_at FROM study_notes ORDER BY updated_at DESC"
    )
    rows = [dict(row) for row in await cursor.fetchall()]
    for row in rows:
        row["document_ids"] = json.loads(row["document_ids"])
        row["document_names"] = []
        for doc_id in row["document_ids"]:
            doc = await get_document(db, doc_id)
            row["document_names"].append(doc["filename"] if doc else "Deleted document")
    return rows


async def get_study_note(db, note_id: str) -> dict | None:
    cursor = await db.execute("SELECT * FROM study_notes WHERE id = ?", (note_id,))
    row = await cursor.fetchone()
    if not row:
        return None
    note = dict(row)
    note["document_ids"] = json.loads(note["document_ids"])
    saved_content = json.loads(note["content"])
    note.update(saved_content)
    note["content"] = saved_content.get("content", {})
    note["document_names"] = []
    for doc_id in note["document_ids"]:
        doc = await get_document(db, doc_id)
        note["document_names"].append(doc["filename"] if doc else "Deleted document")
    return note


async def delete_study_note(db, note_id: str) -> bool:
    cursor = await db.execute("DELETE FROM study_notes WHERE id = ?", (note_id,))
    return cursor.rowcount > 0


# ── Generation orchestration and teacher drafts ──────────────────────────────

def _job_from_row(row) -> dict | None:
    if not row:
        return None
    item = dict(row)
    item["document_ids"] = json.loads(item["document_ids"])
    item["request"] = json.loads(item.pop("request_json"))
    return item


async def create_generation_job(db, job_id: str, document_ids: list[str], request: dict, now: str, idempotency_key: str | None = None) -> tuple[dict, bool]:
    request_json = json.dumps(request, sort_keys=True)
    if idempotency_key:
        cursor = await db.execute("SELECT * FROM generation_jobs WHERE idempotency_key = ?", (idempotency_key,))
        existing = await cursor.fetchone()
        if existing:
            result = _job_from_row(existing)
            if result["document_ids"] != document_ids or result["request"] != request:
                raise ValueError("Idempotency-Key was already used with a different generation request")
            return result, False
    await db.execute(
        """INSERT INTO generation_jobs
           (id, idempotency_key, document_ids, request_json, status, created_at, updated_at)
           VALUES (?, ?, ?, ?, 'queued', ?, ?)""",
        (job_id, idempotency_key, json.dumps(document_ids), request_json, now, now),
    )
    cursor = await db.execute("SELECT * FROM generation_jobs WHERE id = ?", (job_id,))
    return _job_from_row(await cursor.fetchone()), True


async def get_generation_job(db, job_id: str) -> dict | None:
    cursor = await db.execute("SELECT * FROM generation_jobs WHERE id = ?", (job_id,))
    return _job_from_row(await cursor.fetchone())


async def list_generation_jobs(db, limit: int = 30) -> list[dict]:
    cursor = await db.execute(
        "SELECT * FROM generation_jobs ORDER BY created_at DESC LIMIT ?",
        (max(1, min(limit, 100)),),
    )
    return [_job_from_row(row) for row in await cursor.fetchall()]


async def claim_generation_job(db, job_id: str, now: str) -> bool:
    cursor = await db.execute(
        """UPDATE generation_jobs SET status = 'running', attempt_count = attempt_count + 1,
                  error = NULL, started_at = ?, updated_at = ?
           WHERE id = ? AND status = 'queued'""",
        (now, now, job_id),
    )
    await db.commit()
    return cursor.rowcount == 1


async def set_generation_job_status(db, job_id: str, status: str, now: str, error: str | None = None, expected_attempt_count: int | None = None) -> None:
    sql = "UPDATE generation_jobs SET status = ?, error = ?, updated_at = ? WHERE id = ?"
    params = [status, error, now, job_id]
    if expected_attempt_count is not None:
        sql += " AND attempt_count = ?"
        params.append(expected_attempt_count)
    await db.execute(sql, params)


async def retry_generation_job_row(db, job_id: str, now: str) -> bool:
    cursor = await db.execute(
        """UPDATE generation_jobs SET status = 'queued', error = NULL, completed_at = NULL,
                  updated_at = ? WHERE id = ? AND status = 'failed'""",
        (now, job_id),
    )
    return cursor.rowcount == 1


async def save_generation_draft(db, draft_id: str, job_id: str, output: dict, now: str, expected_attempt_count: int) -> dict:
    cursor = await db.execute("SELECT status, attempt_count FROM generation_jobs WHERE id = ?", (job_id,))
    job = await cursor.fetchone()
    if not job or job["status"] != "running" or job["attempt_count"] != expected_attempt_count:
        raise RuntimeError("This generation attempt was superseded; its output was discarded.")
    cursor = await db.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM generation_drafts WHERE job_id = ?", (job_id,))
    version = (await cursor.fetchone())[0]
    await db.execute(
        """INSERT INTO generation_drafts (id, job_id, version, status, output_json, created_at, updated_at)
           VALUES (?, ?, ?, 'awaiting_teacher_review', ?, ?, ?)""",
        (draft_id, job_id, version, json.dumps(output), now, now),
    )
    updated = await db.execute(
        """UPDATE generation_jobs SET status = 'awaiting_teacher_review', current_draft_id = ?,
                  error = NULL, completed_at = ?, updated_at = ? WHERE id = ? AND status = 'running' AND attempt_count = ?""",
        (draft_id, now, now, job_id, expected_attempt_count),
    )
    if updated.rowcount != 1:
        raise RuntimeError("This generation attempt was superseded; its output was discarded.")
    await add_draft_event(db, draft_id, version, "system", "draft_created", "", now)
    return {"id": draft_id, "job_id": job_id, "version": version, "status": "awaiting_teacher_review", "output": output}


async def get_generation_draft(db, draft_id: str) -> dict | None:
    cursor = await db.execute("SELECT * FROM generation_drafts WHERE id = ?", (draft_id,))
    row = await cursor.fetchone()
    if not row:
        return None
    result = dict(row)
    result["output"] = json.loads(result.pop("output_json"))
    job_cursor = await db.execute("SELECT status, error FROM generation_jobs WHERE id = ?", (result["job_id"],))
    job_row = await job_cursor.fetchone()
    result["job_status"] = job_row["status"] if job_row else "unknown"
    result["job_error"] = job_row["error"] if job_row else None
    events_cursor = await db.execute(
        """SELECT e.actor, e.action, e.comment, e.version, e.created_at, e.draft_id
           FROM draft_events e JOIN generation_drafts d ON d.id = e.draft_id
           WHERE d.job_id = ? ORDER BY e.id""",
        (result["job_id"],),
    )
    result["history"] = [dict(event) for event in await events_cursor.fetchall()]
    return result


async def list_review_queue(db) -> list[dict]:
    cursor = await db.execute(
        """SELECT d.id, d.job_id, d.version, d.status, d.error, d.created_at, d.updated_at,
                  j.document_ids, j.request_json, j.status as job_status, j.error as job_error
           FROM generation_drafts d JOIN generation_jobs j ON j.id = d.job_id
           WHERE d.status IN ('awaiting_teacher_review', 'approved', 'finalizing', 'changes_requested', 'rejected')
           ORDER BY d.created_at DESC"""
    )
    items = []
    for row in await cursor.fetchall():
        item = dict(row)
        item["document_ids"] = json.loads(item.pop("document_ids"))
        item["request"] = json.loads(item.pop("request_json"))
        items.append(item)
    return items


async def add_draft_event(db, draft_id: str, version: int, actor: str, action: str, comment: str, now: str) -> None:
    await db.execute(
        "INSERT INTO draft_events (draft_id, version, actor, action, comment, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (draft_id, version, actor, action, comment, now),
    )


# ── Attempt helpers ───────────────────────────────────────────────────────────

async def insert_attempt(db, attempt_id: str, test_set_id: str, started_at: str) -> None:
    await db.execute(
        "INSERT INTO attempts (id, test_set_id, started_at) VALUES (?, ?, ?)",
        (attempt_id, test_set_id, started_at),
    )


async def complete_attempt(db, attempt_id: str, completed_at: str, score: int, total: int) -> None:
    await db.execute(
        "UPDATE attempts SET completed_at = ?, score = ?, total = ? WHERE id = ?",
        (completed_at, score, total, attempt_id),
    )


async def insert_attempt_answers(db, attempt_id: str, results: list[dict]) -> None:
    await db.executemany(
        "INSERT INTO attempt_answers (attempt_id, question_id, user_answers, is_correct) VALUES (?, ?, ?, ?)",
        [
            (
                attempt_id,
                r["question_db_id"],
                json.dumps(r["user_answers"] if "user_answers" in r else [r["user_answer"]]),
                int(r["is_correct"]),
            )
            for r in results
        ],
    )


async def get_attempts_for_test_set(db, test_set_id: str) -> list[dict]:
    cursor = await db.execute(
        "SELECT * FROM attempts WHERE test_set_id = ? ORDER BY started_at DESC",
        (test_set_id,),
    )
    rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def get_attempts_for_test_sets(db, test_set_ids: list[str]) -> dict:
    """
    Fetch all attempts for multiple test sets in one query.
    Returns a dict keyed by test_set_id, each value a list of attempt dicts.
    """
    if not test_set_ids:
        return {}
    placeholders = ",".join("?" * len(test_set_ids))
    cursor = await db.execute(
        f"SELECT * FROM attempts WHERE test_set_id IN ({placeholders}) ORDER BY started_at DESC",
        test_set_ids,
    )
    rows = await cursor.fetchall()
    result = {ts_id: [] for ts_id in test_set_ids}
    for row in rows:
        row_dict = dict(row)
        result[row_dict["test_set_id"]].append(row_dict)
    return result


async def get_attempt_answers_for_attempts(db, attempt_ids: list[str]) -> dict:
    """
    Fetch all attempt answers for multiple attempts in one query.
    Returns a dict keyed by attempt_id, each value a list of answer dicts.
    """
    if not attempt_ids:
        return {}
    placeholders = ",".join("?" * len(attempt_ids))
    cursor = await db.execute(
        f"""
        SELECT
            aa.attempt_id    AS attempt_id,
            aa.user_answers  AS user_answers,
            aa.is_correct    AS is_correct,
            q.question_index AS question_index,
            q.question_type  AS question_type,
            q.question_text  AS question,
            q.options        AS options,
            q.correct_answers AS correct_answers
        FROM attempt_answers aa
        JOIN questions q ON q.id = aa.question_id
        WHERE aa.attempt_id IN ({placeholders})
        ORDER BY aa.attempt_id, q.question_index
        """,
        attempt_ids,
    )
    rows = await cursor.fetchall()
    result = {aid: [] for aid in attempt_ids}
    for row in rows:
        row_dict = dict(row)
        aid = row_dict["attempt_id"]
        result[aid].append({
            "question_index":  row_dict["question_index"],
            "question_type":   row_dict["question_type"],
            "question":        row_dict["question"],
            "options":         json.loads(row_dict["options"]),
            "correct_answers": json.loads(row_dict["correct_answers"]),
            "user_answers":    json.loads(row_dict["user_answers"]),
            "is_correct":      bool(row_dict["is_correct"]),
        })
    return result


async def get_attempt_answers(db, attempt_id: str) -> list[dict]:
    """
    Retrieve per-question answer records for a completed attempt,
    joined with question data so the frontend has everything it needs
    to render a breakdown without a second round-trip.

    Returns one dict per question, ordered by question_index.
    """
    cursor = await db.execute(
        """
        SELECT
            aa.id            AS answer_id,
            aa.user_answers  AS user_answers,
            aa.is_correct    AS is_correct,
            q.question_index AS question_index,
            q.question_type  AS question_type,
            q.question_text  AS question,
            q.options        AS options,
            q.correct_answers AS correct_answers
        FROM attempt_answers aa
        JOIN questions q ON q.id = aa.question_id
        WHERE aa.attempt_id = ?
        ORDER BY q.question_index
        """,
        (attempt_id,),
    )
    rows = await cursor.fetchall()
    return [
        {
            "question_index":  row["question_index"],
            "question_type":   row["question_type"],
            "question":        row["question"],
            "options":         json.loads(row["options"]),
            "correct_answers": json.loads(row["correct_answers"]),
            "user_answers":    json.loads(row["user_answers"]),
            "is_correct":      bool(row["is_correct"]),
        }
        for row in rows
    ]


# ── Quiz helpers ─────────────────────────────────────────────────────────────

async def get_or_create_quiz(db, document_ids: list[str], doc_names: dict[str, str]) -> dict:
    key = json.dumps(sorted(document_ids))
    cursor = await db.execute("SELECT * FROM quizzes WHERE document_ids = ?", (key,))
    row = await cursor.fetchone()
    if row:
        return dict(row)

    quiz_id = str(_uuid.uuid4())
    name = " + ".join(doc_names.get(did, did) for did in sorted(document_ids))
    created_at = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "INSERT INTO quizzes (id, document_ids, name, created_at) VALUES (?, ?, ?, ?)",
        (quiz_id, key, name, created_at),
    )
    return {"id": quiz_id, "document_ids": key, "name": name, "created_at": created_at}


async def list_quizzes(db) -> list[dict]:
    cursor = await db.execute("SELECT * FROM quizzes ORDER BY created_at DESC")
    quizzes = [dict(row) for row in await cursor.fetchall()]

    for quiz in quizzes:
        # Parse document_ids and resolve filenames
        doc_ids = json.loads(quiz["document_ids"])
        doc_names = []
        for did in doc_ids:
            doc = await get_document(db, did)
            doc_names.append(doc["filename"] if doc else did)
        quiz["doc_names"] = doc_names

        # Fetch test sets for this quiz
        ts_cursor = await db.execute(
            "SELECT * FROM test_sets WHERE quiz_id = ? ORDER BY created_at DESC",
            (quiz["id"],),
        )
        test_sets = [dict(r) for r in await ts_cursor.fetchall()]

        for ts in test_sets:
            # Fetch best attempt
            best_cursor = await db.execute(
                "SELECT score, total FROM attempts WHERE test_set_id = ? ORDER BY score DESC LIMIT 1",
                (ts["id"],),
            )
            best_row = await best_cursor.fetchone()
            ts["best_attempt"] = dict(best_row) if best_row else None

        quiz["test_sets"] = test_sets

    return quizzes


async def get_quiz(db, quiz_id: str) -> dict | None:
    cursor = await db.execute("SELECT * FROM quizzes WHERE id = ?", (quiz_id,))
    row = await cursor.fetchone()
    if not row:
        return None
    quiz = dict(row)

    doc_ids = json.loads(quiz["document_ids"])
    doc_names = []
    for did in doc_ids:
        doc = await get_document(db, did)
        doc_names.append(doc["filename"] if doc else did)
    quiz["doc_names"] = doc_names

    ts_cursor = await db.execute(
        "SELECT * FROM test_sets WHERE quiz_id = ? ORDER BY created_at DESC",
        (quiz["id"],),
    )
    test_sets = [dict(r) for r in await ts_cursor.fetchall()]

    for ts in test_sets:
        best_cursor = await db.execute(
            "SELECT score, total FROM attempts WHERE test_set_id = ? ORDER BY score DESC LIMIT 1",
            (ts["id"],),
        )
        best_row = await best_cursor.fetchone()
        ts["best_attempt"] = dict(best_row) if best_row else None

    quiz["test_sets"] = test_sets
    return quiz


async def rename_quiz(db, quiz_id: str, name: str) -> None:
    await db.execute("UPDATE quizzes SET name = ? WHERE id = ?", (name, quiz_id))


async def update_test_set_quiz(db, test_set_id: str, quiz_id: str, document_ids: list[str]) -> None:
    await db.execute(
        "UPDATE test_sets SET quiz_id = ?, document_ids = ? WHERE id = ?",
        (quiz_id, json.dumps(sorted(document_ids)), test_set_id),
    )


# ── Study Chat helpers ──────────────────────────────────────────────────────────

async def insert_study_chat(db, chat_id: str, document_ids: list[str], now: str) -> None:
    """Insert new study chat and associate documents via junction table."""
    await db.execute(
        "INSERT INTO study_chats (id, created_at, updated_at) VALUES (?, ?, ?)",
        (chat_id, now, now),
    )
    await db.executemany(
        "INSERT INTO study_chat_documents (chat_id, document_id) VALUES (?, ?)",
        [(chat_id, doc_id) for doc_id in document_ids],
    )


async def get_study_chat(db, chat_id: str) -> dict | None:
    """Get chat with document_ids list. Silently drops deleted docs."""
    cursor = await db.execute(
        "SELECT id, created_at, updated_at FROM study_chats WHERE id = ?",
        (chat_id,),
    )
    row = await cursor.fetchone()
    if not row:
        return None

    # Get document IDs (drops deleted docs via JOIN)
    doc_cursor = await db.execute(
        "SELECT scd.document_id FROM study_chat_documents scd "
        "INNER JOIN documents d ON scd.document_id = d.id WHERE scd.chat_id = ?",
        (chat_id,),
    )
    doc_rows = await doc_cursor.fetchall()
    doc_ids = [d[0] for d in doc_rows]

    return {
        "chat_id": row[0],
        "created_at": row[1],
        "updated_at": row[2],
        "document_ids": doc_ids,
    }


async def list_study_chats(db) -> list[dict]:
    """List all chats ordered by updated_at DESC, with preview (first user message)."""
    cursor = await db.execute("""
        SELECT sc.id, sc.created_at, sc.updated_at,
               GROUP_CONCAT(scd.document_id, ',') as doc_ids
        FROM study_chats sc
        LEFT JOIN study_chat_documents scd ON sc.id = scd.chat_id
        GROUP BY sc.id
        ORDER BY sc.updated_at DESC
    """)
    rows = await cursor.fetchall()

    result = []
    for row in rows:
        chat_id, created_at, updated_at, doc_ids_str = row
        doc_ids = doc_ids_str.split(',') if doc_ids_str else []

        # Get first user message as preview
        preview_cursor = await db.execute(
            "SELECT content FROM study_messages WHERE chat_id = ? AND role = 'user' ORDER BY id LIMIT 1",
            (chat_id,),
        )
        preview_row = await preview_cursor.fetchone()
        preview = preview_row[0][:120] if preview_row else ""

        result.append({
            "chat_id": chat_id,
            "created_at": created_at,
            "updated_at": updated_at,
            "document_ids": doc_ids,
            "preview": preview,
        })

    return result


async def get_study_messages(db, chat_id: str) -> list[dict]:
    """Get all messages for a chat ordered by creation time."""
    cursor = await db.execute(
        "SELECT id, role, content, alias_map, created_at FROM study_messages WHERE chat_id = ? ORDER BY id ASC",
        (chat_id,),
    )
    rows = await cursor.fetchall()
    return [{"id": r[0], "role": r[1], "content": r[2], "alias_map": r[3], "created_at": r[4]} for r in rows]


async def insert_study_message(db, chat_id: str, role: str, content: str, now: str, alias_map_json: str | None = None) -> None:
    """Insert one message into a chat. alias_map_json is optional (for assistant messages)."""
    await db.execute(
        "INSERT INTO study_messages (chat_id, role, content, alias_map, created_at) VALUES (?, ?, ?, ?, ?)",
        (chat_id, role, content, alias_map_json, now),
    )


async def touch_study_chat(db, chat_id: str, now: str) -> None:
    """Update the updated_at timestamp on a chat."""
    await db.execute(
        "UPDATE study_chats SET updated_at = ? WHERE id = ?",
        (now, chat_id),
    )


async def delete_study_chat(db, chat_id: str) -> None:
    """Delete a chat and cascade delete all associated data."""
    await db.execute("DELETE FROM study_chats WHERE id = ?", (chat_id,))
