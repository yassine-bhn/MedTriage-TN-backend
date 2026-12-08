"""DRF serializers for minimal non-clinical SubmitCase.

Frozen contract is source-of-truth; this slice is narrower.
additionalProperties false; reject transcript; no PII; no clinical fields; no hard-coded model.
"""

from __future__ import annotations

from rest_framework import serializers

from accounts.roles import ROLES
from triage.models import CASE_STATES, COMMAND_SUBMIT_CASE

ALLOWED_FIELDS = {
    "case_id",
    "idempotency_key",
    "submitted_by_role",
    "language",
    # `transcript` intentionally NOT allowed in this slice; no transcript storage; no PII detection.
}

IDEMPOTENCY_KEY_RE = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"


class RejectUnknownFieldsSerializer(serializers.Serializer):
    """DRF ignores unknown fields by default; reject them for additionalProperties=false."""

    reject_transcript = True  # `SubmitCase` rejects transcript; `ConfirmTranscript` allows it.

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = sorted(set(data.keys()) - set(self.fields.keys()))
            if unknown:
                raise serializers.ValidationError(
                    {field: "Unknown field; additionalProperties=false; not accepted in this slice." for field in unknown}
                )
            if self.reject_transcript and "transcript" in data:
                raise serializers.ValidationError(
                    {"transcript": "transcript not accepted; no transcript storage; no PII detection in this slice."}
                )
        return super().to_internal_value(data)


class SubmitCaseSerializer(RejectUnknownFieldsSerializer):
    case_id = serializers.UUIDField(required=True)
    idempotency_key = serializers.RegexField(regex=IDEMPOTENCY_KEY_RE, required=True, max_length=128)
    submitted_by_role = serializers.ChoiceField(choices=sorted(ROLES), required=False)
    language = serializers.CharField(required=False, allow_blank=True, max_length=32, default="")

    def validate(self, attrs):
        case_id = attrs["case_id"]
        attrs["case_id"] = str(case_id)
        attrs.setdefault("submitted_by_role", None)
        attrs.setdefault("language", "")
        return attrs


class ModelVersionSerializer(RejectUnknownFieldsSerializer):
    slot = serializers.CharField()
    adapter = serializers.CharField()
    version = serializers.CharField()


class WordingSerializer(RejectUnknownFieldsSerializer):
    possible_causes_label = serializers.CharField()
    findings_label = serializers.CharField()
    no_diagnosis = serializers.BooleanField(default=True)
    doctor_always_in_loop = serializers.BooleanField(default=True)
    emergency_samu_190 = serializers.BooleanField(default=True)
    not_a_medical_device = serializers.BooleanField(default=True)


class SamuEmergencyContactSerializer(RejectUnknownFieldsSerializer):
    service = serializers.ChoiceField(choices=("SAMU",))
    number = serializers.CharField()
    configurable = serializers.BooleanField(default=True)
    clinician_confirmed = serializers.BooleanField(default=False)
    reviewed_by = serializers.CharField(default="pending")
    police = serializers.CharField(required=False)
    civil_protection = serializers.CharField(required=False)


class UrgencySerializer(RejectUnknownFieldsSerializer):
    emergency = serializers.BooleanField()
    urgency_label = serializers.ChoiceField(choices=("EMERGENCY", "ROUTINE", "UNKNOWN"))
    emergency_contact = SamuEmergencyContactSerializer()
    doctor_always_in_loop = serializers.BooleanField(default=True)
    wording = WordingSerializer()


class CommandResultSerializer(RejectUnknownFieldsSerializer):
    schema_version = serializers.CharField()
    case_id = serializers.CharField()
    state = serializers.ChoiceField(choices=CASE_STATES)
    accepted = serializers.BooleanField()
    correlation_id = serializers.CharField()
    idempotency_key = serializers.CharField()
    model_versions = serializers.ListField(child=ModelVersionSerializer(), default=list)
    emitted_events = serializers.ListField(
        child=serializers.ChoiceField(choices=("FUSION_RESULT", "DOCTOR_VALIDATED")),
        default=list,
        required=False,
    )


class CaseDTOSerializer(RejectUnknownFieldsSerializer):
    schema_version = serializers.CharField()
    case_id = serializers.CharField(read_only=True)
    state = serializers.ChoiceField(choices=CASE_STATES)
    urgency = UrgencySerializer()
    model_versions = serializers.ListField(child=ModelVersionSerializer(), default=list)
    created_at = serializers.DateTimeField(required=False, read_only=True)
    updated_at = serializers.DateTimeField(required=False, read_only=True)
    partial = serializers.BooleanField(required=False, default=False, read_only=True)


# ----------------------------- contract-parity command serializers -----------------------------

class ConfirmTranscriptSerializer(RejectUnknownFieldsSerializer):
    reject_transcript = False  # `ConfirmTranscript` accepts synthetic transcript; no PII in logs/events; no silent use

    case_id = serializers.CharField(required=True, max_length=64)
    idempotency_key = serializers.RegexField(regex=IDEMPOTENCY_KEY_RE, required=True, max_length=128)
    confirmed = serializers.BooleanField(required=True)
    transcript = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=20000, default=None)


class ReuploadImagingSerializer(RejectUnknownFieldsSerializer):
    case_id = serializers.CharField(required=True, max_length=64)
    idempotency_key = serializers.RegexField(regex=IDEMPOTENCY_KEY_RE, required=True, max_length=128)
    reason = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=512, default=None)


class ValidateReportSerializer(RejectUnknownFieldsSerializer):
    case_id = serializers.CharField(required=True, max_length=64)
    idempotency_key = serializers.RegexField(regex=IDEMPOTENCY_KEY_RE, required=True, max_length=128)
    actor_role = serializers.ChoiceField(choices=("doctor",), required=True)  # contract const doctor; no role elevation
    actor_id = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=64, default=None)
    signature = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=255, default=None)
    reviewed_by = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=128, default=None)
    final_label = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=255, default=None)


class RejectReportSerializer(RejectUnknownFieldsSerializer):
    case_id = serializers.CharField(required=True, max_length=64)
    idempotency_key = serializers.RegexField(regex=IDEMPOTENCY_KEY_RE, required=True, max_length=128)
    actor_role = serializers.ChoiceField(choices=("doctor",), required=True)  # contract const doctor; no role elevation
    actor_id = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=64, default=None)
    reason = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=512, default=None)


class RetryFailedSerializer(RejectUnknownFieldsSerializer):
    case_id = serializers.CharField(required=True, max_length=64)
    idempotency_key = serializers.RegexField(regex=IDEMPOTENCY_KEY_RE, required=True, max_length=128)


COMMAND_NAME = COMMAND_SUBMIT_CASE
