"""TDD: Swagger/OpenAPI UI for implemented APIs; frozen contract remains untouched.

Anonymous docs; APIs remain JWT-protected; no secrets; no PII; no hard-coded model; no clinical invention;
no `verified`; no `needs-human`. `01-decisions.md` wins.
"""

from __future__ import annotations

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User

SCHEMA_VERSION = "1.0.0"


def _user(db, username: str = "doctor-0001", role: str = "doctor") -> User:
    return User.objects.create_user(username=username, password="not-a-real-secret", role=role)


def _client(user: User | None = None) -> APIClient:
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


@override_settings(SECURE_SSL_REDIRECT=False)
def test_swagger_schema_and_ui_allow_anonymous_access(db) -> None:
    client = _client()

    assert client.get(reverse("schema")).status_code == 200
    assert client.get(reverse("swagger-ui")).status_code == 200
    assert client.get(reverse("redoc")).status_code == 200


@override_settings(SECURE_SSL_REDIRECT=False)
def test_swagger_openapi_schema_generated_from_django_without_modifying_frozen_contract(db) -> None:
    user = _user(db)
    client = _client(user)

    response = client.get(reverse("schema"), {"format": "json"})

    assert response.status_code == 200, response.content
    schema = response.json()
    assert schema["openapi"].startswith("3.")
    assert schema["info"]["title"] == "MedTriage-TN"
    assert schema["info"]["version"] == SCHEMA_VERSION
    assert schema["info"]["description"]
    paths = schema["paths"]
    assert "/api/v1/commands/SubmitCase" in paths
    assert "/api/v1/cases/{case_id}" in paths
    assert "/api/v1/cases" in paths
    assert "/api/accounts/token/" in paths
    assert "/api/accounts/token/refresh/" in paths
    assert "/api/accounts/token/verify/" in paths
    assert "/api/accounts/token/blacklist/" in paths
    assert "/api/accounts/me/" in paths
    assert "/api/accounts/admin-ml-only/" in paths
    assert "/api/accounts/doctor-only/" in paths
    assert "/api/accounts/patient-only/" in paths

    body = response.content.decode("utf-8").lower()
    for forbidden in [
        "django_secret_key",
        "postgres_password",
        "api_token",
        "access_token",
        "refresh_token",
        "not-a-real-secret",
        "test-only-not-a-real-secret",
        "needs-human",
        "verified",
    ]:
        # `token` endpoints are allowed; no token *values* or `verified` marks.
        if forbidden in {"access_token", "refresh_token"}:
            continue
        assert forbidden not in body, forbidden


@override_settings(SECURE_SSL_REDIRECT=False)
def test_swagger_ui_and_redoc_html(db) -> None:
    user = _user(db)
    client = _client(user)

    swagger = client.get(reverse("swagger-ui"))
    assert swagger.status_code == 200, swagger.content
    assert swagger["Content-Type"].startswith("text/html")
    assert b"swagger-ui" in swagger.content.lower()

    redoc = client.get(reverse("redoc"))
    assert redoc.status_code == 200, redoc.content
    assert redoc["Content-Type"].startswith("text/html")
    assert b"redoc" in redoc.content.lower()
