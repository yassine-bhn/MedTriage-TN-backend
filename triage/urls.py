"""URLs for triage CQRS slice."""

from __future__ import annotations

from django.urls import path

from triage.views import CaseDTOView, CaseStateListView, SubmitCaseView

app_name = "triage"

urlpatterns = [
    path("api/v1/commands/SubmitCase", SubmitCaseView.as_view(), name="SubmitCase"),
    path("api/v1/cases/<uuid:case_id>", CaseDTOView.as_view(), name="case-dto"),
    path("api/v1/cases", CaseStateListView.as_view(), name="case-states"),
]
