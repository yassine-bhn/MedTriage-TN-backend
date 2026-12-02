"""Contract tests for event schemas (FUSION_RESULT / DOCTOR_VALIDATED; schema_version; no PII; DLQ).

MedTriage-TN: proposal; not a medical device; no diagnosis; no clinical/legal claims;
no real patient data; synthetic only; no PII in events; no raw audio/patient images; no secrets; pseudonymous ids;
no hard-coded model; `model_versions`; `imaging` slot fixed; other slots `TBD`; `schema_version`;
always urgency + emergency SAMU 190; wording "possible causes to discuss with a doctor"/"findings for the doctor to review";
DOCTOR_REVIEW→VALIDATED; EMERGENCY→SAMU 190; no silent drop + DLQ `needs-human`; `01-decisions.md` wins.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

BACKEND_DIR = Path(__file__).resolve().parents[2]
EVENTS_DIR = BACKEND_DIR / "contracts" / "events"
FUSION_RESULT_SCHEMA = EVENTS_DIR / "fusion-result.schema.json"
DOCTOR_VALIDATED_SCHEMA = EVENTS_DIR / "doctor-validated.schema.json"

SCHEMA_VERSION = "1.0.0"

# no PII field names in events
PII_FIELD_NAMES = {
    "email", "e_mail", "phone", "telephone", "phone_number", "mobile", "name", "full_name", "first_name", "last_name",
    "patient_name", "user_name", "username", "actor_name", "doctor_name", "address", "street", "city", "postal_code", "zip",
    "date_of_birth", "dob", "birth_date", "national_id", "id_number", "ssn", "cin", "mrn", "medical_record_number",
    "patient_id", "patient_identifier", "insurance_number", "tax_id", "passport", "ip_address", "mac_address",
    "geolocation", "latitude", "longitude", "location", "raw_audio", "audio", "audio_path", "audio_file", "voice",
    "voice_recording", "recording", "speech", "image", "patient_image", "image_path", "photo", "dicom", "dicom_path",
    "file_path", "filename", "file_name", "path", "secret", "secret_key", "password", "token", "api_key",
}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _load(path: Path) -> dict:
    assert path.exists(), f"missing event schema {path}"
    return json.loads(path.read_text(encoding="utf-8"))


def _validator(schema: dict) -> Draft202012Validator:
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _collect_keys(obj: object, acc: set[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            acc.add(str(k).lower())
            _collect_keys(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            _collect_keys(v, acc)


# ---------------------------------------------------------------------------
# schema validity + versioning
# ---------------------------------------------------------------------------


def test_event_schema_files_exist() -> None:
    assert FUSION_RESULT_SCHEMA.exists()
    assert DOCTOR_VALIDATED_SCHEMA.exists()


@pytest.mark.parametrize("path", [FUSION_RESULT_SCHEMA, DOCTOR_VALIDATED_SCHEMA])
def test_event_schema_is_valid_jsonschema(path: Path) -> None:
    schema = _load(path)
    Draft202012Validator.check_schema(schema)
    assert schema.get("$schema", "").endswith("2020-12/schema") or "json-schema" in schema.get("$schema", "")
    assert schema.get("type") == "object"


@pytest.mark.parametrize("path", [FUSION_RESULT_SCHEMA, DOCTOR_VALIDATED_SCHEMA])
def test_event_schema_version_required(path: Path) -> None:
    schema = _load(path)
    required = schema.get("required", [])
    assert "schema_version" in required
    props = schema.get("properties", {})
    assert "schema_version" in props
    # const or pattern version
    sv = props["schema_version"]
    assert sv.get("const") == SCHEMA_VERSION or sv.get("type") == "string"


@pytest.mark.parametrize("path", [FUSION_RESULT_SCHEMA, DOCTOR_VALIDATED_SCHEMA])
def test_event_type_consts(path: Path) -> None:
    schema = _load(path)
    props = schema.get("properties", {})
    assert "event_type" in props
    et = props["event_type"]
    if path == FUSION_RESULT_SCHEMA:
        assert et.get("const") == "FUSION_RESULT"
    else:
        assert et.get("const") == "DOCTOR_VALIDATED"
    assert "event_type" in schema.get("required", [])


@pytest.mark.parametrize("path", [FUSION_RESULT_SCHEMA, DOCTOR_VALIDATED_SCHEMA])
def test_no_additional_properties_and_no_pii(path: Path) -> None:
    schema = _load(path)
    assert schema.get("additionalProperties") is False
    props = schema.get("properties", {})
    keys = {k.lower() for k in props}
    assert not (keys & PII_FIELD_NAMES), f"PII field in {path.name}: {sorted(keys & PII_FIELD_NAMES)}"
    # pseudonymous ids
    for idfield in ["event_id", "case_id", "correlation_id", "idempotency_key"]:
        assert idfield in props, f"pseudonymous {idfield} required in {path.name}"
    # raw scan no email
    assert not EMAIL_RE.search(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", [FUSION_RESULT_SCHEMA, DOCTOR_VALIDATED_SCHEMA])
def test_event_no_raw_audio_or_patient_images_or_secrets(path: Path) -> None:
    text = path.read_text(encoding="utf-8").lower()
    for bad in [".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".dcm", ".dicom", ".nii", ".png", ".jpg", ".jpeg",
                "raw_audio", "patient_image", "secret_key", "password", "api_key"]:
        assert bad not in text, f"{bad} in {path.name}"


@pytest.mark.parametrize("path", [FUSION_RESULT_SCHEMA, DOCTOR_VALIDATED_SCHEMA])
def test_event_model_versions_and_no_hardcoded_model(path: Path) -> None:
    schema = _load(path)
    props = schema.get("properties", {})
    assert "model_versions" in props, f"model_versions required in {path.name}"
    mv = props["model_versions"]
    # array of {slot, adapter, version}
    item = mv.get("items", {})
    item_props = item.get("properties", {})
    assert {"slot", "adapter", "version"}.issubset(item_props.keys())
    text = path.read_text(encoding="utf-8").lower()
    # `imaging` fixed slot; other slots TBD; no hard-coded model name/version
    assert "imaging" in text
    for pat in [r"\bgpt-?\d\b", r"\bopenai\b", r"\bclaude\b", r"\bllama\b", r"\bmistral\b", r"\bgemini\b",
                r"\bwhisper\b", r"\bdensenet\b", r"\befficientnet\b", r"\bmobilenet\b", r"\btorchxrayvision\b"]:
        assert not re.search(pat, text), f"hard-coded model {pat} in {path.name}"


# ---------------------------------------------------------------------------
# no silent drop + DLQ needs-human + no diagnosis + always urgency/SAMU
# ---------------------------------------------------------------------------


def test_no_silent_drop_and_dlq_needs_human() -> None:
    for path in [FUSION_RESULT_SCHEMA, DOCTOR_VALIDATED_SCHEMA]:
        low = path.read_text(encoding="utf-8").lower()
        assert "no silent drop" in low or "no silent-drop" in low
        assert "dlq" in low or "dead-letter" in low or "dead letter" in low
        assert "needs-human" in low


@pytest.mark.parametrize("path", [FUSION_RESULT_SCHEMA, DOCTOR_VALIDATED_SCHEMA])
def test_no_diagnosis_and_safe_wording(path: Path) -> None:
    text = path.read_text(encoding="utf-8").lower()
    assert not re.search(r"\byou have\b", text)
    assert "not a medical device" in text or "no diagnosis" in text
    assert "possible causes to discuss with a doctor" in text or "possible causes" in text
    assert "findings for the doctor to review" in text or "findings" in text


def test_fusion_result_always_urgency_and_samu_190() -> None:
    schema = _load(FUSION_RESULT_SCHEMA)
    required = schema.get("required", [])
    assert "urgency" in required
    props = schema.get("properties", {})
    urg = props["urgency"]
    urg_props = urg.get("properties", {})
    assert "emergency" in urg_props
    assert "emergency_contact" in urg_props or "samu" in str(urg_props).lower()
    text = FUSION_RESULT_SCHEMA.read_text(encoding="utf-8")
    assert "SAMU 190" in text or "SAMU" in text
    assert "190" in text


def test_fusion_result_event_type_and_state() -> None:
    schema = _load(FUSION_RESULT_SCHEMA)
    props = schema["properties"]
    assert props["event_type"]["const"] == "FUSION_RESULT"
    assert "state" in props
    # CaseState 13 listed
    states = props["state"].get("enum")
    if states is not None:
        assert len(states) == 13


def test_doctor_validated_event_semantics() -> None:
    schema = _load(DOCTOR_VALIDATED_SCHEMA)
    props = schema["properties"]
    assert props["event_type"]["const"] == "DOCTOR_VALIDATED"
    # DOCTOR_REVIEW→VALIDATED
    state = props.get("state", {})
    assert state.get("const") == "VALIDATED" or "VALIDATED" in (state.get("enum") or ["VALIDATED"])
    text = DOCTOR_VALIDATED_SCHEMA.read_text(encoding="utf-8")
    assert re.search(r"DOCTOR_REVIEW\s*(->|→)\s*VALIDATED", text)
    # doctor in loop; pseudonymous actor; reviewed_by; no real signature PII
    assert "actor_id" in props or "actor" in props
    assert "reviewed_by" in props or "reviewed_by" in schema.get("required", [])
    assert "doctor always in loop" in text.lower() or "doctor always in the loop" in text.lower()


def test_doctor_validated_no_prescriptions_no_diagnosis() -> None:
    low = DOCTOR_VALIDATED_SCHEMA.read_text(encoding="utf-8").lower()
    assert "no prescription" in low or "no prescriptions" in low or "dosages" in low
    assert not re.search(r"\byou have\b", low)


# ---------------------------------------------------------------------------
# valid synthetic event validates; PII event rejected; missing schema_version rejected
# ---------------------------------------------------------------------------


def _synthetic_fusion_result() -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": "evt-synthetic-0001",
        "event_type": "FUSION_RESULT",
        "case_id": "case-synthetic-0001",
        "occurred_at": "2026-11-30T00:00:00Z",
        "correlation_id": "corr-synthetic-0001",
        "idempotency_key": "idem-synthetic-0001",
        "pipeline_version": "pipeline-synthetic-1",
        "state": "REPORT_READY",
        "partial": False,
        "warnings": [],
        "model_versions": [{"slot": "imaging", "adapter": "mock", "version": "TBD"}],
        "urgency": {
            "emergency": False,
            "urgency_label": "ROUTINE",
            "emergency_contact": {
                "service": "SAMU",
                "number": "190",
                "configurable": True,
                "clinician_confirmed": False,
                "reviewed_by": "pending",
            },
            "doctor_always_in_loop": True,
        },
        "wording": {
            "possible_causes_label": "possible causes to discuss with a doctor",
            "findings_label": "findings for the doctor to review",
            "no_diagnosis": True,
        },
        "possible_causes": [],
        "findings": [],
        "schema": "synthetic; no PII; no real patient data",
    }


def test_valid_synthetic_fusion_result_event() -> None:
    # remove helper 'schema' key if schema forbids additional props
    schema = _load(FUSION_RESULT_SCHEMA)
    event = _synthetic_fusion_result()
    if schema.get("additionalProperties") is False:
        event.pop("schema", None)
    _validator(schema).validate(event)


def test_reject_fusion_result_with_pii() -> None:
    schema = _load(FUSION_RESULT_SCHEMA)
    event = _synthetic_fusion_result()
    event.pop("schema", None)
    pii_event = dict(event)
    pii_event["patient_name"] = "Synthetic Person"  # not a real person; schema must reject unknown field
    with pytest.raises(Exception):
        _validator(schema).validate(pii_event)
    # reject if a PII key is nested where additionalProperties false
    nested = dict(event)
    nested["wording"] = dict(event["wording"]); nested["wording"]["email"] = "x@example.invalid"
    with pytest.raises(Exception):
        _validator(schema).validate(nested)


def test_reject_event_missing_schema_version() -> None:
    schema = _load(FUSION_RESULT_SCHEMA)
    event = _synthetic_fusion_result(); event.pop("schema", None)
    event.pop("schema_version", None)
    with pytest.raises(Exception):
        _validator(schema).validate(event)


def test_reject_event_missing_required_safety_fields() -> None:
    schema = _load(FUSION_RESULT_SCHEMA)
    event = _synthetic_fusion_result(); event.pop("schema", None)
    for field in ["urgency", "model_versions", "event_type", "case_id"]:
        broken = dict(event); broken.pop(field, None)
        with pytest.raises(Exception):
            _validator(schema).validate(broken)


def test_valid_synthetic_doctor_validated_event() -> None:
    schema = _load(DOCTOR_VALIDATED_SCHEMA)
    event = {
        "schema_version": SCHEMA_VERSION,
        "event_id": "evt-synthetic-0002",
        "event_type": "DOCTOR_VALIDATED",
        "case_id": "case-synthetic-0001",
        "occurred_at": "2026-11-30T00:00:00Z",
        "correlation_id": "corr-synthetic-0001",
        "idempotency_key": "idem-synthetic-0002",
        "state": "VALIDATED",
        "actor_id": "actor-synthetic-doctor-0001",
        "actor_role": "doctor",
        "reviewed_by": "actor-synthetic-doctor-0001",
        "signature": "synthetic-opaque-signature-not-a-real-name",
        "model_versions": [{"slot": "imaging", "adapter": "mock", "version": "TBD"}],
        "no_diagnosis": True,
        "wording": {
            "possible_causes_label": "possible causes to discuss with a doctor",
            "findings_label": "findings for the doctor to review",
            "no_diagnosis": True,
        },
    }
    _validator(schema).validate(event)


def test_reject_doctor_validated_with_pii() -> None:
    schema = _load(DOCTOR_VALIDATED_SCHEMA)
    event = {
        "schema_version": SCHEMA_VERSION,
        "event_id": "evt-synthetic-0002",
        "event_type": "DOCTOR_VALIDATED",
        "case_id": "case-synthetic-0001",
        "occurred_at": "2026-11-30T00:00:00Z",
        "correlation_id": "corr-synthetic-0001",
        "idempotency_key": "idem-synthetic-0002",
        "state": "VALIDATED",
        "actor_id": "actor-synthetic-doctor-0001",
        "actor_role": "doctor",
        "reviewed_by": "actor-synthetic-doctor-0001",
        "signature": "synthetic-opaque-signature-not-a-real-name",
        "model_versions": [{"slot": "imaging", "adapter": "mock", "version": "TBD"}],
        "no_diagnosis": True,
        "wording": {"possible_causes_label": "x", "findings_label": "y", "no_diagnosis": True},
        "doctor_name": "Synthetic Doctor",  # must be rejected
    }
    with pytest.raises(Exception):
        _validator(schema).validate(event)
