import json
import asyncio
from src.llm_client import chat

_MAX_RETRIES = 3

_SYSTEM_PROMPT = "You are a quiz grader. Return valid JSON only. No preamble, no markdown fences, no explanation."

_GRADE_PROMPT = """You are grading a multiple choice question.

Question: {question}

Options:
{options}

Student's answer: {user_answer}
Correct answer: {correct_answer}

Source text the question was based on:
{source_chunks}

Provide:
1. Whether the student's answer is correct.
2. A clear explanation of why the correct answer is right, in 2-3 sentences.
3. The exact short phrase from the source text that most directly supports the correct answer.

Rules:
- The explanation must be based only on the source text provided.
- The citation must be a verbatim phrase from the source text, not a paraphrase.
- Return valid JSON only. No preamble, no markdown fences.

Return this exact JSON structure:
{{
  "is_correct": true,
  "explanation": "...",
  "citations": [
    {{"chunk_id": "...", "supporting_text": "..."}}
  ]
}}"""

_GRADE_PROMPT_MULTI_SELECT = """You are grading a multiple-select question where the student must choose all correct answers.

Question: {question}

Options:
{options}

Student's selections: {user_answers}
All correct answers: {correct_answers}

Grading rule: The student is correct only if their selections exactly match all correct answers — no more, no fewer.
Is correct: {is_correct}

Source text the question was based on:
{source_chunks}

Provide:
1. A clear explanation of why each correct answer is right, in 2-3 sentences total.
2. The exact short phrase from the source text that most directly supports the correct answers.

Rules:
- The explanation must be based only on the source text provided.
- The citation must be a verbatim phrase from the source text, not a paraphrase.
- Return valid JSON only. No preamble, no markdown fences.

Return this exact JSON structure:
{{
  "is_correct": {is_correct_json},
  "explanation": "...",
  "citations": [
    {{"chunk_id": "...", "supporting_text": "..."}}
  ]
}}"""


def _format_options(options: dict) -> str:
    return "\n".join(f"{k}: {v}" for k, v in options.items())


def _format_source_chunks(source_chunks: list[dict]) -> str:
    return "\n\n".join(
        f"[{chunk['chunk_id']}] {chunk['text']}"
        for chunk in source_chunks
    )


def _parse_grade_response(response: str) -> dict:
    cleaned = response.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```")[1]
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    cleaned = cleaned.strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(f"Grader returned invalid JSON: {e}\nRaw: {response}")

    for field in ["is_correct", "explanation", "citations"]:
        if field not in data:
            raise ValueError(f"Grader response missing field '{field}'")

    return data


def _grade_one(question: dict, user_answers: list[str]) -> dict:
    """
    Grade a single question.

    user_answers is always a list:
    - single-answer questions: one-item list e.g. ["B"]
    - multi-select questions:  multi-item list e.g. ["A", "C"]

    Correctness for multi-select: exact set match (all-or-nothing).
    """
    correct_answers = question["correct_answers"]   # always a list from DB
    source_chunks   = question["source_chunks"]
    is_multi_select = question["question_type"] == "multi_select"

    # ── Determine correctness ─────────────────────────────────────────────────
    is_correct = set(user_answers) == set(correct_answers)

    # ── Build grading prompt ──────────────────────────────────────────────────
    if is_multi_select:
        def _fmt_answers(letters):
            return ", ".join(
                f"{l}: {question['options'].get(l, '(unknown)')}" for l in sorted(letters)
            )

        prompt = _GRADE_PROMPT_MULTI_SELECT.format(
            question=question["question"],
            options=_format_options(question["options"]),
            user_answers=_fmt_answers(user_answers),
            correct_answers=_fmt_answers(correct_answers),
            is_correct=str(is_correct).lower(),
            is_correct_json=str(is_correct).lower(),
            source_chunks=_format_source_chunks(source_chunks),
        )
    else:
        user_letter   = user_answers[0] if user_answers else "?"
        correct_letter = correct_answers[0]
        prompt = _GRADE_PROMPT.format(
            question=question["question"],
            options=_format_options(question["options"]),
            correct_answer=f"{correct_letter}: {question['options'][correct_letter]}",
            user_answer=f"{user_letter}: {question['options'].get(user_letter, '(no answer)')}",
            source_chunks=_format_source_chunks(source_chunks),
        )

    # ── Call LLM ──────────────────────────────────────────────────────────────
    for attempt in range(_MAX_RETRIES):
        try:
            response = chat(prompt, system=_SYSTEM_PROMPT)
            data = _parse_grade_response(response)

            return {
                "question_id":    question["question_id"],
                "question_db_id": question["db_id"],
                "question":       question["question"],
                "question_type":  question["question_type"],
                "options":        question["options"],
                "user_answers":   user_answers,
                "correct_answers": correct_answers,
                # Legacy single-answer fields — kept for DB insert_attempt_answers compat
                "user_answer":    user_answers[0] if len(user_answers) == 1 else ",".join(sorted(user_answers)),
                "correct_answer": correct_answers[0] if len(correct_answers) == 1 else ",".join(sorted(correct_answers)),
                "is_correct":     is_correct,
                "explanation":    data["explanation"],
                "citations":      data["citations"],
                "source_chunks":  question["source_chunks"],
            }
        except ValueError as e:
            if attempt == _MAX_RETRIES - 1:
                raise RuntimeError(
                    f"Failed to grade question {question['question_id']} "
                    f"after {_MAX_RETRIES} attempts: {e}"
                )
            continue


async def grade(test_set_id: str, answers: list[dict]) -> dict:
    """
    Grade a full quiz submission.

    answers: [{"question_id": 1, "user_answers": ["B"]}, ...]

    Reads questions from SQLite, writes attempt + answers to SQLite.
    Returns full grading payload.
    """
    import uuid
    from datetime import datetime, timezone
    from database import (
        get_db,
        get_questions_for_test_set,
        insert_attempt,
        complete_attempt,
        insert_attempt_answers,
    )

    async with get_db() as db:
        questions = await get_questions_for_test_set(db, test_set_id)

    if not questions:
        raise ValueError(f"No questions found for test set '{test_set_id}'.")

    question_map = {q["question_id"]: q for q in questions}

    # ── Create attempt record ─────────────────────────────────────────────────
    attempt_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc).isoformat()

    async with get_db() as db:
        await insert_attempt(db, attempt_id, test_set_id, started_at)
        await db.commit()

    # ── Grade each answer (sync LLM calls in executor) ────────────────────────
    results = []
    for answer in answers:
        question_id  = answer["question_id"]
        user_answers = answer["user_answers"]   # always a list

        if question_id not in question_map:
            raise ValueError(f"Question {question_id} not found in test set.")

        result = await asyncio.get_running_loop().run_in_executor(
            None, _grade_one, question_map[question_id], user_answers
        )
        results.append(result)

    # ── Persist attempt results ───────────────────────────────────────────────
    correct_count = sum(1 for r in results if r["is_correct"])
    total         = len(results)
    completed_at  = datetime.now(timezone.utc).isoformat()

    async with get_db() as db:
        await complete_attempt(db, attempt_id, completed_at, correct_count, total)
        await insert_attempt_answers(db, attempt_id, results)
        await db.commit()

    # Strip internal fields not intended for API consumers
    for r in results:
        r.pop("question_db_id", None)
        r.pop("user_answer", None)     # legacy comma-joined string, DB compat only
        r.pop("correct_answer", None)  # legacy single-answer string, DB compat only

    return {
        "test_set_id": test_set_id,
        "attempt_id":  attempt_id,
        "score":       correct_count,
        "total":       total,
        "percentage":  round(correct_count / total * 100, 1) if total > 0 else 0,
        "results":     results,
    }
