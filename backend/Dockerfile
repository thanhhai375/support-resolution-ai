# ==================================================
# SONGNHAT COPILOT — Production Backend
# Build context: repository root
# ==================================================
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

# Keep the repository layout inside the image so the BPMN file is available
# at /app/camunda/ticket-triage.bpmn to the existing Camunda deployment code.
WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY camunda/ ./camunda/

WORKDIR /app/backend
EXPOSE 8000

# Production must not use the development auto-reloader.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
