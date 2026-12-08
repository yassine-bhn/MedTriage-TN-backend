"""TDD: no-model backend + big-data process. No model picked; no hard-coded model; no TBD; no clinical; no PII.

Conservative; DOCTOR_REVIEW->VALIDATED doctor-only; EMERGENCY->SAMU 190; no silent drop + DLQ needs-human;
transactional outbox; schema-valid DOCTOR_VALIDATED; no FUSION_RESULT; no model promotion. 01-decisions.md wins.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from django.test import override_settings
from jsonschema import Draft202012Validator
from rest_framework.test import APIClient

from accounts.models import User

SCHEMA_VERSION = "1.0.0"


def _client(user: User) -> APIClient:
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def _doctor() -> User:
    return User.objects.create_user(username=f"doc-{uuid.uuid4().hex[:8]}", password="x", role="doctor")


def _mk_case(user: User, *, state: str = "DOCTOR_REVIEW"):
    from triage.models import Case  # noqa: PLC0415

    return Case.objects.create(
        case_id=str(uuid.uuid4()),
        owner_user=user,
        actor_role=user.role,
        submitted_by_role=user.role,
        state=state,
        command="SubmitCase",
        idempotency_key=uuid.uuid4().hex,
        canonical_payload_hash="0" * 64,
        correlation_id=uuid.uuid4().hex,
    )


@override_settings(SECURE_SSL_REDIRECT=False)
def test_validate_report_emits_schema_valid_doctor_validated_no_model_no_tbd(db) -> None:
    doctor = _doctor()
    case = _mk_case(doctor)
    resp = _client(doctor).post(
        "/api/v1/commands/ValidateReport",
        {"case_id": case.case_id, "idempotency_key": "bigdata-k", "actor_role": "doctor", "signature": "opaque-doctor-token"},
        format="json",
    )
    assert resp.status_code == 200, resp.content

    from triage.models import OutboxEvent  # noqa: PLC0415

    ev = OutboxEvent.objects.get(case_id=case.case_id, event_type="DOCTOR_VALIDATED")
    payload = ev.payload
    schema_path = Path(__file__).resolve().parents[2] / "contracts" / "events" / "doctor-validated.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema).validate(payload)

    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["event_type"] == "DOCTOR_VALIDATED"
    assert payload["state"] == "VALIDATED"
    assert payload["actor_role"] == "doctor"
    assert payload["actor_id"] == str(doctor.pk)
    assert payload["reviewed_by"] == str(doctor.pk)  # pseudonymous real doctor; pending->signed
    assert payload["model_versions"] == []  # no model picked; no hard-coded model
    assert payload["no_diagnosis"] is True
    assert payload["no_pii"] is True
    assert "transcript" not in payload
    assert not any(v == "TBD" for v in json.dumps(payload).split())
    # no clinical invention; no PII; no silent; SAMU wording retained
    body = json.dumps(payload).lower()
    assert "transcript" not in body
    assert "patient_name" not in body and "email" not in body and "password" not in body
    assert ev.published_at is None  # big-data relay follow-up; not silently marked published
    assert not OutboxEvent.objects.filter(event_type="FUSION_RESULT").exists()


def test_model_registry_has_no_tbd_placeholder_and_no_model(db) -> None:
    from triage.models import ModelRegistry  # noqa: PLC0415

    m = ModelRegistry.objects.create(slot="imaging", adapter="registered-later", active=False)
    assert m.version != "TBD"
    assert m.active is False
    assert ModelRegistry.objects.filter(active=True).count() == 0


def test_outbox_publish_success_and_failure_no_silent_drop_dlq_needs_human(db) -> None:
    from triage.bigdata import publish_outbox_events  # noqa: PLC0415
    from triage.models import OutboxEvent, OutboxDLQ  # noqa: PLC0415

    ok = OutboxEvent.objects.create(
        event_type="DOCTOR_VALIDATED",
        schema_version=SCHEMA_VERSION,
        case_id=str(uuid.uuid4()),
        correlation_id=uuid.uuid4().hex,
        idempotency_key="ok",
        payload={"event_type": "DOCTOR_VALIDATED", "schema_version": SCHEMA_VERSION, "no_diagnosis": True, "model_versions": []},
    )
    seen = {}

    def good_publisher(payload):
        seen["payload"] = payload

    result = publish_outbox_events(publisher=good_publisher)
    ok.refresh_from_db()
    assert result["published"] == 1 and result["dlq"] == 0
    assert ok.published_at is not None and ok.dlq_status is None
    assert seen["payload"]["no_diagnosis"] is True

    bad = OutboxEvent.objects.create(
        event_type="DOCTOR_VALIDATED",
        schema_version=SCHEMA_VERSION,
        case_id=str(uuid.uuid4()),
        correlation_id=uuid.uuid4().hex,
        idempotency_key="bad",
        payload={"event_type": "DOCTOR_VALIDATED", "schema_version": SCHEMA_VERSION},
    )

    def bad_publisher(payload):
        raise RuntimeError("pii-name@example.com should not leak")

    result2 = publish_outbox_events(publisher=bad_publisher)
    bad.refresh_from_db()
    assert result2["dlq"] == 1
    assert bad.published_at is None
    assert bad.dlq_status == "needs-human"
    assert bad.attempts >= 1
    dlq = OutboxDLQ.objects.get(event_id=bad.id)
    assert dlq.status == "needs-human"
    assert dlq.error_type == "RuntimeError"
    assert "pii-name@example.com" not in json.dumps(dlq.payload)
    assert "pii-name@example.com" not in dlq.error_type
