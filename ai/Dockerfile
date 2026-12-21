# Doxa AI service. Build from ai/:   docker build -t doxa-ai .
# Needs ~2 GB RAM at runtime (torch + multilingual-e5-base embeddings): not Render's free plan.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/models \
    PORT=8001

WORKDIR /app

# CPU-only torch first (the default wheel bundles ~2 GB of CUDA libraries we do not use).
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch
COPY requirements.txt .
RUN pip install -r requirements.txt

# Download the embedding model at build time: no 1.1 GB download when a CV arrives.
ARG EMBED_MODEL=intfloat/multilingual-e5-base
ENV EMBED_MODEL=${EMBED_MODEL}
RUN python -c "from sentence_transformers import SentenceTransformer as S; S('${EMBED_MODEL}')"
ENV HF_HUB_OFFLINE=1

COPY app ./app

RUN useradd --create-home --uid 10001 doxa && chown -R doxa /app /models
USER doxa

EXPOSE 8001
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
