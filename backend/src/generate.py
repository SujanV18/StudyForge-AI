import re
import json
import random
import asyncio
from src.llm_client import chat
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


def _sanitise_for_frontend(questions: list[dict]) -> list[dict]:
    return [
        {
            "question_id": q["question_id"],
            "question_type": q["question_type"],
            "question": q["question"],
            "options": q["options"],
        }
        for q in questions
    ]


# ── Question generation ───────────────────────────────────────────────────────

def _generate_one(
    question_type: str,
    source_chunks: list[dict],
    question_id: int,
) -> dict:
    text = _format_chunks(source_chunks)

    is_multi_select = question_type == "multi_select"

    prompt_map = {
        "single_chunk":  _SINGLE_PROMPT,
        "multi_chunk":   _MULTI_PROMPT,
        "document_wide": _DOCUMENT_PROMPT,
        "multi_select":  _MULTI_SELECT_PROMPT,
    }
    prompt = prompt_map[question_type].format(text=text)

    for attempt in range(_MAX_RETRIES):
        try:
            response = chat(prompt, system=_SYSTEM_PROMPT)

            if is_multi_select:
                data = _parse_llm_response_multi_select(response)
                data = _shuffle_options_multi_select(data)
                return {
                    "question_id":     question_id,
                    "question_type":   question_type,
                    "question":        data["question"],
                    "options":         data["options"],
                    "correct_answers": data["correct_answers"],    # list
                    "correct_answer":  data["correct_answers"][0], # legacy compat
                    "source_chunks":   source_chunks,
                }
            else:
                data = _parse_llm_response(response)
                data = _shuffle_options(data)
                return {
                    "question_id":     question_id,
                    "question_type":   question_type,
                    "question":        data["question"],
                    "options":         data["options"],
                    "correct_answers": [data["correct_answer"]],   # normalised
                    "correct_answer":  data["correct_answer"],     # legacy compat
                    "source_chunks":   source_chunks,
                }

        except ValueError as e:
            if attempt == _MAX_RETRIES - 1:
                raise RuntimeError(
                    f"Failed to generate {question_type} question after {_MAX_RETRIES} attempts: {e}"
                )
            continue


# ── Public entry point ────────────────────────────────────────────────────────

async def generate(document_ids: list[str], n_questions: int, mix: dict) -> tuple[str, list[dict]]:
    """
    Generate a quiz for the given document(s).
    Reads chunks from SQLite, writes test_set + questions to SQLite.
    Returns (test_set_id, sanitised_questions_for_frontend).

    mix keys: single_chunk, multi_chunk, document_wide, multi_select (all fractions summing to 1.0)
    """
    import uuid
    from datetime import datetime, timezone
    from database import (
        get_db, get_chunks_for_document, get_document,
        insert_test_set, insert_questions, get_or_create_quiz,
    )

    # ── Load chunks from all documents ────────────────────────────────────────
    async with get_db() as db:
        all_chunks = []
        for doc_id in document_ids:
            doc_chunks = await get_chunks_for_document(db, doc_id)
            all_chunks.extend(doc_chunks)

        # Fetch doc names for quiz creation
        doc_names = {}
        for doc_id in document_ids:
            doc = await get_document(db, doc_id)
            if doc:
                doc_names[doc["id"]] = doc["filename"]

    if not all_chunks:
        raise ValueError(f"No chunks found for documents {document_ids}. Were they uploaded correctly?")

    # ── Filter noise ──────────────────────────────────────────────────────────
    chunks = [c for c in all_chunks if not _is_noise_chunk(c)]
    chunks = [c for c in chunks if len(c["text"]) >= _MIN_CHUNK_CHARS]

    if not chunks:
        raise ValueError("No substantial chunks found after filtering.")

    # ── Create or find quiz ───────────────────────────────────────────────────
    async with get_db() as db:
        quiz = await get_or_create_quiz(db, document_ids, doc_names)
        await db.commit()
    quiz_id = quiz["id"]

    # ── Resolve counts ────────────────────────────────────────────────────────
    counts = _resolve_counts(n_questions, mix)

    # ── Generate questions (sync LLM calls, run in executor) ──────────────────
    questions = []
    question_id = 1

    for _ in range(counts.get("single_chunk", 0)):
        source = _sample_single(chunks)
        q = await asyncio.get_running_loop().run_in_executor(
            None, _generate_one, "single_chunk", source, question_id
        )
        questions.append(q)
        question_id += 1

    for _ in range(counts.get("multi_chunk", 0)):
        source = await asyncio.get_running_loop().run_in_executor(
            None, _sample_multi, document_ids, chunks
        )
        q = await asyncio.get_running_loop().run_in_executor(
            None, _generate_one, "multi_chunk", source, question_id
        )
        questions.append(q)
        question_id += 1

    for _ in range(counts.get("document_wide", 0)):
        source = _sample_document_wide(chunks)
        q = await asyncio.get_running_loop().run_in_executor(
            None, _generate_one, "document_wide", source, question_id
        )
        questions.append(q)
        question_id += 1

    for _ in range(counts.get("multi_select", 0)):
        source = await asyncio.get_running_loop().run_in_executor(
            None, _sample_multi, document_ids, chunks
        )
        q = await asyncio.get_running_loop().run_in_executor(
            None, _generate_one, "multi_select", source, question_id
        )
        questions.append(q)
        question_id += 1

    # ── Persist test set + questions to DB ────────────────────────────────────
    test_set_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()

    async with get_db() as db:
        await insert_test_set(db, test_set_id, document_ids, quiz_id, created_at, n_questions, mix)
        await insert_questions(db, test_set_id, questions)
        await db.commit()

    return test_set_id, _sanitise_for_frontend(questions)