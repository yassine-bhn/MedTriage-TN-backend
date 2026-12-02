"""Contract tests for the frozen OpenAPI source-of-truth + contract mock (no PII).

MedTriage-TN: proposal; not a medical device; no diagnosis; no clinical/legal claims;
wording "possible causes to discuss with a doctor" / "findings for the doctor to review"; never states a diagnosis;
always urgency + emergency SAMU 190 (configurable; clinician-confirmed; police 197; civil protection 198);
no prescriptions/dosages v1; doctor always in loop; DOCTOR_REVIEW→VALIDATED; EMERGENCY→SAMU 190;
no real patient data; synthetic only; no PII in events/logs; no secrets; no raw audio/patient images; pseudonymous;
no hard-coded model; adapter+registry active version; `imaging` slot fixed; other slots `TBD`; `model_versions`;
`schema_version`; JWT; roles patient/doctor/admin-ml; CQRS commands + read-only DTO projections;
13 persisted states (`01-decisions.md` wins; '14-state' conflict `needs-human`; no invented 14th);
events FUSION_RESULT / DOCTOR_VALIDATED; no silent drop + DLQ `needs-human`; not legal advice; `proposal`.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
import referencing
import yaml
from jsonschema import Draft202012Validator
from referencing.jsonschema import DRAFT202012

BACKEND_DIR = Path(__file__).resolve().parents[2]
CONTRACT_PATH = BACKEND_DIR / "contracts" / "openapi" / "medtriage.openapi.yaml"
MOCK_DIR = BACKEND_DIR / "mock"

CONTRACT_URI = "https://medtriage.local/openapi.json"

# `01-decisions.md` §3.8 — exactly these 13 listed states; no invented 14th. Conflict '14-state' `needs-human`.
CASE_STATES: list[str] = [
    "CREATED",
    "INPUT_READY",
    "ASR_RUNNING",
    "NEEDS_CONFIRMATION",
    "TRIAGE_RUNNING",
    "IMAGING_RUNNING",
    "NEEDS_REUPLOAD",
    "EMERGENCY",
    "REPORT_PENDING",
    "REPORT_READY",
    "DOCTOR_REVIEW",
    "VALIDATED",
    "FAILED",
]

COMMANDS: list[str] = [
    "SubmitCase",
    "ConfirmTranscript",
    "ReuploadImaging",
    "ValidateReport",
    "RejectReport",
    "RetryFailed",
]

ROLES: list[str] = ["patient", "doctor", "admin-ml"]

# wording invariants
ALLOWED_POSSIBLE_CAUSES = "possible causes to discuss with a doctor"
ALLOWED_FINDINGS = "findings for the doctor to review"
FORBIDDEN_DIAGNOSIS_PATTERNS = [
    r"\byou have\b",
    r"\byou are diagnosed\b",
    r"\bdiagnos(is|ed|es)\s+(is|that|with)\b",
    r"\bdiagnosis\s*:\s*\w",
    r"\byou've got\b",
    r"\bconfirmed diagnosis\b",
]

# no hard-coded model name/version anywhere in contract + mock
HARDCODED_MODEL_TOKENS = [
    r"\bgpt-?\d\b", r"\bgpt-4\b", r"\bgpt4\b", r"\bopenai\b", r"\banthropic\b", r"\bclaude\b",
    r"\bllama\b", r"\bmistral\b", r"\bmixtral\b", r"\bgemini\b", r"\bpalm\b", r"\bgemma\b",
    r"\bqwen\b", r"\bwhisper\b", r"\bwav2vec\b", r"\bhubert\b",
    r"\bdensenet\b", r"\befficientnet\b", r"\bmobilenet\b", r"\bresnet\b", r"\btorchxrayvision\b",
    r"\brad-dino\b", r"\binception\b", r"\b\bvit\b\b", r"\bnllb\b", r"\bmbart\b",
    r"\b\d+\.\d+\.\d+.*model\b",
]

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _load_contract() -> dict[str, Any]:
    assert CONTRACT_PATH.exists(), f"missing frozen contract {CONTRACT_PATH}"
    doc = yaml.safe_load(CONTRACT_PATH.read_text(encoding="utf-8"))
    assert isinstance(doc, dict), "OpenAPI root must be a mapping"
    return doc


def _contract_text() -> str:
    return CONTRACT_PATH.read_text(encoding="utf-8")


def _registry(doc: dict[str, Any]) -> referencing.Registry:
    resource = referencing.Resource(contents=doc, specification=DRAFT202012)
    return referencing.Registry().with_resource(CONTRACT_URI, resource)


def _component_validator(doc: dict[str, Any], component: str) -> Draft202012Validator:
    return Draft202012Validator(
        {"$ref": f"{CONTRACT_URI}#/components/schemas/{component}"},
        registry=_registry(doc),
    )


def _mock_text() -> str:
    parts: list[str] = []
    for p in sorted(MOCK_DIR.rglob("*")):
        if p.is_file() and p.suffix in {".py", ".json", ".yaml", ".yml"}:
            parts.append(p.read_text(encoding="utf-8"))
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Frozen contract structure
# ---------------------------------------------------------------------------


def test_contract_file_exists_and_is_frozen_openapi() -> None:
    doc = _load_contract()
    assert str(doc["openapi"]).startswith("3."), f"OpenAPI 3.x required, got {doc['openapi']!r}"
    assert doc.get("info", {}).get("version"), "info.version required"
    assert "paths" in doc and doc["paths"], "frozen contract must declare paths"
    assert "components" in doc and doc["components"].get("schemas"), "components.schemas required"


def test_schema_version_present() -> None:
    doc = _load_contract()
    sv = doc.get("schema_version") or doc.get("x-schema-version") or doc.get("info", {}).get("schema_version")
    assert sv, "contract `schema_version` required"
    text = _contract_text()
    assert "schema_version" in text
    # `schema_version` also present on schemas / responses for forward-compatible events
    schemas = doc["components"]["schemas"]
    assert any("schema_version" in (s.get("properties") or {}) for s in schemas.values() if isinstance(s, dict))


def test_jwt_security_scheme() -> None:
    doc = _load_contract()
    schemes = doc["components"]["securitySchemes"]
    jwt = [s for s in schemes.values() if isinstance(s, dict) and s.get("type") == "http"]
    assert jwt, "JWT http bearer security scheme required"
    bearer = [s for s in jwt if s.get("scheme") == "bearer"]
    assert bearer, "scheme must be `bearer`"
    assert any(str(s.get("bearerFormat", "")).upper() == "JWT" for s in bearer), "bearerFormat JWT required"
    # global security requires authentication
    assert doc.get("security"), "global security required"


def test_roles_patient_doctor_admin_ml() -> None:
    doc = _load_contract()
    schemas = doc["components"]["schemas"]
    assert "Role" in schemas, "Role schema required"
    role_enum = schemas["Role"].get("enum", [])
    assert role_enum == ROLES, f"roles must be {ROLES}, got {role_enum}"
    text = _contract_text()
    for r in ROLES:
        assert r in text


def test_case_state_machine_exactly_13_listed_states() -> None:
    doc = _load_contract()
    schemas = doc["components"]["schemas"]
    assert "CaseState" in schemas, "CaseState schema required"
    states = schemas["CaseState"].get("enum", [])
    assert states == CASE_STATES, f"exactly the 13 listed states in order, got {states}"
    assert len(states) == 13, f"13 states, got {len(states)}"


def test_no_invented_14th_state_and_conflict_needs_human() -> None:
    doc = _load_contract()
    states = doc["components"]["schemas"]["CaseState"]["enum"]
    assert len(states) == 13
    assert states == CASE_STATES
    # no invented 14th; document conflict + needs-human
    text = _contract_text().lower()
    assert "needs-human" in text
    assert "14" in _contract_text()  # '14-state' conflict recorded
    # no obvious invented 14th state token
    for bad in ["READY_FOR_TRIAGE", "PENDING_REVIEW", "CLOSED", "CANCELLED", "ARCHIVED", "COMPLETED"]:
        assert bad not in states, f"invented state {bad}"
    # required safety transitions
    joined = _contract_text()
    assert re.search(r"DOCTOR_REVIEW\s*(->|→)\s*VALIDATED", joined), "DOCTOR_REVIEW→VALIDATED required"
    assert re.search(r"EMERGENCY\s*(->|→)\s*SAMU\s*190", joined), "EMERGENCY→SAMU 190 required"


# ---------------------------------------------------------------------------
# CQRS commands + read-only DTO projections
# ---------------------------------------------------------------------------


def test_commands_present_and_are_mutations() -> None:
    doc = _load_contract()
    schemas = doc["components"]["schemas"]
    paths = doc["paths"]
    text = _contract_text()
    for cmd in COMMANDS:
        assert cmd in schemas, f"command schema {cmd} required"
        assert cmd in text
        # operationId matches command name; POST mutation
        found = False
        for path, item in paths.items():
            post = (item or {}).get("post")
            if post and post.get("operationId") == cmd:
                found = True
                assert "requestBody" in post, f"{cmd} must accept a request body"
        assert found, f"POST operation operationId={cmd} required"
    assert len(COMMANDS) == 6


def test_commands_have_no_pii_fields() -> None:
    doc = _load_contract()
    schemas = doc["components"]["schemas"]
    for cmd in COMMANDS:
        props = schemas[cmd].get("properties", {})
        assert not (set(k.lower() for k in props) & _PII_FIELD_NAMES), f"PII field in {cmd}: {sorted(props)}"


def test_queries_read_only_dtos() -> None:
    doc = _load_contract()
    paths = doc["paths"]
    get_ops = 0
    for item in paths.values():
        get = (item or {}).get("get")
        if not get:
            continue
        get_ops += 1
        assert "requestBody" not in get, "queries are read-only; no request body on GET"
    assert get_ops >= 1, "at least one read-only query projection required"
    schemas = doc["components"]["schemas"]
    # read-only DTOs present
    assert any(name.endswith("DTO") for name in schemas), "read-only DTO projections required"


def test_model_versions_and_imaging_slot_no_hardcoded_model() -> None:
    doc = _load_contract()
    schemas = doc["components"]["schemas"]
    assert "ModelVersion" in schemas or "ModelVersions" in schemas
    mv = schemas.get("ModelVersion", {})
    props = mv.get("properties", {})
    assert {"slot", "adapter", "version"}.issubset(props.keys()), "model_versions need slot/adapter/version"
    text = _contract_text()
    assert "model_versions" in text
    # `imaging` slot name fixed
    assert re.search(r"\bimaging\b", text)
    # other slot names TBD
    assert "TBD" in text
    # no hard-coded model name/version anywhere in contract + mock
    haystack = (_contract_text() + "\n" + _mock_text()).lower()
    for pat in HARDCODED_MODEL_TOKENS:
        assert not re.search(pat, haystack, re.IGNORECASE), f"hard-coded model token matched {pat!r}"


# ---------------------------------------------------------------------------
# Safety / no-diagnosis / always urgency + SAMU 190
# ---------------------------------------------------------------------------


def test_no_clinical_diagnosis_wording() -> None:
    haystack = (_contract_text() + "\n" + _mock_text()).lower()
    assert ALLOWED_POSSIBLE_CAUSES in haystack or "possible causes" in haystack
    assert ALLOWED_FINDINGS in haystack or "findings for the doctor to review" in haystack
    for pat in FORBIDDEN_DIAGNOSIS_PATTERNS:
        assert not re.search(pat, haystack), f"forbidden diagnosis wording matched {pat!r}"
    assert "not a medical device" in haystack
    assert "proposal" in haystack


def test_always_urgency_and_emergency_samu_190() -> None:
    text = _contract_text()
    low = text.lower()
    assert "urgency" in low, "urgency must always be shown"
    assert "SAMU 190" in text, "emergency SAMU 190 must always be shown"
    assert "190" in text
    assert "configurable" in low
    assert "clinician" in low  # clinician-confirmed; not invented
    # always-urgency components in schemas
    doc = _load_contract()
    schemas = doc["components"]["schemas"]
    assert "Urgency" in schemas
    urg = schemas["Urgency"]
    assert "emergency_contact" in urg.get("properties", {}) or "emergency" in urg.get("properties", {})
    # urgency always present on reports/events
    report = schemas.get("ReportDTO", {})
    assert "urgency" in report.get("required", []) or "urgency" in report.get("properties", {})


def test_doctor_always_in_loop_and_no_prescriptions() -> None:
    low = _contract_text().lower()
    assert "doctor always in loop" in low or "doctor always in the loop" in low or "doctor always-in-loop" in low
    assert "no prescriptions" in low or "no prescription" in low or "prescriptions/dosages v1" in low
    assert "dosage" in low or "dosages" in low or "no prescriptions/dosages v1" in low


def test_events_referenced_and_schema_version() -> None:
    text = _contract_text()
    assert "FUSION_RESULT" in text
    assert "DOCTOR_VALIDATED" in text
    assert "schema_version" in text


def test_no_silent_drop_and_dlq_needs_human() -> None:
    low = (_contract_text() + "\n" + _mock_text()).lower()
    assert "dlq" in low or "dead-letter" in low or "dead letter" in low, "DLQ required"
    assert "no silent drop" in low or "no silent-drop" in low or "no silently drop" in low
    assert "needs-human" in low


# ---------------------------------------------------------------------------
# no PII anywhere in contract
# ---------------------------------------------------------------------------

_PII_FIELD_NAMES = {
    "email", "e_mail", "mail", "email_address",
    "phone", "telephone", "phone_number", "mobile", "mobile_number", "cell", "fax",
    "name", "full_name", "first_name", "last_name", "given_name", "family_name", "surname",
    "patient_name", "user_name", "username", "actor_name", "doctor_name",
    "address", "street", "street_address", "address_line_1", "address_line_2", "city", "postal_code", "zip", "zip_code", "postcode",
    "date_of_birth", "dob", "birth_date", "birthdate", "birth",
    "national_id", "id_number", "identity_number", "ssn", "social_security_number", "cin",
    "mrn", "medical_record_number", "patient_id", "patient_identifier", "insurance_number", "insurance_id", "policy_number", "tax_id",
    "passport", "passport_number", "driver_license", "drivers_license",
    "ip", "ip_address", "ipv4", "ipv6", "mac_address", "device_id", "geolocation", "gps", "latitude", "longitude", "location",
    "raw_audio", "audio", "audio_path", "audio_file", "audio_url", "voice", "voice_recording", "recording", "speech", "waveform",
    "image", "patient_image", "image_path", "image_url", "photo", "picture", "dicom", "dicom_path", "dicom_file", "nifti",
    "file_path", "filename", "file_name", "path",
    "secret", "secret_key", "password", "token", "access_token", "refresh_token", "api_key", "apikey",
}


def test_no_pii_fields_in_contract_schemas() -> None:
    doc = _load_contract()
    schemas = doc["components"]["schemas"]
    for schema_name, schema in schemas.items():
        props = (schema or {}).get("properties", {})
        for key in props:
            assert key.lower() not in _PII_FIELD_NAMES, f"PII field `{key}` in schema {schema_name}"
    # no PII in raw contract text (email pattern)
    assert not EMAIL_RE.search(_contract_text()), "email-like PII in contract"


# ---------------------------------------------------------------------------
# Contract tests vs mock server
# ---------------------------------------------------------------------------


def _http(method: str, url: str, *, token: str | None, body: dict | None = None) -> tuple[int, dict]:
    data = None
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as resp:  # noqa: S310 (local synthetic mock)
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        payload = e.read().decode("utf-8") or "{}"
        try:
            return e.code, json.loads(payload)
        except json.JSONDecodeError:
            return e.code, {}


def test_contract_against_mock_server() -> None:
    """Contract tests vs mock: mock implements frozen contract; responses validate; no real data; JWT required."""
    doc = _load_contract()
    # import mock package (contract mock; synthetic; no real data)
    from mock import start_mock_server  # noqa: PLC0415

    server, thread, base_url = start_mock_server()
    try:
        synthetic_token = "synthetic-test-jwt-not-a-real-secret"

        # --- every command endpoint returns schema-valid CommandResult ---
        for cmd in COMMANDS:
            status, payload = _http("POST", f"{base_url}/api/v1/commands/{cmd}", token=synthetic_token, body=_synthetic_command_body(cmd))
            assert status == 200, f"{cmd} -> {status}: {payload}"
            _component_validator(doc, "CommandResult").validate(payload)
            assert payload.get("schema_version"), "schema_version in CommandResult"
            assert payload.get("state") in CASE_STATES

        # --- read-only query projections return schema-valid DTOs ---
        checks = [
            ("/api/v1/cases/case-synthetic-0001", "CaseDTO"),
            ("/api/v1/cases/case-synthetic-0001/report", "ReportDTO"),
            ("/api/v1/doctor/queue", "DoctorQueueDTO"),
            ("/api/v1/models", "ModelVersionsDTO"),
        ]
        for path, component in checks:
            status, payload = _http("GET", f"{base_url}{path}", token=synthetic_token)
            assert status == 200, f"GET {path} -> {status}: {payload}"
            _component_validator(doc, component).validate(payload)

        # --- no PII in any mock payload ---
        for path, _component in checks:
            _status, payload = _http("GET", f"{base_url}{path}", token=synthetic_token)
            assert not EMAIL_RE.search(json.dumps(payload))

        # --- JWT required: no token -> 401; query strings unaffected ---
        status, _ = _http("GET", f"{base_url}/api/v1/models", token=None)
        assert status == 401, f"unauthenticated must be 401, got {status}"
        status, _ = _http("POST", f"{base_url}/api/v1/commands/SubmitCase", token=None, body={})
        assert status == 401, f"unauthenticated command must be 401, got {status}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_mock_is_synthetic_no_real_data() -> None:
    haystack = _mock_text()
    assert not EMAIL_RE.search(haystack), "no PII/email in mock"
    low = haystack.lower()
    assert "synthetic" in low
    # no raw audio / patient image files in mock
    for p in MOCK_DIR.rglob("*"):
        assert p.suffix.lower() not in {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".dcm", ".dicom", ".nii", ".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"}, p


def _synthetic_command_body(cmd: str) -> dict[str, Any]:
    base: dict[str, Any] = {"case_id": "case-synthetic-0001", "idempotency_key": f"synthetic-{cmd}-0001"}
    if cmd == "SubmitCase":
        base["transcript"] = "synthetic test input; no real patient data; no PII"
        base["language"] = "TBD"
    elif cmd == "ConfirmTranscript":
        base["transcript"] = "synthetic confirmed transcript; no real patient data; no PII"
        base["confirmed"] = True
    elif cmd == "ReuploadImaging":
        base["reason"] = "synthetic reupload reason; no patient image in contract"
    elif cmd == "ValidateReport":
        base["actor_role"] = "doctor"
        base["signature"] = "synthetic-opaque-signature-not-a-real-name"
    elif cmd == "RejectReport":
        base["actor_role"] = "doctor"
        base["reason"] = "synthetic rejection reason; no clinical content invented"
    elif cmd == "RetryFailed":
        pass
    return base
