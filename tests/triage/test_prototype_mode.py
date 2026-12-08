"""CH6 prototype mode: additive, synthetic, no safety downgrade, no PII, schema_version, no silent drop."""
from __future__ import annotations

import uuid

import pytest
from rest_framework.test import APIClient
from accounts.models import User

SCHEMA_VERSION = "1.0.0"


def _authed():
    c = APIClient()
    u = User.objects.create_user(username=f'u-{uuid.uuid4()}', password='x')
    c.force_authenticate(user=u)
    return c


@pytest.mark.django_db
def test_prototype_mode_explicit_and_safety_retained():
    c = _authed()
    r = c.get("/api/v1/prototype")
    assert r.status_code == 200
    data = r.json()
    assert data["schema_version"] == SCHEMA_VERSION
    assert "prototype_mode" in data and isinstance(data["prototype_mode"], bool)
    s = data["safety"]
    # clinical safety never downgraded
    assert s["not_a_diagnosis"] and s["rules_before_models"] and s["red_flag_yaml_no_ml"]
    assert s["emergency_samu_190"] and s["emergency_police_197"] and s["emergency_civil_protection_198"]
    assert s["emergency_synchronous_vs_eventual"]
    assert s["doctor_review_then_validated"] and s["real_doctor_confirms_including_medicine"]
    assert s["no_medical_claims_from_voice"] and s["transcript_confirmation_mandatory"]
    assert s["no_pii"] and s["no_silent_drop"]
    assert s["prototype_cannot_downgrade_safety"] and s["prototype_excluded_from_training_and_promotion"]
    assert s["medication_only_via_doctor_confirmed_medicines_slot"] and s["no_medication_in_prototype"] and s["no_invented_dosage"]
    # retained safety screens list
    assert "EMERGENCY_SAMU_190" in data["retained_screens_safety"]
    assert "DOCTOR_REVIEW->VALIDATED" in data["retained_screens_safety"]
    assert "burned_in_id_check" in data["retained_screens_safety"]


@pytest.mark.django_db
def test_prototype_report_three_languages_not_validated_not_diagnosis():
    c = _authed()
    for lang in ("DERJA_TN", "FR", "EN"):
        r = c.get(f"/api/v1/prototype/report?language={lang}")
        assert r.status_code == 200
        d = r.json()
        assert d["schema_version"] == SCHEMA_VERSION
        assert d["synthetic"] and d["not_a_diagnosis"]
        assert d["validation_state"] == "DOCTOR_REVIEW"  # not auto VALIDATED
        assert d["language"] == lang
        assert set(d["languages"]) == {"DERJA_TN", "FR", "EN"}
        assert d["report"]["samu"]  # SAMU present per language
        assert "190" in d["report"]["samu"]
    # unknown language falls back safely to DERJA_TN
    r = c.get("/api/v1/prototype/report?language=XX")
    assert r.json()["language"] == "DERJA_TN"


@pytest.mark.django_db
def test_prototype_analysis_status_partial_no_silent_drop():
    c = _authed()
    r = c.get(f"/api/v1/prototype/analysis-status/{uuid.uuid4()}")
    d = r.json()
    assert d["schema_version"] == SCHEMA_VERSION
    assert d["partial_results_valid"] and d["no_silent_drop"]
    assert d["retry"]["safe"] and d["retry"]["manual"]
    keys = [s["key"] for s in d["steps"]]
    assert keys == ["transcription", "image", "report"]


@pytest.mark.django_db
def test_reserve_voice_analysis_noop_bientot_no_clinical_output():
    c = _authed()
    r = c.post("/api/v1/prototype/voice-analysis", data={}, content_type="application/json")
    assert r.status_code == 200
    d = r.json()
    assert d["noop"] and d["status"] == "BIENTOT"
    assert d["no_clinical_output"] and d["no_medical_claims_from_voice"] and d["non_trained"]
    assert d["no_silent_drop"] and d["schema_version"] == SCHEMA_VERSION


def test_existing_cqrs_endpoints_unaffected():
    # additive only: no rename/removal
    from triage import urls

    names = {p.name for p in urls.urlpatterns}
    assert {"SubmitCase", "ConfirmTranscript", "ValidateReport", "RejectReport", "RetryFailed", "model-versions", "doctor-queue"}.issubset(names)
    assert {"prototype-mode", "prototype-report", "prototype-analysis-status", "prototype-voice-analysis"}.issubset(names)


@pytest.mark.django_db
@pytest.mark.parametrize("cmd", ["SubmitChatMessage","AttachImage","StartAnalysis","EndVoiceCall","RecordTranscription","SetReportLanguage","RequestReportTts","ReserveVoiceAnalysis","ValidateCase"])
def test_prototype_cqrs_commands_additive_no_silent_drop_no_safety_downgrade(cmd):
    c = _authed()
    r = c.post(f"/api/v1/prototype/commands/{cmd}", data={}, content_type="application/json")
    assert r.status_code == 200, r.content
    d = r.json()
    assert d["schema_version"] == SCHEMA_VERSION
    assert d["command"] == cmd and d["accepted"]
    assert d["noop_prototype"] and d["no_clinical_output"] and d["no_pii"]
    assert d["red_flag_first_synchronous_samu_190"] and d["emergency_samu_190"]
    assert d["no_silent_drop"] and d["not_fed_to_training_or_promotion"]
    assert "ValidateReport" in d["note_real_validation"]


@pytest.mark.django_db
def test_unknown_prototype_command_no_silent_drop():
    c = _authed()
    r = c.post("/api/v1/prototype/commands/Nope", data={}, content_type="application/json")
    assert r.status_code == 400
    assert r.json()["no_silent_drop"] is True
