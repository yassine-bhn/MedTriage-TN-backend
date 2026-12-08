"""Django settings for MedTriage-TN backend (S0 + M1 synthetic skeleton).

proposal; not a medical device; no diagnosis; no clinical/legal claims;
no real patient data; synthetic only; no PII in events/logs; no secrets/PII/raw audio/patient images;
`.env` not committed; `.env.example` placeholders only; `SECRET_KEY` required from env (no committed default);
`DEBUG` default False; `ALLOWED_HOSTS`; secure defaults; no PII logs; no hard-coded model;
`01-decisions.md` wins; `vision/` unedited; `proposal`.
"""

from __future__ import annotations

import os
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

# django-environ; reads `.env` if present locally (not committed); no secrets in code.
env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, []),
    DJANGO_CSRF_TRUSTED_ORIGINS=(list, []),
)
env.read_env(os.fspath(BASE_DIR / ".env"), overwrite=False)

# ---------------------------------------------------------------------------
# Security / env
# ---------------------------------------------------------------------------
# `SECRET_KEY` REQUIRED from env; no committed default secret; raise `ImproperlyConfigured` if missing/empty.
SECRET_KEY = env.str("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set and non-empty; no committed default secret. "
        "Set it in environment or local `.env` (not committed)."
    )
# `DEBUG` default False.
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

# Secure defaults (still env-overridable; never commit secrets).
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=not DEBUG)
SESSION_COOKIE_SECURE = env.bool("DJANGO_SESSION_COOKIE_SECURE", default=not DEBUG)
CSRF_COOKIE_SECURE = env.bool("DJANGO_CSRF_COOKIE_SECURE", default=not DEBUG)
SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = env.bool("DJANGO_SECURE_HSTS_PRELOAD", default=False)
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"

# No PII logs: do not log request bodies, auth headers, tokens, patient data, raw audio, patient images.
# Keep logging minimal; no secrets in logs; pseudonymous IDs only in later tasks.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "WARNING",
    },
}

# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # DRF + JWT (not Flask); no hard-coded model.
    "rest_framework",
    "rest_framework_simplejwt",
    # token blacklist; rotation/blacklist `needs-human` if risky; safe defaults (no auto-rotation).
    "rest_framework_simplejwt.token_blacklist",
    # custom user; roles patient/doctor/admin-ml; object permissions; no PII in events/logs; no hard-coded model.
    "accounts",
    # minimal non-clinical CQRS triage slice; no clinical fields; no diagnosis; no model in this slice.
    "triage",
    # SQL + Redis hybrid document store; no clinical data; no PII in events/logs; no secrets.
    "hybrid",
    # CORS secure; not allow-all; `CORS_ALLOWED_ORIGINS` env; no secrets.
    "corsheaders",
    # Swagger/OpenAPI UI (`drf-spectacular`) for implemented APIs; frozen `contracts/openapi` remains source-of-truth.
    "drf_spectacular",
]

# Custom user model; pseudonymous; no PII; no `email`; roles `patient`/`doctor`/`admin-ml`.
AUTH_USER_MODEL = "accounts.User"

MIDDLEWARE = [
    # CorsMiddleware must be first.
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "medtriage.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "medtriage.wsgi.application"
ASGI_APPLICATION = "medtriage.asgi.application"

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
# Env-driven; `DATABASE_URL`. No real patient data; synthetic only; no PII in DB notes.
# `01-decisions.md` says PostgreSQL for real deployments; Task 1 scaffold uses
# `django-environ` `env.db` and a local synthetic default for `manage.py check`/`makemigrations --check`.
# PostgreSQL package wiring + migration verification is later (Task 4); nothing `verified`.
DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default=f"sqlite:///{os.fspath(BASE_DIR / 'db.sqlite3')}",
    ),
}
# CQRS command writes + transactional outbox consistency; production PostgreSQL; no `migrate` on real PostgreSQL here.
DATABASES["default"]["ATOMIC_REQUESTS"] = True

# ---------------------------------------------------------------------------
# Redis cache + Celery broker + SQL + Redis hybrid NoSQL
# ---------------------------------------------------------------------------
# SQL + Redis hybrid chosen by user. Production Kafka + Spark + HDFS + HBase remain separate (`01-decisions.md` §9).
# Redis for cache, Celery broker/result, and NoSQL key-value/document mirror. No secrets in code; no PII in events/logs.
REDIS_URL = env.str("REDIS_URL", default="redis://localhost:6379/0")
REDIS_CACHE_URL = env.str("REDIS_CACHE_URL", default=REDIS_URL)
REDIS_NOSQL_URL = env.str("REDIS_NOSQL_URL", default="redis://localhost:6379/2")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_CACHE_URL,
    },
}

CELERY_BROKER_URL = env.str("CELERY_BROKER_URL", default="redis://localhost:6379/3")
CELERY_RESULT_BACKEND = env.str("CELERY_RESULT_BACKEND", default="redis://localhost:6379/4")
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)
CELERY_TASK_EAGER_PROPAGATES = env.bool("CELERY_TASK_EAGER_PROPAGATES", default=True)
CELERY_TIMEZONE = "UTC"


# ---------------------------------------------------------------------------
# Internationalization
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------
STATIC_URL = "static/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# CORS secure (django-cors-headers). Not allow-all. No secrets. CSRF + XSS preserved.
# `CORS_ALLOWED_ORIGINS` env comma-separated; `CORS_ALLOW_CREDENTIALS` env; no real hosts needed.
# ---------------------------------------------------------------------------
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOW_CREDENTIALS = env.bool("CORS_ALLOW_CREDENTIALS", default=False)

# ---------------------------------------------------------------------------
# DRF + JWT (djangorestframework-simplejwt); no PII in token payload; no hard-coded model.
# Role gating + object permissions in `accounts.permissions`; `IsAuthenticated` default.
# Throttling; `transaction.atomic`; CSRF/XSS preserved. No secrets.
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/min",
        "user": "240/min",
    },
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

# Swagger/OpenAPI (`drf-spectacular`). Anonymous docs; actual API endpoints remain JWT + role-gated; no secrets; no PII.
# Frozen source-of-truth remains `contracts/openapi/medtriage.openapi.yaml`; generated schema is additive, not a rewrite.
SCHEMA_VERSION = "1.0.0"
SPECTACULAR_SETTINGS = {
    "TITLE": "MedTriage-TN",
    "DESCRIPTION": (
        "Django 5.x + DRF + JWT MedTriage-TN API. Frozen OpenAPI contract `contracts/openapi/medtriage.openapi.yaml` "
        "remains source-of-truth; generated Swagger lists implemented APIs. No PII; no diagnosis; no hard-coded model; "
        "no clinical verification; `DOCTOR_REVIEW→VALIDATED` requires real doctor; `EMERGENCY→SAMU 190`."
    ),
    "VERSION": SCHEMA_VERSION,
    "SCHEMA_VERSION": SCHEMA_VERSION,
    "SERVE_PERMISSIONS": ["rest_framework.permissions.AllowAny"],
    "SERVE_AUTHENTICATION": [],
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": False,
}

# JWT signs with `SECRET_KEY`; no separate committed secret; no PII in claims.
# `USER_ID_FIELD="id"`; `USER_ID_CLAIM="user_id"` pseudonymous; no `email`/`username` in token.
# `AUTH_HEADER_TYPES=("Bearer",)`. token_blacklist app installed.
# Rotation + blacklist safe defaults OFF; `ROTATE_REFRESH_TOKENS`/`BLACKLIST_AFTER_ROTATION`
# `needs-human` before enabling. Secure token storage mobile `TBD` `needs-human`.
SIMPLE_JWT = {
    "SIGNING_KEY": SECRET_KEY,
    "ALGORITHM": "HS256",
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    "TOKEN_TYPE_CLAIM": "token_type",
    "JTI_CLAIM": "jti",
    "AUTH_HEADER_TYPES": ("Bearer",),
    "UPDATE_LAST_LOGIN": False,
    # safe defaults; enabling rotation/blacklist is `needs-human`.
    "ROTATE_REFRESH_TOKENS": False,
    "BLACKLIST_AFTER_ROTATION": False,
    # no PII; no hard-coded model; no clinical.
}
# Secure token storage mobile `TBD` `needs-human`. No real patient data. No secrets committed.


# CH6 prototype mode (user,2026-12-03): explicit, server-visible, default off in production;
# synthetic labeled output only; NEVER downgrades clinical safety; no real clinical output in prototype;
# no PII; no invented clinical claims; no medical claims from voice; not fed to training/eval/promotion.
PROTOTYPE_MODE = __import__('os').environ.get('PROTOTYPE_MODE', '0') in ('1', 'true', 'True', 'yes')
