import json
import httpx
from config import get_settings

settings = get_settings()

# ── Groq headers (built once) ─────────────────────────────────────────────────

def _groq_headers() -> dict:
    return {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }


# ── Non-streaming chat ────────────────────────────────────────────────────────

def chat(prompt: str, system: str = "") -> str:
    """
    Send a prompt to the LLM and return the response text.
    Works with both Ollama and Groq (OpenAI-compatible endpoint).
    Retries up to 2 times on failure.
    """
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    if settings.llm_provider == "groq":
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = _groq_headers()
        model = settings.groq_model
    else:
        url = f"{settings.llm_base_url}/v1/chat/completions"
        headers = {}
        model = settings.llm_model

    payload = {"model": model, "messages": messages, "stream": False}

    last_error = None
    for attempt in range(3):
        try:
            response = httpx.post(url, json=payload, headers=headers, timeout=120.0)
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"]
        except Exception as e:
            last_error = e
            continue

    raise RuntimeError(f"LLM call failed after 3 attempts: {last_error}")


# ── Streaming chat ────────────────────────────────────────────────────────────

def chat_stream(system: str, messages: list[dict]):
    """
    Stream chat completions from the LLM.
    Yields raw text delta strings as they arrive.
    Handles both Ollama (/api/chat) and Groq (/v1/chat/completions SSE).
    """
    full_messages = [{"role": "system", "content": system}] + messages

    if settings.llm_provider == "groq":
        yield from _chat_stream_groq(full_messages)
        return

    # ── Ollama (/api/chat native format) ─────────────────────────────────
    payload = {
        "model": settings.llm_model,
        "messages": full_messages,
        "stream": True,
    }
    with httpx.stream(
        "POST",
        f"{settings.llm_base_url}/api/chat",
        json=payload,
        timeout=120.0,
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line:
                continue
            data = json.loads(line)
            content = data.get("message", {}).get("content", "")
            if content:
                yield content
            if data.get("done", False):
                return


def _chat_stream_groq(messages: list[dict]):
    """Groq streaming — OpenAI SSE format."""
    payload = {
        "model": settings.groq_model,
        "messages": messages,
        "stream": True,
    }
    with httpx.stream(
        "POST",
        "https://api.groq.com/openai/v1/chat/completions",
        json=payload,
        headers=_groq_headers(),
        timeout=120.0,
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line or not line.startswith("data: "):
                continue
            raw = line[len("data: "):]
            if raw.strip() == "[DONE]":
                return
            try:
                data = json.loads(raw)
                delta = data["choices"][0]["delta"].get("content", "")
                if delta:
                    yield delta
            except (json.JSONDecodeError, KeyError, IndexError):
                continue


# ── HyDE ──────────────────────────────────────────────────────────────────────

def generate_hypothetical_answer(query: str) -> str:
    system = (
        "You are a document passage generator. "
        "Write a single short paragraph (2-3 sentences) that directly answers the question. "
        "Use technical vocabulary appropriate to the topic. "
        "Do not explain your reasoning. Output only the paragraph."
    )
    try:
        return chat(f"Question: {query}\n\nWrite a short passage that answers this question:", system=system)
    except Exception:
        return query


# ── Embeddings ────────────────────────────────────────────────────────────────

# Lazy-loaded sentence-transformers model — only initialised if provider is st
_st_model = None

def _get_st_model():
    global _st_model
    if _st_model is None:
        from sentence_transformers import SentenceTransformer
        print(f"[embed] Loading sentence-transformers model: {settings.st_embedding_model}")
        _st_model = SentenceTransformer(settings.st_embedding_model)
        print("[embed] Model loaded.")
    return _st_model


def embed(text: str) -> list[float]:
    """
    Embed a single string. Branches on embedding_provider:
      - 'ollama': calls local Ollama /v1/embeddings
      - 'sentence_transformers': runs BAAI/bge-small-en-v1.5 in-process
    """
    if settings.embedding_provider == "sentence_transformers":
        model = _get_st_model()
        vector = model.encode(text, normalize_embeddings=True)
        return vector.tolist()

    # ── Ollama ────────────────────────────────────────────────────────────
    payload = {
        "model": settings.embedding_model,
        "input": text,
    }
    last_error = None
    for attempt in range(3):
        try:
            response = httpx.post(
                f"{settings.llm_base_url}/v1/embeddings",
                json=payload,
                timeout=120.0,
            )
            response.raise_for_status()
            return response.json()["data"][0]["embedding"]
        except Exception as e:
            last_error = e
            continue

    raise RuntimeError(f"Embed call failed after 3 attempts: {last_error}")