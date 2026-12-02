"""WSGI entrypoint for MedTriage-TN backend."""

from __future__ import annotations

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "medtriage.settings")

application = get_wsgi_application()
