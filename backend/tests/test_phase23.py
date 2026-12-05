"""Focused checks for job idempotency, approvals, service auth, and finalization."""

import asyncio
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi import Depends, FastAPI, HTTPException, Request
from starlette.middleware.sessions import SessionMiddleware
import httpx

import database
from config import get_settings
from database import (
    add_draft_event,
    claim_generation_job,
    create_generation_job,
    get_db,
    get_generation_draft,
    get_generation_job,
    init_db,
    retry_generation_job_row,
    save_generation_draft,
    set_generation_job_status,
)
from src.orchestration import draft_is_approvable, finalize_approved_draft, record_finalization_failure, record_teacher_decision
from src.security import csrf_token_for, require_csrf, require_service_token, require_teacher

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


class Phase23DatabaseChecks(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.original_db_path = database.DB_PATH
        database.DB_PATH = Path(self.tempdir.name) / "phase23.sqlite"
        await init_db()

    async def asyncTearDown(self):
        database.DB_PATH = self.original_db_path
        self.tempdir.cleanup()

    async def create_and_claim_job(self, job_id="job-1"):
        async with get_db() as db:
            job, created = await create_generation_job(
                db, job_id, [], {"output_types": ["notes"], "n_questions": None, "mix": None},
                "2026-01-01T00:00:00+00:00", "key-1",
            )
            await db.commit()
            self.assertTrue(created)
            self.assertTrue(await claim_generation_job(db, job_id, "2026-01-01T00:00:01+00:00"))
            return await get_generation_job(db, job_id)

    async def test_idempotent_creation_and_duplicate_delivery_claim(self):
        async with get_db() as db:
            request = {"output_types": ["notes"], "n_questions": None, "mix": None}
            first, created = await create_generation_job(db, "job-1", [], request, "now", "same-key")
            second, duplicate_created = await create_generation_job(db, "job-2", [], request, "later", "same-key")
            await db.commit()
            self.assertTrue(created)
            self.assertFalse(duplicate_created)
            self.assertEqual(first["id"], second["id"])
            with self.assertRaises(ValueError):
                await create_generation_job(db, "job-3", [], {**request, "output_types": ["quiz"]}, "later", "same-key")
            self.assertTrue(await claim_generation_job(db, "job-1", "now"))
            self.assertFalse(await claim_generation_job(db, "job-1", "now-again"))

    async def test_retry_increments_attempt_and_discards_stale_worker_output(self):
        await self.create_and_claim_job()
        async with get_db() as db:
            await save_generation_draft(db, "draft-1", "job-1", {"notes": {"title": "Notes"}}, "now", 1)
            await db.commit()
            await set_generation_job_status(db, "job-1", "failed", "later", "interrupted")
            self.assertTrue(await retry_generation_job_row(db, "job-1", "retry"))
            await db.commit()
            self.assertTrue(await claim_generation_job(db, "job-1", "retry-running"))
            await db.execute("BEGIN IMMEDIATE")
            with self.assertRaises(RuntimeError):
                await save_generation_draft(db, "stale-draft", "job-1", {"notes": {}}, "late", 1)
            await db.rollback()
            cursor = await db.execute("SELECT COUNT(*) FROM generation_drafts WHERE job_id = ?", ("job-1",))
            self.assertEqual((await cursor.fetchone())[0], 1)

    async def test_unsupported_and_stale_versions_cannot_be_approved(self):
        await self.create_and_claim_job()
        unsupported = {
            "notes": {"title": "Notes"},
            "quiz": {"questions": [], "rejected_questions": [{"question": "unsupported"}]},
        }
        async with get_db() as db:
            await save_generation_draft(db, "draft-1", "job-1", unsupported, "now", 1)
            await db.commit()
        self.assertFalse(draft_is_approvable(unsupported))
        with self.assertRaises(ValueError):
            await record_teacher_decision("draft-1", "teacher", "approve", "", 2)
        with self.assertRaises(ValueError):
            await record_teacher_decision("draft-1", "teacher", "approve", "", 1)
        async with get_db() as db:
            draft = await get_generation_draft(db, "draft-1")
            self.assertEqual(draft["status"], "awaiting_teacher_review")

    async def test_changes_request_is_audited_and_invalidates_current_review(self):
        await self.create_and_claim_job()
        async with get_db() as db:
            await save_generation_draft(db, "draft-1", "job-1", {"notes": {"title": "Notes"}}, "now", 1)
            await db.commit()
        draft = await record_teacher_decision("draft-1", "teacher", "request_changes", "Add clearer definitions.", 1)
        self.assertEqual(draft["status"], "changes_requested")
        self.assertTrue(any(event["action"] == "changes_requested" and event["comment"] == "Add clearer definitions." for event in draft["history"]))
        async with get_db() as db:
            job = await get_generation_job(db, "job-1")
        self.assertEqual(job["status"], "failed")  # no n8n webhook configured in this isolated check

    async def test_approved_notes_finalize_once_and_duplicate_callback_is_safe(self):
        await self.create_and_claim_job()
        async with get_db() as db:
            await save_generation_draft(
                db, "draft-1", "job-1",
                {"output_types": ["notes"], "notes": {"title": "Approved notes", "content": {"summary": []}, "citations": []}, "quiz": None},
                "now", 1,
            )
            await db.execute("UPDATE generation_drafts SET status = 'finalizing' WHERE id = ?", ("draft-1",))
            await set_generation_job_status(db, "job-1", "finalizing", "now")
            await add_draft_event(db, "draft-1", 1, "teacher", "approved", "looks good", "now")
            await db.commit()

        result = await finalize_approved_draft("draft-1", 1)
        duplicate = await finalize_approved_draft("draft-1", 1)
        self.assertEqual(result["status"], "finalized")
        self.assertFalse(result["duplicate"])
        self.assertTrue(duplicate["duplicate"])
        async with get_db() as db:
            notes = await (await db.execute("SELECT COUNT(*) FROM study_notes")).fetchone()
            outputs = await (await db.execute("SELECT COUNT(*) FROM finalized_outputs")).fetchone()
            job = await get_generation_job(db, "job-1")
        self.assertEqual(notes[0], 1)
        self.assertEqual(outputs[0], 1)
        self.assertEqual(job["status"], "finalized")

    async def test_failed_finalization_rolls_back_and_remains_retryable(self):
        await self.create_and_claim_job()
        async with get_db() as db:
            await save_generation_draft(db, "draft-1", "job-1", {"notes": {"content": {"summary": []}}}, "now", 1)
            await db.execute("UPDATE generation_drafts SET status = 'finalizing' WHERE id = ?", ("draft-1",))
            await set_generation_job_status(db, "job-1", "finalizing", "now")
            await add_draft_event(db, "draft-1", 1, "teacher", "approved", "approved version", "now")
            await db.commit()

        with self.assertRaises(KeyError):
            await finalize_approved_draft("draft-1", 1)
        await record_finalization_failure("draft-1", "simulated persistence failure")
        async with get_db() as db:
            draft = await get_generation_draft(db, "draft-1")
            job = await get_generation_job(db, "job-1")
            note_count = (await (await db.execute("SELECT COUNT(*) FROM study_notes")).fetchone())[0]
            output_count = (await (await db.execute("SELECT COUNT(*) FROM finalized_outputs")).fetchone())[0]
        self.assertEqual(draft["status"], "approved")
        self.assertIn("simulated persistence failure", draft["error"])
        self.assertEqual(job["status"], "approved")
        self.assertEqual(note_count, 0)
        self.assertEqual(output_count, 0)


class Phase23AuthorizationChecks(unittest.IsolatedAsyncioTestCase):
    def test_teacher_and_csrf_guards_and_private_service_token(self):
        settings = get_settings()
        old_user, old_service = settings.teacher_username, settings.studyforge_service_token
        settings.teacher_username = "teacher1"
        settings.studyforge_service_token = "s" * 48
        try:
            with self.assertRaises(HTTPException) as unauthenticated:
                require_teacher(SimpleNamespace(session={}))
            self.assertEqual(unauthenticated.exception.status_code, 401)
            request = SimpleNamespace(session={"teacher_username": "teacher1", "csrf_token": "csrf-value"})
            self.assertEqual(require_teacher(request), "teacher1")
            with self.assertRaises(HTTPException) as missing_csrf:
                require_csrf(request, None)
            self.assertEqual(missing_csrf.exception.status_code, 403)
            require_csrf(request, "csrf-value")
            with self.assertRaises(HTTPException):
                require_service_token("Bearer wrong")
            require_service_token(f"Bearer {'s' * 48}")
        finally:
            settings.teacher_username = old_user
            settings.studyforge_service_token = old_service

    async def test_fastapi_routes_require_cookie_teacher_and_csrf(self):
        app = FastAPI()
        app.add_middleware(SessionMiddleware, secret_key="test-session-secret-" + "x" * 32)
        settings = get_settings()
        old_user = settings.teacher_username
        settings.teacher_username = "teacher1"

        @app.get("/csrf")
        def csrf_route(request: Request):
            return {"csrf_token": csrf_token_for(request)}

        @app.post("/login")
        def login_route(request: Request, _csrf=Depends(require_csrf)):
            request.session["teacher_username"] = "teacher1"
            return {"ok": True}

        @app.get("/teacher")
        def teacher_route(teacher=Depends(require_teacher)):
            return {"teacher": teacher}

        @app.post("/teacher/action")
        def teacher_action(teacher=Depends(require_teacher), _csrf=Depends(require_csrf)):
            return {"teacher": teacher}

        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                self.assertEqual((await client.get("/teacher")).status_code, 401)
                token = (await client.get("/csrf")).json()["csrf_token"]
                self.assertEqual((await client.post("/login", headers={"X-CSRF-Token": "wrong"})).status_code, 403)
                self.assertEqual((await client.post("/login", headers={"X-CSRF-Token": token})).status_code, 200)
                self.assertEqual((await client.get("/teacher")).status_code, 200)
                self.assertEqual((await client.post("/teacher/action")).status_code, 403)
                self.assertEqual((await client.post("/teacher/action", headers={"X-CSRF-Token": token})).status_code, 200)
        finally:
            settings.teacher_username = old_user


if __name__ == "__main__":
    unittest.main()
