"""Root URL configuration for MedTriage-TN backend.

proposal; no clinical output; no diagnosis; no PII; synthetic only.
Task 1 scaffold + Task 3 accounts JWT. `01-decisions.md` wins; `vision/` unedited.
"""

from __future__ import annotations

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    # Task 3: custom user + JWT token endpoints + role-gated views; no PII; no clinical.
    path("api/accounts/", include("accounts.urls")),
]
