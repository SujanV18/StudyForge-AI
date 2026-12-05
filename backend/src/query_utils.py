"""Query preprocessing utilities."""
from src.llm_client import chat


def decompose_query(query: str) -> list[str]:
    """
    Detect if a query asks about multiple distinct topics.
    If so, return a list of sub-queries. Otherwise return [query].
    """
    system = (
        "You are a query analyser. Detect if the user's question asks about multiple "
        "distinct topics. If yes, split into separate focused questions, one per line. "
        "If no, return the original question on a single line. "
        "Output ONLY the question(s), one per line. No numbering, no explanation, no preamble."
    )
    try:
        result = chat(f"Query: {query}", system=system)
        lines = [l.strip() for l in result.strip().splitlines() if l.strip()]
        return lines[:5] if lines else [query]
    except Exception:
        return [query]
