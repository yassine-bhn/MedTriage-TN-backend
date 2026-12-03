"""Root URL configuration for MedTriage-TN backend.

proposal; no clinical output; no diagnosis; no PII; synthetic only.
Task 1 scaffold + Task 3 accounts JWT. `01-decisions.md` wins; `vision/` unedited.
"""

from __future__ import annotations

from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    # Swagger/OpenAPI; anonymous docs; actual APIs remain JWT; no secrets; no PII; frozen contract remains source-of-truth.
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    # custom user + JWT token endpoints + role-gated views; no PII in events/logs; no clinical output.
    path("api/accounts/", include("accounts.urls")),
    # triage CQRS slice; contract paths under /api/v1/.
    path("", include("triage.urls")),
]
