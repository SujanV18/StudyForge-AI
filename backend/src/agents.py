"""Structured study-content agents and the A2A client used by quiz generation."""

import asyncio
import json
import re
from typing import Literal

import httpx
from pydantic import BaseModel, Field, field_validator, model_validator

from config import get_settings
from src.llm_client import chat

settings = get_settings()
_MAX_OUTPUT_RETRIES = 3


class SourceEvidence(BaseModel):
    chunk_id: str
    document_id: str
    document_name: str
    page_number: int = 1
    text: str


class GroundedStatement(BaseModel):
    text: str = Field(min_length=1)
    source_chunk_ids: list[str] = Field(min_length=1)


class NoteSection(BaseModel):
    title: str = Field(min_length=1)
    points: list[GroundedStatement] = Field(min_length=1)


class NoteTerm(BaseModel):
    term: str = Field(min_length=1)
    definition: str = Field(min_length=1)
    source_chunk_ids: list[str] = Field(min_length=1)


class ContentAnalysisInput(BaseModel):
    evidence: list[SourceEvidence] = Field(min_length=1)


class ContentAnalysisOutput(BaseModel):
    summary: list[GroundedStatement] = Field(min_length=1)
    outline: list[NoteSection] = Field(default_factory=list)
    key_concepts: list[GroundedStatement] = Field(default_factory=list)
    terms: list[NoteTerm] = Field(default_factory=list)

    @model_validator(mode="after")
    def require_note_content(self):
        if not (self.outline or self.key_concepts or self.terms):
            raise ValueError("Analysis did not produce structured note content")
        return self


class QuizQuestionDraft(BaseModel):
    question: str = Field(min_length=8)
    options: dict[str, str]
    correct_answers: list[str] = Field(min_length=1, max_length=3)
    source_chunk_ids: list[str] = Field(min_length=1)

    @field_validator("options")
    @classmethod
    def validate_options(cls, value):
        if set(value) != {"A", "B", "C", "D"} or any(not v.strip() for v in value.values()):
            raise ValueError("Questions must contain four non-empty A-D options")
        if len({v.strip() for v in value.values()}) != 4:
            raise ValueError("Answer options must be distinct")
        return value

    @model_validator(mode="after")
    def validate_answers(self):
        if len(set(self.correct_answers)) != len(self.correct_answers):
            raise ValueError("Correct answers must be unique")
        if not set(self.correct_answers).issubset(self.options):
            raise ValueError("Correct answers must refer to supplied options")
        return self


class QuizCreationInput(BaseModel):
    question_type: str
    evidence: list[SourceEvidence] = Field(min_length=1)
    revision_feedback: str | None = None


class AccuracyReviewInput(BaseModel):
    question: str = Field(min_length=1)
    options: dict[str, str]
    correct_answers: list[str] = Field(min_length=1)
    evidence: list[SourceEvidence] = Field(min_length=1)


class AccuracyReviewOutput(BaseModel):
    verdict: Literal["supported", "unsupported"]
    evidence_refs: list[str] = Field(default_factory=list)
    reason: str = Field(min_length=1)


def _parse_json(text: str) -> dict:
    """Parse a JSON object, tolerating a single markdown code fence."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Agent returned invalid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Agent response must be a JSON object")
    return parsed


def _render_evidence(evidence: list[SourceEvidence]) -> str:
    return "\n\n".join(
        f"[source_id={item.chunk_id} | document={item.document_name} | page={item.page_number}]\n{item.text}"
        for item in evidence
    )


def _validate_source_ids(source_ids: list[str], evidence: list[SourceEvidence]) -> None:
    allowed = {item.chunk_id for item in evidence}
    if not source_ids or not set(source_ids).issubset(allowed):
        raise ValueError("Agent cited a missing or unknown source chunk")


class ContentAnalystAgent:
    """Turns bounded, cited evidence batches into structured study-note sections."""

    async def analyze(self, request: ContentAnalysisInput) -> ContentAnalysisOutput:
        prompt = f"""Create study notes using only the supplied source evidence.
Return one JSON object with: summary (list of {{text, source_chunk_ids}}), outline
(list of {{title, points:[{{text, source_chunk_ids}}]}}), key_concepts
(list of {{text, source_chunk_ids}}), and terms (list of {{term, definition, source_chunk_ids}}).
Every factual statement must cite one or more source_chunk_ids copied exactly from the
evidence. Do not add outside facts. Keep the outline concise and do not invent terms.

Evidence:
{_render_evidence(request.evidence)}"""
        raw = await asyncio.to_thread(chat, prompt, "You are the Content Analyst. Return valid JSON only.")
        result = ContentAnalysisOutput.model_validate(_parse_json(raw))
        allowed = {item.chunk_id for item in request.evidence}
        statements = [*result.summary, *result.key_concepts]
        statements.extend(point for section in result.outline for point in section.points)
        for item in result.terms:
            _validate_source_ids(item.source_chunk_ids, request.evidence)
        for item in statements:
            _validate_source_ids(item.source_chunk_ids, request.evidence)
        if not allowed:
            raise ValueError("No source evidence was supplied")
        return result


class QuizCreatorAgent:
    """Creates or revises validated multiple-choice questions from course evidence."""

    async def create_question(self, request: QuizCreationInput) -> QuizQuestionDraft:
        type_guidance = {
            "single_chunk": "Test understanding of the supplied section using evidence from that section.",
            "multi_chunk": "Require synthesis or comparison across at least two supplied source chunks.",
            "document_wide": "Test the broad themes or relationships represented across the supplied document excerpts.",
            "multi_select": "Ask the learner to select all correct answers; exactly two or three options must be correct.",
        }.get(request.question_type, "Test understanding of the supplied course evidence.")
        feedback = (
            f"\nReviewer feedback that must be addressed: {request.revision_feedback}\n"
            if request.revision_feedback else ""
        )
        prompt = f"""Create exactly one {request.question_type} multiple-choice question from the
supplied evidence. Return JSON with question, options (A-D), correct_answers (letters),
and source_chunk_ids (one or more exact evidence IDs). The correct answer and every
claim in the question must be supported by the evidence. Distractors should be plausible
but clearly incorrect. Do not use outside knowledge. For multi_select use 2 or 3
correct_answers; otherwise use exactly 1. Keep the question self-contained.
Question type guidance: {type_guidance}
{feedback}
Evidence:
{_render_evidence(request.evidence)}"""
        last_error = None
        for _ in range(_MAX_OUTPUT_RETRIES):
            raw = await asyncio.to_thread(chat, prompt, "You are the Quiz Creator. Return valid JSON only.")
            try:
                payload = _parse_json(raw)
                if "correct_answers" not in payload and "correct_answer" in payload:
                    payload["correct_answers"] = [payload.pop("correct_answer")]
                if "source_chunk_ids" not in payload:
                    payload["source_chunk_ids"] = [item.chunk_id for item in request.evidence]
                result = QuizQuestionDraft.model_validate(payload)
                _validate_source_ids(result.source_chunk_ids, request.evidence)
                expected_answers = (2, 3) if request.question_type == "multi_select" else (1,)
                if len(result.correct_answers) not in expected_answers:
                    raise ValueError("Correct answer count does not match the question type")
                return result
            except ValueError as exc:
                last_error = exc
        raise ValueError(f"Quiz Creator returned invalid structured output after {_MAX_OUTPUT_RETRIES} attempts: {last_error}")


def _text_from_a2a_response(value) -> str:
    """Read text from A2A Message, Task, Artifact, Part, or StreamResponse objects."""
    found: list[str] = []
    visited: set[int] = set()

    def walk(item, depth=0):
        if item is None or depth > 8 or id(item) in visited:
            return
        visited.add(id(item))
        if isinstance(item, str):
            found.append(item)
            return
        text_value = getattr(item, "text", None)
        if isinstance(text_value, str):
            found.append(text_value)
        for attr in ("root", "task", "message", "artifact", "artifacts", "parts", "part"):
            child = getattr(item, attr, None)
            if isinstance(child, (list, tuple)) or (
                hasattr(child, "__iter__") and not isinstance(child, (str, bytes, dict))
            ):
                for element in child:
                    walk(element, depth + 1)
            elif child is not None and child is not item:
                walk(child, depth + 1)

    walk(value)
    return "\n".join(part for part in found if part.strip())


async def _call_a2a_reviewer(request: AccuracyReviewInput) -> AccuracyReviewOutput:
    from a2a.client import A2ACardResolver, ClientConfig, create_client
    from a2a.helpers import new_text_message
    from a2a.types import Role, SendMessageRequest

    headers = {}
    if settings.a2a_reviewer_api_key:
        headers["X-API-Key"] = settings.a2a_reviewer_api_key
    timeout = httpx.Timeout(settings.a2a_reviewer_timeout_seconds)
    async with httpx.AsyncClient(timeout=timeout, headers=headers) as http_client:
        resolver = A2ACardResolver(httpx_client=http_client, base_url=settings.a2a_reviewer_url)
        card = await resolver.get_agent_card()
        client = await create_client(
            agent=card,
            client_config=ClientConfig(streaming=False, httpx_client=http_client),
        )
        try:
            message = new_text_message(
                request.model_dump_json(),
                role=Role.ROLE_USER,
            )
            a2a_request = SendMessageRequest(message=message)
            response = None
            async for item in client.send_message(a2a_request):
                response = item
            if response is None:
                raise ValueError("A2A reviewer returned no response")
            raw = _text_from_a2a_response(response)
            result = AccuracyReviewOutput.model_validate(_parse_json(raw))
            known_ids = {item.chunk_id for item in request.evidence}
            if not set(result.evidence_refs).issubset(known_ids):
                raise ValueError("A2A reviewer referenced an unknown evidence chunk")
            if result.verdict == "supported" and not result.evidence_refs:
                raise ValueError("A2A reviewer marked a question supported without evidence")
            return result
        finally:
            await client.close()


async def review_question_via_a2a(request: AccuracyReviewInput) -> AccuracyReviewOutput:
    """Discover and call the A2A specialist, mapping failures to a safe fail-closed error."""
    try:
        return await _call_a2a_reviewer(request)
    except Exception as exc:
        raise RuntimeError(
            "The Accuracy Reviewer is unavailable or returned an invalid result; no unreviewed quiz was saved."
        ) from exc


class AccuracyReviewerAgent:
    """A2A specialist which checks question claims and answer support against evidence."""

    async def review(self, request: AccuracyReviewInput) -> AccuracyReviewOutput:
        prompt = f"""Review the question and correct answer against the supplied course evidence.
Check the question's factual claims and whether each listed correct answer is explicitly
supported. A merely plausible answer is not supported. Return JSON with verdict
(supported or unsupported), evidence_refs (exact source IDs), and a short reason.
Mark unsupported if any required claim or correct answer is not established by evidence.
Use only the supplied evidence.

Question: {request.question}
Options: {json.dumps(request.options, ensure_ascii=False)}
Correct answer letters: {json.dumps(request.correct_answers)}

Evidence:
{_render_evidence(request.evidence)}"""
        raw = await asyncio.to_thread(chat, prompt, "You are the Accuracy Reviewer. Return valid JSON only.")
        result = AccuracyReviewOutput.model_validate(_parse_json(raw))
        allowed = {item.chunk_id for item in request.evidence}
        if not set(result.evidence_refs).issubset(allowed):
            raise ValueError("Reviewer cited an unknown source chunk")
        if result.verdict == "supported" and not result.evidence_refs:
            raise ValueError("Reviewer must cite evidence for a supported question")
        return result


def review_retry_limit() -> int:
    """Number of additional Quiz Creator revisions after the initial question."""
    return settings.question_revision_limit
