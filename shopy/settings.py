"""
Django settings for the SHOPY project.

Environment-specific values are read from a local ``.env`` file (see
``.env.example``). Never commit real credentials or secret keys.
"""

import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    """Return a boolean value from an environment variable."""
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    """Return a comma-separated environment variable as a clean list."""
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


def env_int(name: str, default: int) -> int:
    """Return an integer environment variable with a clear error message."""
    raw = os.getenv(name, str(default)).strip()
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise ImproperlyConfigured(f"{name} must be an integer, got {raw!r}.") from exc


# Core security -------------------------------------------------------------

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "").strip()
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY is missing. Copy .env.example to .env and set a secret key."
    )

DEBUG = env_bool("DJANGO_DEBUG", False)

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]")

CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")


# Application definition ----------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "import_export",
    "accounts.apps.AccountsConfig",
    "products.apps.ProductsConfig",
    "cart.apps.CartConfig",
    "orders.apps.OrdersConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "shopy.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "cart.context_processors.cart",
                "products.context_processors.marketplace_categories",
            ],
        },
    },
]

WSGI_APPLICATION = "shopy.wsgi.application"
ASGI_APPLICATION = "shopy.asgi.application"


# Database ------------------------------------------------------------------
# Local development keeps the file-based SQLite database. Deployments may set
# DATABASE_URL to a persistent PostgreSQL instance (for example Neon or Render
# Postgres) without changing any application code or migrations.

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

if DATABASE_URL:
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=env_int("DATABASE_CONN_MAX_AGE", 600),
            conn_health_checks=True,
            ssl_require=env_bool("DATABASE_SSL_REQUIRE", False),
        )
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }


# Authentication ------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "home"


# Internationalization ------------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True


# Static and media files ----------------------------------------------------
# Static files are collected into STATIC_ROOT and served by WhiteNoise in
# production, so no separate CDN or web-server rewrite rule is required.
# Uploaded media stays on local disk by default; set SHOPY_MEDIA_STORAGE=s3 to
# use any S3-compatible object store (Neon Object Storage, Backblaze B2, AWS S3).

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = os.getenv("SHOPY_MEDIA_URL", "media/")
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

MEDIA_STORAGE = os.getenv("SHOPY_MEDIA_STORAGE", "local").strip().lower()
if MEDIA_STORAGE not in {"local", "s3"}:
    raise ImproperlyConfigured(
        "SHOPY_MEDIA_STORAGE must be either 'local' or 's3'."
    )

if MEDIA_STORAGE == "s3":
    S3_BUCKET_NAME = os.getenv("SHOPY_S3_BUCKET_NAME", "").strip()
    S3_ACCESS_KEY_ID = os.getenv("SHOPY_S3_ACCESS_KEY_ID", "").strip()
    S3_SECRET_ACCESS_KEY = os.getenv("SHOPY_S3_SECRET_ACCESS_KEY", "").strip()
    S3_ENDPOINT_URL = os.getenv("SHOPY_S3_ENDPOINT_URL", "").strip()
    S3_REGION_NAME = os.getenv("SHOPY_S3_REGION_NAME", "").strip()
    S3_CUSTOM_DOMAIN = os.getenv("SHOPY_S3_CUSTOM_DOMAIN", "").strip()

    missing = [
        name
        for name, value in (
            ("SHOPY_S3_BUCKET_NAME", S3_BUCKET_NAME),
            ("SHOPY_S3_ACCESS_KEY_ID", S3_ACCESS_KEY_ID),
            ("SHOPY_S3_SECRET_ACCESS_KEY", S3_SECRET_ACCESS_KEY),
        )
        if not value
    ]
    if missing:
        raise ImproperlyConfigured(
            "SHOPY_MEDIA_STORAGE=s3 requires: " + ", ".join(missing)
        )

    S3_OPTIONS = {
        "bucket_name": S3_BUCKET_NAME,
        "access_key": S3_ACCESS_KEY_ID,
        "secret_key": S3_SECRET_ACCESS_KEY,
        "default_acl": None,
        "file_overwrite": False,
        "querystring_auth": env_bool("SHOPY_S3_QUERYSTRING_AUTH", False),
        "location": os.getenv("SHOPY_S3_LOCATION", "media").strip("/"),
    }
    if S3_ENDPOINT_URL:
        S3_OPTIONS["endpoint_url"] = S3_ENDPOINT_URL
    if S3_REGION_NAME:
        S3_OPTIONS["region_name"] = S3_REGION_NAME
    if S3_CUSTOM_DOMAIN:
        S3_OPTIONS["custom_domain"] = S3_CUSTOM_DOMAIN

    STORAGES["default"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": S3_OPTIONS,
    }
    MEDIA_URL = os.getenv("SHOPY_S3_MEDIA_URL", MEDIA_URL)

# Keep product image uploads in memory below the 5 MB validation limit.
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

# Marketplace display settings
SHOPY_CURRENCY_SYMBOL = os.getenv("SHOPY_CURRENCY_SYMBOL", "₹")


# Payment gateway (Stripe Test Mode supported) ------------------------------
# Secrets are read from the environment and are never rendered in templates,
# returned to the browser or written to logs. Missing values are handled safely
# by the payment service.

STRIPE_PUBLISHABLE_KEY = os.getenv("STRIPE_PUBLISHABLE_KEY", "").strip()
STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "").strip()
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
STRIPE_TEST_MODE = env_bool("STRIPE_TEST_MODE", True)

if STRIPE_TEST_MODE and STRIPE_SECRET_KEY.startswith("sk_live_"):
    raise ImproperlyConfigured(
        "STRIPE_TEST_MODE=True but a live Stripe secret key was provided."
    )
if (not STRIPE_TEST_MODE) and STRIPE_SECRET_KEY.startswith("sk_test_"):
    raise ImproperlyConfigured(
        "STRIPE_TEST_MODE=False but a test Stripe secret key was provided."
    )

# Default primary key -------------------------------------------------------

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Browser and transport security --------------------------------------------

X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"

# Only trust X-Forwarded-Proto when the app runs behind a proxy that strips
# client-supplied values (Render, Railway, Fly.io and similar platforms do).
if env_bool("DJANGO_TRUST_X_FORWARDED_PROTO", False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = env_bool("DJANGO_SESSION_COOKIE_SECURE", True)
    CSRF_COOKIE_SECURE = env_bool("DJANGO_CSRF_COOKIE_SECURE", True)
    SECURE_HSTS_SECONDS = env_int("DJANGO_SECURE_HSTS_SECONDS", 31536000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool(
        "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", True
    )
    SECURE_HSTS_PRELOAD = env_bool("DJANGO_SECURE_HSTS_PRELOAD", True)


# Logging -------------------------------------------------------------------
# Application logs go to stdout so hosting platforms can capture them without
# writing sensitive data to disk. Secrets are never logged by the app.

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "{levelname} {asctime} {name} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": os.getenv("DJANGO_LOG_LEVEL", "INFO").strip().upper(),
    },
}
