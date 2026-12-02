"""No-PII / no-clinical runtime guards for SQL + Redis hybrid documents.

This store is not clinical. It must not store PII, raw audio/images, transcripts,
diagnosis, medicine, prescription, reviewed_by, final_label, etc. `no_pii` /
`no_clinical` markers are allowed. No clinical invention; no verified.
"""

from __future__ import annotations

import json
import re
from typing import Any

EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

# Exact normalized key names. `no_pii`, `no_clinical`, `not_pii`, `not_clinical`,
# `not_a_medical_device` are not forbidden. Conservative; no clinical fields.
FORBIDDEN_KEYS = frozenset(
    {
        # PII
        "name",
        "full_name",
        "first_name",
        "last_name",
        "email",
        "email_address",
        "phone",
        "phone_number",
        "address",
        "street",
        "city",
        "zip",
        "zip_code",
        "postal_code",
        "dob",
        "date_of_birth",
        "ssn",
        "national_id",
        "passport",
        "passport_number",
        "patient_name",
        "patient_id",
        "mrn",
        # clinical / no raw patient data in hybrid
        "clinical",
        "clinical_field",
        "patient",
        "transcript",
        "raw_audio",
        "audio",
        "audio_bytes",
        "image",
        "image_bytes",
        "patient_image",
        "clinical_picture",
        "clinical_pictures",
        "xray",
        "x_ray",
        "x-ray",
        "dicom",
        "nii",
        "nifti",
        "imaging",
        "diagnosis",
        "symptom",
        "symptoms",
        "medicine",
        "medicines",
        "prescription",
        "dosage",
        "final_label",
        "reviewed_by",
        "clinician",
        "doctor",
        "doctor_id",
        "emergency",
        "urgency",
        "samu",
        "kb-01",
        "kb_01",
        "red_flag",
        "redflag",
    }
)


class HybridStoreError(RuntimeError):
    """Hybrid store failure; no silent drop; no clinical/PII payloads."""


def _normalize_key(key: str) -> str:
    return key.strip().lower().replace("-", "_").replace(" ", "_")


def assert_no_pii_or_clinical_key(key: str) -> None:
    """Reject forbidden key names. `no_pii` / `no_clinical` markers are allowed."""
    normalized = _normalize_key(key)
    # `SqlDocument.key` is `namespace:key`; `RedisDocumentStore` namespaces. Check last segment.
    last = normalized.split(":")[-1]
    if normalized in FORBIDDEN_KEYS or last in FORBIDDEN_KEYS:
        raise HybridStoreError("no-PII/no-clinical: forbidden key name")


def assert_no_pii_or_clinical(value: Any) -> None:
    """Recursively reject forbidden key names + email-shaped string values.

    No PII; no clinical fields; no transcript; no raw audio/image; no diagnosis;
    no medicine/prescription; no reviewed_by/final_label in hybrid. No clinical invention.
    """
    if isinstance(value, dict):
        for key, nested in value.items():
            if not isinstance(key, str):
                raise HybridStoreError("no-PII/no-clinical: keys must be strings")
            assert_no_pii_or_clinical_key(key)
            assert_no_pii_or_clinical(nested)
    elif isinstance(value, (list, tuple)):
        for nested in value:
            assert_no_pii_or_clinical(nested)
    elif isinstance(value, str):
        if EMAIL_RE.search(value):
            raise HybridStoreError("no-PII/no-clinical: email-shaped value")


def assert_no_pii_or_clinical_raw_bytes(value: bytes) -> None:
    """Guard raw Redis `set` bytes. JSON objects are inspected; no clinical/PII."""
    try:
        decoded = value.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HybridStoreError("no-PII/no-clinical: non-UTF8 raw value") from exc
    if EMAIL_RE.search(decoded):
        raise HybridStoreError("no-PII/no-clinical: email-shaped value")
    try:
        parsed = json.loads(decoded)
    except json.JSONDecodeError:
        return
    assert_no_pii_or_clinical(parsed)


def assert_no_pii_or_clinical_string(value: str) -> None:
    if EMAIL_RE.search(value):
        raise HybridStoreError("no-PII/no-clinical: email-shaped value")
