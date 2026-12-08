"""TDD: contract-parity for the 8 missing APIs (Approach A safety-preserving CQRS skeleton).

No clinical invention; no diagnosis; no hard-coded model; no PII in tokens/events/logs;
conservative safety; DOCTOR_REVIEW->VALIDATED doctor-only; EMERGENCY->SAMU 190; reviewed_by pending->signed;
no FUSION_RESULT in Approach 1; transactional outbox; no silent drop. `01-decisions.md` wins.
"""

from __future__ import annotations

import uuid

from django.test import override_settings
from rest_framework.test import APIClient

from accounts.models import User

SCHEMA_VERSION = "1.0.0"
SAMU = "190"
POLICE = "197"
CIVIL = "198"
WORDING_POSSIBLE = "possible causes to discuss with a doctor"
WORDING_FINDINGS = "findings for the doctor to review"


def _client(user: User | None = None) -> APIClient:
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


def _user(role: str = "patient", username: str | None = None) -> User:
    return User.objects.create_user(username=username or f"{role}-{uuid.uuid4().hex[:8]}", password="x", role=role)


def _mk_case(user: User, *, state: str = "CREATED", case_id: str | None = None, command: str = "SubmitCase"):
    from triage.models import Case  # noqa: PLC0415

    return Case.objects.create(
        case_id=case_id or str(uuid.uuid4()),
        owner_user=user,
        actor_role=user.role,
        submitted_by_role=user.role,
        state=state,
        command=command,
        idempotency_key=f"seed-{uuid.uuid4().hex[:8]}",
        canonical_payload_hash="0" * 64,
        correlation_id=uuid.uuid4().hex,
    )


def _no_pii(body: str, user: User) -> None:
    low = body.lower()
    for forbidden in ["patient_name", "first_name", "last_name", "email", "phone", "address", "owner_user", user.username.lower(), "password", "secret"]:
        assert forbidden not in low, forbidden


# ----------------------------- ConfirmTranscript -----------------------------

@override_settings(SECURE_SSL_REDIRECT=False)
def test_confirm_transcript_needs_confirmation_to_triage_running(db) -> None:
    user = _user("patient")
    case = _mk_case(user, state="NEEDS_CONFIRMATION")
    resp = _client(user).post(
        "/api/v1/commands/ConfirmTranscript",
        {"case_id": case.case_id, "idempotency_key": "idem-ct-1", "confirmed": True, "transcript": "synthetic; no PII"},
        format="json",
    )
    assert resp.status_code == 200, resp.content
    p = resp.json()
    assert p["schema_version"] == SCHEMA_VERSION and p["accepted"] is True and p["state"] == "TRIAGE_RUNNING"
    assert p["model_versions"] == [] and p["emitted_events"] == []
    case.refresh_from_db()
    assert case.state == "TRIAGE_RUNNING"
    _no_pii(resp.content.decode(), user)
    assert "synthetic; no pii" not in resp.content.decode().lower()  # transcript not echoed in event/response


def test_confirm_transcript_requires_confirmed_and_known_case_and_valid_state(db) -> None:
    user = _user("patient")
    case = _mk_case(user, state="NEEDS_CONFIRMATION")
    c = _client(user)
    # confirmed required
    assert c.post("/api/v1/commands/ConfirmTranscript", {"case_id": case.case_id, "idempotency_key": "k"}, format="json").status_code == 400
    # unknown field rejected
    assert c.post("/api/v1/commands/ConfirmTranscript", {"case_id": case.case_id, "idempotency_key": "k", "confirmed": True, "x": 1}, format="json").status_code == 400
    # unknown case
    assert c.post("/api/v1/commands/ConfirmTranscript", {"case_id": str(uuid.uuid4()), "idempotency_key": "k", "confirmed": True}, format="json").status_code == 404
    # invalid source state
    bad = _mk_case(user, state="VALIDATED")
    assert c.post("/api/v1/commands/ConfirmTranscript", {"case_id": bad.case_id, "idempotency_key": "k", "confirmed": True}, format="json").status_code == 400
    # unauthenticated
    assert _client().post("/api/v1/commands/ConfirmTranscript", {"case_id": case.case_id, "idempotency_key": "k", "confirmed": True}, format="json").status_code == 401


def test_confirm_transcript_confirmed_false_does_not_persist_transcript_or_advance(db) -> None:
    # R4 no silent transcript: confirmed=false must not store transcript; no silent use; NEEDS_CONFIRMATION.
    user = _user("patient")
    case = _mk_case(user, state="NEEDS_CONFIRMATION")
    resp = _client(user).post(
        "/api/v1/commands/ConfirmTranscript",
        {"case_id": case.case_id, "idempotency_key": "idem-ct-false", "confirmed": False, "transcript": "synthetic secret no PII"},
        format="json",
    )
    assert resp.status_code == 200, resp.content
    assert resp.json()["state"] == "NEEDS_CONFIRMATION"
    case.refresh_from_db()
    assert case.state == "NEEDS_CONFIRMATION"
    assert case.transcript == ""  # confirmed=false no silent transcript storage
    assert "synthetic secret" not in resp.content.decode().lower()


def test_confirm_transcript_idempotent_replay_and_conflict(db) -> None:
    user = _user("patient")
    case = _mk_case(user, state="NEEDS_CONFIRMATION")
    c = _client(user)
    body = {"case_id": case.case_id, "idempotency_key": "idem-ct-x", "confirmed": True}
    r1 = c.post("/api/v1/commands/ConfirmTranscript", body, format="json")
    r2 = c.post("/api/v1/commands/ConfirmTranscript", body, format="json")
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["correlation_id"] == r2.json()["correlation_id"]
    # same key, different canonical request -> 400
    conflict = c.post("/api/v1/commands/ConfirmTranscript", {**body, "confirmed": True, "transcript": "different"}, format="json")
    assert conflict.status_code == 400


# ----------------------------- ReuploadImaging -----------------------------

def test_reupload_imaging_to_needs_reupload(db) -> None:
    user = _user("patient")
    case = _mk_case(user, state="IMAGING_RUNNING")
    resp = _client(user).post("/api/v1/commands/ReuploadImaging", {"case_id": case.case_id, "idempotency_key": "idem-ri-1", "reason": "quality"}, format="json")
    assert resp.status_code == 200, resp.content
    p = resp.json()
    assert p["state"] == "NEEDS_REUPLOAD" and p["accepted"] is True and p["schema_version"] == SCHEMA_VERSION
    assert p["emitted_events"] == [] and p["model_versions"] == []
    case.refresh_from_db()
    assert case.state == "NEEDS_REUPLOAD"
    _no_pii(resp.content.decode(), user)


def test_reupload_imaging_requires_known_case_and_auth(db) -> None:
    user = _user("patient")
    case = _mk_case(user, state="IMAGING_RUNNING")
    assert _client(user).post("/api/v1/commands/ReuploadImaging", {"case_id": str(uuid.uuid4()), "idempotency_key": "k"}, format="json").status_code == 404
    assert _client().post("/api/v1/commands/ReuploadImaging", {"case_id": case.case_id, "idempotency_key": "k"}, format="json").status_code == 401
    assert _client(user).post("/api/v1/commands/ReuploadImaging", {"case_id": case.case_id, "idempotency_key": "k", "nope": 1}, format="json").status_code == 400


# ----------------------------- ValidateReport -----------------------------

def test_validate_report_doctor_review_to_validated_emits_doctor_validated(db) -> None:
    doctor = _user("doctor")
    case = _mk_case(doctor, state="DOCTOR_REVIEW")
    resp = _client(doctor).post(
        "/api/v1/commands/ValidateReport",
        {"case_id": case.case_id, "idempotency_key": "idem-vr-1", "actor_role": "doctor", "signature": "opaque-doctor-token"},
        format="json",
    )
    assert resp.status_code == 200, resp.content
    p = resp.json()
    assert p["state"] == "VALIDATED" and p["accepted"] is True and p["schema_version"] == SCHEMA_VERSION
    assert p["emitted_events"] == ["DOCTOR_VALIDATED"]
    assert "FUSION_RESULT" not in p["emitted_events"]
    assert p["model_versions"] == []
    case.refresh_from_db()
    assert case.state == "VALIDATED"
    assert case.reviewed_by == str(doctor.pk)  # server-derived pseudonymous real doctor; `pending→signed`; not caller-chosen
    # transactional outbox DOCTOR_VALIDATED, no PII, schema_version
    from triage.models import OutboxEvent  # noqa: PLC0415

    ev = OutboxEvent.objects.filter(case_id=case.case_id, event_type="DOCTOR_VALIDATED").first()
    assert ev is not None and ev.schema_version == SCHEMA_VERSION and ev.published_at is None
    assert not OutboxEvent.objects.filter(case_id=case.case_id, event_type="FUSION_RESULT").exists()
    _no_pii(resp.content.decode(), doctor)
    _no_pii(str(ev.payload).lower(), doctor)


def test_validate_report_requires_doctor_role_and_actor_role_and_valid_state(db) -> None:
    doctor = _user("doctor")
    patient = _user("patient")
    case = _mk_case(doctor, state="DOCTOR_REVIEW")
    body = {"case_id": case.case_id, "idempotency_key": "k", "actor_role": "doctor"}
    # non-doctor forbidden
    assert _client(patient).post("/api/v1/commands/ValidateReport", {**body}, format="json").status_code == 403
    # actor_role must match authenticated doctor; no role elevation
    assert _client(doctor).post("/api/v1/commands/ValidateReport", {**body, "actor_role": "patient"}, format="json").status_code == 400
    # actor_role required
    assert _client(doctor).post("/api/v1/commands/ValidateReport", {"case_id": case.case_id, "idempotency_key": "k"}, format="json").status_code == 400
    # invalid source state
    other = _mk_case(doctor, state="CREATED")
    assert _client(doctor).post("/api/v1/commands/ValidateReport", {"case_id": other.case_id, "idempotency_key": "k", "actor_role": "doctor"}, format="json").status_code == 400
    # unauthenticated
    assert _client().post("/api/v1/commands/ValidateReport", {**body}, format="json").status_code == 401


def test_validate_report_reviewed_by_server_derived_signed_no_fabricated(db) -> None:
    # R2: reviewed_by=_actor_id(doctor); pending->signed; no caller-chosen reviewed_by/actor_id; no VALIDATED w/o opaque signature.
    doctor = _user("doctor")
    case = _mk_case(doctor, state="DOCTOR_REVIEW")
    c = _client(doctor)
    base = {"case_id": case.case_id, "idempotency_key": "k-reviewed", "actor_role": "doctor", "signature": "opaque-token"}
    # caller-chosen reviewed_by not accepted as identity
    assert c.post("/api/v1/commands/ValidateReport", {**base, "reviewed_by": "someone-else"}, format="json").status_code in (400, 403)
    # caller-chosen actor_id must match authenticated pseudonymous doctor
    assert c.post("/api/v1/commands/ValidateReport", {**base, "actor_id": "someone-else"}, format="json").status_code in (400, 403)
    # no VALIDATED without non-empty opaque signature; no fabricated; no clinical verification
    assert c.post("/api/v1/commands/ValidateReport", {"case_id": case.case_id, "idempotency_key": "k-sig", "actor_role": "doctor"}, format="json").status_code == 400
    assert c.post("/api/v1/commands/ValidateReport", {**base, "signature": ""}, format="json").status_code in (400, 403)
    case.refresh_from_db()
    assert case.state == "DOCTOR_REVIEW"
    assert case.reviewed_by == "pending"
    from triage.models import OutboxEvent  # noqa: PLC0415

    assert OutboxEvent.objects.filter(case_id=case.case_id).count() == 0


def test_validate_report_admin_ml_cannot_validate_requires_doctor(db) -> None:
    # R1/F1: DOCTOR_REVIEW->VALIDATED requires real doctor; admin-ml cannot validate; actor_role const doctor; no auto-validate.
    admin = _user("admin-ml")
    case = _mk_case(admin, state="DOCTOR_REVIEW")
    c = _client(admin)
    assert c.post("/api/v1/commands/ValidateReport", {"case_id": case.case_id, "idempotency_key": "k-admin", "actor_role": "admin-ml"}, format="json").status_code == 403
    assert c.post("/api/v1/commands/ValidateReport", {"case_id": case.case_id, "idempotency_key": "k-admin-d", "actor_role": "doctor"}, format="json").status_code == 403
    case.refresh_from_db()
    assert case.state == "DOCTOR_REVIEW"
    from triage.models import OutboxEvent  # noqa: PLC0415

    assert OutboxEvent.objects.filter(case_id=case.case_id).count() == 0


def test_reject_report_admin_ml_cannot_reject_requires_doctor(db) -> None:
    admin = _user("admin-ml")
    case = _mk_case(admin, state="DOCTOR_REVIEW")
    resp = _client(admin).post("/api/v1/commands/RejectReport", {"case_id": case.case_id, "idempotency_key": "k-admin-rr", "actor_role": "admin-ml"}, format="json")
    assert resp.status_code == 403
    case.refresh_from_db()
    assert case.state == "DOCTOR_REVIEW"


def test_validate_report_idempotent_replay(db) -> None:
    doctor = _user("doctor")
    case = _mk_case(doctor, state="DOCTOR_REVIEW")
    c = _client(doctor)
    body = {"case_id": case.case_id, "idempotency_key": "idem-vr-x", "actor_role": "doctor", "signature": "opaque-token"}
    r1 = c.post("/api/v1/commands/ValidateReport", body, format="json")
    r2 = c.post("/api/v1/commands/ValidateReport", body, format="json")
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["correlation_id"] == r2.json()["correlation_id"]
    from triage.models import OutboxEvent  # noqa: PLC0415

    assert OutboxEvent.objects.filter(case_id=case.case_id, event_type="DOCTOR_VALIDATED").count() == 1


# ----------------------------- RejectReport -----------------------------

def test_reject_report_not_validated(db) -> None:
    doctor = _user("doctor")
    case = _mk_case(doctor, state="DOCTOR_REVIEW")
    resp = _client(doctor).post(
        "/api/v1/commands/RejectReport",
        {"case_id": case.case_id, "idempotency_key": "idem-rr-1", "actor_role": "doctor", "reason": "needs rework"},
        format="json",
    )
    assert resp.status_code == 200, resp.content
    p = resp.json()
    assert p["state"] == "DOCTOR_REVIEW" and p["state"] != "VALIDATED"
    assert p["emitted_events"] == [] and p["schema_version"] == SCHEMA_VERSION
    case.refresh_from_db()
    assert case.state == "DOCTOR_REVIEW"
    from triage.models import OutboxEvent  # noqa: PLC0415

    assert OutboxEvent.objects.filter(case_id=case.case_id).count() == 0
    _no_pii(resp.content.decode(), doctor)


def test_reject_report_requires_doctor_and_valid_state(db) -> None:
    doctor = _user("doctor")
    patient = _user("patient")
    case = _mk_case(doctor, state="DOCTOR_REVIEW")
    body = {"case_id": case.case_id, "idempotency_key": "k", "actor_role": "doctor"}
    assert _client(patient).post("/api/v1/commands/RejectReport", {**body}, format="json").status_code == 403
    assert _client(doctor).post("/api/v1/commands/RejectReport", {"case_id": case.case_id, "idempotency_key": "k"}, format="json").status_code == 400
    other = _mk_case(doctor, state="CREATED")
    assert _client(doctor).post("/api/v1/commands/RejectReport", {"case_id": other.case_id, "idempotency_key": "k", "actor_role": "doctor"}, format="json").status_code == 400


# ----------------------------- RetryFailed -----------------------------

def test_retry_failed_to_created_no_fusion_result(db) -> None:
    user = _user("patient")
    case = _mk_case(user, state="FAILED")
    resp = _client(user).post("/api/v1/commands/RetryFailed", {"case_id": case.case_id, "idempotency_key": "idem-tf-1"}, format="json")
    assert resp.status_code == 200, resp.content
    p = resp.json()
    assert p["state"] == "CREATED" and p["accepted"] is True and p["schema_version"] == SCHEMA_VERSION
    assert p["emitted_events"] == [] and "FUSION_RESULT" not in p["emitted_events"]
    case.refresh_from_db()
    assert case.state == "CREATED"
    _no_pii(resp.content.decode(), user)


def test_retry_failed_requires_failed_state_and_auth(db) -> None:
    user = _user("patient")
    case = _mk_case(user, state="CREATED")
    assert _client(user).post("/api/v1/commands/RetryFailed", {"case_id": case.case_id, "idempotency_key": "k"}, format="json").status_code == 400
    failed = _mk_case(user, state="FAILED")
    assert _client().post("/api/v1/commands/RetryFailed", {"case_id": failed.case_id, "idempotency_key": "k"}, format="json").status_code == 401
    assert _client(user).post("/api/v1/commands/RetryFailed", {"case_id": str(uuid.uuid4()), "idempotency_key": "k"}, format="json").status_code == 404


# ----------------------------- GetReport -----------------------------

def test_get_report_readonly_safe_dto(db) -> None:
    user = _user("patient")
    case = _mk_case(user, state="DOCTOR_REVIEW")
    resp = _client(user).get(f"/api/v1/cases/{case.case_id}/report")
    assert resp.status_code == 200, resp.content
    p = resp.json()
    assert p["schema_version"] == SCHEMA_VERSION and p["case_id"] == case.case_id
    assert p["possible_causes"] == [] and p["findings"] == []  # no invented clinical content
    assert p["partial"] is False and p["warnings"] == [] and p["model_versions"] == []
    assert p["reviewed_by"] == "pending"
    w = p["wording"]
    assert w["possible_causes_label"] == WORDING_POSSIBLE and w["findings_label"] == WORDING_FINDINGS
    assert w["no_diagnosis"] is True and w["doctor_always_in_loop"] is True and w["emergency_samu_190"] is True and w["not_a_medical_device"] is True
    u = p["urgency"]
    assert u["emergency_contact"]["number"] == SAMU and u["emergency_contact"]["police"] == POLICE and u["emergency_contact"]["civil_protection"] == CIVIL
    assert u["emergency_contact"]["reviewed_by"] == "pending" and u["emergency_contact"]["clinician_confirmed"] is False
    assert u["doctor_always_in_loop"] is True
    _no_pii(resp.content.decode(), user)
    # read-only: no mutation
    case.refresh_from_db()
    assert case.state == "DOCTOR_REVIEW"


def test_get_report_object_permission_and_404_and_auth(db) -> None:
    owner = _user("patient")
    other = _user("patient")
    case = _mk_case(owner, state="DOCTOR_REVIEW")
    assert _client(other).get(f"/api/v1/cases/{case.case_id}/report").status_code == 403
    assert _client(owner).get(f"/api/v1/cases/{uuid.uuid4()}/report").status_code == 404
    assert _client().get(f"/api/v1/cases/{case.case_id}/report").status_code == 401
    # admin-ml allowed
    admin = _user("admin-ml")
    assert _client(admin).get(f"/api/v1/cases/{case.case_id}/report").status_code == 200


# ----------------------------- GetDoctorQueue -----------------------------

def test_doctor_queue_only_doctor_review_no_pii(db) -> None:
    doctor = _user("doctor")
    owner = _user("patient")
    _mk_case(owner, state="DOCTOR_REVIEW")
    _mk_case(owner, state="VALIDATED")
    _mk_case(owner, state="CREATED")
    resp = _client(doctor).get("/api/v1/doctor/queue")
    assert resp.status_code == 200, resp.content
    p = resp.json()
    assert p["schema_version"] == SCHEMA_VERSION
    assert all(item["state"] == "DOCTOR_REVIEW" for item in p["items"])
    assert len(p["items"]) == 1
    _no_pii(resp.content.decode(), doctor)
    # no clinical output; safe `no_diagnosis` wording is allowed
    body = resp.content.decode().lower()
    assert "you have" not in body and '"possible_causes":' not in body and '"findings":' not in body
    assert '"no_diagnosis": true' in body or '"no_diagnosis":true' in body


def test_doctor_queue_requires_doctor_or_admin_ml(db) -> None:
    patient = _user("patient")
    assert _client(patient).get("/api/v1/doctor/queue").status_code == 403
    assert _client().get("/api/v1/doctor/queue").status_code == 401
    admin = _user("admin-ml")
    assert _client(admin).get("/api/v1/doctor/queue").status_code == 200


# ----------------------------- GetModels -----------------------------

def test_models_readonly_no_hardcoded(db) -> None:
    user = _user("patient")
    resp = _client(user).get("/api/v1/models")
    assert resp.status_code == 200, resp.content
    p = resp.json()
    assert p["schema_version"] == SCHEMA_VERSION
    assert "model_versions" in p
    # no hard-coded model invented
    assert p.get("no_hardcoded_model", True) is True
    # empty registry -> no active models
    assert p["model_versions"] == []
    _no_pii(resp.content.decode(), user)
    assert _client().get("/api/v1/models").status_code == 401


def test_models_returns_registered_active_adapter(db) -> None:
    from triage.models import ModelRegistry  # noqa: PLC0415

    user = _user("admin-ml")
    ModelRegistry.objects.create(slot="imaging", adapter="some-adapter", version="1.0.0", active=True)
    ModelRegistry.objects.create(slot="imaging", adapter="old", version="0.9.0", active=False)
    ModelRegistry.objects.create(slot="asr", adapter="asr-adapter", version="2.0.0", active=True)
    resp = _client(user).get("/api/v1/models")
    assert resp.status_code == 200
    versions = resp.json()["model_versions"]
    assert {"slot": "imaging", "adapter": "some-adapter", "version": "1.0.0"} in versions
    assert {"slot": "asr", "adapter": "asr-adapter", "version": "2.0.0"} in versions
    assert all(v["adapter"] != "old" for v in versions)


# ----------------------------- no silent drop / outbox atomic -----------------------------

def test_outbox_written_atomically_with_validate_report(db) -> None:
    doctor = _user("doctor")
    case = _mk_case(doctor, state="DOCTOR_REVIEW")
    resp = _client(doctor).post("/api/v1/commands/ValidateReport", {"case_id": case.case_id, "idempotency_key": "k", "actor_role": "doctor", "signature": "opaque-token"}, format="json")
    assert resp.status_code == 200
    from triage.models import AuditRecord, OutboxEvent  # noqa: PLC0415

    assert AuditRecord.objects.filter(case_id=case.case_id, action="ValidateReport").exists()
    assert OutboxEvent.objects.filter(case_id=case.case_id, event_type="DOCTOR_VALIDATED").exists()
