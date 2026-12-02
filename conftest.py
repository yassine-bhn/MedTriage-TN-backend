"""Root pytest-django conftest for Task 1 scaffold.

Runs before `django.setup()`. Sets only a clearly test-only, non-secret ephemeral env value so
`medtriage.settings` (which requires `DJANGO_SECRET_KEY` from env, no committed default secret) can load.
No real secrets; no PII; synthetic only; `.env` not committed.
"""

from __future__ import annotations

import os
import secrets

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "medtriage.settings")
# test-only non-secret ephemeral value; `settings.SECRET_KEY` itself has no committed default.
os.environ.setdefault("DJANGO_SECRET_KEY", secrets.token_urlsafe(32))
