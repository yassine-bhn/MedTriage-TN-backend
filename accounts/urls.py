"""URLs for accounts: JWT token endpoints + minimal protected views. No PII. No secrets."""

from __future__ import annotations

from django.urls import path

from accounts.views import (
    AdminMlOnlyView,
    DoctorOnlyView,
    MedTriageTokenObtainPairView,
    MeView,
    PatientOnlyView,
    TokenBlacklistView,
    TokenRefreshView,
    TokenVerifyView,
)

app_name = "accounts"

urlpatterns = [
    # JWT token endpoints; `djangorestframework-simplejwt`; `token_blacklist`.
    path("token/", MedTriageTokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("token/verify/", TokenVerifyView.as_view(), name="token_verify"),
    path("token/blacklist/", TokenBlacklistView.as_view(), name="token_blacklist"),
    # minimal protected endpoints for role gating / object perms / no-PII checks
    path("me/", MeView.as_view(), name="me"),
    path("admin-ml-only/", AdminMlOnlyView.as_view(), name="admin_ml_only"),
    path("doctor-only/", DoctorOnlyView.as_view(), name="doctor_only"),
    path("patient-only/", PatientOnlyView.as_view(), name="patient_only"),
]
