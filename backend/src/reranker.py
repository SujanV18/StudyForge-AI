"""
Cross-encoder reranker using sentence-transformers.
Model is loaded lazily on first use and cached for the process lifetime.
"""

_model = None
_MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"


def _get_model():
    """Lazy load — avoids import-time cost when reranker is disabled."""
    global _model
    if _model is None:
        from sentence_transformers.cross_encoder import CrossEncoder
        _model = CrossEncoder(_MODEL_NAME)
    return _model


def rerank(query: str, chunks: list[dict], top_n: int) -> list[dict]:
    """
    Rerank chunks using a cross-encoder model.

    Takes (query, chunk_text) pairs, scores them jointly, returns
    top_n chunks sorted by cross-encoder score descending.

    Args:
        query:   The retrieval query string.
        chunks:  List of chunk dicts, each with at minimum {"chunk_id", "text"}.
        top_n:   Number of chunks to return after reranking.

    Returns:
        List of up to top_n chunk dicts, sorted best-first by cross-encoder score.
        If chunks is empty, returns [].
        If len(chunks) <= top_n, all chunks are returned (still reranked).
    """
    if not chunks:
        return []

    model = _get_model()
    pairs = [(query, chunk["text"]) for chunk in chunks]
    scores = model.predict(pairs)   # returns numpy array of floats

    ranked = sorted(zip(scores, chunks), key=lambda x: x[0], reverse=True)
    return [chunk for _, chunk in ranked[:top_n]]
