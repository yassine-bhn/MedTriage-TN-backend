"""ASGI entrypoint for MedTriage-TN backend.

ASGI not required for Task 1; WSGI + Gunicorn default. No channels/async-views required.
"""

from __future__ import annotations

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "medtriage.settings")

application = get_asgi_application()
