FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --shell /bin/bash appuser
WORKDIR /app

COPY backend/pyproject.toml ./
COPY backend/alembic.ini ./
COPY backend/alembic ./alembic
COPY backend/app ./app

RUN pip install --no-cache-dir . \
    && mkdir -p /app/storage/documents \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 10000

CMD ["sh", "-c", "echo \"[boot] Running database migrations...\" && python -m alembic upgrade head && echo \"[boot] Starting Uvicorn on 0.0.0.0:${PORT:-10000}...\" && exec python -m uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-10000}\""]
