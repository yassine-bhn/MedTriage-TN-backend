# MedTriage-TN Django 5.x + DRF + JWT + Celery + Redis + PostgreSQL backend.
# No secrets in image; no PII in image; `.env` not committed; no hard-coded model; no clinical rules invented.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_SETTINGS_MODULE=medtriage.settings

WORKDIR /app

COPY pyproject.toml ./
COPY . .

RUN python -m pip install --upgrade pip && \
    python -m pip install -e ".[dev]"

EXPOSE 8000

# SECRET_KEY required at runtime; no committed default secret. Production PostgreSQL via DATABASE_URL.
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
