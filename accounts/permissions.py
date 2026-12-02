"""DRF permissions: role gating + object permissions. No PII. No clinical. No diagnosis.

Roles `patient`/`doctor`/`admin-ml`. `IsAuthenticated` always. Object-level `IsOwnerOrAdmin`.
`DOCTOR_REVIEW→VALIDATED` not violated; `EMERGENCY→SAMU 190` untouched; no model promotion.
`admin-ml` object access allowed; `doctor` not auto-allowed; ownership matches pseudonymous id.
"""

from __future__ import annotations

from typing import ClassVar

from rest_framework.permissions import BasePermission

from accounts.models import _object_owner_id
from accounts.roles import ROLE_ADMIN_ML, ROLE_DOCTOR, ROLE_PATIENT


def _authenticated(request) -> bool:
    user = getattr(request, "user", None)
    return bool(user and getattr(user, "is_authenticated", False))


class RoleRequired(BasePermission):
    """Require authenticated user with role in `required_roles`. Subclass per role."""

    required_roles: ClassVar[frozenset[str]] = frozenset()
    message = "Required role not held."

    def has_permission(self, request, view) -> bool:
        if not _authenticated(request):
            return False
        user = request.user
        role = getattr(user, "role", None)
        return role in self.required_roles


class IsPatient(RoleRequired):
    required_roles = frozenset({ROLE_PATIENT})
    message = "Patient role required."


class IsDoctor(RoleRequired):
    required_roles = frozenset({ROLE_DOCTOR})
    message = "Doctor role required."


class IsAdminMl(RoleRequired):
    required_roles = frozenset({ROLE_ADMIN_ML})
    message = "admin-ml role required."


class IsDoctorOrAdminMl(RoleRequired):
    required_roles = frozenset({ROLE_DOCTOR, ROLE_ADMIN_ML})
    message = "Doctor or admin-ml role required."


class IsOwnerOrAdmin(BasePermission):
    """Object-level permission: owner (pseudonymous id match) OR `admin-ml`. No PII.

    `has_permission`: authenticated. `has_object_permission`: owner or admin-ml.
    `owner`/`owner_id`/`user`/`user_id`/`patient_id`... checked; no real patient data.
    `DOCTOR_REVIEW→VALIDATED` not violated; no clinical action.
    """

    def has_permission(self, request, view) -> bool:
        return _authenticated(request)

    def has_object_permission(self, request, view, obj) -> bool:
        if not _authenticated(request):
            return False
        user = request.user
        if getattr(user, "role", None) == ROLE_ADMIN_ML:
            return True
        if getattr(user, "is_superuser", False):
            return True
        owner_id = _object_owner_id(obj)
        user_id = getattr(user, "id", getattr(user, "pk", None))
        return owner_id is not None and user_id is not None and str(owner_id) == str(user_id)
