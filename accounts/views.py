"""DRF views. Thin; no domain logic; no ML; no clinical; no diagnosis; no PII.

Token endpoints via `djangorestframework-simplejwt`. `MedTriageTokenObtainPairView` no-PII tokens.
Role-gated views; object permissions via `IsOwnerOrAdmin`. `IsAuthenticated`.
`DOCTOR_REVIEW→VALIDATED` not violated; `EMERGENCY→SAMU 190` untouched; no hard-coded model.
"""

from __future__ import annotations

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import (
    TokenBlacklistView,
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
)

from accounts.permissions import IsAdminMl, IsDoctor, IsOwnerOrAdmin, IsPatient
from accounts.serializers import MedTriageTokenObtainPairSerializer

__all__ = [
    "MedTriageTokenObtainPairView",
    "TokenRefreshView",
    "TokenVerifyView",
    "TokenBlacklistView",
    "MeView",
    "AdminMlOnlyView",
    "DoctorOnlyView",
    "PatientOnlyView",
    "OwnerObjectView",
]


class MedTriageTokenObtainPairView(TokenObtainPairView):
    """JWT obtain pair; no PII in token claims; `AllowAny` for obtaining tokens."""

    serializer_class = MedTriageTokenObtainPairSerializer


class MeView(APIView):
    """Current pseudonymous user DTO. No PII. No domain logic."""

    permission_classes = [IsAuthenticated]

    def get(self, request) -> Response:
        user = request.user
        return Response(
            {
                "id": user.pk,
                "role": getattr(user, "role", None),
                "is_active": getattr(user, "is_active", True),
            }
        )


class AdminMlOnlyView(APIView):
    """Role gating: `admin-ml` only. No clinical; no model promotion."""

    permission_classes = [IsAuthenticated, IsAdminMl]

    def get(self, request) -> Response:
        return Response({"ok": True, "role": request.user.role})


class DoctorOnlyView(APIView):
    """Role gating: `doctor` only. Doctor always in loop; no diagnosis; no auto-validate."""

    permission_classes = [IsAuthenticated, IsDoctor]

    def get(self, request) -> Response:
        return Response({"ok": True, "role": request.user.role})


class PatientOnlyView(APIView):
    """Role gating: `patient` only."""

    permission_classes = [IsAuthenticated, IsPatient]

    def get(self, request) -> Response:
        return Response({"ok": True, "role": request.user.role})


class OwnerObjectView(APIView):
    """Object-level permission example: `IsOwnerOrAdmin`. No PII. No domain model."""

    permission_classes = [IsAuthenticated, IsOwnerOrAdmin]
