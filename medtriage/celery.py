"""Celery app for MedTriage-TN. Redis broker/result. No PII in tasks/logs; no clinical payloads invented."""

from __future__ import annotations

import os

from celery import Celery
from django.conf import settings

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "medtriage.settings")

app = Celery("medtriage")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.conf.broker_url = getattr(settings, "CELERY_BROKER_URL", None) or os.environ.get(
    "CELERY_BROKER_URL", "redis://localhost:6379/3"
)
app.conf.result_backend = getattr(settings, "CELERY_RESULT_BACKEND", None) or os.environ.get(
    "CELERY_RESULT_BACKEND", "redis://localhost:6379/4"
)
app.conf.task_always_eager = bool(getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False))
app.conf.task_eager_propagates = True
app.autodiscover_tasks()


@app.task(bind=True)
def debug_task(self) -> dict[str, str]:
    return {"request_id": str(self.request.id or ""), "no_pii": "true"}
