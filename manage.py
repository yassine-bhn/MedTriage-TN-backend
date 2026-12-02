#!/usr/bin/env python

from __future__ import annotations

import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "medtriage.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "Couldn't import Django. Install project dependencies in the local venv "
            "(`.venv/bin/pip install -e '.[dev]'`). No secrets required in code."
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
