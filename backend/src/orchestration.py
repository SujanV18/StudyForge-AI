"""n8n job dispatch, idempotent generation, teacher decisions, and finalization."""

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

import httpx

from config import get_settings
from database import (
    add_draft_event,
    claim_generation_job,
    create_generation_job,
    get_db,
    get_generation_draft,
    get_generation_job,
    insert_study_note,
    list_generation_jobs,
    list_review_queue,
    retry_generation_job_row,
    save_generation_draft,
    set_generation_job_status,
)

logger = logging.getLogger(__name__)
settings = get_settings()
JOB_STATES = {
    "queued", "running", "awaiting_teacher_review", "failed", "approved",
    "finalizing", "finalized", "rejected", "changes_requested",
}
_UUID_NAMESPACE = uuid.UUID("f12a40c0-88b6-4c74-b844-72050fc516d4")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def generation_job_status(job_id: str) -> dict | None:
    async with get_db() as db:
        await db.execute("BEGIN IMMEDIATE")
        job = await get_generation_job(db, job_id)
        if job and job["status"] in {"queued", "running"}:
            try:
                lease_start = job.get("started_at") if job["status"] == "running" else job.get("updated_at")
                started = datetime.fromisoformat(lease_start)
                if started < datetime.now(timezone.utc) - timedelta(seconds=settings.generation_lease_seconds):
                    await set_generation_job_status(db, job_id, "failed", utc_now(), "n8n did not start or finish this generation before its lease expired. Retry is safe.")
                    await db.commit()
                    job = await get_generation_job(db, job_id)
            except (TypeError, ValueError):
                pass
        return job


async def recent_generation_jobs() -> list[dict]:
    async with get_db() as db:
        rows = await list_generation_jobs(db)
        return [
            {key: row[key] for key in ("id", "status", "attempt_count", "error", "created_at", "updated_at", "current_draft_id", "request")}
            for row in rows
        ]


async def create_job(document_ids: list[str], request: dict, idempotency_key: str | None = None) -> tuple[dict, bool]:
    job_id = str(uuid.uuid4())
    async with get_db() as db:
        await db.execute("BEGIN IMMEDIATE")
        for document_id in document_ids:
            cursor = await db.execute("SELECT id FROM documents WHERE id = ?", (document_id,))
            if not await cursor.fetchone():
                raise ValueError(f"Document {document_id} was not found")
        job, created = await create_generation_job(db, job_id, document_ids, request, utc_now(), idempotency_key)
        await db.commit()
    if created:
        await dispatch_generation(job_id)
        async with get_db() as db:
            job = await get_generation_job(db, job_id)
    return job, created


async def _post_webhook(url: str, payload: dict) -> tuple[bool, str | None]:
    if not url:
        return False, "n8n webhook URL is not configured. Set the required webhook URL and retry."
    if not settings.n8n_webhook_token:
        return False, "n8n webhook credentials are not configured. Set N8N_WEBHOOK_TOKEN and retry."
    try:
        async with httpx.AsyncClient(timeout=settings.n8n_request_timeout_seconds) as client:
            response = await client.post(
                url,
                json=payload,
                headers={"Authorization": f"Bearer {settings.n8n_webhook_token}"},
            )
            response.raise_for_status()
        return True, None
    except httpx.TimeoutException:
        return False, "n8n did not respond before the webhook timeout. Retry this same job safely."
    except httpx.HTTPStatusError as exc:
        return False, f"n8n webhook returned HTTP {exc.response.status_code}. Retry this same job safely."
    except httpx.HTTPError:
        return False, "n8n could not be reached. Check its URL and network, then retry this same job."


async def dispatch_generation(job_id: str) -> bool:
    ok, error = await _post_webhook(settings.n8n_generation_webhook_url, {"job_id": job_id})
    if not ok:
        async with get_db() as db:
            await db.execute(
                "UPDATE generation_jobs SET status = 'failed', error = ?, updated_at = ? WHERE id = ? AND status = 'queued'",
                (error, utc_now(), job_id),
            )
            await db.commit()
        return False
    return True


async def retry_job(job_id: str) -> dict:
    now = utc_now()
    async with get_db() as db:
        await db.execute("BEGIN IMMEDIATE")
        job = await get_generation_job(db, job_id)
        if not job:
            raise KeyError("Generation job not found")
        if job["status"] in {"queued", "running"}:
            try:
                lease_start = job.get("started_at") if job["status"] == "running" else job.get("updated_at")
                started = datetime.fromisoformat(lease_start)
                if started < datetime.now(timezone.utc) - timedelta(seconds=settings.generation_lease_seconds):
                    await set_generation_job_status(db, job_id, "failed", now, "n8n did not start or finish this generation before its lease expired. Retry is safe.")
                    job["status"] = "failed"
            except (TypeError, ValueError):
                pass
        if job["status"] != "failed" or not await retry_generation_job_row(db, job_id, now):
            raise ValueError("Only failed or timed-out jobs can be retried")
        await db.commit()
    await dispatch_generation(job_id)
    async with get_db() as db:
        return await get_generation_job(db, job_id)


async def process_generation_job(job_id: str) -> dict:
    now = utc_now()
    async with get_db() as db:
        job = await get_generation_job(db, job_id)
        if not job:
            raise KeyError("Generation job not found")
        claimed = await claim_generation_job(db, job_id, now)
        if not claimed:
            return {"job_id": job_id, "status": job["status"], "current_draft_id": job.get("current_draft_id"), "duplicate": True}
        job = await get_generation_job(db, job_id)
        attempt_count = job["attempt_count"]

    try:
        output_types = job["request"]["output_types"]
        output: dict = {"output_types": output_types, "notes": None, "quiz": None}
        if "notes" in output_types:
            from src.notes import generate_note_content
            output["notes"] = await generate_note_content(job["document_ids"])
        if "quiz" in output_types:
            from src.generate import generate
            result = await generate(
                job["document_ids"],
                job["request"]["n_questions"],
                job["request"]["mix"],
                persist=False,
                include_answers=True,
            )
            _, questions, rejected = result
            output["quiz"] = {
                "questions": questions,
                "rejected_questions": rejected,
                "requested_question_count": job["request"]["n_questions"],
                "mix": job["request"]["mix"],
            }
        draft_id = str(uuid.uuid4())
        async with get_db() as db:
            await db.execute("BEGIN IMMEDIATE")
            current = await get_generation_job(db, job_id)
            if not current or current["status"] != "running" or current["attempt_count"] != attempt_count:
                raise RuntimeError("This generation attempt was superseded; its output was discarded.")
            draft = await save_generation_draft(db, draft_id, job_id, output, utc_now(), attempt_count)
            await db.commit()
        return {"job_id": job_id, "draft_id": draft_id, "draft_version": draft["version"], "status": "awaiting_teacher_review"}
    except Exception as exc:
        logger.exception("Generation job %s failed", job_id)
        async with get_db() as db:
            current = await get_generation_job(db, job_id)
            if current and current["status"] == "running" and current["attempt_count"] == attempt_count:
                message = str(exc).strip().splitlines()[0][:400] or "Generation failed."
                await set_generation_job_status(db, job_id, "failed", utc_now(), message, expected_attempt_count=attempt_count)
                await db.commit()
        raise


async def teacher_queue() -> list[dict]:
    async with get_db() as db:
        return await list_review_queue(db)


async def teacher_draft(draft_id: str) -> dict | None:
    async with get_db() as db:
        return await get_generation_draft(db, draft_id)


def draft_is_approvable(output: dict) -> bool:
    quiz = output.get("quiz")
    if not quiz:
        return True
    if quiz.get("rejected_questions"):
        return False
    questions = quiz.get("questions") or []
    if not questions:
        return False
    return all(
        question.get("review_status") == "supported"
        and question.get("review_result", {}).get("verdict") == "supported"
        and bool(question.get("review_result", {}).get("evidence_refs"))
        for question in questions
    )


async def record_teacher_decision(draft_id: str, teacher: str, action: str, comment: str, expected_version: int) -> dict:
    allowed = {"approve", "reject", "request_changes"}
    if action not in allowed:
        raise ValueError("Unknown teacher action")
    if action in {"reject", "request_changes"} and not comment.strip():
        raise ValueError("Add a reason or requested changes before submitting")
    now = utc_now()
    async with get_db() as db:
        await db.execute("BEGIN IMMEDIATE")
        draft = await get_generation_draft(db, draft_id)
        if not draft:
            await db.rollback()
            raise KeyError("Draft not found")
        if draft["version"] != expected_version or draft["status"] != "awaiting_teacher_review":
            await db.rollback()
            raise ValueError("This draft version is stale or no longer awaiting review")
        job = await get_generation_job(db, draft["job_id"])
        if not job or job.get("current_draft_id") != draft_id:
            await db.rollback()
            raise ValueError("Only the current draft version can be reviewed")
        if action == "approve" and not draft_is_approvable(draft["output"]):
            await db.rollback()
            raise ValueError("This draft has rejected or unsupported questions. Request changes before approving it.")
        status = {"approve": "finalizing", "reject": "rejected", "request_changes": "changes_requested"}[action]
        await db.execute("UPDATE generation_drafts SET status = ?, updated_at = ? WHERE id = ? AND version = ?", (status, now, draft_id, expected_version))
        await db.execute("UPDATE generation_jobs SET status = ?, error = NULL, updated_at = ? WHERE id = ?", (status, now, job["id"]))
        action_name = "approved" if action == "approve" else ("rejected" if action == "reject" else "changes_requested")
        await add_draft_event(db, draft_id, expected_version, teacher, action_name, comment.strip(), now)
        if action == "approve":
            await add_draft_event(db, draft_id, expected_version, "system", "finalization_dispatched", "", now)
        await db.commit()

    if action == "approve":
        ok, error = await _post_webhook(settings.n8n_finalization_webhook_url, {"draft_id": draft_id, "draft_version": expected_version})
        if not ok:
            async with get_db() as db:
                await db.execute("BEGIN IMMEDIATE")
                changed = await db.execute("UPDATE generation_drafts SET status = 'approved', error = ?, updated_at = ? WHERE id = ? AND status = 'finalizing'", (error, utc_now(), draft_id))
                if changed.rowcount:
                    await db.execute("UPDATE generation_jobs SET status = 'approved', error = ?, updated_at = ? WHERE id = ? AND status = 'finalizing'", (error, utc_now(), job["id"]))
                    await add_draft_event(db, draft_id, expected_version, "system", "finalization_dispatch_failed", error or "", utc_now())
                await db.commit()
    elif action == "request_changes":
        async with get_db() as db:
            await db.execute("UPDATE generation_jobs SET status = 'queued', error = NULL, completed_at = NULL, updated_at = ? WHERE id = ? AND status = 'changes_requested'", (utc_now(), job["id"]))
            await db.commit()
        await dispatch_generation(job["id"])
    return await teacher_draft(draft_id)


async def retry_finalization(draft_id: str, teacher: str) -> dict:
    now = utc_now()
    async with get_db() as db:
        await db.execute("BEGIN IMMEDIATE")
        draft = await get_generation_draft(db, draft_id)
        if not draft or draft["status"] not in {"approved", "finalizing"}:
            await db.rollback()
            raise ValueError("Only an approved draft can be finalized or retried")
        job = await get_generation_job(db, draft["job_id"])
        if not job or job.get("current_draft_id") != draft_id or not draft_is_approvable(draft["output"]):
            await db.rollback()
            raise ValueError("This draft is no longer eligible for finalization")
        await db.execute("UPDATE generation_drafts SET status = 'finalizing', error = NULL, updated_at = ? WHERE id = ?", (now, draft_id))
        await set_generation_job_status(db, job["id"], "finalizing", now)
        await add_draft_event(db, draft_id, draft["version"], teacher, "finalization_retried", "", now)
        await db.commit()
    ok, error = await _post_webhook(settings.n8n_finalization_webhook_url, {"draft_id": draft_id, "draft_version": draft["version"]})
    if not ok:
        async with get_db() as db:
            await db.execute("BEGIN IMMEDIATE")
            changed = await db.execute("UPDATE generation_drafts SET error = ?, updated_at = ? WHERE id = ? AND status = 'finalizing'", (error, utc_now(), draft_id))
            if changed.rowcount:
                await db.execute("UPDATE generation_jobs SET error = ?, updated_at = ? WHERE id = ? AND status = 'finalizing'", (error, utc_now(), job["id"]))
                await add_draft_event(db, draft_id, draft["version"], "system", "finalization_dispatch_failed", error or "", utc_now())
            await db.commit()
    return await teacher_draft(draft_id)


async def finalize_approved_draft(draft_id: str, expected_version: int) -> dict:
    now = utc_now()
    async with get_db() as db:
        await db.execute("BEGIN IMMEDIATE")
        draft = await get_generation_draft(db, draft_id)
        if not draft:
            await db.rollback()
            raise KeyError("Draft not found")
        if draft["version"] != expected_version:
            await db.rollback()
            raise ValueError("Only the exact teacher-approved draft version can be finalized")
        finalized_cursor = await db.execute("SELECT artifact_json FROM finalized_outputs WHERE draft_id = ?", (draft_id,))
        finalized = await finalized_cursor.fetchone()
        if finalized:
            if draft["status"] != "finalized":
                await db.rollback()
                raise ValueError("Finalized output is not in a consistent state")
            await db.commit()
            return {"draft_id": draft_id, "status": "finalized", "artifacts": json.loads(finalized[0]), "duplicate": True}
        job = await get_generation_job(db, draft["job_id"])
        if draft["status"] not in {"approved", "finalizing"}:
            await db.rollback()
            raise ValueError("Only the exact teacher-approved draft version can be finalized")
        if not job or job.get("current_draft_id") != draft_id or not draft_is_approvable(draft["output"]):
            await db.rollback()
            raise ValueError("Draft is stale or has unresolved unsupported questions")
        approval_cursor = await db.execute(
            "SELECT 1 FROM draft_events WHERE draft_id = ? AND version = ? AND action = 'approved' AND actor != 'system' LIMIT 1",
            (draft_id, expected_version),
        )
        if not await approval_cursor.fetchone():
            await db.rollback()
            raise ValueError("A teacher approval event is required before finalization")

        artifacts = {}
        output = draft["output"]
        if output.get("notes"):
            note_id = str(uuid.uuid5(_UUID_NAMESPACE, f"{draft_id}:notes"))
            note_payload = output["notes"]
            await insert_study_note(db, note_id, note_payload["title"], job["document_ids"], note_payload, now)
            artifacts["note_ids"] = [note_id]
        if output.get("quiz"):
            from src.generate import _resolve_counts, persist_generated_quiz
            quiz = output["quiz"]
            test_set_id = str(uuid.uuid5(_UUID_NAMESPACE, f"{draft_id}:quiz"))
            test_set_id = await persist_generated_quiz(
                db,
                job["document_ids"],
                quiz["questions"],
                _resolve_counts(quiz["requested_question_count"], quiz["mix"]),
                test_set_id=test_set_id,
                created_at=now,
            )
            artifacts["test_set_ids"] = [test_set_id] if test_set_id else []

        await db.execute("INSERT INTO finalized_outputs (draft_id, artifact_json, finalized_at) VALUES (?, ?, ?)", (draft_id, json.dumps(artifacts), now))
        await db.execute("UPDATE generation_drafts SET status = 'finalized', error = NULL, updated_at = ? WHERE id = ?", (now, draft_id))
        await set_generation_job_status(db, job["id"], "finalized", now)
        await add_draft_event(db, draft_id, expected_version, "system", "finalized", "", now)
        await db.commit()
    return {"draft_id": draft_id, "status": "finalized", "artifacts": artifacts, "duplicate": False}


async def record_finalization_failure(draft_id: str, message: str) -> None:
    async with get_db() as db:
        await db.execute("BEGIN IMMEDIATE")
        draft = await get_generation_draft(db, draft_id)
        if not draft or draft["status"] not in {"approved", "finalizing"}:
            return
        now = utc_now()
        await db.execute("UPDATE generation_drafts SET status = 'approved', error = ?, updated_at = ? WHERE id = ?", (message[:400], now, draft_id))
        await set_generation_job_status(db, draft["job_id"], "approved", now, message[:400])
        await add_draft_event(db, draft_id, draft["version"], "system", "finalization_failed", message[:400], now)
        await db.commit()
