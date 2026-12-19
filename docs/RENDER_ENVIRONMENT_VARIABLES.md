# Render environment variables — SHOPY

Complete, copy-paste-ready environment-variable reference for deploying SHOPY on
**Render Free + Neon Free PostgreSQL + Backblaze B2 + Stripe Test Mode**.

Verified against `shopy/settings.py` and `.env.example`. Every name below is
actually read by the code. No real credentials appear here; every value is a
placeholder.

> Do not add these to `.env.example`, `README.md`, source code or Git. Enter them
> only in the Render Dashboard (Environment → Environment Variables) or in a
> local, uncommitted `.env` for testing.

---

## 1. Copy-paste template

Render supports **Add variable → Import from .env**. Paste this block after
replacing every `REPLACE_...` value. Comments are allowed; keep them on their own
lines.

```dotenv
# ── Core ────────────────────────────────────────────────────────────────
DJANGO_SECRET_KEY=REPLACE_WITH_LONG_RANDOM_SECRET_KEY
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=REPLACE_WITH_SERVICE_NAME.onrender.com
CSRF_TRUSTED_ORIGINS=https://REPLACE_WITH_SERVICE_NAME.onrender.com
SHOPY_CURRENCY_SYMBOL="₹"

# ── Transport and security (recommended production values) ──────────────
DJANGO_TRUST_X_FORWARDED_PROTO=True
DJANGO_SECURE_SSL_REDIRECT=True
DJANGO_SESSION_COOKIE_SECURE=True
DJANGO_CSRF_COOKIE_SECURE=True
DJANGO_SECURE_HSTS_SECONDS=31536000
DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS=True
DJANGO_SECURE_HSTS_PRELOAD=True
DJANGO_LOG_LEVEL=INFO

# ── Database: Neon (use the DIRECT endpoint, no "-pooler") ──────────────
DATABASE_URL=postgresql://USER:PASSWORD@ep-REPLACE.REGION.aws.neon.tech/neondb?sslmode=require
DATABASE_CONN_MAX_AGE=600
DATABASE_SSL_REQUIRE=True

# ── Media: Backblaze B2 (S3-compatible API) ─────────────────────────────
SHOPY_MEDIA_STORAGE=s3
SHOPY_S3_BUCKET_NAME=REPLACE_WITH_B2_BUCKET_NAME
SHOPY_S3_ACCESS_KEY_ID=REPLACE_WITH_B2_KEY_ID
SHOPY_S3_SECRET_ACCESS_KEY=REPLACE_WITH_B2_APPLICATION_KEY
SHOPY_S3_ENDPOINT_URL=https://s3.REPLACE_WITH_B2_REGION.backblazeb2.com
SHOPY_S3_REGION_NAME=REPLACE_WITH_B2_REGION
SHOPY_S3_LOCATION=media
SHOPY_S3_QUERYSTRING_AUTH=False
# SHOPY_S3_CUSTOM_DOMAIN=        # leave unset unless you add a CDN/custom domain
# SHOPY_S3_MEDIA_URL=            # leave unset; product image URLs come from the storage backend
# SHOPY_MEDIA_URL=media/         # local default; not used for B2 URLs

# ── Payments: Stripe TEST MODE ONLY ─────────────────────────────────────
# Leave the three credentials empty until you have Test Mode values. Online
# payment is then disabled safely; the rest of the store still works.
#
# When ready, paste values from the Stripe Dashboard while TEST MODE is on:
#   STRIPE_PUBLISHABLE_KEY=pk_test_xxxxxxxxxxxxxxxx
#   STRIPE_SECRET_KEY=sk_test_xxxxxxxxxxxxxxxx
#   STRIPE_WEBHOOK_SECRET=whsec_xxxxxxxxxxxxxxxx
STRIPE_PUBLISHABLE_KEY=
STRIPE_SECRET_KEY=
STRIPE_WEBHOOK_SECRET=
STRIPE_TEST_MODE=True
```

### Minimal switch-on order

If you deploy before every provider exists, remember:

- `DJANGO_SECRET_KEY` is mandatory — the app refuses to start without it.
- `SHOPY_MEDIA_STORAGE=s3` is mandatory on Render; if `SHOPY_S3_BUCKET_NAME`,
  `SHOPY_S3_ACCESS_KEY_ID` or `SHOPY_S3_SECRET_ACCESS_KEY` is missing, startup
  fails with a clear error. Set all B2 values in the same save.
- `DATABASE_URL` empty makes `build.sh` migrate the ephemeral SQLite file, which
  is lost on the next deploy/restart. Set Neon before the first real deploy.
- Stripe credentials may stay empty; only online payment is disabled. Keep
  `STRIPE_TEST_MODE=True`. A `sk_live_...` secret is rejected on startup.
- `DJANGO_TRUST_X_FORWARDED_PROTO=True` is important on Render. Render terminates
  TLS and forwards plain HTTP; without this setting, Django can build `http://`
  Stripe callback URLs even though the public site is HTTPS.

---

## 2. Variable reference

### Core

| Variable | Needed | Secret | Source | Purpose / production value |
| --- | --- | --- | --- | --- |
| `DJANGO_SECRET_KEY` | **Required** | **Yes** | You / Render "Generate" | Django cryptographic signing. No default; missing value stops startup. Use a long random value. |
| `DJANGO_DEBUG` | **Required** | No | You | Must be `False` in production. Enables secure-cookie, SSL-redirect and HSTS defaults, and hides debug pages. |
| `DJANGO_ALLOWED_HOSTS` | **Required** | No | Render hostname | Comma-separated hostnames Django accepts. Set `<service>.onrender.com` (add a custom domain later). |
| `CSRF_TRUSTED_ORIGINS` | **Required** | No | Render URL | Origins **with scheme** allowed to POST forms, e.g. `https://<service>.onrender.com`. |
| `SHOPY_CURRENCY_SYMBOL` | Optional | No | You | Currency symbol used in templates. Default `₹`. |

### Transport / security (only applied when `DJANGO_DEBUG=False`)

| Variable | Needed | Secret | Source | Purpose / production value |
| --- | --- | --- | --- | --- |
| `DJANGO_TRUST_X_FORWARDED_PROTO` | **Required on Render** | No | You | Trust Render's `X-Forwarded-Proto: https`. Without it Django sees HTTP, which can cause HTTPS redirect loops and `http://` Stripe callback URLs. |
| `DJANGO_SECURE_SSL_REDIRECT` | Optional | No | You | Redirect HTTP → HTTPS. Default `True` when `DEBUG=False`. |
| `DJANGO_SESSION_COOKIE_SECURE` | Optional | No | You | Session cookie sent only over HTTPS. Default `True`. |
| `DJANGO_CSRF_COOKIE_SECURE` | Optional | No | You | CSRF cookie sent only over HTTPS. Default `True`. |
| `DJANGO_SECURE_HSTS_SECONDS` | Optional | No | You | HSTS max-age. Default `31536000` (1 year). |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | Optional | No | You | Adds `includeSubDomains` to HSTS. Default `True`. |
| `DJANGO_SECURE_HSTS_PRELOAD` | Optional | No | You | Adds the HSTS preload flag. Default `True`; it does **not** submit you to the preload list. |
| `DJANGO_LOG_LEVEL` | Optional | No | You | Root log level written to stdout. Default `INFO`. |

### Database — Neon

| Variable | Needed | Secret | Source | Purpose / production value |
| --- | --- | --- | --- | --- |
| `DATABASE_URL` | **Required** | **Yes** | Neon → Connect | PostgreSQL DSN. Must be the **direct** endpoint (no `-pooler`). Include `sslmode=require`; keep `channel_binding=require` if Neon provides it. Empty means local SQLite. |
| `DATABASE_CONN_MAX_AGE` | Optional | No | You | Seconds to keep a DB connection open. Default `600`; `conn_health_checks` is always on. |
| `DATABASE_SSL_REQUIRE` | **Required for Neon** | No | You | Forces TLS (`sslmode=require`). Set `True`; Neon rejects non-TLS connections. |

### Media — Backblaze B2

| Variable | Needed | Secret | Source | Purpose / production value |
| --- | --- | --- | --- | --- |
| `SHOPY_MEDIA_STORAGE` | **Required** | No | You | `local` or `s3`. Must be `s3` on Render (ephemeral disk). Invalid values stop startup. |
| `SHOPY_MEDIA_URL` | Optional | No | You | Local media URL prefix. Default `media/`. Not used to build B2 image URLs. |
| `SHOPY_S3_BUCKET_NAME` | **Required when `s3`** | No | B2 | Bucket name. |
| `SHOPY_S3_ACCESS_KEY_ID` | **Required when `s3`** | **Yes** | B2 | S3-compatible application **keyID** (not the master key). |
| `SHOPY_S3_SECRET_ACCESS_KEY` | **Required when `s3`** | **Yes** | B2 | S3-compatible application **key**. |
| `SHOPY_S3_ENDPOINT_URL` | **Required for B2** | No | B2 | `https://s3.<region>.backblazeb2.com`, e.g. `https://s3.us-west-004.backblazeb2.com`. |
| `SHOPY_S3_REGION_NAME` | **Required for B2** | No | B2 | Bucket region, e.g. `us-west-004`. Must match the endpoint. |
| `SHOPY_S3_LOCATION` | Optional | No | You | Key prefix inside the bucket. Default `media`. |
| `SHOPY_S3_QUERYSTRING_AUTH` | Optional | No | You | `False` for a public bucket (stable URLs); `True` for a private bucket (time-limited signed URLs). |
| `SHOPY_S3_CUSTOM_DOMAIN` | Optional | No | You | CDN/custom domain prepended to media URLs. Leave unset normally. |
| `SHOPY_S3_MEDIA_URL` | Optional | No | You | Overrides `MEDIA_URL` only. Leave unset; `ImageField.url` already returns the B2 URL. |

### Payments — Stripe Test Mode only

| Variable | Needed | Secret | Source | Purpose / production value |
| --- | --- | --- | --- | --- |
| `STRIPE_PUBLISHABLE_KEY` | Needed for online pay | No (browser-safe) | Stripe → Test Mode | Test publishable key, normally `pk_test_...`. Empty disables online payment safely. |
| `STRIPE_SECRET_KEY` | Needed for online pay | **Yes** | Stripe → Test Mode | Server-side API key, normally `sk_test_...`. Never rendered or logged. A `sk_live_...` value is rejected. |
| `STRIPE_WEBHOOK_SECRET` | Needed for webhooks | **Yes** | Stripe → Webhooks | Signing secret (`whsec_...`) used to verify webhook signatures on the raw body. |
| `STRIPE_TEST_MODE` | **Required** | No | You | Keep `True`. Live Mode is intentionally unsupported. |

Webhook URL: `https://<service>.onrender.com/orders/payment/stripe/webhook/`.

### Provided by Render / implicit — do not set manually

| Variable | Secret | Source | Purpose |
| --- | --- | --- | --- |
| `PORT` | No | Render | Port Render assigns (default `10000`); referenced by the Gunicorn Start Command. |
| `RENDER_EXTERNAL_HOSTNAME` | No | Render | Your public `onrender.com` hostname. The app does not read it, but it is handy to copy into `DJANGO_ALLOWED_HOSTS`. |
| `PYTHON_VERSION` | No | Render / `.python-version` | Requests Python 3.11. `.python-version` already pins it; setting it in the dashboard is optional. |
| `DJANGO_SETTINGS_MODULE` | No | Code | Set by `manage.py` / `shopy/wsgi.py`; do not set it manually. |

---

## 3. Variables that must remain secret

Treat these as credentials. Never commit them, paste them in a screenshot, send
them in chat, or write them to logs:

- `DJANGO_SECRET_KEY`
- `DATABASE_URL` (contains the Neon password)
- `SHOPY_S3_ACCESS_KEY_ID`
- `SHOPY_S3_SECRET_ACCESS_KEY`
- `STRIPE_SECRET_KEY`
- `STRIPE_WEBHOOK_SECRET`

`STRIPE_PUBLISHABLE_KEY` is browser-safe by design, but keep it out of public
posts anyway.

Non-secret configuration (`DJANGO_*`, `CSRF_TRUSTED_ORIGINS`, bucket name,
endpoint, region, `SHOPY_S3_*` flags, the URL hostnames) can be documented, but
keeping all values in Render avoids drift.

---

## 4. Where each value comes from

**Render (dashboard, after creating the service)**
- Service hostname → `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`
- `PORT` (automatic), `RENDER_EXTERNAL_HOSTNAME` (automatic)
- Optional `PYTHON_VERSION=3.11` (`.python-version` already pins it)

**Generated by you**
- `DJANGO_SECRET_KEY` — use Render's Generate button or:
  - PowerShell: `.\.venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"`
  - bash: `.venv/bin/python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"`

**Neon (Connect panel)**
- `DATABASE_URL` — pooling **off**, copy the direct string, keep `sslmode=require`

**Backblaze B2**
- `SHOPY_S3_BUCKET_NAME` — bucket name
- `SHOPY_S3_ACCESS_KEY_ID` — application keyID
- `SHOPY_S3_SECRET_ACCESS_KEY` — application key
- `SHOPY_S3_ENDPOINT_URL` — `https://s3.<region>.backblazeb2.com`
- `SHOPY_S3_REGION_NAME` — bucket region

**Stripe (Test Mode only)**
- `STRIPE_PUBLISHABLE_KEY` — Test Mode publishable key (`pk_test_...`)
- `STRIPE_SECRET_KEY` — Test Mode secret key (`sk_test_...`)
- `STRIPE_WEBHOOK_SECRET` — webhook signing secret (`whsec_...`)

**Chosen by you**
- `DJANGO_DEBUG`, all `DJANGO_SECURE_*`, `DJANGO_TRUST_X_FORWARDED_PROTO`,
  `DJANGO_LOG_LEVEL`, `DATABASE_*` tuning, `SHOPY_MEDIA_STORAGE`,
  `SHOPY_S3_LOCATION`, `SHOPY_S3_QUERYSTRING_AUTH`, `STRIPE_TEST_MODE`

---

## 5. Setup instructions

1. **Create the Render Web Service first** so you know the hostname
   `https://<service>.onrender.com`. Build: `bash build.sh`. Start:
   `gunicorn shopy.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120 --log-file -`.
2. **Neon:** create a Free project near Render; in **Connect**, turn pooling off
   and copy the **direct** connection string. Confirm it ends with
   `?sslmode=require` (keep `&channel_binding=require` if present). If the host
   contains `-pooler`, remove it.
3. **Backblaze B2:** create a DNS-safe bucket (lowercase letters, digits,
   hyphens; no dots) and an **S3-compatible application key** with
   list/read/write/delete capabilities. Note keyID, application key, region and
   endpoint. The master key does not work with the S3 API.
4. **Stripe:** switch to **Test Mode**; copy the publishable key and secret key.
   Create a webhook for
   `https://<service>.onrender.com/orders/payment/stripe/webhook/` and copy its
   signing secret.
5. **Generate** `DJANGO_SECRET_KEY`.
6. **Render → Environment → Import from .env**, paste the block from §1, replace
   every placeholder, and save with **Save, rebuild, and deploy** (or **Save and
   deploy**).
7. **Watch the build log**: install → `collectstatic` → `migrate` → Gunicorn
   start. A missing required variable fails fast with a clear message.
8. **Create the administrator locally against Neon** (Render Free has no shell):

   ```powershell
   $env:DATABASE_URL="postgresql://...direct.../neondb?sslmode=require"
   .\.venv\Scripts\python.exe manage.py migrate --noinput
   .\.venv\Scripts\python.exe manage.py createsuperuser
   Remove-Item Env:DATABASE_URL
   ```

   ```bash
   DATABASE_URL="postgresql://...direct.../neondb?sslmode=require" \
     .venv/bin/python manage.py migrate --noinput
   DATABASE_URL="postgresql://...direct.../neondb?sslmode=require" \
     .venv/bin/python manage.py createsuperuser
   ```

   Do not save the Neon URL in `.env`; the development SQLite database stays
   untouched.
9. **Add Stripe Test Mode values** when ready, then redeploy/restart.
10. **Smoke test**: storefront, admin login, product create, B2 image upload and
    persistence after a redeploy, cart/checkout/order, COD, and a Stripe Test
    Mode payment with card `4242 4242 4242 4242`.

---

## 6. Gotchas

- **Empty vs unset:** `SHOPY_S3_MEDIA_URL=` (empty) sets `MEDIA_URL` to an empty
  string. Leave that variable unset; do not add it with an empty value.
- **`SHOPY_MEDIA_STORAGE=s3` requires all three** of bucket, access key and
  secret, or startup fails. Set them in the same save.
- **`DATABASE_URL` empty on Render** means ephemeral SQLite. It works for a
  smoke test but loses data on redeploy.
- **`STRIPE_TEST_MODE=False`** is not supported; live keys are refused. Keep
  Test Mode keys and `STRIPE_TEST_MODE=True`.
- **HTTPS callbacks:** the app normalises public callback URLs to HTTPS, but
  `DJANGO_TRUST_X_FORWARDED_PROTO=True` is still the correct Render setting and
  avoids redirect loops.
- **Custom domain later:** add it to both `DJANGO_ALLOWED_HOSTS` and
  `CSRF_TRUSTED_ORIGINS` (scheme included).
- **Render Free has no shell**; admin creation must run locally against Neon.
- **Do not paste secrets** into `.env.example`, README, docs, screenshots, the
  LinkedIn draft or Git.
