"""Backend → big data handoff. No model. No clinical invention. No PII. No silent drop.

Transactional `OutboxEvent` already written atomically. This relay (caller supplies a publisher; no Kafka client added here)
publishes no-PII schema-valid events to big data (`Kafka→Spark→HDFS+HBase` in production; local `lite`). On success marks
`published_at`. On failure routes to `OutboxDLQ` + `dlq_status="needs-human"` + `last_error` type; never silently drops;
never marks published. No `FUSION_RESULT`. No hard-coded model. `schema_version`. `01-decisions.md` wins.
"""

from __future__ import annotations

from collections.abc import Callable

from django.db import transaction
from django.utils import timezone

from triage.models import OutboxEvent

NEEDS_HUMAN = "needs-human"

Publisher = Callable[[dict], None]


def _safe_payload(event: OutboxEvent) -> dict:
    # already no PII; never add transcript/raw audio/image/PII; no clinical invention; no model picked.
    return event.payload


@transaction.atomic
def publish_outbox_events(*, publisher: Publisher, limit: int = 100, event_type: str | None = None) -> dict:
    """Relay pending outbox events to `publisher`. No silent drop; `needs-human` DLQ on error. No Kafka added."""
    qs = OutboxEvent.objects.select_for_update().filter(published_at__isnull=True).exclude(dlq_status=NEEDS_HUMAN).order_by("id")
    if event_type:
        qs = qs.filter(event_type=event_type)
    pending = list(qs[:limit])
    published = 0
    dlq = 0
    for event in pending:
        payload = _safe_payload(event)
        try:
            publisher(payload)
        except Exception as exc:  # noqa: BLE001 - no silent drop; route DLQ needs-human; no PII in error
            event.attempts += 1
            event.last_error = type(exc).__name__
            event.dlq_status = NEEDS_HUMAN
            event.dlq_at = timezone.now()
            event.save(update_fields=["attempts", "last_error", "dlq_status", "dlq_at"])
            from triage.models import OutboxDLQ  # noqa: PLC0415

            OutboxDLQ.objects.create(
                event_id=event.id,
                event_type=event.event_type,
                schema_version=event.schema_version,
                case_id=event.case_id,
                payload=payload,
                error_type=type(exc).__name__,
                status=NEEDS_HUMAN,
            )
            dlq += 1
            continue
        event.attempts += 1
        event.published_at = timezone.now()
        event.save(update_fields=["attempts", "published_at"])
        published += 1
    return {"published": published, "dlq": dlq, "needs_human": dlq, "no_silent_drop": True}
