"""Django app config for `accounts` (custom user + roles + object permissions).

MedTriage-TN proposal; not a medical device; no diagnosis; no real patient data; no PII;
no secrets; no clinical/legal claims; no hard-coded model.
"""

from __future__ import annotations

from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"
    verbose_name = "Accounts (custom user; roles; object permissions)"
