"""TDD: frozen `SubmitCase` narrow slice + `CommandResult` + `CaseDTO` + `Urgency`.

Non-clinical `CREATED` only; no PII; no transcript; no `FUSION_RESULT`; no `DOCTOR_VALIDATED`;
no `DOCTOR_REVIEW→VALIDATED`; no hard-coded model; `model_versions=[]`; `emitted_events=[]`.
Real data per `01-decisions`; this slice has no clinical fields; no clinical invention; no `verified`.
"""

from __future__ import annotations

import uuid
from unittest.mock import patch

from django.test import override_settings
from rest_framework.test import APIClient

from accounts.models import User
from triage.models import AuditRecord, Case
from triage.serializers import CaseDTOSerializer, CommandResultSerializer, SubmitCaseSerializer

SCHEMA_VERSION = "1.0.0"
CASE_ID = "123e4567-e89b-12d3-a456-426614174000"


def _client(user: User) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _payload(user: User, *, case_id: str = CASE_ID, idempotency_key: str = "idem-0001", **extra) -> dict:
    return {
        "case_id": case_id,
        "idempotency_key": idempotency_key,
        "submitted_by_role": user.role,
        **extra,
    }


def _submit(user: User, payload: dict):
    return _client(user).post("/api/v1/commands/SubmitCase", payload, format="json")


@override_settings(SECURE_SSL_REDIRECT=False)
def test_submit_case_uses_command_result_serializer(db) -> None:
    user = User.objects.create_user(username="patient-0001", password="not-a-real-secret", role="patient")

    with patch("triage.views.CommandResultSerializer", wraps=CommandResultSerializer) as mock_serializer:
        response = _submit(user, _payload(user, case_id=str(uuid.uuid4())))

    assert response.status_code == 200, response.content
    assert mock_serializer.called
    payload = response.json()
    assert CommandResultSerializer(data=payload).is_valid(), CommandResultSerializer(data=payload).errors
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["state"] == "CREATED"
    assert payload["model_versions"] == []
    assert payload["emitted_events"] == []
    assert "DOCTOR_VALIDATED" not in response.content.decode("utf-8")
    assert "FUSION_RESULT" not in response.content.decode("utf-8")


@override_settings(SECURE_SSL_REDIRECT=False)
def test_case_dto_uses_case_dto_serializer_and_urgency_contract(db) -> None:
    user = User.objects.create_user(username="patient-0001", password="not-a-real-secret", role="patient")
    case_id = str(uuid.uuid4())
    assert _submit(user, _payload(user, case_id=case_id)).status_code == 200

    with patch("triage.views.CaseDTOSerializer", wraps=CaseDTOSerializer) as mock_serializer:
        response = _client(user).get(f"/api/v1/cases/{case_id}", format="json")

    assert response.status_code == 200, response.content
    assert mock_serializer.called
    payload = response.json()
    serializer = CaseDTOSerializer(data=payload)
    assert serializer.is_valid(), serializer.errors
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["case_id"] == case_id
    assert payload["state"] == "CREATED"
    assert payload["model_versions"] == []
    assert payload["partial"] is False

    urgency = payload["urgency"]
    assert urgency["emergency"] is True
    assert urgency["urgency_label"] == "UNKNOWN"
    assert urgency["doctor_always_in_loop"] is True
    assert urgency["emergency_contact"] == {
        "service": "SAMU",
        "number": "190",
        "configurable": True,
        "clinician_confirmed": False,
        "reviewed_by": "pending",
        "police": "197",
        "civil_protection": "198",
    }
    wording = urgency["wording"]
    assert wording["possible_causes_label"] == "possible causes to discuss with a doctor"
    assert wording["findings_label"] == "findings for the doctor to review"
    assert wording["no_diagnosis"] is True
    assert wording["doctor_always_in_loop"] is True
    assert wording["emergency_samu_190"] is True
    assert wording["not_a_medical_device"] is True

    body = response.content.decode("utf-8").lower().replace("no_diagnosis", "")
    for forbidden in [
        "transcript",
        "patient_name",
        "first_name",
        "last_name",
        "email",
        "phone",
        "address",
        "mrn",
        "diagnosis",
        "symptom",
        "prescription",
        "dosage",
        "medicine",
        "owner_user",
        "username",
        user.username.lower(),
    ]:
        assert forbidden not in body, forbidden


@override_settings(SECURE_SSL_REDIRECT=False)
def test_submit_case_rejects_transcript_and_no_pii_unknown_fields(db) -> None:
    user = User.objects.create_user(username="patient-0001", password="not-a-real-secret", role="patient")

    forbidden_payloads = [
        {"transcript": "not accepted"},
        {"email": "person@example.invalid"},
        {"patient_name": "not accepted"},
        {"name": "not accepted"},
        {"first_name": "not accepted"},
        {"last_name": "not accepted"},
        {"phone": "not accepted"},
        {"address": "not accepted"},
        {"mrn": "not accepted"},
        {"dob": "not accepted"},
        {"ssn": "not accepted"},
        {"raw_audio": "not accepted"},
        {"patient_image": "not accepted"},
        {"diagnosis": "not accepted"},
        {"symptom": "not accepted"},
        {"medicine": "not accepted"},
        {"prescription": "not accepted"},
        {"dosage": "not accepted"},
        {"clinical": {"diagnosis": "not accepted"}},
    ]

    for extra in forbidden_payloads:
        response = _submit(user, _payload(user, case_id=str(uuid.uuid4()), idempotency_key=f"idem-{len(str(extra))}", **extra))
        assert response.status_code == 400, response.content

    assert Case.objects.count() == 0
    assert AuditRecord.objects.count() == 0


@override_settings(SECURE_SSL_REDIRECT=False)
def test_submit_case_rejects_role_elevation_without_writing(db) -> None:
    user = User.objects.create_user(username="patient-0001", password="not-a-real-secret", role="patient")

    response = _submit(user, _payload(user, case_id=str(uuid.uuid4()), submitted_by_role="doctor"))

    assert response.status_code == 400, response.content
    assert "no role elevation" in response.content.decode("utf-8")
    assert Case.objects.count() == 0
    assert AuditRecord.objects.count() == 0


@override_settings(SECURE_SSL_REDIRECT=False)
def test_submit_case_idempotent_replay_and_conflict(db) -> None:
    user = User.objects.create_user(username="patient-0001", password="not-a-real-secret", role="patient")
    payload = _payload(user, case_id=str(uuid.uuid4()), idempotency_key="idem-repeat-0001", language="fr")

    first = _submit(user, payload)
    replay = _submit(user, payload)

    assert first.status_code == 200, first.content
    assert replay.status_code == 200, replay.content
    assert first.json() == replay.json()
    assert Case.objects.count() == 1
    assert AuditRecord.objects.count() == 1

    conflict = _submit(user, {**payload, "language": "ar"})
    assert conflict.status_code == 400, conflict.content
    assert Case.objects.count() == 1
    assert AuditRecord.objects.count() == 1


def test_submit_case_serializer_rejects_transcript_and_unknown_fields() -> None:
    serializer = SubmitCaseSerializer(
        data={
            "case_id": CASE_ID,
            "idempotency_key": "idem-0001",
            "submitted_by_role": "patient",
            "transcript": "not accepted",
            "email": "person@example.invalid",
        }
    )

    assert not serializer.is_valid()
    assert "transcript" in serializer.errors
    assert "email" in serializer.errors


@override_settings(SECURE_SSL_REDIRECT=False)
def test_case_dto_denies_django_superuser_without_admin_ml_role(db) -> None:
    owner = User.objects.create_user(username="owner-0001", password="not-a-real-secret", role="doctor")
    superuser = User.objects.create_user(
        username="django-superuser-0001",
        password="not-a-real-secret",
        role="patient",
        is_superuser=True,
        is_staff=True,
    )
    case_id = str(uuid.uuid4())
    Case.objects.create(
        case_id=case_id,
        owner_user=owner,
        actor_role="doctor",
        submitted_by_role="doctor",
        state="CREATED",
        command="SubmitCase",
        idempotency_key="idem-0001",
        canonical_payload_hash="0" * 64,
        correlation_id="corr-0001",
    )

    response = _client(superuser).get(f"/api/v1/cases/{case_id}", format="json")

    assert response.status_code == 403, response.content
    assert "Object permission denied." in response.content.decode("utf-8")


def test_case_dto_serializer_rejects_extra_fields_and_uses_urgency_serializer() -> None:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "case_id": CASE_ID,
        "state": "CREATED",
        "urgency": {
            "emergency": True,
            "urgency_label": "UNKNOWN",
            "emergency_contact": {
                "service": "SAMU",
                "number": "190",
                "configurable": True,
                "clinician_confirmed": False,
                "reviewed_by": "pending",
                "police": "197",
                "civil_protection": "198",
            },
            "doctor_always_in_loop": True,
            "wording": {
                "possible_causes_label": "possible causes to discuss with a doctor",
                "findings_label": "findings for the doctor to review",
                "no_diagnosis": True,
                "doctor_always_in_loop": True,
                "emergency_samu_190": True,
                "not_a_medical_device": True,
            },
        },
        "model_versions": [],
        "partial": False,
        "email": "person@example.invalid",
    }

    serializer = CaseDTOSerializer(data=payload)
    assert not serializer.is_valid()
    assert "email" in serializer.errors
