"""Phase 7 deployment-readiness checks.

These tests validate the committed configuration, deployment artifacts and the
environment-driven settings used in production. They never contact an external
database, object store, payment gateway or hosting provider.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

BASE_DIR = Path(settings.BASE_DIR)

NEUTRAL_ENV = {
    "DJANGO_SECRET_KEY": (
        "deployment-readiness-secret-key-0123456789-abcdefghijklmnopqrstuvwxyz"
    ),
    "DJANGO_DEBUG": "False",
    "DJANGO_ALLOWED_HOSTS": "example.com",
    "CSRF_TRUSTED_ORIGINS": "https://example.com",
    "DATABASE_URL": "",
    "DATABASE_CONN_MAX_AGE": "600",
    "DATABASE_SSL_REQUIRE": "False",
    "SHOPY_MEDIA_STORAGE": "local",
    "STRIPE_TEST_MODE": "True",
    "DJANGO_TRUST_X_FORWARDED_PROTO": "False",
    "DJANGO_SECURE_SSL_REDIRECT": "True",
    "DJANGO_SESSION_COOKIE_SECURE": "True",
    "DJANGO_CSRF_COOKIE_SECURE": "True",
    "DJANGO_SECURE_HSTS_SECONDS": "31536000",
    "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS": "True",
    "DJANGO_SECURE_HSTS_PRELOAD": "True",
}

ENV_EXAMPLE_KEYS = {
    "DJANGO_SECRET_KEY",
    "DJANGO_DEBUG",
    "DJANGO_ALLOWED_HOSTS",
    "CSRF_TRUSTED_ORIGINS",
    "SHOPY_CURRENCY_SYMBOL",
    "DJANGO_SECURE_SSL_REDIRECT",
    "DJANGO_SESSION_COOKIE_SECURE",
    "DJANGO_CSRF_COOKIE_SECURE",
    "DJANGO_SECURE_HSTS_SECONDS",
    "DJANGO_TRUST_X_FORWARDED_PROTO",
    "DJANGO_LOG_LEVEL",
    "DATABASE_URL",
    "DATABASE_CONN_MAX_AGE",
    "DATABASE_SSL_REQUIRE",
    "SHOPY_MEDIA_STORAGE",
    "SHOPY_MEDIA_URL",
    "SHOPY_S3_BUCKET_NAME",
    "SHOPY_S3_ACCESS_KEY_ID",
    "SHOPY_S3_SECRET_ACCESS_KEY",
    "SHOPY_S3_ENDPOINT_URL",
    "SHOPY_S3_REGION_NAME",
    "SHOPY_S3_CUSTOM_DOMAIN",
    "SHOPY_S3_LOCATION",
    "SHOPY_S3_QUERYSTRING_AUTH",
    "SHOPY_S3_MEDIA_URL",
    "STRIPE_PUBLISHABLE_KEY",
    "STRIPE_SECRET_KEY",
    "STRIPE_WEBHOOK_SECRET",
    "STRIPE_TEST_MODE",
}

REQUIRED_REQUIREMENTS = {
    "django",
    "python-dotenv",
    "pillow",
    "stripe",
    "gunicorn",
    "whitenoise",
    "dj-database-url",
    "psycopg",
    "django-storages",
    "boto3",
    "django-import-export",
}

LIVE_SECRET_PATTERNS = [
    re.compile(r"rzp_live_[A-Za-z0-9]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk_live_[A-Za-z0-9]{10,}"),
]

SKIPPED_SCAN_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    "media",
    "staticfiles",
    "htmlcov",
}
SKIPPED_SCAN_FILES = {".env", "db.sqlite3"}


def run_settings(expression: str, **overrides) -> object:
    """Import Django settings in a clean subprocess and return an expression."""
    env = os.environ.copy()
    env.update(NEUTRAL_ENV)
    env.update(overrides)
    env["DJANGO_SETTINGS_MODULE"] = "shopy.settings"
    env["PYTHONIOENCODING"] = "utf-8"

    code = (
        "import json\n"
        "from django.conf import settings\n"
        f"print(json.dumps({expression}))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BASE_DIR,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode != 0:
        raise AssertionError(
            "Django settings failed to load in a subprocess:\n"
            f"{result.stdout}\n{result.stderr}"
        )
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    return json.loads(lines[-1])


def run_settings_error(**overrides) -> tuple[int, str]:
    """Return the exit code and combined output from a settings import that fails."""
    env = os.environ.copy()
    env.update(NEUTRAL_ENV)
    env.update(overrides)
    env["DJANGO_SETTINGS_MODULE"] = "shopy.settings"
    env["PYTHONIOENCODING"] = "utf-8"

    code = "from django.conf import settings\nprint(settings.DEBUG)\n"
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BASE_DIR,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    return result.returncode, result.stdout + result.stderr


def project_text_files():
    """Yield readable project text files while skipping local state and tools."""
    for path in BASE_DIR.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(BASE_DIR)
        if set(relative.parts) & SKIPPED_SCAN_DIRS:
            continue
        if str(relative) in SKIPPED_SCAN_FILES:
            continue
        try:
            if path.stat().st_size > 2 * 1024 * 1024:
                continue
            yield path, path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue


class ProductionSettingsTests(SimpleTestCase):
    def test_https_and_cookie_hardening_are_enabled_outside_debug(self):
        values = run_settings(
            "{\n"
            '  "debug": settings.DEBUG,\n'
            '  "ssl_redirect": settings.SECURE_SSL_REDIRECT,\n'
            '  "session_cookie_secure": settings.SESSION_COOKIE_SECURE,\n'
            '  "csrf_cookie_secure": settings.CSRF_COOKIE_SECURE,\n'
            '  "hsts_seconds": settings.SECURE_HSTS_SECONDS,\n'
            '  "hsts_subdomains": settings.SECURE_HSTS_INCLUDE_SUBDOMAINS,\n'
            '  "hsts_preload": settings.SECURE_HSTS_PRELOAD,\n'
            '  "x_frame_options": settings.X_FRAME_OPTIONS,\n'
            '  "nosniff": settings.SECURE_CONTENT_TYPE_NOSNIFF,\n'
            '  "referrer_policy": settings.SECURE_REFERRER_POLICY,\n'
            "}"
        )
        self.assertFalse(values["debug"])
        self.assertTrue(values["ssl_redirect"])
        self.assertTrue(values["session_cookie_secure"])
        self.assertTrue(values["csrf_cookie_secure"])
        self.assertGreaterEqual(values["hsts_seconds"], 31536000)
        self.assertTrue(values["hsts_subdomains"])
        self.assertTrue(values["hsts_preload"])
        self.assertEqual(values["x_frame_options"], "DENY")
        self.assertTrue(values["nosniff"])
        self.assertEqual(values["referrer_policy"], "same-origin")

    def test_debug_mode_keeps_local_http_usable(self):
        values = run_settings(
            '{"debug": settings.DEBUG, "ssl_redirect": settings.SECURE_SSL_REDIRECT, '
            '"session_cookie_secure": settings.SESSION_COOKIE_SECURE, '
            '"hsts_seconds": settings.SECURE_HSTS_SECONDS}',
            DJANGO_DEBUG="True",
        )
        self.assertTrue(values["debug"])
        self.assertFalse(values["ssl_redirect"])
        self.assertFalse(values["session_cookie_secure"])
        self.assertEqual(values["hsts_seconds"], 0)

    def test_whitenoise_serves_compressed_static_files(self):
        middleware = list(settings.MIDDLEWARE)
        self.assertIn("whitenoise.middleware.WhiteNoiseMiddleware", middleware)
        self.assertLess(
            middleware.index("django.middleware.security.SecurityMiddleware"),
            middleware.index("whitenoise.middleware.WhiteNoiseMiddleware"),
        )
        self.assertTrue(
            settings.STORAGES["staticfiles"]["BACKEND"].endswith(
                "CompressedStaticFilesStorage"
            )
        )
        self.assertEqual(Path(settings.STATIC_ROOT).name, "staticfiles")

    def test_sqlite_is_used_when_database_url_is_empty(self):
        values = run_settings(
            '{"engine": settings.DATABASES["default"]["ENGINE"], '
            '"name": str(settings.DATABASES["default"]["NAME"])}'
        )
        self.assertEqual(values["engine"], "django.db.backends.sqlite3")
        self.assertTrue(values["name"].endswith("db.sqlite3"))

    def test_database_url_switches_to_postgresql_without_code_changes(self):
        values = run_settings(
            '{"engine": settings.DATABASES["default"]["ENGINE"], '
            '"host": settings.DATABASES["default"]["HOST"], '
            '"name": settings.DATABASES["default"]["NAME"], '
            '"options": settings.DATABASES["default"]["OPTIONS"], '
            '"conn_max_age": settings.DATABASES["default"]["CONN_MAX_AGE"]}',
            DATABASE_URL="postgresql://user:pass@db.example.com:5432/shopy",
            DATABASE_SSL_REQUIRE="True",
        )
        self.assertEqual(values["engine"], "django.db.backends.postgresql")
        self.assertEqual(values["host"], "db.example.com")
        self.assertEqual(values["name"], "shopy")
        self.assertEqual(values["options"].get("sslmode"), "require")
        self.assertEqual(values["conn_max_age"], 600)

    def test_s3_media_backend_is_selected_when_configured(self):
        values = run_settings(
            '{"backend": settings.STORAGES["default"]["BACKEND"], '
            '"bucket": settings.STORAGES["default"]["OPTIONS"]["bucket_name"], '
            '"endpoint": settings.STORAGES["default"]["OPTIONS"]["endpoint_url"]}',
            SHOPY_MEDIA_STORAGE="s3",
            SHOPY_S3_BUCKET_NAME="shopy-media",
            SHOPY_S3_ACCESS_KEY_ID="test-access-key",
            SHOPY_S3_SECRET_ACCESS_KEY="test-secret-key",
            SHOPY_S3_ENDPOINT_URL="https://objects.example.com",
        )
        self.assertEqual(values["backend"], "storages.backends.s3.S3Storage")
        self.assertEqual(values["bucket"], "shopy-media")
        self.assertEqual(values["endpoint"], "https://objects.example.com")

    def test_missing_secret_key_refuses_to_start(self):
        code, output = run_settings_error(DJANGO_SECRET_KEY="")
        self.assertNotEqual(code, 0)
        self.assertIn("DJANGO_SECRET_KEY is missing", output)

    def test_live_stripe_key_is_refused_in_test_mode(self):
        live_key = "sk_" + "live_" + "1234567890abcdef"
        code, output = run_settings_error(
            STRIPE_TEST_MODE="True", STRIPE_SECRET_KEY=live_key
        )
        self.assertNotEqual(code, 0)
        self.assertIn("STRIPE_TEST_MODE=True", output)

    def test_test_stripe_key_is_refused_when_test_mode_disabled(self):
        test_key = "sk_" + "test_" + "1234567890abcdef"
        code, output = run_settings_error(
            STRIPE_TEST_MODE="False", STRIPE_SECRET_KEY=test_key
        )
        self.assertNotEqual(code, 0)
        self.assertIn("STRIPE_TEST_MODE=False", output)

    def test_s3_media_requires_credentials(self):
        code, output = run_settings_error(
            SHOPY_MEDIA_STORAGE="s3",
            SHOPY_S3_BUCKET_NAME="",
            SHOPY_S3_ACCESS_KEY_ID="",
            SHOPY_S3_SECRET_ACCESS_KEY="",
        )
        self.assertNotEqual(code, 0)
        self.assertIn("SHOPY_S3_BUCKET_NAME", output)

    def test_proxy_header_is_opt_in(self):
        disabled = run_settings(
            '{"header": list(getattr(settings, "SECURE_PROXY_SSL_HEADER", None) or [])}',
            DJANGO_TRUST_X_FORWARDED_PROTO="False",
        )
        enabled = run_settings(
            '{"header": list(getattr(settings, "SECURE_PROXY_SSL_HEADER", None) or [])}',
            DJANGO_TRUST_X_FORWARDED_PROTO="True",
        )
        self.assertEqual(disabled["header"], [])
        self.assertEqual(enabled["header"], ["HTTP_X_FORWARDED_PROTO", "https"])


class RepositoryReadinessTests(SimpleTestCase):
    def test_env_example_documents_every_supported_setting(self):
        content = (BASE_DIR / ".env.example").read_text(encoding="utf-8")
        values = dict(
            re.findall(r"^([A-Z][A-Z0-9_]+)=(.*)$", content, re.MULTILINE)
        )
        self.assertEqual(ENV_EXAMPLE_KEYS - set(values), set())
        self.assertEqual(values.get("STRIPE_PUBLISHABLE_KEY"), "")
        self.assertEqual(values.get("STRIPE_SECRET_KEY"), "")
        self.assertEqual(values.get("STRIPE_WEBHOOK_SECRET"), "")
        self.assertEqual(values.get("STRIPE_TEST_MODE"), "True")
        self.assertIsNone(re.search(r"sk_live_[A-Za-z0-9]{10,}", content))
        self.assertTrue(
            values.get("DJANGO_SECRET_KEY", "").startswith(("replace", "change"))
        )

    def test_gitignore_protects_secrets_state_and_build_output(self):
        entries = {
            line.strip()
            for line in (BASE_DIR / ".gitignore").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")
        }
        for expected in (
            ".env",
            "db.sqlite3",
            ".venv/",
            "__pycache__/",
            "media/",
            "staticfiles/",
        ):
            self.assertIn(expected, entries)

    def test_git_ignores_local_secrets_and_state(self):
        for target in (".env", "db.sqlite3", "media/", "staticfiles/", ".venv/"):
            result = subprocess.run(
                ["git", "check-ignore", "-q", target],
                cwd=BASE_DIR,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, f"{target} is not ignored by Git")

    def test_requirements_are_pinned_and_include_the_production_stack(self):
        content = (BASE_DIR / "requirements.txt").read_text(encoding="utf-8")
        packages = {}
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            self.assertRegex(line, r"^[A-Za-z0-9_.\-\[\]]+==[^\s]+$")
            name = re.split(r"==|\[", line, maxsplit=1)[0].lower()
            packages[name] = line
        self.assertEqual(REQUIRED_REQUIREMENTS - set(packages), set())

    def test_deployment_artifacts_are_provider_agnostic(self):
        procfile = (BASE_DIR / "Procfile").read_text(encoding="utf-8")
        build_script = (BASE_DIR / "build.sh").read_text(encoding="utf-8")
        self.assertIn("gunicorn shopy.wsgi:application", procfile)
        self.assertIn("collectstatic --noinput", build_script)
        self.assertIn("migrate --noinput", build_script)
        self.assertIn("pip install -r requirements.txt", build_script)
        self.assertNotIn("rzp_live_", procfile + build_script)

    def test_readme_documents_deployment_and_limitations(self):
        content = (BASE_DIR / "README.md").read_text(encoding="utf-8")
        for heading in (
            "## Deployment",
            "### Deployment architecture",
            "### Free-tier comparison",
            "## Limitations",
            "## Screenshots",
            "## Submission checklist",
        ):
            self.assertIn(heading, content)
        for term in (
            "DATABASE_URL",
            "WhiteNoise",
            "SHOPY_MEDIA_STORAGE",
            "Razorpay Test Mode",
            "PythonAnywhere",
        ):
            self.assertIn(term, content)

    def test_no_live_payment_or_cloud_credentials_are_committed(self):
        findings = []
        for path, content in project_text_files():
            for pattern in LIVE_SECRET_PATTERNS:
                if pattern.search(content):
                    findings.append(str(path.relative_to(BASE_DIR)))
        self.assertEqual(findings, [])
