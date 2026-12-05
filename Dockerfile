# ── Stage 1: Build React frontend ─────────────────────────────────────────────
FROM node:20-slim AS frontend-build

WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build


# ── Stage 2: Python backend ───────────────────────────────────────────────────
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 appuser

WORKDIR /app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    -r requirements.txt

# Pre-download the embedding model into the image
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-small-en-v1.5')"

COPY backend/ .
COPY --from=frontend-build /app/frontend/dist ./static

RUN mkdir -p /data && chown -R appuser:appuser /data /app

USER appuser

ENV ENVIRONMENT=production \
    DATA_DIR=/data \
    LLM_PROVIDER=groq \
    EMBEDDING_PROVIDER=sentence_transformers \
    PORT=7860 \
    A2A_REVIEWER_HOST=127.0.0.1 \
    A2A_REVIEWER_PORT=9999 \
    A2A_REVIEWER_URL=http://127.0.0.1:9999 \
    A2A_REVIEWER_PUBLIC_URL=http://127.0.0.1:9999/

EXPOSE 7860 9999

CMD ["sh", "-c", "uvicorn src.a2a_reviewer:app --host \"${A2A_REVIEWER_HOST}\" --port \"${A2A_REVIEWER_PORT}\" & exec uvicorn main:app --host 0.0.0.0 --port \"${PORT}\""]
