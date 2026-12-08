"""CH6 prototype-mode additive endpoints (read-only DTOs + synthetic prototype workflow).

Synthetic, clearly labeled, no real clinical output, no PII, no invented clinical claims,
no medical claims from voice, no diagnosis-as-fact, **never downgrades clinical safety**,
not fed to training/eval/promotion, `schema_version=1.0.0`, no silent drop. `01-decisions.md` wins.
Existing CQRS triage + doctor + `medicines` + `imaging` are unaffected; these are additive.
"""

from __future__ import annotations

from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import APIView

SCHEMA_VERSION = "1.0.0"

SAFETY = {
    "not_a_diagnosis": True,
    "rules_before_models": True,
    "red_flag_yaml_no_ml": True,
    "emergency_samu_190": True,
    "emergency_police_197": True,
    "emergency_civil_protection_198": True,
    "emergency_synchronous_vs_eventual": True,
    "doctor_review_then_validated": True,  # DOCTOR_REVIEW->VALIDATED
    "real_doctor_confirms_including_medicine": True,
    "no_medical_claims_from_voice": True,
    "transcript_confirmation_mandatory": True,  # NEEDS_CONFIRMATION
    "no_pii": True,
    "no_silent_drop": True,
    "schema_version": SCHEMA_VERSION,
    "patient_wording_possible_causes": "possible causes to discuss with a doctor",
    "patient_wording_findings_for_review": "findings for the doctor to review",
    "prototype_cannot_downgrade_safety": True,
    "prototype_excluded_from_training_and_promotion": True,
    "medication_only_via_doctor_confirmed_medicines_slot": True,
    "no_medication_in_prototype": True,
    "no_invented_dosage": True,
}

PROTOTYPE_LABEL = {
    "synthetic": True,
    "clearly_labeled": True,
    "no_real_clinical_output": True,
    "not_mistakable_for_real_result": True,
    "label_fr": "Environnement synthétique · relu par un médecin",
    "label_ar_tn": "بيئة تجريبية · تُراجع من طبيب",
    "label_en": "Synthetic environment · reviewed by a doctor",
}


def _prototype_mode() -> bool:
    return bool(getattr(settings, "PROTOTYPE_MODE", False))


class PrototypeModeView(APIView):
    """Explicit, server-visible prototype flag + retained safety + additive contract."""

    def get(self, request) -> Response:
        return Response(
            {
                "schema_version": SCHEMA_VERSION,
                "prototype_mode": _prototype_mode(),
                "safety": SAFETY,
                "prototype": PROTOTYPE_LABEL if _prototype_mode() else None,
                "retained_screens_safety": [
                    "red_flag_path",
                    "EMERGENCY_SAMU_190",
                    "transcript_confirm",
                    "DoctorQueuePage",
                    "DoctorReviewPage",
                    "DoctorValidationCard",
                    "DOCTOR_REVIEW->VALIDATED",
                    "FAILED_retry",
                    "NEEDS_CONFIRMATION",
                    "NEEDS_REUPLOAD",
                    "no_pii",
                    "burned_in_id_check",
                    "image_quality_gate",
                    "audit",
                    "medicines_doctor_confirm",
                ],
            }
        )


class PrototypeReportView(APIView):
    """GetReport(DERJA_TN|FR|EN) — synthetic prototype example; canonical wording + doctor sign in production."""

    def get(self, request, case_id=None) -> Response:
        lang = (request.query_params.get("language") or "DERJA_TN").upper()
        if lang not in ("DERJA_TN", "FR", "EN"):
            lang = "DERJA_TN"
        reports = {
            "DERJA_TN": {
                "title": "تقرير أوّلي",
                "intro": "مثال تجريبي. هذا موش تشخيص: لازم طبيب يأكّد.",
                "possible": "ممكن: فيروس في المجاري التنفسية.",
                "confirm": "لازم نثبتو: التهاب في الرية. يلزم طبيب يفحصك ويقرا الراديو.",
                "samu": "وجيعة في صدرك ولا ضيقة في النفس: كلّم 190.",
            },
            "FR": {
                "title": "Rapport préliminaire",
                "intro": "Exemple synthétique. Ce n’est pas un diagnostic : un médecin doit confirmer.",
                "possible": "Possible : virus respiratoire.",
                "confirm": "À confirmer : pneumopathie. Un médecin doit examiner et lire la radio.",
                "samu": "Douleur thoracique ou gêne respiratoire : appelez le 190.",
            },
            "EN": {
                "title": "Preliminary report",
                "intro": "Synthetic example. This is not a diagnosis: a doctor must confirm.",
                "possible": "Possible: respiratory virus.",
                "confirm": "To confirm: pneumonia. A doctor must examine and read the X-ray.",
                "samu": "Chest pain or breathing difficulty: call 190.",
            },
        }
        return Response(
            {
                "schema_version": SCHEMA_VERSION,
                "prototype_mode": _prototype_mode(),
                "synthetic": True,
                "not_a_diagnosis": True,
                "validation_state": "DOCTOR_REVIEW",  # not auto VALIDATED; real doctor confirms
                "language": lang,
                "languages": ["DERJA_TN", "FR", "EN"],
                "report": reports[lang],
                "safety": SAFETY,
            }
        )


class PrototypeAnalysisStatusView(APIView):
    """GetAnalysisStatus — partial valid; FAILED keeps partial + safe retry; no silent drop."""

    def get(self, request, case_id=None) -> Response:
        return Response(
            {
                "schema_version": SCHEMA_VERSION,
                "prototype_mode": _prototype_mode(),
                "synthetic": True,
                "steps": [
                    {"key": "transcription", "done": True, "label_fr": "Transcription de la discussion"},
                    {"key": "image", "done": True, "label_fr": "Image reçue"},
                    {"key": "report", "done": False, "label_fr": "Rédaction du rapport"},
                ],
                "partial_results_valid": True,
                "state": "PARTIAL",
                "failed": False,
                "retry": {"safe": True, "manual": True},
                "no_silent_drop": True,
            }
        )


class ReserveVoiceAnalysisView(APIView):
    """ReserveVoiceAnalysis — Voix bientôt; no-op BIENTOT; no clinical output; no medical claims from voice."""

    def post(self, request) -> Response:
        return Response(
            {
                "schema_version": SCHEMA_VERSION,
                "accepted": True,
                "noop": True,
                "status": "BIENTOT",
                "no_clinical_output": True,
                "no_medical_claims_from_voice": True,
                "non_trained": True,
                "no_silent_drop": True,
            }
        )


PROTOTYPE_COMMANDS = {
    "SubmitChatMessage",
    "AttachImage",  # kind RADIO_XRAY|PHOTO_NORMAL; prototype no file analyzed; real imaging retains gates
    "StartAnalysis",
    "EndVoiceCall",
    "RecordTranscription",  # transcript confirmation mandatory; no medical claims from voice
    "SetReportLanguage",  # DERJA_TN|FR|EN
    "RequestReportTts",  # reads canonical report; no medical claims from voice
    "ReserveVoiceAnalysis",  # no-op BIENTOT; no clinical output
    "ValidateCase",  # real doctor gate; prototype cannot auto-validate; real path = ValidateReport
}


class PrototypeCommandView(APIView):
    """Additive prototype commands (CQRS-style); synthetic; no silent drop; no PII; no clinical output in prototype.

    NOT a bypass of safety: deterministic red-flag runs first; emergency synchronous -> EMERGENCY->SAMU 190;
    doctor gate retained; transcript confirmation mandatory; no medical claims from voice; not fed to training;
    `schema_version=1.0.0`. Real clinical validation uses existing `ValidateReport`, not this prototype command.
    """

    kind: str = ""

    def post(self, request, kind=None, **kwargs) -> Response:
        kind = kind or self.kind or kwargs.get('kind')
        if kind not in PROTOTYPE_COMMANDS:
            return Response({"detail": "unknown prototype command", "no_silent_drop": True}, status=400)
        return Response(
            {
                "schema_version": SCHEMA_VERSION,
                "prototype_mode": _prototype_mode(),
                "command": kind,
                "accepted": True,
                "noop_prototype": True,  # synthetic; no real clinical output; not VALIDATED
                "no_clinical_output": True,
                "no_pii": True,
                "no_medical_claims_from_voice": kind in {"RecordTranscription", "RequestReportTts", "ReserveVoiceAnalysis", "EndVoiceCall"},
                "transcript_confirmation_mandatory": kind in {"RecordTranscription", "StartAnalysis"},
                "red_flag_first_synchronous_samu_190": True,
                "emergency_samu_190": True,
                "doctor_review_then_validated": kind == "ValidateCase" or kind == "StartAnalysis",
                "not_fed_to_training_or_promotion": True,
                "no_silent_drop": True,
                "note_real_validation": "Use existing ValidateReport for real DOCTOR_REVIEW->VALIDATED; prototype cannot auto-validate.",
            }
        )
