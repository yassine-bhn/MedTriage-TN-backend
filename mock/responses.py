"""Canned synthetic contract-mock responses (no real data; no PII; no secrets; no hard-coded model).

proposal; not a medical device; no diagnosis; `01-decisions.md` wins.
wording "possible causes to discuss with a doctor"/"findings for the doctor to review";
always urgency + emergency SAMU 190; doctor always in the loop; DOCTOR_REVIEW→VALIDATED; EMERGENCY→SAMU 190.
`imaging` slot fixed; other slots `TBD`; adapter `mock`; version `TBD`; `model_versions`; `schema_version`.
`reviewed_by: pending`. no silent drop + DLQ `needs-human`.
"""

from __future__ import annotations

from typing import Any

SCHEMA_VERSION = "1.0.0"

# synthetic pseudonymous identifiers only; no PII; no real person names
SYNTHETIC_CASE_ID = "case-synthetic-0001"
SYNTHETIC_ACTOR_ID = "actor-synthetic-doctor-0001"

# no hard-coded model; mock adapter; `imaging` slot fixed; other slots `TBD`; version `TBD`
MOCK_MODEL_VERSIONS: list[dict[str, str]] = [
    {"slot": "imaging", "adapter": "mock", "version": "TBD"},
]

WORDING: dict[str, Any] = {
    "possible_causes_label": "possible causes to discuss with a doctor",
    "findings_label": "findings for the doctor to review",
    "no_diagnosis": True,
    "doctor_always_in_loop": True,
    "emergency_samu_190": True,
    "not_a_medical_device": True,
}

SAMU_EMERGENCY_CONTACT: dict[str, Any] = {
    "service": "SAMU",
    "number": "190",
    "configurable": True,
    "clinician_confirmed": False,  # `needs-human`; not invented
    "reviewed_by": "pending",  # `pending→signed`
    "police": "197",
    "civil_protection": "198",
}

URGENCY: dict[str, Any] = {
    "emergency": False,
    "urgency_label": "ROUTINE",
    "emergency_contact": SAMU_EMERGENCY_CONTACT,
    "doctor_always_in_loop": True,
    "wording": WORDING,
}

EMERGENCY_URGENCY: dict[str, Any] = {
    **URGENCY,
    "emergency": True,
    "urgency_label": "EMERGENCY",  # `EMERGENCY→SAMU 190`
}

CASE_STATES = [
    "CREATED", "INPUT_READY", "ASR_RUNNING", "NEEDS_CONFIRMATION", "TRIAGE_RUNNING", "IMAGING_RUNNING",
    "NEEDS_REUPLOAD", "EMERGENCY", "REPORT_PENDING", "REPORT_READY", "DOCTOR_REVIEW", "VALIDATED", "FAILED",
]

COMMANDS = ["SubmitCase", "ConfirmTranscript", "ReuploadImaging", "ValidateReport", "RejectReport", "RetryFailed"]

_EMITTED = {
    "ValidateReport": ["DOCTOR_VALIDATED"],
    "RetryFailed": ["FUSION_RESULT"],
}


def command_result(command: str, case_id: str, idempotency_key: str, state: str = "REPORT_READY") -> dict[str, Any]:
    """CQRS CommandResult; schema-valid; no PII; no diagnosis; `model_versions`; `schema_version`; synthetic."""
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id or SYNTHETIC_CASE_ID,
        "state": state if state in CASE_STATES else "REPORT_READY",
        "accepted": True,
        "correlation_id": "corr-synthetic-0001",
        "idempotency_key": idempotency_key or f"synthetic-{command}-0001",
        "model_versions": MOCK_MODEL_VERSIONS,
    }
    emitted = _EMITTED.get(command)
    if emitted:
        result["emitted_events"] = emitted
    return result


def case_dto(case_id: str) -> dict[str, Any]:
    """Read-only CaseDTO; no PII; no diagnosis; always urgency + SAMU 190; `model_versions`; `schema_version`."""
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id or SYNTHETIC_CASE_ID,
        "state": "DOCTOR_REVIEW",
        "urgency": URGENCY,
        "model_versions": MOCK_MODEL_VERSIONS,
        "created_at": "2026-11-30T00:00:00Z",
        "updated_at": "2026-11-30T00:00:00Z",
        "partial": False,
    }


def report_dto(case_id: str) -> dict[str, Any]:
    """Read-only ReportDTO; NOT a diagnosis; possible causes/findings wording; always urgency + SAMU 190; no PII."""
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id or SYNTHETIC_CASE_ID,
        "state": "DOCTOR_REVIEW",
        "urgency": URGENCY,
        "wording": WORDING,
        "possible_causes": [],  # possible causes to discuss with a doctor; no invented clinical content; synthetic
        "findings": [],  # findings for the doctor to review; no invented clinical content; synthetic
        "partial": False,
        "warnings": [],
        "model_versions": MOCK_MODEL_VERSIONS,
        "reviewed_by": "pending",  # `pending→signed`; pseudonymous; no PII
    }


def doctor_queue_dto() -> dict[str, Any]:
    """Read-only doctor queue; no PII; no diagnosis; `schema_version`."""
    return {
        "schema_version": SCHEMA_VERSION,
        "items": [
            {
                "case_id": SYNTHETIC_CASE_ID,
                "state": "DOCTOR_REVIEW",
                "urgency": URGENCY,
                "model_versions": MOCK_MODEL_VERSIONS,
            }
        ],
    }


def model_versions_dto() -> dict[str, Any]:
    """Read-only `model_versions`; no hard-coded model; `imaging` fixed; other slots `TBD`; `schema_version`."""
    return {
        "schema_version": SCHEMA_VERSION,
        "model_versions": MOCK_MODEL_VERSIONS,
        "imaging_slot": "imaging",
        "no_hardcoded_model": True,
    }
