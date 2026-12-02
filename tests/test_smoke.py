"""Smoke test for Task 1 scaffold + test harness + env hygiene.

MedTriage-TN: proposal; not a medical device; no diagnosis; no clinical/legal claims;
no real patient data; synthetic only; no PII/secrets/raw audio/patient images;
`.env` not committed; no secret key default committed; `01-decisions.md` wins; `vision/` unedited.
"""

from __future__ import annotations

import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
SETTINGS_PATH = BACKEND_DIR / "medtriage" / "settings.py"
MANAGE_PATH = BACKEND_DIR / "manage.py"
ENV_EXAMPLE_PATH = BACKEND_DIR / ".env.example"
ENV_PATH = BACKEND_DIR / ".env"
GITIGNORE_PATH = BACKEND_DIR / ".gitignore"

# Clearly test-only, not a real secret; not committed as a `SECRET_KEY` default. Ephemeral at runtime.
TEST_ONLY_ENV_SECRET = secrets.token_urlsafe(32)

PLACEHOLDER_SECRET_VALUES = {
    "",
    "CHANGEME",
    "REPLACE_ME",
    "REPLACE-ME",
    "TBD",
    "...",
    "<CHANGEME>",
    "<REPLACE_ME>",
}


def _non_comment_lines(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]


def test_django_check_and_settings_no_secrets() -> None:
    """Assert `manage.py check` no errors; no secret key default committed;
    `DEBUG` default False; `.env.example` has no real secrets; `.env` not committed."""

    # --- prerequisites: scaffold files exist -------------------------------------
    assert MANAGE_PATH.exists(), f"missing {MANAGE_PATH}"
    assert SETTINGS_PATH.exists(), f"missing {SETTINGS_PATH}"
    assert ENV_EXAMPLE_PATH.exists(), f"missing {ENV_EXAMPLE_PATH}"
    assert not ENV_PATH.exists(), ".env must not be committed / created here"

    settings_src = SETTINGS_PATH.read_text(encoding="utf-8")

    # --- 1) `manage.py check` no errors -----------------------------------------
    env = os.environ.copy()
    env.setdefault("DJANGO_SECRET_KEY", TEST_ONLY_ENV_SECRET)
    env.setdefault("DJANGO_SETTINGS_MODULE", "medtriage.settings")
    # `DEBUG` default False: do not force it on for this check.
    env.pop("DJANGO_DEBUG", None)
    result = subprocess.run(
        [sys.executable, str(MANAGE_PATH), "check"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, (
        f"`manage.py check` failed (rc={result.returncode}):\n"
        f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )
    # Django prints "System check identified no issues (0 silenced)."
    assert "no issues" in result.stdout.lower() or "0 issues" in result.stdout.lower() or result.stdout.strip() == "", (
        f"unexpected `manage.py check` output: {result.stdout!r}"
    )

    # --- 2) no secret key default committed -------------------------------------
    secret_key_lines = [
        ln
        for ln in _non_comment_lines(settings_src)
        if re.match(r"\s*SECRET_KEY\s*=", ln)
    ]
    assert secret_key_lines, "settings.py must define SECRET_KEY"
    assert any(
        'env("DJANGO_SECRET_KEY")' in ln or 'env.str("DJANGO_SECRET_KEY")' in ln
        for ln in secret_key_lines
    ), f"SECRET_KEY must be read from env, no default: {secret_key_lines}"
    assert not any("default" in ln for ln in secret_key_lines), (
        f"SECRET_KEY must not have a default: {secret_key_lines}"
    )
    # `DJANGO_SECRET_KEY=(str, None)` no-op default must not be registered.
    assert "DJANGO_SECRET_KEY=(str, None)" not in settings_src, "no DJANGO_SECRET_KEY=(str, None) default"
    # no literal `SECRET_KEY = "..."` anywhere in settings
    assert not re.search(r"SECRET_KEY\s*=\s*[\"'][^\"']*[\"']", settings_src), (
        "no literal SECRET_KEY value committed"
    )
    # no `env(..., default=...)` for SECRET_KEY
    assert not re.search(r"SECRET_KEY\s*=\s*env[a-zA-Z_]*\([^,)]*,\s*default\s*=", settings_src), (
        "no SECRET_KEY default committed"
    )
    # `.env` not committed; only `.env.example`
    assert not ENV_PATH.exists(), ".env must not be committed"
    assert not re.search(r"\bSECRET_KEY\s*=\s*[\"'][^\"']+[\"']", ENV_EXAMPLE_PATH.read_text(encoding="utf-8")), (
        ".env.example must not contain a real secret key"
    )

    # --- 3) `DEBUG` default False -----------------------------------------------
    assert 'DEBUG = env.bool("DJANGO_DEBUG", default=False)' in settings_src, (
        "DEBUG must default to False via env.bool('DJANGO_DEBUG', default=False)"
    )
    # runtime: with no DJANGO_DEBUG env, Django settings.DEBUG is False
    from django.conf import settings  # noqa: PLC0415  (import after Django setup by pytest-django)

    assert settings.DEBUG is False, f"settings.DEBUG default must be False, got {settings.DEBUG!r}"

    # --- 4) `.env.example` only placeholders; no real secrets -------------------
    env_example = ENV_EXAMPLE_PATH.read_text(encoding="utf-8")
    assert "DJANGO_SECRET_KEY" in env_example, ".env.example must list DJANGO_SECRET_KEY placeholder"
    for line in _non_comment_lines(env_example):
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        # no real secrets for secret-key fields
        if key in {"DJANGO_SECRET_KEY", "SECRET_KEY"}:
            assert (
                value in PLACEHOLDER_SECRET_VALUES
                or value.startswith("CHANGEME")
                or value.startswith("REPLACE_ME")
                or value.startswith("REPLACE-ME")
                or value.startswith("<")
                or value.startswith("your-")
                or value.startswith("YOUR_")
            ), f"secret key must be a placeholder in .env.example, got {value!r}"
        # no PII / raw audio / patient image hints
        lowered_value = value.lower()
        assert "real patient" not in lowered_value
        assert "real-patient" not in lowered_value


def test_env_not_committed() -> None:
    """`.env` not committed: file absent; `.gitignore` ignores `.env`, doesn't un-ignore it, allows `.env.example`."""
    assert not ENV_PATH.exists(), ".env must not be committed / created here"
    assert GITIGNORE_PATH.exists(), f"missing {GITIGNORE_PATH}"
    lines = [
        ln.strip()
        for ln in GITIGNORE_PATH.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    assert ".env" in lines or "*.env" in lines, ".env must be gitignored"
    assert "!.env" not in lines, ".env must not be un-ignored"
    assert not any(ln.startswith("!") and ln.lstrip("!") == ".env" for ln in lines), ".env must not be un-ignored"
    # `.env.example` is committed; not ignored-and-unignored incorrectly.
    assert ENV_EXAMPLE_PATH.exists(), f"missing {ENV_EXAMPLE_PATH}"
    assert not any(ln.lstrip("!") == ".env.example" and not ln.startswith("!") for ln in lines), (
        ".env.example must not be ignored without un-ignore"
    )


def test_empty_secret_key_raises_improperly_configured() -> None:
    """Missing/empty `DJANGO_SECRET_KEY` raises `django.core.exceptions.ImproperlyConfigured`; no default."""
    env = os.environ.copy()
    env["DJANGO_SETTINGS_MODULE"] = "medtriage.settings"
    env["DJANGO_SECRET_KEY"] = ""  # empty; not a secret
    env.pop("DJANGO_DEBUG", None)
    result = subprocess.run(
        [sys.executable, str(MANAGE_PATH), "check"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0, f"empty DJANGO_SECRET_KEY must fail; rc={result.returncode}"
    combined = (result.stdout + result.stderr).lower()
    assert "improperlyconfigured" in combined or "django_secret_key" in combined, (
        f"expected ImproperlyConfigured for empty secret; got rc={result.returncode}\n"
        f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )


def test_atomic_requests_enabled() -> None:
    """`DATABASES['default']['ATOMIC_REQUESTS']` is True; not verified; no `migrate` on real PostgreSQL."""
    from django.conf import settings  # noqa: PLC0415

    assert settings.DATABASES["default"]["ATOMIC_REQUESTS"] is True


def test_secure_defaults_no_op_xss_filter_removed() -> None:
    """Keep secure defaults; no-op `SECURE_BROWSER_XSS_FILTER` removed."""
    from django.conf import settings  # noqa: PLC0415

    assert settings.SECURE_CONTENT_TYPE_NOSNIFF is True
    assert settings.X_FRAME_OPTIONS == "DENY"
    assert settings.SECURE_REFERRER_POLICY == "same-origin"
    assert not hasattr(settings, "SECURE_BROWSER_XSS_FILTER"), "no-op SECURE_BROWSER_XSS_FILTER must be removed"
    assert "SECURE_BROWSER_XSS_FILTER" not in SETTINGS_PATH.read_text(encoding="utf-8")
