"""UserManager for custom `User`. No PII; synthetic only; `transaction.atomic`. No secrets."""

from __future__ import annotations

from django.contrib.auth.base_user import BaseUserManager
from django.db import transaction

from accounts.roles import ROLE_ADMIN_ML, ROLE_PATIENT, ROLES


class UserManager(BaseUserManager):
    """Manager creating pseudonymous users. No email; no real patient data; no PII."""

    @transaction.atomic
    def create_user(
        self,
        username: str,
        password: str | None = None,
        *,
        role: str = ROLE_PATIENT,
        **extra_fields,
    ) -> "User":
        if not username:
            raise ValueError("username must be set (pseudonymous; not real PII).")
        if role not in ROLES:
            raise ValueError(f"role must be one of {sorted(ROLES)}; got {role!r}")
        extra_fields.setdefault("is_active", True)
        user = self.model(username=username, role=role, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    @transaction.atomic
    def create_superuser(
        self,
        username: str,
        password: str | None = None,
        **extra_fields,
    ) -> "User":
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", ROLE_ADMIN_ML)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self.create_user(username, password, **extra_fields)
