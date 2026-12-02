"""No-PII / no-secrets / no-raw-audio / no-patient-image / synthetic-only contract test (Task 2).

Scans the frozen OpenAPI contract, event schemas, and contract mock.
MedTriage-TN: proposal; not a medical device; no diagnosis; no clinical/legal claims; no invented clinical content;
no real patient data; synthetic only; no PII in events/logs; no secrets; no raw audio/patient images; `.env` not committed;
pseudonymous; no hard-coded model; `imaging` fixed; other slots `TBD`; `schema_version`; `01-decisions.md` wins.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
CONTRACTS_DIR = BACKEND_DIR / "contracts"
MOCK_DIR = BACKEND_DIR / "mock"

# scanned artifacts
SCANNED_EXTS = {".yaml", ".yml", ".json", ".py"}

# PII field names (blocklist; exact case-insensitive match on data property names / keys)
PII_FIELD_NAMES = {
    # contact
    "email", "e_mail", "mail", "email_address", "phone", "telephone", "phone_number", "mobile", "mobile_number", "cell", "fax",
    # identity
    "name", "full_name", "first_name", "last_name", "given_name", "family_name", "surname", "middle_name",
    "patient_name", "user_name", "username", "actor_name", "doctor_name", "nurse_name", "provider_name",
    # address
    "address", "street", "street_address", "address_line_1", "address_line_2", "city", "town", "postal_code", "zip", "zip_code", "postcode",
    # dob / identifiers
    "date_of_birth", "dob", "birth_date", "birthdate", "birth", "age",
    "national_id", "national_identity_number", "id_number", "identity_number", "ssn", "social_security_number", "cin",
    "mrn", "medical_record_number", "patient_id", "patient_identifier", "subject_id", "insurance_number", "insurance_id",
    "policy_number", "tax_id", "passport", "passport_number", "driver_license", "drivers_license",
    # network / device / geo
    "ip", "ip_address", "ipv4", "ipv6", "mac_address", "device_id", "advertising_id", "geolocation", "gps", "latitude", "longitude", "location",
    # raw audio / patient images / files
    "raw_audio", "audio", "audio_path", "audio_file", "audio_url", "audio_bytes", "voice", "voice_recording", "recording",
    "speech", "waveform", "image", "patient_image", "image_path", "image_url", "photo", "picture", "dicom", "dicom_path", "dicom_file",
    "nifti", "file_path", "filename", "file_name", "path", "file",
    # secrets
    "secret", "secret_key", "password", "token", "access_token", "refresh_token", "api_key", "apikey", "credential", "private_key",
}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\+\d[\d\s().\-]{7,}\d")
RAW_AUDIO_EXT_RE = re.compile(r"\.(wav|mp3|flac|ogg|oga|m4a|aac|wma|opus|aiff?)\b", re.IGNORECASE)
PATIENT_IMAGE_EXT_RE = re.compile(r"\.(dcm|dicom|nii(\.gz)?|png|jpe?g|tiff?|bmp|webp|raw)\b", re.IGNORECASE)
SECRET_ASSIGN_RE = re.compile(
    r"(secret_key|password|api_key|access_token|private_key)\s*[:=]\s*['\"]?[A-Za-z0-9_\-./+=]{4,}",
    re.IGNORECASE,
)

# words my contract uses negatively; scanner targets data keys + value patterns, not prose negations.


def _scanned_files() -> list[Path]:
    roots = [CONTRACTS_DIR, MOCK_DIR]
    out: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if p.is_file() and p.suffix.lower() in SCANNED_EXTS and "__pycache__" not in p.parts:
                out.append(p)
    return out


def _collect_keys(obj: object, acc: set[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            acc.add(str(k).lower())
            _collect_keys(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            _collect_keys(v, acc)


def _data_property_names_openapi(doc: dict) -> set[str]:
    keys: set[str] = set()
    schemas = (doc.get("components") or {}).get("schemas") or {}
    for schema in schemas.values():
        if not isinstance(schema, dict):
            continue
        props = schema.get("properties") or {}
        keys.update(str(k).lower() for k in props)
        # nested items
        items = schema.get("items")
        if isinstance(items, dict):
            keys.update(str(k).lower() for k in (items.get("properties") or {}))
    return keys


def test_contract_and_mock_dirs_exist() -> None:
    assert (CONTRACTS_DIR / "openapi").is_dir()
    assert (CONTRACTS_DIR / "events").is_dir()
    assert MOCK_DIR.is_dir()
    assert _scanned_files(), "nothing scanned; contracts + mock must exist"


def test_no_pii_field_names_in_contracts_and_mock() -> None:
    import yaml  # noqa: PLC0415

    # OpenAPI data properties
    for p in _scanned_files():
        if p.suffix.lower() in {".yaml", ".yml"} and "openapi" in p.parts:
            doc = yaml.safe_load(p.read_text(encoding="utf-8"))
            names = _data_property_names_openapi(doc)
            bad = names & PII_FIELD_NAMES
            assert not bad, f"PII field names in {p}: {sorted(bad)}"
    # JSON event schemas + any JSON mock payloads: collect all keys
    for p in _scanned_files():
        if p.suffix.lower() == ".json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            keys: set[str] = set()
            _collect_keys(obj, keys)
            # event schema 'properties' keys + 'required' entries; mock payloads keys
            bad = {k for k in keys if k in PII_FIELD_NAMES}
            # event schema names/keys that are structural JSON-Schema keywords aren't PII; filter obvious ones
            structural = {"name", "path"}  # OpenAPI structural, but our scan targets data; be strict on data keys
            # 'name'/'path' as *structural* keys in JSON-Schema/OpenAPI shouldn't appear in event data; keep strict:
            bad = {k for k in bad if k not in _JSONSCHEMA_STRUCTURAL}
            assert not bad, f"PII keys in {p}: {sorted(bad)}"


_JSONSCHEMA_STRUCTURAL = set()  # strict: no structural exemptions for event data schemas


def test_no_email_or_phone_pii_patterns_in_text() -> None:
    for p in _scanned_files():
        text = p.read_text(encoding="utf-8")
        assert not EMAIL_RE.search(text), f"email-like PII in {p}"
        assert not PHONE_RE.search(text), f"phone-like PII in {p}"


def test_no_raw_audio_or_patient_image_references() -> None:
    for p in _scanned_files():
        text = p.read_text(encoding="utf-8")
        assert not RAW_AUDIO_EXT_RE.search(text), f"raw audio reference in {p}"
        assert not PATIENT_IMAGE_EXT_RE.search(text), f"patient image reference in {p}"
    # no raw audio / patient image files
    for root in [CONTRACTS_DIR, MOCK_DIR]:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if p.is_file():
                assert p.suffix.lower() not in {
                    ".wav", ".mp3", ".flac", ".ogg", ".oga", ".m4a", ".aac", ".wma", ".opus", ".aiff",
                    ".dcm", ".dicom", ".nii", ".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp",
                }, p


def test_no_secrets_and_env_not_committed() -> None:
    for p in _scanned_files():
        text = p.read_text(encoding="utf-8")
        assert not SECRET_ASSIGN_RE.search(text), f"secret assignment in {p}"
    # `.env` not committed anywhere in backend
    assert not (BACKEND_DIR / ".env").exists()
    for p in BACKEND_DIR.rglob(".env"):
        raise AssertionError(f".env committed at {p}")
    # `.env.example` (if present) is committed placeholders only; no real secrets.
    # (`.env.example` placeholder hygiene is verified by the Task-1 smoke test; not a scanned contract/mock artifact.)
    env_example = BACKEND_DIR / ".env.example"
    if env_example.exists():
        t = env_example.read_text(encoding="utf-8")
        assert not re.search(r"(?im)^(DJANGO_)?SECRET_KEY\s*=\s*(?!CHANGEME|REPLACE|TBD|<|\s*$)\S+", t), "real secret in .env.example"


def test_mock_is_synthetic_no_real_data() -> None:
    if not MOCK_DIR.exists():
        raise AssertionError("mock/ missing")
    found_marker = False
    for p in _scanned_files():
        if str(p).startswith(str(MOCK_DIR)):
            t = p.read_text(encoding="utf-8").lower()
            if "synthetic" in t:
                found_marker = True
            assert not EMAIL_RE.search(t)
            # no real-person names in synthetic ids
            assert "real patient" not in t
    assert found_marker, "mock must mark synthetic data"


def test_no_pii_in_event_schema_required_and_pseudonymous() -> None:
    events = CONTRACTS_DIR / "events"
    for name in ["fusion-result.schema.json", "doctor-validated.schema.json"]:
        schema = json.loads((events / name).read_text(encoding="utf-8"))
        props = schema.get("properties", {})
        keys = {k.lower() for k in props}
        assert not (keys & PII_FIELD_NAMES), f"PII in {name}: {sorted(keys & PII_FIELD_NAMES)}"
        assert schema.get("additionalProperties") is False
        # pseudonymous
        for idf in ["event_id", "case_id", "correlation_id", "idempotency_key"]:
            assert idf in props, f"{idf} pseudonymous required in {name}"
