"""DRF views for minimal non-clinical SubmitCase CQRS slice. Thin; no ML; no clinical logic."""

from __future__ import annotations

import hashlib
import json

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsDoctor, IsDoctorOrAdminMl
from accounts.roles import ROLE_ADMIN_ML
from triage import commands
from triage.models import (
    CASE_STATES,
    COMMAND_SUBMIT_CASE,
    SAFE_FINDINGS,
    SAFE_POSSIBLE_CAUSES,
    SCHEMA_VERSION,
    AuditRecord,
    Case,
    CaseState,
    new_correlation_id,
)
from triage.serializers import (
    CaseDTOSerializer,
    CommandResultSerializer,
    ConfirmTranscriptSerializer,
    RejectReportSerializer,
    ReuploadImagingSerializer,
    RetryFailedSerializer,
    SubmitCaseSerializer,
    ValidateReportSerializer,
)


def _canonical_payload(data: dict) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _payload_hash(data: dict) -> str:
    return hashlib.sha256(_canonical_payload(data).encode("utf-8")).hexdigest()


def _command_result(case: Case) -> dict:
    return CommandResultSerializer(
        {
            "schema_version": SCHEMA_VERSION,
            "case_id": case.case_id,
            "state": case.state,
            "accepted": True,
            "correlation_id": case.correlation_id,
            "idempotency_key": case.idempotency_key,
            "model_versions": [],
            "emitted_events": [],
        }
    ).data


def _urgency() -> dict:
    """Conservative unknown/not-evaluated urgency.

    No red-flag YAML has run. unknown != safe. Do NOT emit emergency=false for unevaluated cases.
    Keep doctor-in-loop + SAMU 190/197/198. reviewed_by=pending; clinician_confirmed=false; no clinical invention.
    """
    return {
        # `emergency` is required boolean; conservative unknown/not-evaluated => true, not `emergency=false`.
        "emergency": True,
        "urgency_label": "UNKNOWN",
        "emergency_contact": {
            "service": "SAMU",
            "number": "190",
            "configurable": True,
            "clinician_confirmed": False,
            "reviewed_by": "pending",
            "police": "197",
            "civil_protection": "198",
        },
        "doctor_always_in_loop": True,
        "wording": {
            "possible_causes_label": SAFE_POSSIBLE_CAUSES,
            "findings_label": SAFE_FINDINGS,
            "no_diagnosis": True,
            "doctor_always_in_loop": True,
            "emergency_samu_190": True,
            "not_a_medical_device": True,
        },
    }


def _case_dto(case: Case) -> dict:
    return CaseDTOSerializer(
        {
            "schema_version": SCHEMA_VERSION,
            "case_id": case.case_id,
            "state": case.state,
            "urgency": _urgency(),
            "model_versions": [],
            "created_at": case.created_at,
            "updated_at": case.updated_at,
            "partial": False,
        }
    ).data


class SubmitCaseView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request) -> Response:
        serializer = SubmitCaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)

        case_id = data["case_id"]
        idempotency_key = data["idempotency_key"]
        submitted_by_role = data.get("submitted_by_role")
        user_role = getattr(request.user, "role", None)

        if submitted_by_role is not None and submitted_by_role != user_role:
            return Response(
                {"detail": "submitted_by_role must match authenticated role; no role elevation."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Canonical request for idempotency; no transcript; no PII fields accepted.
        canonical_request = {
            "command": COMMAND_SUBMIT_CASE,
            "case_id": case_id,
            "idempotency_key": idempotency_key,
            "submitted_by_role": submitted_by_role,
            "language": data.get("language", ""),
            "actor_id": str(request.user.pk),
        }
        payload_hash = _payload_hash(canonical_request)

        with transaction.atomic():
            existing = Case.objects.select_for_update().filter(case_id=case_id).first()
            if existing is not None:
                if (
                    existing.owner_user_id != request.user.pk
                    or existing.command != COMMAND_SUBMIT_CASE
                    or existing.idempotency_key != idempotency_key
                    or existing.canonical_payload_hash != payload_hash
                ):
                    return Response(
                        {"detail": "Idempotency conflict or object conflict; same key must have same canonical request."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                return Response(_command_result(existing), status=status.HTTP_200_OK)

            correlation_id = new_correlation_id()
            case = Case.objects.create(
                case_id=case_id,
                owner_user=request.user,
                actor_role=user_role or "",
                submitted_by_role=submitted_by_role,
                state=CaseState.CREATED.value,
                command=COMMAND_SUBMIT_CASE,
                idempotency_key=idempotency_key,
                canonical_payload_hash=payload_hash,
                correlation_id=correlation_id,
            )
            AuditRecord.objects.create(
                case_id=case.case_id,
                actor_id=str(request.user.pk),
                actor_role=user_role or "",
                action=COMMAND_SUBMIT_CASE,
                version=SCHEMA_VERSION,
                schema_version=SCHEMA_VERSION,
                model_versions=[],
                correlation_id=correlation_id,
                idempotency_key=idempotency_key,
                state_before=None,
                state_after=CaseState.CREATED.value,
            )

        return Response(_command_result(case), status=status.HTTP_200_OK)


class CaseDTOView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, case_id) -> Response:
        case = get_object_or_404(Case, case_id=str(case_id))
        user_role = getattr(request.user, "role", None)
        if case.owner_user_id != request.user.pk and user_role != ROLE_ADMIN_ML:
            return Response({"detail": "Object permission denied."}, status=status.HTTP_403_FORBIDDEN)
        return Response(_case_dto(case), status=status.HTTP_200_OK)


class CaseStateListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request) -> Response:
        return Response({"schema_version": SCHEMA_VERSION, "states": list(CASE_STATES)})


# ----------------------------- contract-parity queries (read-only) -----------------------------

def _wording() -> dict:
    return {
        "possible_causes_label": SAFE_POSSIBLE_CAUSES,
        "findings_label": SAFE_FINDINGS,
        "no_diagnosis": True,
        "doctor_always_in_loop": True,
        "emergency_samu_190": True,
        "not_a_medical_device": True,
    }


def _report_dto(case: Case) -> dict:
    """Read-only ReportDTO; NOT a diagnosis; no invented clinical; always urgency + SAMU 190; no PII."""
    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case.case_id,
        "state": case.state,
        "urgency": _urgency(),
        "wording": _wording(),
        "possible_causes": [],  # possible causes to discuss with a doctor; no invented clinical content
        "findings": [],  # findings for the doctor to review; no invented clinical content
        "partial": False,
        "warnings": [],
        "model_versions": commands.model_versions(),
        "reviewed_by": case.reviewed_by or "pending",  # `pending→signed`; pseudonymous; no PII
    }


class ReportDTOView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, case_id) -> Response:
        case = get_object_or_404(Case, case_id=str(case_id))
        user_role = getattr(request.user, "role", None)
        if case.owner_user_id != request.user.pk and user_role != ROLE_ADMIN_ML:
            return Response({"detail": "Object permission denied."}, status=status.HTTP_403_FORBIDDEN)
        return Response(_report_dto(case), status=status.HTTP_200_OK)


class DoctorQueueView(APIView):
    permission_classes = [IsAuthenticated, IsDoctorOrAdminMl]

    def get(self, request) -> Response:
        items = [
            {
                "case_id": c.case_id,
                "state": c.state,
                "urgency": _urgency(),
                "model_versions": [],
            }
            for c in Case.objects.filter(state=CaseState.DOCTOR_REVIEW.value).order_by("id")
        ]
        return Response({"schema_version": SCHEMA_VERSION, "items": items}, status=status.HTTP_200_OK)


class ModelVersionsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request) -> Response:
        return Response(
            {
                "schema_version": SCHEMA_VERSION,
                "model_versions": commands.model_versions(),
                "imaging_slot": "imaging",
                "no_hardcoded_model": True,
            },
            status=status.HTTP_200_OK,
        )


# ----------------------------- contract-parity commands (CQRS) -----------------------------

class ConfirmTranscriptView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request) -> Response:
        serializer = ConfirmTranscriptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = dict(serializer.validated_data)
        return commands.confirm_transcript(
            case_id=d["case_id"],
            idempotency_key=d["idempotency_key"],
            confirmed=d["confirmed"],
            transcript=d.get("transcript"),
            user=request.user,
        )


class ReuploadImagingView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request) -> Response:
        serializer = ReuploadImagingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = dict(serializer.validated_data)
        return commands.reupload_imaging(
            case_id=d["case_id"],
            idempotency_key=d["idempotency_key"],
            reason=d.get("reason"),
            user=request.user,
        )


class ValidateReportView(APIView):
    permission_classes = [IsAuthenticated, IsDoctor]  # DOCTOR_REVIEW→VALIDATED requires real doctor; no admin-ml

    def post(self, request) -> Response:
        serializer = ValidateReportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = dict(serializer.validated_data)
        return commands.validate_report(
            case_id=d["case_id"],
            idempotency_key=d["idempotency_key"],
            actor_role=d["actor_role"],
            actor_id=d.get("actor_id"),
            signature=d.get("signature"),
            reviewed_by=d.get("reviewed_by"),
            final_label=d.get("final_label"),
            user=request.user,
        )


class RejectReportView(APIView):
    permission_classes = [IsAuthenticated, IsDoctor]  # doctor rejects; no admin-ml

    def post(self, request) -> Response:
        serializer = RejectReportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = dict(serializer.validated_data)
        return commands.reject_report(
            case_id=d["case_id"],
            idempotency_key=d["idempotency_key"],
            actor_role=d["actor_role"],
            actor_id=d.get("actor_id"),
            reason=d.get("reason"),
            user=request.user,
        )


class RetryFailedView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request) -> Response:
        serializer = RetryFailedSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = dict(serializer.validated_data)
        return commands.retry_failed(
            case_id=d["case_id"],
            idempotency_key=d["idempotency_key"],
            user=request.user,
        )
