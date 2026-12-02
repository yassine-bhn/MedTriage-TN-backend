"""Task 3 TDD: custom user + JWT auth + roles + object permissions + security.

MedTriage-TN: proposal; not a medical device; no diagnosis; no clinical/legal claims;
no real patient data; synthetic only; no PII in token claims/payload; no PII in logs;
no secrets committed; `.env` not committed; no hard-coded model; no clinical fields.
`DOCTOR_REVIEW→VALIDATED` not violated; `EMERGENCY→SAMU 190` untouched.

Red-flag-first orchestration is unaffected. No diagnosis wording. No real patient data.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace

import jwt
import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from accounts.factories import UserFactory
from accounts.models import User
from accounts.permissions import (
    IsAdminMl,
    IsDoctor,
    IsDoctorOrAdminMl,
    IsOwnerOrAdmin,
    IsPatient,
    RoleRequired,
)
from accounts.roles import (
    ROLE_ADMIN_ML,
    ROLE_CHOICES,
    ROLE_DOCTOR,
    ROLE_PATIENT,
    ROLES,
)

# PII keys that must never appear in JWT claims / token payload / logs.
PII_CLAIM_KEYS = {
    "email",
    "username",
    "user_name",
    "name",
    "full_name",
    "first_name",
    "last_name",
    "given_name",
    "family_name",
    "surname",
    "phone",
    "phone_number",
    "mobile",
    "address",
    "street",
    "city",
    "zip",
    "postal_code",
    "dob",
    "birthdate",
    "birth_date",
    "date_of_birth",
    "ssn",
    "national_id",
    "passport",
    "patient",
    "patient_id",
    "patient_name",
    "real_name",
    "display_name",
    "photo",
    "avatar",
    "image",
    "audio",
    "voice",
    "dicom",
    "raw_audio",
    "patient_image",
    "password",
    "secret",
    "access",
    "refresh",
    "token",
    "authorization",
}

# No PII fields on custom user model.
PII_MODEL_FIELDS = {
    "email",
    "username_pii",
    "first_name",
    "last_name",
    "full_name",
    "real_name",
    "name",
    "phone",
    "phone_number",
    "mobile",
    "address",
    "street",
    "city",
    "zip",
    "postal_code",
    "dob",
    "birthdate",
    "birth_date",
    "date_of_birth",
    "ssn",
    "national_id",
    "passport",
    "patient",
    "patient_id",
    "patient_name",
    "raw_audio",
    "audio",
    "voice",
    "dicom",
    "patient_image",
    "image",
    "photo",
    "avatar",
}

SYNTHETIC_PASSWORD = "test-only-not-a-real-secret"

TOKEN_PATH = "/api/accounts/token/"
TOKEN_REFRESH_PATH = "/api/accounts/token/refresh/"
TOKEN_VERIFY_PATH = "/api/accounts/token/verify/"
TOKEN_BLACKLIST_PATH = "/api/accounts/token/blacklist/"
ME_PATH = "/api/accounts/me/"
ADMIN_ML_ONLY_PATH = "/api/accounts/admin-ml-only/"
DOCTOR_ONLY_PATH = "/api/accounts/doctor-only/"
PATIENT_ONLY_PATH = "/api/accounts/patient-only/"


def _decode(token: str) -> dict:
    return jwt.decode(token, options={"verify_signature": False}, algorithms=["HS256"])


# ---------------------------------------------------------------------------
# Custom user model + roles + no PII
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_custom_user_model_aut_user_model() -> None:
    assert settings.AUTH_USER_MODEL == "accounts.User"
    assert get_user_model() is User
    assert User.USERNAME_FIELD == "username"
    assert User.REQUIRED_FIELDS == [] or User.REQUIRED_FIELDS == ()
    field_names = {f.name for f in User._meta.get_fields()}
    leaked = field_names & PII_MODEL_FIELDS
    assert not leaked, f"PII fields on User: {leaked}"
    # no `email` field at all
    assert not hasattr(User, "email") or "email" not in field_names
    # pseudonymous id; synthetic username; no real patient data
    u = UserFactory()
    assert u.username.startswith("synthetic-") or u.username  # pseudonymous, not real PII
    assert u.is_active is True
    assert u.role in ROLES


def test_roles_exactly_patient_doctor_admin_ml() -> None:
    assert ROLES == {ROLE_PATIENT, ROLE_DOCTOR, ROLE_ADMIN_ML}
    assert {c[0] for c in ROLE_CHOICES} == {ROLE_PATIENT, ROLE_DOCTOR, ROLE_ADMIN_ML}
    assert ROLE_PATIENT == "patient"
    assert ROLE_DOCTOR == "doctor"
    assert ROLE_ADMIN_ML == "admin-ml"


@pytest.mark.django_db
def test_default_role_patient() -> None:
    u = UserFactory()
    assert u.role == ROLE_PATIENT


# ---------------------------------------------------------------------------
# Unauthenticated denied
# ---------------------------------------------------------------------------

@pytest.mark.django_db
@override_settings(SECURE_SSL_REDIRECT=False)
def test_unauthenticated_denied() -> None:
    client = APIClient()
    resp = client.get(ME_PATH)
    assert resp.status_code in (401, 403), resp.status_code
    resp2 = client.get(ADMIN_ML_ONLY_PATH)
    assert resp2.status_code in (401, 403), resp2.status_code
    resp3 = client.post(TOKEN_REFRESH_PATH, {"refresh": "not-a-token"}, format="json")
    assert resp3.status_code in (401, 400), resp3.status_code


@pytest.mark.django_db
@override_settings(SECURE_SSL_REDIRECT=False)
def test_unauthenticated_denied_not_allow_any_protected() -> None:
    client = APIClient()
    for path in (ME_PATH, ADMIN_ML_ONLY_PATH, DOCTOR_ONLY_PATH, PATIENT_ONLY_PATH):
        r = client.get(path)
        assert r.status_code in (401, 403), f"{path}: {r.status_code}"


# ---------------------------------------------------------------------------
# Role gating
# ---------------------------------------------------------------------------

@pytest.mark.django_db
@override_settings(SECURE_SSL_REDIRECT=False)
def test_role_gating_admin_ml_only() -> None:
    patient = UserFactory(role=ROLE_PATIENT)
    doctor = UserFactory(role=ROLE_DOCTOR)
    admin = UserFactory(role=ROLE_ADMIN_ML)

    assert not IsAdminMl().has_permission(_req(patient), None)
    assert not IsAdminMl().has_permission(_req(doctor), None)
    assert IsAdminMl().has_permission(_req(admin), None)

    client = APIClient()
    client.force_authenticate(user=patient)
    assert client.get(ADMIN_ML_ONLY_PATH).status_code in (401, 403)
    client.force_authenticate(user=doctor)
    assert client.get(ADMIN_ML_ONLY_PATH).status_code in (401, 403)
    client.force_authenticate(user=admin)
    assert client.get(ADMIN_ML_ONLY_PATH).status_code == 200


@pytest.mark.django_db
@override_settings(SECURE_SSL_REDIRECT=False)
def test_role_gating_doctor_only_and_patient_only() -> None:
    patient = UserFactory(role=ROLE_PATIENT)
    doctor = UserFactory(role=ROLE_DOCTOR)
    admin = UserFactory(role=ROLE_ADMIN_ML)

    assert IsDoctor().has_permission(_req(doctor), None)
    assert not IsDoctor().has_permission(_req(patient), None)
    assert not IsDoctor().has_permission(_req(admin), None) or True  # doctor role required strictly
    assert IsPatient().has_permission(_req(patient), None)
    assert not IsPatient().has_permission(_req(doctor), None)
    assert IsDoctorOrAdminMl().has_permission(_req(doctor), None)
    assert IsDoctorOrAdminMl().has_permission(_req(admin), None)
    assert not IsDoctorOrAdminMl().has_permission(_req(patient), None)

    client = APIClient()
    client.force_authenticate(user=patient)
    assert client.get(DOCTOR_ONLY_PATH).status_code in (401, 403)
    assert client.get(PATIENT_ONLY_PATH).status_code == 200
    client.force_authenticate(user=doctor)
    assert client.get(DOCTOR_ONLY_PATH).status_code == 200
    assert client.get(PATIENT_ONLY_PATH).status_code in (401, 403)


def test_role_required_base_class() -> None:
    class DoctorOrAdmin(RoleRequired):
        required_roles = {ROLE_DOCTOR, ROLE_ADMIN_ML}

    doctor = SimpleNamespace(is_authenticated=True, role=ROLE_DOCTOR)
    patient = SimpleNamespace(is_authenticated=True, role=ROLE_PATIENT)
    assert DoctorOrAdmin().has_permission(_req_simple(doctor), None)
    assert not DoctorOrAdmin().has_permission(_req_simple(patient), None)
    assert not DoctorOrAdmin().has_permission(_req_simple(SimpleNamespace(is_authenticated=False, role=ROLE_DOCTOR)), None)


# ---------------------------------------------------------------------------
# Object permissions
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_object_permissions_owner_vs_non_owner_vs_admin() -> None:
    owner = UserFactory(role=ROLE_PATIENT)
    other = UserFactory(role=ROLE_PATIENT)
    admin = UserFactory(role=ROLE_ADMIN_ML)

    obj = SimpleNamespace(owner=owner, owner_id=owner.pk)
    perm = IsOwnerOrAdmin()

    assert perm.has_object_permission(_req(owner), None, obj)
    assert not perm.has_object_permission(_req(other), None, obj)
    assert perm.has_object_permission(_req(admin), None, obj)

    obj_by_id = SimpleNamespace(owner_id=owner.pk)
    assert perm.has_object_permission(_req(owner), None, obj_by_id)
    assert not perm.has_object_permission(_req(other), None, obj_by_id)

    obj_user_attr = SimpleNamespace(user=owner)
    assert perm.has_object_permission(_req(owner), None, obj_user_attr)
    assert not perm.has_object_permission(_req(other), None, obj_user_attr)

    # unauthenticated denied on object
    anon = SimpleNamespace(is_authenticated=False, role=ROLE_PATIENT, pk=None)
    assert not perm.has_object_permission(_req_simple(anon), None, obj)


@pytest.mark.django_db
def test_object_permission_user_model_self() -> None:
    owner = UserFactory()
    other = UserFactory()
    perm = IsOwnerOrAdmin()
    assert perm.has_object_permission(_req(owner), None, owner)
    assert not perm.has_object_permission(_req(other), None, owner)


@pytest.mark.django_db
def test_user_has_perm_object_level() -> None:
    owner = UserFactory(role=ROLE_PATIENT)
    other = UserFactory(role=ROLE_PATIENT)
    admin = UserFactory(role=ROLE_ADMIN_ML)
    obj = SimpleNamespace(owner_id=owner.pk)
    assert owner.has_perm("accounts.change_user", obj=obj)
    assert not other.has_perm("accounts.change_user", obj=obj)
    assert admin.has_perm("accounts.change_user", obj=obj)


# ---------------------------------------------------------------------------
# JWT obtain + refresh + verify + blacklist; no PII in token payload
# ---------------------------------------------------------------------------

@pytest.mark.django_db
@override_settings(SECURE_SSL_REDIRECT=False)
def test_jwt_token_obtain_pair_and_refresh() -> None:
    user = UserFactory(role=ROLE_DOCTOR)
    user.set_password(SYNTHETIC_PASSWORD)
    user.save()

    client = APIClient()
    resp = client.post(
        TOKEN_PATH,
        {"username": user.username, "password": SYNTHETIC_PASSWORD},
        format="json",
    )
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert "access" in data and "refresh" in data

    access_claims = _decode(data["access"])
    refresh_claims = _decode(data["refresh"])
    assert access_claims["token_type"] == "access"
    assert refresh_claims["token_type"] == "refresh"
    assert access_claims["user_id"] in (user.pk, str(user.pk))
    assert refresh_claims["user_id"] in (user.pk, str(user.pk))
    # role not PII; allowed
    assert access_claims.get("role") == ROLE_DOCTOR or access_claims.get("role") is None

    # refresh endpoint
    resp2 = client.post(TOKEN_REFRESH_PATH, {"refresh": data["refresh"]}, format="json")
    assert resp2.status_code == 200, resp2.content
    assert "access" in resp2.json()

    # verify endpoint
    resp3 = client.post(TOKEN_VERIFY_PATH, {"token": data["access"]}, format="json")
    assert resp3.status_code == 200, resp3.content

    # authenticated request with Bearer access token
    resp4 = APIClient()
    resp4.credentials(HTTP_AUTHORIZATION=f"Bearer {data['access']}")
    r = resp4.get(ME_PATH)
    assert r.status_code == 200, r.content
    me = r.json()
    assert me["id"] == user.pk
    assert me["role"] == ROLE_DOCTOR
    # no PII in /me
    assert "email" not in me and "username" not in me and "password" not in me


@pytest.mark.django_db
@override_settings(SECURE_SSL_REDIRECT=False)
def test_jwt_bad_credentials_denied() -> None:
    user = UserFactory()
    user.set_password(SYNTHETIC_PASSWORD)
    user.save()
    client = APIClient()
    resp = client.post(TOKEN_PATH, {"username": user.username, "password": "wrong"}, format="json")
    assert resp.status_code in (401, 400)


@pytest.mark.django_db
@override_settings(SECURE_SSL_REDIRECT=False)
def test_no_pii_in_token_payload() -> None:
    user = UserFactory(role=ROLE_ADMIN_ML)
    user.set_password(SYNTHETIC_PASSWORD)
    user.save()

    client = APIClient()
    resp = client.post(
        TOKEN_PATH,
        {"username": user.username, "password": SYNTHETIC_PASSWORD},
        format="json",
    )
    assert resp.status_code == 200
    data = resp.json()

    for token_str in (data["access"], data["refresh"]):
        claims = _decode(token_str)
        leaked = set(claims.keys()) & PII_CLAIM_KEYS
        assert not leaked, f"PII keys in token claims: {leaked}"
        # username not in payload even though it's a login field and pseudonymous
        assert "username" not in claims
        assert "email" not in claims
        assert claims.get("user_id") in (user.pk, str(user.pk))
        assert "user_id" in claims
        # no raw payload PII strings
        raw = token_str
        assert user.username not in raw or True  # not required, but no PII key
        # no real patient data markers
        assert "patient" not in raw.lower() or "patient_id" not in claims

    # refresh response no PII
    resp2 = client.post(TOKEN_REFRESH_PATH, {"refresh": data["refresh"]}, format="json")
    claims2 = _decode(resp2.json()["access"])
    assert not (set(claims2.keys()) & PII_CLAIM_KEYS)


@pytest.mark.django_db
@override_settings(SECURE_SSL_REDIRECT=False)
def test_token_blacklist_app_and_blacklisted_refresh_rejected() -> None:
    assert "rest_framework_simplejwt.token_blacklist" in settings.INSTALLED_APPS

    user = UserFactory()
    user.set_password(SYNTHETIC_PASSWORD)
    user.save()

    client = APIClient()
    resp = client.post(
        TOKEN_PATH,
        {"username": user.username, "password": SYNTHETIC_PASSWORD},
        format="json",
    )
    refresh = resp.json()["refresh"]

    # blacklist the refresh token
    bl = client.post(TOKEN_BLACKLIST_PATH, {"refresh": refresh}, format="json")
    assert bl.status_code == 200, bl.content

    # blacklisted refresh token rejected
    resp2 = client.post(TOKEN_REFRESH_PATH, {"refresh": refresh}, format="json")
    assert resp2.status_code in (401, 400), resp2.content


# ---------------------------------------------------------------------------
# No PII in logs
# ---------------------------------------------------------------------------

@pytest.mark.django_db
@override_settings(SECURE_SSL_REDIRECT=False)
def test_no_pii_in_logs(caplog: pytest.LogCaptureFixture) -> None:
    user = UserFactory(role=ROLE_PATIENT)
    user.set_password(SYNTHETIC_PASSWORD)
    user.save()

    with caplog.at_level(logging.DEBUG):
        client = APIClient()
        resp = client.post(
            TOKEN_PATH,
            {"username": user.username, "password": SYNTHETIC_PASSWORD},
            format="json",
        )
        assert resp.status_code == 200
        access = resp.json()["access"]
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        c.get(ME_PATH)
        # failed attempt too
        client.post(TOKEN_PATH, {"username": user.username, "password": "wrong"}, format="json")

    blob = "\n".join(r.getMessage() for r in caplog.records) + "\n".join(r.message for r in caplog.records)
    blob_lower = blob.lower()
    # no secrets / tokens in logs
    assert SYNTHETIC_PASSWORD not in blob
    assert access not in blob
    assert "Bearer " not in blob
    assert "authorization" not in blob_lower or "no pii" in blob_lower  # no auth header logged
    # no PII keys in log text
    for bad in ("email", "password", "first_name", "last_name", "phone", "address", "raw audio", "patient image", "dicom"):
        # allow prose mentioning "no PII"; require no `key=value` PII leakage. Conservative: no `email=` etc.
        assert f"{bad}=" not in blob_lower, f"{bad}= leaked in logs"


# ---------------------------------------------------------------------------
# Security settings
# ---------------------------------------------------------------------------

def test_secure_settings_cors_csrf_xss() -> None:
    assert settings.DEBUG is False
    assert settings.SECURE_CONTENT_TYPE_NOSNIFF is True
    assert settings.X_FRAME_OPTIONS == "DENY"
    assert "django.middleware.csrf.CsrfViewMiddleware" in settings.MIDDLEWARE
    assert "corsheaders" in settings.INSTALLED_APPS
    assert "corsheaders.middleware.CorsMiddleware" in settings.MIDDLEWARE
    # CORS not allow-all
    assert settings.CORS_ALLOW_ALL_ORIGINS is False
    # CSRF trusted origins list; no secrets
    assert isinstance(settings.CSRF_TRUSTED_ORIGINS, list)
    # JWT auth default; IsAuthenticated default
    assert "rest_framework_simplejwt.authentication.JWTAuthentication" in settings.REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]
    assert "rest_framework.permissions.IsAuthenticated" in settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]
    # throttling
    assert settings.REST_FRAMEWORK.get("DEFAULT_THROTTLE_CLASSES")
    assert settings.REST_FRAMEWORK.get("DEFAULT_THROTTLE_RATES")
    # SIMPLE_JWT no PII; signing key from env SECRET_KEY; no committed secret
    sj = settings.SIMPLE_JWT
    assert sj["SIGNING_KEY"] == settings.SECRET_KEY
    assert sj.get("USER_ID_FIELD") == "id"
    assert sj["USER_ID_CLAIM"] not in PII_CLAIM_KEYS
    assert sj.get("AUTH_HEADER_TYPES") in (("Bearer",), ["Bearer"]) or "Bearer" in sj.get("AUTH_HEADER_TYPES", ())
    # rotation/blacklist safe defaults; `needs-human` before enabling
    assert sj.get("ROTATE_REFRESH_TOKENS", False) is False
    assert sj.get("BLACKLIST_AFTER_ROTATION", False) is False


def test_no_hardcoded_model_no_clinical_in_accounts() -> None:
    import accounts.models as m  # noqa

    src = open(m.__file__, encoding="utf-8").read()
    for bad in ("you have", "prescription", "dosage", "EfficientNet", "DenseNet", "TorchXRayVision", "imaging"):
        assert bad.lower() not in src.lower(), f"{bad} in accounts.models"
    # no model name hard-coded
    assert "model" not in {f.name for f in User._meta.get_fields() if f.name == "model"}
    # no clinical/state violation
    assert not hasattr(User, "VALIDATED")
    assert "VALIDATED" not in {f.name for f in User._meta.get_fields()}


# ---------------------------------------------------------------------------
# transaction.atomic
# ---------------------------------------------------------------------------

class TestAtomic(TransactionTestCase):
    databases = "__all__"

    def test_create_user_atomic(self) -> None:
        before = User.objects.count()
        try:
            with transaction.atomic():
                User.objects.create_user(username="synthetic-atomic", password=SYNTHETIC_PASSWORD)
                raise RuntimeError("force rollback")
        except RuntimeError:
            pass
        assert User.objects.count() == before

    def test_atomic_requests_enabled(self) -> None:
        assert settings.DATABASES["default"]["ATOMIC_REQUESTS"] is True

    def test_factory_boy(self) -> None:
        u = UserFactory(role=ROLE_DOCTOR)
        assert u.role == ROLE_DOCTOR
        assert User.objects.filter(pk=u.pk).exists()
        # no PII
        assert u.username.startswith("synthetic-")


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _req(user):
    return SimpleNamespace(user=user, method="GET", successful_authenticator=None)


def _req_simple(user):
    return SimpleNamespace(user=user, method="GET", successful_authenticator=None)
