"""Roles for custom user. Not PII. Not clinical scope expansion.

Roles `patient` / `doctor` / `admin-ml` per `01-decisions.md` §1 users + §2 stack.
Doctor always in loop; `DOCTOR_REVIEW→VALIDATED` requires `doctor`; no auto-validation;
not a medical device; no diagnosis. `admin-ml` is admin/ML engineer; no model promotion here
(`ADR-0005`, Sprint 6 `needs-human`); no hard-coded model.

`ROLE_ADMIN_ML = "admin-ml"` hyphenated exactly as source. No invented roles.
"""

from __future__ import annotations

ROLE_PATIENT = "patient"
ROLE_DOCTOR = "doctor"
ROLE_ADMIN_ML = "admin-ml"

ROLE_CHOICES = (
    (ROLE_PATIENT, "patient"),
    (ROLE_DOCTOR, "doctor"),
    (ROLE_ADMIN_ML, "admin-ml"),
)

ROLES = frozenset({ROLE_PATIENT, ROLE_DOCTOR, ROLE_ADMIN_ML})
