"""Persistence for minimal non-clinical SubmitCase slice.

No real clinical data; no PII in events/logs; no transcript; no diagnosis;
no clinical fields; no hard-coded model; model_versions always [] in this slice;
no FUSION_RESULT; no DOCTOR_VALIDATED; no event; no outbox in this slice.
13 states only; initial CREATED; no transitions except creation.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models

SCHEMA_VERSION = "1.0.0"
COMMAND_SUBMIT_CASE = "SubmitCase"

SAFE_POSSIBLE_CAUSES = "possible causes to discuss with a doctor"
SAFE_FINDINGS = "findings for the doctor to review"


class CaseState(models.TextChoices):
    CREATED = "CREATED", "CREATED"
    INPUT_READY = "INPUT_READY", "INPUT_READY"
    ASR_RUNNING = "ASR_RUNNING", "ASR_RUNNING"
    NEEDS_CONFIRMATION = "NEEDS_CONFIRMATION", "NEEDS_CONFIRMATION"
    TRIAGE_RUNNING = "TRIAGE_RUNNING", "TRIAGE_RUNNING"
    IMAGING_RUNNING = "IMAGING_RUNNING", "IMAGING_RUNNING"
    NEEDS_REUPLOAD = "NEEDS_REUPLOAD", "NEEDS_REUPLOAD"
    EMERGENCY = "EMERGENCY", "EMERGENCY"
    REPORT_PENDING = "REPORT_PENDING", "REPORT_PENDING"
    REPORT_READY = "REPORT_READY", "REPORT_READY"
    DOCTOR_REVIEW = "DOCTOR_REVIEW", "DOCTOR_REVIEW"
    VALIDATED = "VALIDATED", "VALIDATED"
    FAILED = "FAILED", "FAILED"


CASE_STATES = tuple(state.value for state in CaseState)


def new_correlation_id() -> str:
    return uuid.uuid4().hex


class Case(models.Model):
    """Write-side case. Pseudonymous; no clinical fields; no transcript; no PII."""

    id = models.BigAutoField(primary_key=True)
    case_id = models.CharField(max_length=36, unique=True)
    owner_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="triage_cases",
    )
    actor_role = models.CharField(max_length=16)
    submitted_by_role = models.CharField(max_length=16, null=True, blank=True)
    state = models.CharField(max_length=32, choices=CaseState.choices, default=CaseState.CREATED.value)
    command = models.CharField(max_length=64, default=COMMAND_SUBMIT_CASE)
    idempotency_key = models.CharField(max_length=128)
    canonical_payload_hash = models.CharField(max_length=64)
    correlation_id = models.CharField(max_length=32)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner_user", "command", "case_id", "idempotency_key"],
                name="uniq_submitcase_actor_command_case_idempotency",
            ),
        ]

    def __str__(self) -> str:
        return f"Case {self.case_id} ({self.state})"


class AuditRecord(models.Model):
    """Auditable output. Pseudonymous; no PII; no clinical content; no event; no outbox."""

    id = models.BigAutoField(primary_key=True)
    case_id = models.CharField(max_length=36)
    actor_id = models.CharField(max_length=32)
    actor_role = models.CharField(max_length=16)
    action = models.CharField(max_length=64)
    occurred_at = models.DateTimeField(auto_now_add=True)
    version = models.CharField(max_length=16, default=SCHEMA_VERSION)
    model_versions = models.JSONField(default=list)
    correlation_id = models.CharField(max_length=32)
    idempotency_key = models.CharField(max_length=128)
    state_before = models.CharField(max_length=32, null=True, blank=True)
    state_after = models.CharField(max_length=32)
    schema_version = models.CharField(max_length=16, default=SCHEMA_VERSION)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"Audit {self.action} {self.case_id}"
