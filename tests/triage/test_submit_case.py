"""TDD: minimal non-clinical SubmitCase CQRS slice.

No real clinical data; no PII; no transcript; no diagnosis; no clinical output;
no hard-coded model; no FUSION_RESULT; no DOCTOR_VALIDATED; no PII in events/logs.
"""

from __future__ import annotations

import uuid

from django.test import override_settings
from rest_framework.test import APIClient

from accounts.models import User

SCHEMA_VERSION = "1.0.0"
SAFE_POSSIBLE_CAUSES = "possible causes to discuss with a doctor"
SAFE_FINDINGS = "findings for the doctor to review"


def _client(user: User) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _payload(user: User, *, case_id: str | None = None, idempotency_key: str = "idem-submitcase-0001") -> dict:
    return {
        "case_id": case_id or str(uuid.uuid4()),
        "idempotency_key": idempotency_key,
        "submitted_by_role": user.role,
    }


@override_settings(SECURE_SSL_REDIRECT=False)
def test_submit_case_creates_created_case_and_audit_and_returns_safe_command_result(db) -> None:
    user = User.objects.create_user(username="patient-0001", password="not-a-real-secret", role="patient")
    case_id = str(uuid.uuid4())

    response = _client(user).post("/api/v1/commands/SubmitCase", _payload(user, case_id=case_id), format="json")

    assert response.status_code == 200, response.content
    payload = response.json()

    # CommandResult exact shape; no PII; no clinical output; no event.
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["case_id"] == case_id
    assert payload["state"] == "CREATED"
    assert payload["accepted"] is True
    assert isinstance(payload["correlation_id"], str) and payload["correlation_id"]
    assert payload["idempotency_key"] == "idem-submitcase-0001"
    assert payload["model_versions"] == []
    assert payload["emitted_events"] == []
    assert set(payload) == {
        "schema_version",
        "case_id",
        "state",
        "accepted",
        "correlation_id",
        "idempotency_key",
        "model_versions",
        "emitted_events",
    }

    # Persisted case; pseudonymous owner; no clinical fields; initial CREATED; no transcript.
    from triage.models import AuditRecord, Case  # noqa: PLC0415

    case = Case.objects.get(case_id=case_id)
    assert case.state == "CREATED"
    assert case.owner_user_id == user.pk
    assert case.idempotency_key == "idem-submitcase-0001"
    assert case.command == "SubmitCase"

    audit = AuditRecord.objects.get(case_id=case_id)
    assert audit.action == "SubmitCase"
    assert audit.actor_role == "patient"
    assert audit.state_after == "CREATED"
    assert audit.model_versions == []
    assert audit.correlation_id == payload["correlation_id"]
    assert audit.idempotency_key == payload["idempotency_key"]

    # No PII keys in response/audit; no diagnosis wording.
    body = response.content.decode("utf-8").lower()
    for forbidden in [
        "transcript",
        "patient_name",
        "first_name",
        "last_name",
        "email",
        "phone",
        "address",
        "you have",
        "diagnosis",
        "prescription",
        "dosage",
        "owner_user",
        user.username.lower(),
    ]:
        assert forbidden not in body, forbidden

    # Safe clinical boundary wording is reserved for DTO/event outputs; command itself does not diagnose.
    assert SAFE_POSSIBLE_CAUSES
    assert SAFE_FINDINGS
