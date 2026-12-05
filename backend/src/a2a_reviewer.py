"""Standalone A2A service for the Accuracy Reviewer specialist.

Run from the backend directory with:
    uvicorn src.a2a_reviewer:app --host 127.0.0.1 --port 9999
"""

import logging

from a2a.helpers import get_message_text, new_task_from_user_message, new_text_message, new_text_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill, TaskState
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from config import get_settings
from src.agents import AccuracyReviewInput, AccuracyReviewerAgent

logger = logging.getLogger(__name__)
settings = get_settings()


class AccuracyReviewerExecutor(AgentExecutor):
    """A2A task adapter for the separately addressable Accuracy Reviewer."""

    def __init__(self):
        self.agent = AccuracyReviewerAgent()

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        task = context.current_task or new_task_from_user_message(context.message)
        if context.current_task is None:
            await event_queue.enqueue_event(task)
        updater = TaskUpdater(event_queue, task.id, task.context_id)
        await updater.update_status(
            state=TaskState.TASK_STATE_WORKING,
            message=new_text_message("Checking question support against course evidence."),
        )
        try:
            request = AccuracyReviewInput.model_validate_json(get_message_text(context.message))
            result = await self.agent.review(request)
            await updater.add_artifact(
                name="accuracy-review",
                parts=[new_text_part(result.model_dump_json(), media_type="application/json")],
            )
            await updater.update_status(
                state=TaskState.TASK_STATE_COMPLETED,
                message=new_text_message("Accuracy review completed."),
            )
        except Exception as exc:
            logger.exception("A2A Accuracy Reviewer failed")
            await updater.update_status(
                state=TaskState.TASK_STATE_FAILED,
                message=new_text_message("The Accuracy Reviewer could not complete this review."),
            )
            raise exc

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        raise NotImplementedError("Accuracy review requests are not cancellable.")


review_skill = AgentSkill(
    id="question_source_accuracy_review",
    name="Accuracy Reviewer",
    description="Checks quiz question claims and correct answers against cited course evidence.",
    tags=["quiz", "accuracy", "source-grounding"],
    examples=["Review whether the supplied answer is supported by the course excerpts."],
    input_modes=["text/plain"],
    output_modes=["application/json"],
)

review_card = AgentCard(
    name="StudyForge AI Accuracy Reviewer",
    description="A source-grounding specialist for course quiz questions.",
    version="1.0.0",
    default_input_modes=["text/plain"],
    default_output_modes=["application/json"],
    capabilities=AgentCapabilities(streaming=False),
    supported_interfaces=[
        AgentInterface(
            protocol_binding="JSONRPC",
            url=settings.a2a_reviewer_public_url,
            protocol_version="1.0",
        )
    ],
    skills=[review_skill],
)

handler = DefaultRequestHandler(
    agent_executor=AccuracyReviewerExecutor(),
    task_store=InMemoryTaskStore(),
    agent_card=review_card,
)

app = FastAPI(
    title="StudyForge AI Accuracy Reviewer",
    routes=[
        *create_agent_card_routes(review_card),
        *create_jsonrpc_routes(handler, rpc_url="/"),
    ],
)


@app.middleware("http")
async def require_a2a_api_key(request: Request, call_next):
    configured_key = settings.a2a_reviewer_api_key
    if configured_key and request.url.path != "/health":
        supplied_key = request.headers.get("X-API-Key", "")
        if supplied_key != configured_key:
            return JSONResponse(status_code=401, content={"detail": "Invalid reviewer credentials."})
    return await call_next(request)


@app.get("/health")
async def health():
    return {"status": "ok", "agent": "accuracy-reviewer"}
