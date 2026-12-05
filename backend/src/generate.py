import re
import json
import random
import asyncio
from src.agents import (
    AccuracyReviewInput,
    QuizCreationInput,
    QuizCreatorAgent,
    SourceEvidence,
    review_question_via_a2a,
    review_retry_limit,
)
from src.ingest import retrieve_chunks
from config import get_settings

settings = get_settings()

_MAX_RETRIES = 3


# ── Noise filtering ───────────────────────────────────────────────────────────

_MIN_CHUNK_CHARS = 300

_NOISE_PATTERNS = [
    r"week\s+\d+",
    r"topic\s+\d+",
    r"^\s*https?://",
    r"group project",
    r"individual project",
    r"<start of",
    r"<end of",
    r"figure \d+",
    r"table \d+",
    r"\d+\.\d+%",
    r"^\s*\d+\s*-\s*(outstanding|excellent|good|fair|poor|inadequate)",
    r"arxiv preprint",
    r"et al\.",
    r"proceedings of the",
    r"arXiv:\d+\.\d+",
]


def _is_noise_chunk(chunk: dict) -> bool:
    text_lower = chunk["text"].lower()
    lines = [l for l in text_lower.splitlines() if l.strip()]
    if not lines:
        return True

    noise_lines = sum(
        1 for line in lines
        if any(re.search(p, line) for p in _NOISE_PATTERNS)
    )
    numeric_lines = sum(
        1 for line in lines
        if len(re.findall(r'\d+\.?\d*', line)) >= 3
    )

    return (noise_lines / len(lines)) > 0.4 or (numeric_lines / len(lines)) > 0.5


# ── Chunk sampling ────────────────────────────────────────────────────────────

def _sample_single(chunks: list[dict]) -> list[dict]:
    return [random.choice(chunks)]


def _sample_multi(document_ids: list[str], chunks: list[dict]) -> list[dict]:
    anchor = random.choice(chunks)
    similar = retrieve_chunks(
        document_ids,
        anchor["text"],
        use_rrf=settings.enable_rrf,
        use_cross_encoder=settings.enable_cross_encoder,
    )

    seen = set()
    result = []
    for chunk in [anchor] + similar:
        if chunk["chunk_id"] not in seen:
            seen.add(chunk["chunk_id"])
            result.append(chunk)

    return result[:3]


def _sample_document_wide(chunks: list[dict], n_samples: int = 5) -> list[dict]:
    if len(chunks) <= n_samples:
        return chunks

    interval = len(chunks) // n_samples
    sampled = []
    for i in range(n_samples):
        window_start = i * interval
        window_end = min(window_start + interval, len(chunks))
        sampled.append(random.choice(chunks[window_start:window_end]))

    return sampled


# ── Prompts ───────────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = (
    "You are a quiz question generator. Return valid JSON only. "
    "No preamble, no markdown fences, no explanation. "
    "CRITICAL: You can see the source text, BUT the student CANNOT see the source text. "
    "Every question must be fully self-contained and make complete sense "
    "without access to any document, excerpt, or passage."
)

_SINGLE_PROMPT = """Given the following text excerpt, generate exactly 1 multiple choice question.

Rules:
- The question should test understanding of the document as a whole, not a single detail.
- Provide exactly 4 options labelled A, B, C, D.
- Exactly one option must be correct.
- HARD RULE: The student cannot see the source text. NEVER write questions containing
  phrases like "according to the text", "based on the excerpt", "as described in the
  passage", "in the document", "the author states", or any phrase that assumes the
  reader has access to source material. Violating this rule makes the question
  unanswerable. The question must stand completely alone.
- The question must test understanding or reasoning, not memorization of names, citations, or listed criteria.
- The correct answer must not repeat or paraphrase the question itself.
- Return valid JSON only.

Excerpt:
{text}

Return this exact JSON structure:
{{
  "question": "...",
  "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
  "correct_answer": "A"
}}"""

_MULTI_PROMPT = """Given the following related excerpts, generate exactly 1 multiple choice question that requires comparing or contrasting ideas across them.

Rules:
- The question must require synthesising information from more than one excerpt.
- Provide exactly 4 options labelled A, B, C, D.
- Exactly one option must be correct.
- HARD RULE: The student cannot see the source text. NEVER write questions containing
  phrases like "according to the text", "based on the excerpt", "as described in the
  passage", "in the document", "the author states", or any phrase that assumes the
  reader has access to source material. Violating this rule makes the question
  unanswerable. The question must stand completely alone.
- The question must test understanding or reasoning, not memorization of names, citations, or listed criteria.
- The correct answer must not repeat or paraphrase the question itself.
- Return valid JSON only.

Excerpts:
{text}

Return this exact JSON structure:
{{
  "question": "...",
  "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
  "correct_answer": "A"
}}"""

_DOCUMENT_PROMPT = """Given the following excerpts sampled from across a document, generate exactly 1 multiple choice question that tests understanding of the document's main ideas.

Rules:
- The question should test high-level understanding, themes, or conclusions — not a detail from a single excerpt.
- Provide exactly 4 options labelled A, B, C, D.
- Exactly one option must be correct.
- HARD RULE: The student cannot see the source text. NEVER write questions containing
  phrases like "according to the text", "based on the excerpt", "as described in the
  passage", "in the document", "the author states", or any phrase that assumes the
  reader has access to source material. Violating this rule makes the question
  unanswerable. The question must stand completely alone.
- The question must test understanding or reasoning, not memorization of names, citations, or listed criteria.
- The correct answer must not repeat or paraphrase the question itself.
- Return valid JSON only.

Excerpts:
{text}

Return this exact JSON structure:
{{
  "question": "...",
  "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
  "correct_answer": "A"
}}"""

_MULTI_SELECT_PROMPT = """Given the following related excerpts, generate exactly 1 multiple-select question where more than one answer is correct.

Rules:
- The question must have exactly 2 or 3 correct answers out of 4 options (A, B, C, D).
- Each correct answer must be independently supported by the source text — not just "not wrong".
- The incorrect options must be plausible distractors, not obviously false.
- The question stem must explicitly tell the student to select all correct answers.
- HARD RULE: The student cannot see the source text. NEVER write questions containing
  phrases like "according to the text", "based on the excerpt", "as described in the
  passage", "in the document", "the author states", or any phrase that assumes the
  reader has access to source material. Violating this rule makes the question
  unanswerable. The question must stand completely alone.
- The question must test understanding or reasoning, not memorization of names, citations, or listed criteria.
- Return valid JSON only.

Excerpts:
{text}

Return this exact JSON structure:
{{
  "question": "Which of the following are true? (Select all that apply)",
  "options": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
  "correct_answers": ["A", "C"]
}}"""


# ── Helpers ───────────────────────────────────────────────────────────────────

def _format_chunks(chunks: list[dict]) -> str:
    return "\n\n---\n\n".join(chunk["text"] for chunk in chunks)


def _parse_llm_response(response: str) -> dict:
    cleaned = response.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```")[1]
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    cleaned = cleaned.strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(f"LLM returned invalid JSON: {e}\nRaw: {response}")

    for field in ["question", "options", "correct_answer"]:
        if field not in data:
            raise ValueError(f"LLM response missing field '{field}'")

    if data["correct_answer"] not in data["options"]:
        raise ValueError(f"correct_answer '{data['correct_answer']}' not in options")

    option_texts = list(data["options"].values())
    if len(set(option_texts)) != len(option_texts):
        raise ValueError("options contain duplicate text — cannot shuffle reliably")

    return data


def _parse_llm_response_multi_select(response: str) -> dict:
    """Parse and validate a multi-select LLM response."""
    cleaned = response.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```")[1]
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    cleaned = cleaned.strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(f"LLM returned invalid JSON: {e}\nRaw: {response}")

    for field in ["question", "options", "correct_answers"]:
        if field not in data:
            raise ValueError(f"LLM response missing field '{field}'")

    if not isinstance(data["correct_answers"], list):
        raise ValueError("correct_answers must be a list")

    valid_letters = set(data["options"].keys())
    answers = data["correct_answers"]

    if len(answers) < 2 or len(answers) > 3:
        raise ValueError(
            f"multi_select requires 2 or 3 correct answers, got {len(answers)}"
        )

    if len(set(answers)) != len(answers):
        raise ValueError("correct_answers contains duplicates")

    for letter in answers:
        if letter not in valid_letters:
            raise ValueError(f"correct_answers letter '{letter}' not in options")

    option_texts = list(data["options"].values())
    if len(set(option_texts)) != len(option_texts):
        raise ValueError("options contain duplicate text — cannot shuffle reliably")

    return data


def _shuffle_options(data: dict) -> dict:
    letters = ["A", "B", "C", "D"]
    original_options = data["options"]
    correct_letter = data["correct_answer"]
    correct_text = original_options[correct_letter]

    option_texts = list(original_options.values())
    random.shuffle(option_texts)

    new_options = {letter: text for letter, text in zip(letters, option_texts)}
    new_correct = next(
        letter for letter, text in new_options.items()
        if text == correct_text
    )

    data["options"] = new_options
    data["correct_answer"] = new_correct
    return data


def _shuffle_options_multi_select(data: dict) -> dict:
    """Shuffle options for a multi-select question, updating correct_answers."""
    letters = ["A", "B", "C", "D"]
    original_options = data["options"]
    correct_texts = {original_options[l] for l in data["correct_answers"]}

    option_texts = list(original_options.values())
    random.shuffle(option_texts)

    new_options = {letter: text for letter, text in zip(letters, option_texts)}
    new_correct = sorted(
        letter for letter, text in new_options.items()
        if text in correct_texts
    )

    data["options"] = new_options
    data["correct_answers"] = new_correct
    return data


def _resolve_counts(n: int, mix: dict) -> dict:
    counts = {k: int(n * v) for k, v in mix.items()}
    remainder = n - sum(counts.values())
    if remainder > 0:
        largest = max(counts, key=counts.get)
        counts[largest] += remainder
    return counts


def _sanitise_for_frontend(questions: list[dict], include_answers: bool = False) -> list[dict]:
    result = []
    for q in questions:
        item = {
            "question_id": q["question_id"],
            "question_type": q["question_type"],
            "question": q["question"],
            "options": q["options"],
            "review_status": q.get("review_status", "unverified"),
            "review_result": q.get("review_result"),
            "revision_history": q.get("revision_history", []),
            "source_chunks": [
                {
                    "chunk_id": chunk["chunk_id"],
                    "document_id": chunk["document_id"],
                    "document_name": chunk["document_name"],
                    "page_number": chunk.get("page_number", 1),
                }
                for chunk in q.get("source_chunks", [])
            ],
        }
        if include_answers:
            item["correct_answers"] = q.get("correct_answers", [q.get("correct_answer")])
        result.append(item)
    return result


# ── Question generation ───────────────────────────────────────────────────────

async def _generate_one(
    question_type: str,
    source_chunks: list[dict],
    question_id: int,
    revision_feedback: str | None = None,
) -> dict:
    evidence = [SourceEvidence(
        chunk_id=chunk["chunk_id"],
        document_id=chunk["document_id"],
        document_name=chunk["document_name"],
        page_number=int(chunk.get("page_number") or 1),
        text=chunk["text"],
    ) for chunk in source_chunks]
    draft = await QuizCreatorAgent().create_question(QuizCreationInput(
        question_type=question_type,
        evidence=evidence,
        revision_feedback=revision_feedback,
    ))

    data = {"question": draft.question, "options": draft.options, "correct_answers": draft.correct_answers}
    if question_type == "multi_select":
        data = _shuffle_options_multi_select(data)
    else:
        data["correct_answer"] = data["correct_answers"][0]
        data = _shuffle_options(data)
        data["correct_answers"] = [data["correct_answer"]]
    cited_chunks = [chunk for chunk in source_chunks if chunk["chunk_id"] in draft.source_chunk_ids]
    return {
        "question_id": question_id,
        "question_type": question_type,
        "question": data["question"],
        "options": data["options"],
        "correct_answers": data["correct_answers"],
        "correct_answer": data["correct_answers"][0],
        "source_chunks": cited_chunks,
        "review_status": "unverified",
        "review_result": None,
    }


async def _create_and_review_one(question_type: str, source_chunks: list[dict], question_id: int):
    question = await _generate_one(question_type, source_chunks, question_id)
    evidence = [SourceEvidence(
        chunk_id=chunk["chunk_id"],
        document_id=chunk["document_id"],
        document_name=chunk["document_name"],
        page_number=int(chunk.get("page_number") or 1),
        text=chunk["text"],
    ) for chunk in source_chunks]
    limit = review_retry_limit()
    last_review = None
    review_history = []

    for revision_index in range(limit + 1):
        last_review = await review_question_via_a2a(AccuracyReviewInput(
            question=question["question"],
            options=question["options"],
            correct_answers=question["correct_answers"],
            evidence=evidence,
        ))
        review_history.append({
            "attempt": revision_index + 1,
            "question": question["question"],
            "options": question["options"],
            "correct_answers": question["correct_answers"],
            "verdict": last_review.verdict,
            "reason": last_review.reason,
            "evidence_refs": last_review.evidence_refs,
        })
        if last_review.verdict == "supported":
            question["review_status"] = "supported"
            question["review_result"] = last_review.model_dump()
            question["revision_history"] = review_history
            source_by_id = {chunk["chunk_id"]: chunk for chunk in source_chunks}
            cited_ids = list(dict.fromkeys([
                *(chunk["chunk_id"] for chunk in question["source_chunks"]),
                *last_review.evidence_refs,
            ]))
            question["source_chunks"] = [source_by_id[source_id] for source_id in cited_ids if source_id in source_by_id]
            return question, None
        if revision_index < limit:
            feedback = (
                f"{last_review.reason} Evidence references: "
                f"{', '.join(last_review.evidence_refs) or 'none'}. Revise so every factual "
                "claim and correct answer is directly supported by the supplied sources."
            )
            question = await _generate_one(question_type, source_chunks, question_id, feedback)

    return None, {
        "question_id": question_id,
        "question_type": question_type,
        "question": question["question"],
        "review_status": "rejected",
        "reason": last_review.reason if last_review else "Question did not pass source review.",
        "revision_limit": limit,
        "revision_history": review_history,
    }


# ── Public entry point ────────────────────────────────────────────────────────

async def generate(
    document_ids: list[str],
    n_questions: int,
    mix: dict,
    *,
    persist: bool = False,
    include_answers: bool = False,
) -> tuple[str | None, list[dict], list[dict]]:
    """
    Generate a quiz for the given document(s).
    Reads chunks from SQLite and generates only Accuracy Reviewer-approved questions.
    Persistence is opt-in and is used only by an approved-draft finalizer.
    Returns (test_set_id, accepted_questions, rejected_questions). Rejected questions
    are returned for inspection and are never inserted into usable test sets.

    mix keys: single_chunk, multi_chunk, document_wide, multi_select (all fractions summing to 1.0)
    """
    import uuid
    from datetime import datetime, timezone
    from database import get_db, get_chunks_for_document, get_document

    # ── Load and label chunks from all documents ──────────────────────────────
    async with get_db() as db:
        all_chunks = []
        doc_names = {}
        for doc_id in document_ids:
            doc = await get_document(db, doc_id)
            if not doc:
                raise ValueError(f"Document {doc_id} was not found")
            doc_names[doc_id] = doc["filename"]
            doc_chunks = await get_chunks_for_document(db, doc_id)
            all_chunks.extend({
                **chunk,
                "document_id": doc_id,
                "document_name": doc["filename"],
            } for chunk in doc_chunks)

    if not all_chunks:
        raise ValueError(f"No chunks found for documents {document_ids}. Were they uploaded correctly?")

    # ── Filter noise ──────────────────────────────────────────────────────────
    chunks = [c for c in all_chunks if not _is_noise_chunk(c)]
    chunks = [c for c in chunks if len(c["text"]) >= _MIN_CHUNK_CHARS]

    if not chunks:
        raise ValueError("No substantial chunks found after filtering.")

    # ── Resolve counts ────────────────────────────────────────────────────────
    counts = _resolve_counts(n_questions, mix)

    # ── Generate questions and require a successful A2A source review ─────────
    questions = []
    rejected_questions = []
    source_by_id = {chunk["chunk_id"]: chunk for chunk in chunks}
    question_id = 1

    for question_type in ("single_chunk", "multi_chunk", "document_wide", "multi_select"):
        for _ in range(counts.get(question_type, 0)):
            if question_type in {"multi_chunk", "multi_select"}:
                sampled = await asyncio.get_running_loop().run_in_executor(
                    None, _sample_multi, document_ids, chunks
                )
            elif question_type == "document_wide":
                sampled = _sample_document_wide(chunks)
            else:
                sampled = _sample_single(chunks)

            source = []
            seen_source_ids = set()
            for chunk in sampled:
                chunk_id = chunk.get("chunk_id") or chunk.get("id")
                canonical = source_by_id.get(chunk_id)
                if canonical and chunk_id not in seen_source_ids:
                    source.append(canonical)
                    seen_source_ids.add(chunk_id)
            if not source:
                raise ValueError("Could not map generated-question evidence to uploaded sources")

            accepted, rejected = await _create_and_review_one(question_type, source, question_id)
            if accepted:
                questions.append(accepted)
            if rejected:
                rejected_questions.append(rejected)
            question_id += 1

    # ── Persist only reviewer-supported questions ────────────────────────────
    test_set_id = None
    if persist and questions:
        async with get_db() as db:
            test_set_id = await persist_generated_quiz(db, document_ids, questions, counts)
            await db.commit()

    return test_set_id, _sanitise_for_frontend(questions, include_answers), rejected_questions


async def persist_generated_quiz(db, document_ids: list[str], questions: list[dict], counts: dict, test_set_id: str | None = None, created_at: str | None = None) -> str | None:
    """Publish a reviewed quiz into student-facing tables; call only from finalization."""
    if not questions:
        return None
    import uuid
    from datetime import datetime, timezone
    from database import get_document, get_or_create_quiz, insert_questions, insert_test_set

    doc_names = {}
    for doc_id in document_ids:
        doc = await get_document(db, doc_id)
        if not doc:
            raise ValueError(f"Document {doc_id} was not found during finalization")
        doc_names[doc_id] = doc["filename"]
    quiz = await get_or_create_quiz(db, document_ids, doc_names)
    test_set_id = test_set_id or str(uuid.uuid4())
    created_at = created_at or datetime.now(timezone.utc).isoformat()
    accepted_counts = {key: 0 for key in counts}
    for question in questions:
        accepted_counts[question["question_type"]] += 1
    accepted_mix = {key: value / len(questions) for key, value in accepted_counts.items()}
    await insert_test_set(db, test_set_id, document_ids, quiz["id"], created_at, len(questions), accepted_mix)
    await insert_questions(db, test_set_id, questions)
    return test_set_id
