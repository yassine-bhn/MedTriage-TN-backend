"""CQRS command handlers for contract-parity skeleton (Approach A).

Thin; atomic; idempotent; no ML; no clinical invention; no PII; no silent drop;
transactional outbox; `DOCTOR_REVIEW→VALIDATED`; `EMERGENCY→SAMU 190`; `reviewed_by=pending→signed`;
no hard-coded model; no `FUSION_RESULT` in Approach 1. `01-decisions.md` wins.
"""

from __future__ import annotations

import hashlib
import json
import uuid

from django.db import transaction
from django.utils import timezone
from rest_framework.response import Response

from triage.models import (
    COMMAND_SUBMIT_CASE,
    SCHEMA_VERSION,
    AuditRecord,
    Case,
    CaseState,
    CommandRecord,
    ModelRegistry,
    OutboxEvent,
)
from triage.serializers import CommandResultSerializer

# --- allowed transitions (no invented states) -------------------------------
CONFIRM_TRANSCRIPT_SOURCES = frozenset({CaseState.NEEDS_CONFIRMATION.value})
REUPLOAD_IMAGING_SOURCES = frozenset({CaseState.IMAGING_RUNNING.value, CaseState.NEEDS_REUPLOAD.value})
VALIDATE_REPORT_SOURCES = frozenset({CaseState.DOCTOR_REVIEW.value})
REJECT_REPORT_SOURCES = frozenset({CaseState.DOCTOR_REVIEW.value})
RETRY_FAILED_SOURCES = frozenset({CaseState.FAILED.value})

ROLE_DOCTOR = "doctor"
ROLE_ADMIN_ML = "admin-ml"

EVENT_DOCTOR_VALIDATED = OutboxEvent.DOCTOR_VALIDATED
EVENT_FUSION_RESULT = OutboxEvent.FUSION_RESULT


def canonical_payload(data: dict) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def payload_hash(data: dict) -> str:
    return hashlib.sha256(canonical_payload(data).encode("utf-8")).hexdigest()


def new_correlation_id() -> str:
    return uuid.uuid4().hex


def model_versions() -> list[dict[str, str]]:
    """Read-only active model adapters; nothing hard-coded; no placeholder; no PII; no model picked."""
    return [
        {"slot": m.slot, "adapter": m.adapter, "version": m.version}
        for m in ModelRegistry.objects.filter(active=True).order_by("slot", "adapter", "version")
    ]


def _command_result(
    *,
    command: str,
    case_id: str,
    state: str,
    idempotency_key: str,
    correlation_id: str,
    emitted_events: list[str] | None = None,
) -> dict:
    return CommandResultSerializer(
        {
            "schema_version": SCHEMA_VERSION,
            "case_id": case_id,
            "state": state,
            "accepted": True,
            "correlation_id": correlation_id,
            "idempotency_key": idempotency_key,
            "model_versions": [],  # conservative; no model output in this slice
            "emitted_events": emitted_events or [],
        }
    ).data


def _conflict(detail: str) -> Response:
    return Response({"detail": detail}, status=400)


def _audit(*, case_id: str, actor_id: str, actor_role: str, action: str, correlation_id: str, idempotency_key: str, state_before: str | None, state_after: str) -> None:
    AuditRecord.objects.create(
        case_id=case_id,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        version=SCHEMA_VERSION,
        schema_version=SCHEMA_VERSION,
        model_versions=[],
        correlation_id=correlation_id,
        idempotency_key=idempotency_key,
        state_before=state_before,
        state_after=state_after,
    )


def _emit_doctor_validated(*, case_id: str, correlation_id: str, idempotency_key: str, reviewed_by: str, actor_id: str, actor_role: str = ROLE_DOCTOR) -> None:
    """Transactional outbox; big data; schema-valid `DOCTOR_VALIDATED`; no model; no silent drop + DLQ `needs-human`; no PII; no clinical."""
    OutboxEvent.objects.create(
        event_type=EVENT_DOCTOR_VALIDATED,
        schema_version=SCHEMA_VERSION,
        case_id=case_id,
        correlation_id=correlation_id,
        idempotency_key=idempotency_key,
        payload={
            "schema_version": SCHEMA_VERSION,
            "event_id": new_correlation_id(),
            "event_type": EVENT_DOCTOR_VALIDATED,
            "case_id": case_id,
            "occurred_at": timezone.now().isoformat(),
            "correlation_id": correlation_id,
            "idempotency_key": idempotency_key,
            "state": CaseState.VALIDATED.value,
            "actor_id": actor_id,  # pseudonymous; no real name; no PII
            "actor_role": actor_role,  # const doctor
            "reviewed_by": reviewed_by,  # pseudonymous real doctor; `pending→signed`; no fabricated
            "model_versions": [],  # no model picked; no hard-coded model; no placeholder
            "no_diagnosis": True,
            "no_pii": True,
            "wording": {
                "possible_causes_label": "possible causes to discuss with a doctor",
                "findings_label": "findings for the doctor to review",
                "no_diagnosis": True,
                "doctor_always_in_loop": True,
                "emergency_samu_190": True,
            },
            # no transcript; no raw audio/image; no PII; no clinical invention; no `FUSION_RESULT`
        },
    )


def _replay(existing: CommandRecord, *, command: str) -> Response:
    emitted = [EVENT_DOCTOR_VALIDATED] if command == "ValidateReport" else []
    return Response(
        _command_result(
            command=command,
            case_id=existing.case_id,
            state=existing.result_state,
            idempotency_key=existing.idempotency_key,
            correlation_id=existing.correlation_id,
            emitted_events=emitted,
        ),
        status=200,
    )


def _record_command(*, case: Case, command: str, idempotency_key: str, canonical_request: dict, correlation_id: str, result_state: str, owner_user) -> None:
    CommandRecord.objects.create(
        case_id=case.case_id,
        command=command,
        idempotency_key=idempotency_key,
        canonical_payload_hash=payload_hash(canonical_request),
        correlation_id=correlation_id,
        owner_user=owner_user,
        result_state=result_state,
    )


def _check_idempotency(*, case: Case, command: str, idempotency_key: str, canonical_request: dict, owner_user) -> Response | None:
    """Return replay Response if same key+request; 400 if conflict; None if new. Same key same canonical request."""
    existing = CommandRecord.objects.select_for_update().filter(
        owner_user=owner_user, command=command, case_id=case.case_id, idempotency_key=idempotency_key
    ).first()
    if existing is None:
        return None
    if existing.canonical_payload_hash != payload_hash(canonical_request):
        return _conflict("Idempotency conflict; same key must have same canonical request.")
    return _replay(existing, command=command)


def _get_case(case_id: str) -> Case | None:
    return Case.objects.select_for_update().filter(case_id=case_id).first()


def _user_role(user) -> str:
    return getattr(user, "role", None) or ""


def _actor_id(user) -> str:
    return str(getattr(user, "pk", ""))


# ----------------------------- commands -----------------------------

def confirm_transcript(*, case_id: str, idempotency_key: str, confirmed: bool, transcript: str | None, user) -> Response:
    """`ConfirmTranscript`; `NEEDS_CONFIRMATION→TRIAGE_RUNNING` on confirmed; no silent transcript; no PII events."""
    command = "ConfirmTranscript"
    actor_role = _user_role(user)
    with transaction.atomic():
        case = _get_case(case_id)
        if case is None:
            return Response({"detail": "Not found."}, status=404)
        # object ownership / no role elevation: must own case or admin-ml
        if case.owner_user_id != getattr(user, "pk", None) and actor_role != ROLE_ADMIN_ML:
            return Response({"detail": "Object permission denied."}, status=403)
        canonical_request = {
            "command": command,
            "case_id": case_id,
            "idempotency_key": idempotency_key,
            "confirmed": bool(confirmed),
            "transcript": transcript or "",
            "actor_id": _actor_id(user),
        }
        replay_or_conflict = _check_idempotency(case=case, command=command, idempotency_key=idempotency_key, canonical_request=canonical_request, owner_user=user)
        if replay_or_conflict is not None:
            return replay_or_conflict
        if case.state not in CONFIRM_TRANSCRIPT_SOURCES:
            return _conflict(f"Invalid state {case.state}; {command} requires NEEDS_CONFIRMATION.")
        before = case.state
        if confirmed and transcript is not None:
            case.transcript = transcript  # stored pseudonymously; no PII in logs/events; no silent transcript; confirmed=false no store
        if confirmed:
            case.state = CaseState.TRIAGE_RUNNING.value
        case.save(update_fields=["transcript", "state", "updated_at"])
        correlation_id = new_correlation_id()
        _audit(case_id=case.case_id, actor_id=_actor_id(user), actor_role=actor_role, action=command, correlation_id=correlation_id, idempotency_key=idempotency_key, state_before=before, state_after=case.state)
        _record_command(case=case, command=command, idempotency_key=idempotency_key, canonical_request=canonical_request, correlation_id=correlation_id, result_state=case.state, owner_user=user)
    return Response(_command_result(command=command, case_id=case.case_id, state=case.state, idempotency_key=idempotency_key, correlation_id=correlation_id), status=200)


def reupload_imaging(*, case_id: str, idempotency_key: str, reason: str | None, user) -> Response:
    """`ReuploadImaging`; `→NEEDS_REUPLOAD`; no patient image; no hard-coded model; imaging failure partial."""
    command = "ReuploadImaging"
    actor_role = _user_role(user)
    with transaction.atomic():
        case = _get_case(case_id)
        if case is None:
            return Response({"detail": "Not found."}, status=404)
        if case.owner_user_id != getattr(user, "pk", None) and actor_role != ROLE_ADMIN_ML:
            return Response({"detail": "Object permission denied."}, status=403)
        canonical_request = {"command": command, "case_id": case_id, "idempotency_key": idempotency_key, "reason": reason or "", "actor_id": _actor_id(user)}
        replay_or_conflict = _check_idempotency(case=case, command=command, idempotency_key=idempotency_key, canonical_request=canonical_request, owner_user=user)
        if replay_or_conflict is not None:
            return replay_or_conflict
        if case.state not in REUPLOAD_IMAGING_SOURCES:
            return _conflict(f"Invalid state {case.state}; {command} requires IMAGING_RUNNING or NEEDS_REUPLOAD.")
        before = case.state
        case.state = CaseState.NEEDS_REUPLOAD.value
        case.save(update_fields=["state", "updated_at"])
        correlation_id = new_correlation_id()
        _audit(case_id=case.case_id, actor_id=_actor_id(user), actor_role=actor_role, action=command, correlation_id=correlation_id, idempotency_key=idempotency_key, state_before=before, state_after=case.state)
        _record_command(case=case, command=command, idempotency_key=idempotency_key, canonical_request=canonical_request, correlation_id=correlation_id, result_state=case.state, owner_user=user)
    return Response(_command_result(command=command, case_id=case.case_id, state=case.state, idempotency_key=idempotency_key, correlation_id=correlation_id), status=200)


def validate_report(
    *,
    case_id: str,
    idempotency_key: str,
    actor_role: str,
    actor_id: str | None,
    signature: str | None,
    reviewed_by: str | None,
    final_label: str | None,
    user,
) -> Response:
    """`ValidateReport`; `DOCTOR_REVIEW→VALIDATED`; doctor-only; signed `reviewed_by`; no auto-validate; emits `DOCTOR_VALIDATED`."""
    command = "ValidateReport"
    user_role = _user_role(user)
    with transaction.atomic():
        case = _get_case(case_id)
        if case is None:
            return Response({"detail": "Not found."}, status=404)
        # `DOCTOR_REVIEW→VALIDATED` requires real doctor; `actor_role` const doctor; no admin-ml; no role elevation; no auto-validate.
        if user_role != ROLE_DOCTOR or actor_role != ROLE_DOCTOR:
            return Response({"detail": "DOCTOR_REVIEW→VALIDATED requires authenticated doctor; actor_role=doctor; no admin-ml."}, status=403)
        if actor_role != user_role:
            return _conflict("actor_role must match authenticated role; no role elevation.")
        # R2: `reviewed_by` server-derived pseudonymous doctor; `pending→signed`; no caller-chosen identity; no role elevation.
        if actor_id is not None and actor_id.strip() != _actor_id(user):
            return Response({"detail": "actor_id must match authenticated pseudonymous doctor; no role elevation."}, status=403)
        if reviewed_by is not None and reviewed_by.strip() not in ("", _actor_id(user)):
            return _conflict("reviewed_by is server-derived pseudonymous doctor; not caller-chosen; `pending→signed`.")
        if reviewed_by is not None and reviewed_by.strip() == "pending":
            return _conflict("reviewed_by=pending cannot be signed manually; server derives real doctor.")
        # no VALIDATED without non-empty opaque `signature`; no fabricated signature; no clinical verification; no PII.
        if signature is None or not signature.strip():
            return _conflict("ValidateReport requires non-empty opaque signature; no fabricated signature; DOCTOR_REVIEW→VALIDATED.")
        canonical_request = {
            "command": command,
            "case_id": case_id,
            "idempotency_key": idempotency_key,
            "actor_role": actor_role,
            "actor_id": _actor_id(user),
            "signature": signature.strip(),
            "reviewed_by": _actor_id(user),
            "final_label": final_label or "",
            "auth_actor_id": _actor_id(user),
        }
        replay_or_conflict = _check_idempotency(case=case, command=command, idempotency_key=idempotency_key, canonical_request=canonical_request, owner_user=user)
        if replay_or_conflict is not None:
            return replay_or_conflict
        if case.state not in VALIDATE_REPORT_SOURCES:
            return _conflict(f"Invalid state {case.state}; {command} requires DOCTOR_REVIEW.")
        before = case.state
        signed_reviewed_by = _actor_id(user)  # server-derived pseudonymous real doctor; `pending→signed`; no real name; no PII; no fabricated
        case.state = CaseState.VALIDATED.value
        case.reviewed_by = signed_reviewed_by
        case.signature = signature.strip()  # opaque token; not cryptographically verified; no PII; no fabricated; no clinical
        case.final_label = final_label or ""  # doctor's label; not system diagnosis; no invented clinical content
        case.save(update_fields=["state", "reviewed_by", "signature", "final_label", "updated_at"])
        correlation_id = new_correlation_id()
        _audit(case_id=case.case_id, actor_id=_actor_id(user), actor_role=user_role, action=command, correlation_id=correlation_id, idempotency_key=idempotency_key, state_before=before, state_after=case.state)
        _emit_doctor_validated(case_id=case.case_id, correlation_id=correlation_id, idempotency_key=idempotency_key, reviewed_by=signed_reviewed_by, actor_id=_actor_id(user), actor_role=ROLE_DOCTOR)
        _record_command(case=case, command=command, idempotency_key=idempotency_key, canonical_request=canonical_request, correlation_id=correlation_id, result_state=case.state, owner_user=user)
    return Response(
        _command_result(command=command, case_id=case.case_id, state=case.state, idempotency_key=idempotency_key, correlation_id=correlation_id, emitted_events=[EVENT_DOCTOR_VALIDATED]),
        status=200,
    )


def reject_report(*, case_id: str, idempotency_key: str, actor_role: str, actor_id: str | None, reason: str | None, user) -> Response:
    """`RejectReport`; `DOCTOR_REVIEW`; not `VALIDATED`; no system diagnosis; no invented clinical content; audited."""
    command = "RejectReport"
    user_role = _user_role(user)
    with transaction.atomic():
        case = _get_case(case_id)
        if case is None:
            return Response({"detail": "Not found."}, status=404)
        # RejectReport requires real doctor; `actor_role` const doctor; no admin-ml; no role elevation; no auto-validate.
        if user_role != ROLE_DOCTOR or actor_role != ROLE_DOCTOR:
            return Response({"detail": "RejectReport requires authenticated doctor; actor_role=doctor; no admin-ml."}, status=403)
        if actor_role != user_role:
            return _conflict("actor_role must match authenticated role; no role elevation.")
        canonical_request = {"command": command, "case_id": case_id, "idempotency_key": idempotency_key, "actor_role": actor_role, "actor_id": actor_id or _actor_id(user), "reason": reason or "", "auth_actor_id": _actor_id(user)}
        replay_or_conflict = _check_idempotency(case=case, command=command, idempotency_key=idempotency_key, canonical_request=canonical_request, owner_user=user)
        if replay_or_conflict is not None:
            return replay_or_conflict
        if case.state not in REJECT_REPORT_SOURCES:
            return _conflict(f"Invalid state {case.state}; {command} requires DOCTOR_REVIEW.")
        before = case.state
        case.state = CaseState.DOCTOR_REVIEW.value  # not VALIDATED
        case.save(update_fields=["state", "updated_at"])
        correlation_id = new_correlation_id()
        _audit(case_id=case.case_id, actor_id=_actor_id(user), actor_role=user_role, action=command, correlation_id=correlation_id, idempotency_key=idempotency_key, state_before=before, state_after=case.state)
        _record_command(case=case, command=command, idempotency_key=idempotency_key, canonical_request=canonical_request, correlation_id=correlation_id, result_state=case.state, owner_user=user)
    return Response(_command_result(command=command, case_id=case.case_id, state=case.state, idempotency_key=idempotency_key, correlation_id=correlation_id), status=200)


def retry_failed(*, case_id: str, idempotency_key: str, user) -> Response:
    """`RetryFailed`; `FAILED→CREATED`; manual; ordered re-run seam; no silent close; no `FUSION_RESULT` Approach 1."""
    command = "RetryFailed"
    actor_role = _user_role(user)
    with transaction.atomic():
        case = _get_case(case_id)
        if case is None:
            return Response({"detail": "Not found."}, status=404)
        if case.owner_user_id != getattr(user, "pk", None) and actor_role != ROLE_ADMIN_ML:
            return Response({"detail": "Object permission denied."}, status=403)
        canonical_request = {"command": command, "case_id": case_id, "idempotency_key": idempotency_key, "actor_id": _actor_id(user)}
        replay_or_conflict = _check_idempotency(case=case, command=command, idempotency_key=idempotency_key, canonical_request=canonical_request, owner_user=user)
        if replay_or_conflict is not None:
            return replay_or_conflict
        if case.state not in RETRY_FAILED_SOURCES:
            return _conflict(f"Invalid state {case.state}; {command} requires FAILED.")
        before = case.state
        case.state = CaseState.CREATED.value
        case.save(update_fields=["state", "updated_at"])
        correlation_id = new_correlation_id()
        _audit(case_id=case.case_id, actor_id=_actor_id(user), actor_role=actor_role, action=command, correlation_id=correlation_id, idempotency_key=idempotency_key, state_before=before, state_after=case.state)
        _record_command(case=case, command=command, idempotency_key=idempotency_key, canonical_request=canonical_request, correlation_id=correlation_id, result_state=case.state, owner_user=user)
    return Response(_command_result(command=command, case_id=case.case_id, state=case.state, idempotency_key=idempotency_key, correlation_id=correlation_id), status=200)


COMMAND_SUBMIT_CASE_NAME = COMMAND_SUBMIT_CASE
