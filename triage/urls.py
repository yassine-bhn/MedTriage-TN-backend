"""URLs for triage CQRS slice + contract-parity endpoints."""

from __future__ import annotations

from django.urls import path

from triage.prototype_views import (
    PrototypeAnalysisStatusView,
    PrototypeCommandView,
    PrototypeModeView,
    PrototypeReportView,
    ReserveVoiceAnalysisView,
)
from triage.views import (
    CaseDTOView,
    CaseStateListView,
    ConfirmTranscriptView,
    DoctorQueueView,
    ModelVersionsView,
    RejectReportView,
    ReportDTOView,
    RetryFailedView,
    ReuploadImagingView,
    SubmitCaseView,
    ValidateReportView,
)

app_name = "triage"

urlpatterns = [
    # CQRS commands (write); contract paths under /api/v1/
    path("api/v1/commands/SubmitCase", SubmitCaseView.as_view(), name="SubmitCase"),
    path("api/v1/commands/ConfirmTranscript", ConfirmTranscriptView.as_view(), name="ConfirmTranscript"),
    path("api/v1/commands/ReuploadImaging", ReuploadImagingView.as_view(), name="ReuploadImaging"),
    path("api/v1/commands/ValidateReport", ValidateReportView.as_view(), name="ValidateReport"),
    path("api/v1/commands/RejectReport", RejectReportView.as_view(), name="RejectReport"),
    path("api/v1/commands/RetryFailed", RetryFailedView.as_view(), name="RetryFailed"),
    # read-only DTOs / projections
    path("api/v1/cases/<uuid:case_id>", CaseDTOView.as_view(), name="case-dto"),
    path("api/v1/cases/<uuid:case_id>/report", ReportDTOView.as_view(), name="case-report"),
    path("api/v1/cases", CaseStateListView.as_view(), name="case-states"),
    path("api/v1/doctor/queue", DoctorQueueView.as_view(), name="doctor-queue"),
    path("api/v1/models", ModelVersionsView.as_view(), name="model-versions"),
    # CH6 additive prototype mode (synthetic; no safety downgrade; no PII; schema_version=1.0.0)
    path("api/v1/prototype", PrototypeModeView.as_view(), name="prototype-mode"),
    path("api/v1/prototype/report/<uuid:case_id>", PrototypeReportView.as_view(), name="prototype-report"),
    path("api/v1/prototype/report", PrototypeReportView.as_view(), name="prototype-report-anon"),
    path("api/v1/prototype/analysis-status/<uuid:case_id>", PrototypeAnalysisStatusView.as_view(), name="prototype-analysis-status"),
    path("api/v1/prototype/voice-analysis", ReserveVoiceAnalysisView.as_view(), name="prototype-voice-analysis"),
    path("api/v1/prototype/commands/<str:kind>", PrototypeCommandView.as_view(), name="prototype-commands"),
]
