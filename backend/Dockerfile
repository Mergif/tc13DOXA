# Doxa backend (FastAPI). Build from backend/:   docker build -t doxa-backend .
# Run:  docker run --env-file .env -p 8000:8000 doxa-backend
# Configuration comes only from environment variables (no .env is copied into the image).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000

WORKDIR /app

# Dependencies first: this layer is reused while only the code changes.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app

# Never run as root.
RUN useradd --create-home --uid 10001 doxa && mkdir -p private_uploads && chown -R doxa /app
USER doxa

EXPOSE 8000

# Migrations first (idempotent; Render's free plan has no pre-deploy step), then the API.
# --proxy-headers: Render terminates HTTPS in front of the container.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
