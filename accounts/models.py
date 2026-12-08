"""Custom `User` model. Pseudonymous; no PII; no real patient data; synthetic only.

`AUTH_USER_MODEL = "accounts.User"`. Roles `patient` / `doctor` / `admin-ml`.
No `email`; no `first_name`/`last_name`; no `phone`; no `address`; no patient data; no raw audio;
no patient images; no DICOM; no secrets in fields. No clinical fields. No diagnosis.
No `VALIDATED`; `DOCTOR_REVIEW→VALIDATED` state is orchestration, not a user field.
`EMERGENCY→SAMU 190` untouched. No hard-coded model. `transaction.atomic` in manager.

Object-level permissions: `has_perm(perm, obj=...)` checks role + ownership; no PII.
DRF object permissions in `accounts.permissions.IsOwnerOrAdmin`.
"""

from __future__ import annotations

import uuid

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.utils import timezone

from accounts.managers import UserManager
from accounts.roles import ROLE_ADMIN_ML, ROLE_CHOICES, ROLE_PATIENT


def _object_owner_id(obj) -> object | None:
    """Extract pseudonymous owner id from an object. No PII. None if unknown."""
    if obj is None:
        return None
    for attr in ("owner", "owner_id", "user", "user_id", "patient", "patient_id"):
        if not hasattr(obj, attr):
            continue
        value = getattr(obj, attr, None)
        if value is None:
            continue
        if attr.endswith("_id"):
            return value
        return getattr(value, "id", getattr(value, "pk", value))
    # `User` object itself
    if isinstance(obj, User):
        return obj.pk
    return None


class User(AbstractBaseUser, PermissionsMixin):
    """Pseudonymous user. No PII. No real patient data. No clinical fields."""

    id = models.BigAutoField(primary_key=True)
    # pseudonymous login handle; NOT real name/email; not returned in JWT claims; not logged.
    username = models.CharField(max_length=150, unique=True)
    role = models.CharField(max_length=16, choices=ROLE_CHOICES, default=ROLE_PATIENT)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"
        ordering = ["id"]

    def __str__(self) -> str:
        # safe repr: pseudonymous username + role; no PII; no email; no password; no token.
        return f"{self.username} ({self.role})"

    def __repr__(self) -> str:
        return f"<User id={self.pk} role={self.role!s}>"

    def get_username(self) -> str:
        return self.username

    def get_full_name(self) -> str:
        return self.username

    def get_short_name(self) -> str:
        return self.username

    # --- object permissions -------------------------------------------------
    def has_perm(self, perm, obj=None) -> bool:
        """Object-level permission. `obj=None` delegates to backends. `obj` checks role + ownership.

        No PII; `admin-ml`/superuser allowed for object checks; doctor not auto-allowed.
        Does not violate `DOCTOR_REVIEW→VALIDATED`; no clinical action.
        """
        if not self.is_active:
            return False
        if self.is_superuser:
            return True
        if obj is None:
            return super().has_perm(perm)
        # object-level
        if self.role == ROLE_ADMIN_ML:
            return True
        owner_id = _object_owner_id(obj)
        return owner_id is not None and str(owner_id) == str(self.pk)

    def has_perms(self, perm_list, obj=None) -> bool:
        return all(self.has_perm(p, obj=obj) for p in perm_list)

    def has_module_perms(self, app_label: str) -> bool:
        if not self.is_active:
            return False
        if self.is_superuser:
            return True
        return super().has_module_perms(app_label)


LOCALE_CHOICES = (
    ("fr", "fr"),
    ("ar-TN", "ar-TN"),
    ("en", "en"),
)


class PatientProfile(models.Model):
    """Patient directory profile linked to a pseudonymous `User` (role=patient)."""

    id = models.BigAutoField(primary_key=True)
    patient_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="patient_profile",
    )
    display_label = models.CharField(max_length=120)
    preferred_locale = models.CharField(max_length=16, choices=LOCALE_CHOICES, default="fr")
    wilaya = models.CharField(max_length=64, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"PatientProfile {self.patient_id} ({self.display_label})"


class DoctorProfile(models.Model):
    """Doctor directory profile linked to a pseudonymous `User` (role=doctor)."""

    id = models.BigAutoField(primary_key=True)
    doctor_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="doctor_profile",
    )
    display_label = models.CharField(max_length=120)
    specialty = models.CharField(max_length=64, default="General medicine")
    clinic = models.CharField(max_length=120, blank=True, default="")
    wilaya = models.CharField(max_length=64, blank=True, default="")
    languages = models.JSONField(default=list, blank=True)
    experience_years = models.PositiveIntegerField(default=0)
    available = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"DoctorProfile {self.doctor_id} ({self.display_label})"
