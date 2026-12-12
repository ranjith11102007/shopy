# Deployment plan — Render + Neon + Backblaze B2 (Option A)

**Status:** Prepared and locally verified. **Not executed.** No account has been
created, no credential entered, and nothing has been committed, pushed, deployed
or published.

**Approved architecture**

```text
Browser
   │ HTTPS
   ▼
Render Free web service (Gunicorn + Django)
   ├── WhiteNoise  ──►  collected static files
   ├── Neon Free PostgreSQL  ◄── DATABASE_URL (direct endpoint)
   ├── Backblaze B2 (S3 API)  ◄── SHOPY_MEDIA_STORAGE=s3
   └── Razorpay Test Mode only
```

---

## 1. Compatibility verification (done locally)

These checks used synthetic, non-secret values. They did **not** contact Render,
Neon, B2 or Razorpay.

| Area | Check | Result |
| --- | --- | --- |
| Render | Python version pinned by `.python-version` (`3.11`) | Compatible |
| Render | WSGI entry point `shopy.wsgi:application` + Gunicorn | Compatible |
| Render | Binds `0.0.0.0:$PORT` | Compatible (`PORT` defaults to `10000`) |
| Render | Build script installs, collects static, migrates | Compatible (`bash build.sh`) |
| Render | Ephemeral disk avoided via Neon + B2 | Compatible |
| Render | `Procfile` | Set the Start Command explicitly in the dashboard; the `Procfile` is kept for Heroku-style platforms |
| Render | Free tier shell access | **None** — create the admin locally against Neon |
| Neon | `dj_database_url.parse` of a Neon URL | `ENGINE=postgresql`, `OPTIONS={'sslmode':'require','channel_binding':'require'}` |
| Neon | `CONN_MAX_AGE=600`, `CONN_HEALTH_CHECKS=True` | Compatible with scale-to-zero |
| Neon | Server-side cursors with pooled endpoint | Use the **direct** endpoint (no `-pooler`) |
| B2 | `django-storages` `S3Storage` with B2 endpoint | Storage class selected, bucket and location read correctly |
| B2 | Generated media URL | `https://s3.us-west-004.backblazeb2.com/<bucket>/media/products/example.jpg` (path-style, valid per B2) |
| B2 | Object ACL behaviour | `default_acl=None` avoids unsupported object ACLs |
| WhiteNoise | Middleware after `SecurityMiddleware`; compressed storage | Compatible |
| Razorpay | `RAZORPAY_TEST_MODE=True`; Live Mode rejected | Compatible |
| Settings | `check --deploy` with Render + Neon + B2-shaped env | Exit 0, no issues |

Verified commands included a subprocess settings import, `dj_database_url.parse`,
`default_storage.url(...)`, and `python manage.py check --deploy` with synthetic
provider values.

### Compatibility notes that need a manual decision or step

1. **Configure Render with an explicit Start Command.** Enter it in the
   dashboard; the `Procfile` is kept for Heroku-style platforms.
2. **Render Free has no shell.** Run `createsuperuser` from your machine against
   the Neon database (see §8).
3. **Use Neon's direct endpoint**, not the pooled `-pooler` endpoint, unless
   `DISABLE_SERVER_SIDE_CURSORS=True` is added later. The current settings do not
   expose that option, and the application does not need pooling.
4. **Use Render's default TCP health check** (or verify `/` responds within the
   5-second HTTP health-check limit). `/` queries Neon, so a DB-touching health
   check can fail during a Neon cold start.
5. **B2 requires a manually created S3-compatible app key.** The master key does
   not work with the S3 API.
6. **B2 bucket access:** a public bucket is simplest for product images. For a
   private bucket, set `SHOPY_S3_QUERYSTRING_AUTH=True` (signed, expiring URLs).
7. **Razorpay webhooks are unreliable while a Free Render service is asleep.**
   The browser callback is the reliable Test Mode path; configure the webhook but
   do not depend on it for a live demo.
8. **Render Free may throttle service-initiated traffic** (external Neon and B2
   calls). This architecture makes such calls on most requests; it is fine for a
   low-traffic demo, not for sustained load.

---

## 2. Provider prerequisites

| Provider | What to create | Notes |
| --- | --- | --- |
| Render | Account + Free **Web Service** | Choose a region near Neon and B2 |
| Neon | Free project + database | Copy the **direct** connection string |
| Backblaze B2 | Account + bucket + S3-compatible application key | Confirm the free allowance at signup |
| Razorpay | **Test Mode** key ID, key secret, webhook secret | Never use Live Mode |

### Backblaze B2 free allowance (published December 2026)

- First **10 GB of storage** is always free.
- Egress is free up to **3× average monthly stored data**; above that, $0.01/GB.
- Class A, B and C API calls are free; the first **2,500 Class D calls/day** are
  free.
- The pricing page lists payment by **credit card or invoice**, so confirm at
  signup whether a payment method is required. Do not enter payment details
  without owner approval.

For a small product catalogue, 10 GB is sufficient. Re-check the pricing page
before creating the account because limits can change.

---

## 3. Complete environment variable list

Set these in the **Render dashboard** (Environment → Environment Variables), not
in Git. Values marked **secret** must never appear in `.env.example`, README,
source code, logs or screenshots.

### Core

| Variable | Required | Secret | Production value |
| --- | --- | --- | --- |
| `DJANGO_SECRET_KEY` | Yes | **Yes** | Long random value (Render "Generate" or `get_random_secret_key()`) |
| `DJANGO_DEBUG` | Yes | No | `False` |
| `DJANGO_ALLOWED_HOSTS` | Yes | No | `<service>.onrender.com` (add custom domain later; `.onrender.com` also works) |
| `CSRF_TRUSTED_ORIGINS` | Yes | No | `https://<service>.onrender.com` |
| `SHOPY_CURRENCY_SYMBOL` | No | No | `₹` (default) |

### Transport and security

| Variable | Required | Secret | Production value |
| --- | --- | --- | --- |
| `DJANGO_TRUST_X_FORWARDED_PROTO` | Yes | No | `True` (critical behind Render's TLS terminator) |
| `DJANGO_SECURE_SSL_REDIRECT` | No | No | `True` |
| `DJANGO_SESSION_COOKIE_SECURE` | No | No | `True` |
| `DJANGO_CSRF_COOKIE_SECURE` | No | No | `True` |
| `DJANGO_SECURE_HSTS_SECONDS` | No | No | `31536000` |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | No | No | `True` |
| `DJANGO_SECURE_HSTS_PRELOAD` | No | No | `True` (do not submit to the preload list) |
| `DJANGO_LOG_LEVEL` | No | No | `INFO` |

### Database (Neon)

| Variable | Required | Secret | Production value |
| --- | --- | --- | --- |
| `DATABASE_URL` | Yes | **Yes** | Direct Neon string: `postgresql://USER:PASSWORD@ep-xxx.REGION.aws.neon.tech/DBNAME?sslmode=require` |
| `DATABASE_CONN_MAX_AGE` | No | No | `600` |
| `DATABASE_SSL_REQUIRE` | No | No | `True` (Neon requires TLS) |

Do **not** include `-pooler` in the host unless server-side cursors are disabled.

### Media (Backblaze B2)

| Variable | Required | Secret | Production value |
| --- | --- | --- | --- |
| `SHOPY_MEDIA_STORAGE` | Yes | No | `s3` |
| `SHOPY_S3_BUCKET_NAME` | Yes | No | `<b2-bucket-name>` |
| `SHOPY_S3_ACCESS_KEY_ID` | Yes | **Yes** | B2 application **keyID** |
| `SHOPY_S3_SECRET_ACCESS_KEY` | Yes | **Yes** | B2 **application key** |
| `SHOPY_S3_ENDPOINT_URL` | Yes | No | `https://s3.<region>.backblazeb2.com` |
| `SHOPY_S3_REGION_NAME` | Yes | No | `<region>`, e.g. `us-west-004` |
| `SHOPY_S3_LOCATION` | No | No | `media` (default) |
| `SHOPY_S3_QUERYSTRING_AUTH` | No | No | `False` for a public bucket; `True` for a private bucket |
| `SHOPY_S3_CUSTOM_DOMAIN` | No | No | Empty unless a CDN/custom domain is configured |
| `SHOPY_S3_MEDIA_URL` | No | No | Empty; `ImageField.url` already returns the B2 URL |
| `SHOPY_MEDIA_URL` | No | No | `media/` (local default; not used for B2 URLs) |

### Payments (Razorpay Test Mode only)

| Variable | Required | Secret | Production value |
| --- | --- | --- | --- |
| `RAZORPAY_KEY_ID` | For payments | No (public in browser) | `rzp_test_...` |
| `RAZORPAY_KEY_SECRET` | For payments | **Yes** | Test Mode key secret |
| `RAZORPAY_WEBHOOK_SECRET` | For webhooks | **Yes** | Webhook signing secret |
| `RAZORPAY_TEST_MODE` | Yes | No | `True` |

### Provided automatically by Render — do not set manually

| Variable | Purpose |
| --- | --- |
| `PORT` | Render assigns the bind port (default `10000`) |
| `RENDER_EXTERNAL_HOSTNAME` | Your `onrender.com` hostname; useful to cross-check `DJANGO_ALLOWED_HOSTS` |
| `PYTHON_VERSION` | Optional; `.python-version` already requests `3.11` |

---

## 4. Render web service configuration

| Field | Value |
| --- | --- |
| Service type | **Web Service** |
| Compute plan | **Free** (0.1 CPU / 512 MB) |
| Region | Closest to the Neon and B2 regions (e.g. Ohio for `us-east`) |
| Branch | `master` (or the branch the owner approves) |
| Runtime | Python 3.11 (`.python-version`) |
| Build Command | `bash build.sh` |
| Start Command | `gunicorn shopy.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120 --log-file -` |
| Health Check | Default TCP check (recommended); `/` only after verifying it stays under 5 seconds |
| Auto-Deploy | Owner's choice |

Why `bash build.sh`: the repository is prepared on Windows, where the executable
bit is not reliably stored. `bash build.sh` avoids a "permission denied" build.

Why the Start Command is explicit: Render's Django guide configures the Start
Command in the dashboard, so the `Procfile` is not something to rely on.

If the free instance reports memory pressure, reduce Gunicorn to `--workers 1`.

---

## 5. Neon setup steps (manual)

1. Create a Neon account and a Free project in the region closest to Render.
2. Use the default database (`neondb`) or create a dedicated one.
3. In **Connect**, turn **Connection pooling off** and copy the **direct**
   connection string (host without `-pooler`, port `5432`).
4. Confirm the string ends with `?sslmode=require` (add
   `&channel_binding=require` if Neon provides it).
5. Store it only in the Render environment variable `DATABASE_URL` (and,
   temporarily, in a local shell when creating the administrator).
6. Do not import `db.sqlite3`. The production database starts empty by design.

Neon Free limits (published): 1 GB storage, 100 CU-hours, 5 GB egress per
project, scale-to-zero after inactivity, data retained while suspended.

---

## 6. Backblaze B2 setup steps (manual)

1. Create a B2 account and confirm the free allowance / payment-method
   requirement before proceeding.
2. Create a bucket in the region closest to Render.
   - Use a DNS-compatible name (lowercase letters, digits, hyphens; **no dots**).
   - Choose **Public** for simple product-image URLs, or **Private** if using
     signed URLs.
3. Create an **S3-compatible application key** (the master key cannot be used):
   - Restrict it to the bucket.
   - Enable at least: `listBuckets`/`listAllBucketNames`, `readBuckets`,
     `listFiles`, `readFiles`, `writeFiles`, `deleteFiles`.
4. Copy the **keyID** into `SHOPY_S3_ACCESS_KEY_ID` and the **application key**
   into `SHOPY_S3_SECRET_ACCESS_KEY`.
5. Set `SHOPY_S3_ENDPOINT_URL=https://s3.<region>.backblazeb2.com` and
   `SHOPY_S3_REGION_NAME=<region>`.
6. Leave `SHOPY_S3_CUSTOM_DOMAIN` and `SHOPY_S3_MEDIA_URL` empty for now.
7. CORS is **not required** for server-side uploads. Add it only if browser-side
   uploads are introduced later.

For a public bucket, `SHOPY_S3_QUERYSTRING_AUTH=False` produces stable URLs such
as `https://s3.<region>.backblazeb2.com/<bucket>/media/products/<file>`.
For a private bucket, set it to `True`; URLs will be time-limited.

---

## 7. Razorpay Test Mode setup (manual)

1. In the Razorpay dashboard, switch to **Test Mode**.
2. Copy the Test **Key ID** (`rzp_test_...`) and **Key Secret** into Render.
3. Create a webhook for
   `https://<service>.onrender.com/orders/payment/webhook/` and copy its secret
   into `RAZORPAY_WEBHOOK_SECRET`.
4. Keep `RAZORPAY_TEST_MODE=True`. The app refuses to start with Live Mode.
5. Do not enter real card, UPI, OTP or bank data at any point.

Webhook caveat: a sleeping Render Free service can miss Razorpay's short webhook
timeout. The browser callback remains the reliable Test Mode verification path.

---

## 8. Ordered manual deployment checklist

### Phase 0 — Pre-flight (local, owner)

- [ ] Review the Phase 7 changes and this plan.
- [ ] Confirm `.env` is not staged and `db.sqlite3` is untouched.
- [ ] Run the local readiness commands (see §10).
- [ ] Create the first commit and push to the approved GitHub repository.
      (Not done by the agent.)

### Phase 1 — Neon

- [ ] Create the Neon Free project and database.
- [ ] Copy the **direct** connection string.
- [ ] Save the password securely; never paste it into Git, chat or screenshots.

### Phase 2 — Backblaze B2

- [ ] Create the bucket and S3-compatible application key.
- [ ] Record the keyID, application key, endpoint and region securely.
- [ ] Confirm the free allowance and whether a payment method is required.

### Phase 3 — Render

- [ ] Create the Free Web Service from the approved repository/branch.
- [ ] Set Build Command `bash build.sh`.
- [ ] Set Start Command:
      `gunicorn shopy.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120 --log-file -`
- [ ] Leave the health check as the default TCP check (or verify `/`).
- [ ] Add every environment variable from §3.
- [ ] Trigger the first deploy and watch the build log for:
      dependency install → `collectstatic` → `migrate` → start.
- [ ] Confirm the deploy is live at `https://<service>.onrender.com/`.

### Phase 4 — Administrator account

Render Free has **no shell**. Create the admin from your machine against Neon:

**PowerShell**

```powershell
$env:DATABASE_URL="postgresql://USER:PASSWORD@ep-xxx.REGION.aws.neon.tech/DBNAME?sslmode=require"
.\.venv\Scripts\python.exe manage.py migrate --noinput
.\.venv\Scripts\python.exe manage.py createsuperuser
Remove-Item Env:DATABASE_URL
```

**bash**

```bash
DATABASE_URL="postgresql://USER:PASSWORD@ep-xxx.REGION.aws.neon.tech/DBNAME?sslmode=require" \
  .venv/bin/python manage.py migrate --noinput
DATABASE_URL="postgresql://USER:PASSWORD@ep-xxx.REGION.aws.neon.tech/DBNAME?sslmode=require" \
  .venv/bin/python manage.py createsuperuser
```

The shell variable overrides the empty `DATABASE_URL` in `.env`, so the local
`db.sqlite3` is not touched. Do not save the Neon URL in `.env`.

### Phase 5 — Razorpay Test Mode

- [ ] Add the Test Mode key ID, key secret and webhook secret in Render.
- [ ] Add the webhook URL in the Razorpay **Test Mode** dashboard.
- [ ] Redeploy or restart so the new environment variables load.

### Phase 6 — Deployed smoke test

- [ ] Homepage loads over HTTPS with static CSS/JS.
- [ ] `/admin/` login works and the administrator can create a category and
      product.
- [ ] Upload a JPEG/PNG/WebP product image; confirm the image URL points to B2
      and the image renders.
- [ ] Redeploy/restart the service; confirm the image still loads (B2
      persistence).
- [ ] Add to cart, update quantity, remove an item.
- [ ] Register/sign in, complete checkout, place an order.
- [ ] Open the order confirmation and order history.
- [ ] Complete a Razorpay **Test Mode** payment; confirm the callback marks the
      order paid.
- [ ] Confirm Live Mode is rejected and no real payment data is requested.
- [ ] Confirm `DEBUG` is off (no debug pages) and cookies are HTTPS-only.
- [ ] Confirm the Neon database retains the order after a Render restart.

### Phase 7 — Presentation and submission (owner)

- [ ] Add real screenshots under `docs/screenshots/` (no fabricated images).
- [ ] Update the README screenshot placeholders and live URL.
- [ ] Review and publish the LinkedIn draft in `docs/LINKEDIN_POST_DRAFT.md`.
- [ ] Submit the repository/live links through the CodeAlpha process.

---

## 9. Post-deploy checks and commands

Local production-like check (no external connection required):

```bash
DJANGO_DEBUG=False \
DJANGO_ALLOWED_HOSTS=<service>.onrender.com \
CSRF_TRUSTED_ORIGINS=https://<service>.onrender.com \
DJANGO_TRUST_X_FORWARDED_PROTO=True \
python manage.py check --deploy
```

Against Neon (temporary shell variable; does not touch `db.sqlite3`):

```bash
DATABASE_URL="postgresql://...direct.../DBNAME?sslmode=require" \
  python manage.py showmigrations
DATABASE_URL="postgresql://...direct.../DBNAME?sslmode=require" \
  python manage.py check --database default
```

Deployed checks:

```text
GET https://<service>.onrender.com/            -> 200
GET https://<service>.onrender.com/shop/       -> 200
GET https://<service>.onrender.com/admin/      -> 200 (login)
GET https://<service>.onrender.com/static/...  -> 200 (WhiteNoise)
```

---

## 10. Pre-deployment readiness commands (local, already passing)

```bash
python manage.py check
python manage.py check --deploy
python manage.py makemigrations --check --dry-run
python manage.py migrate            # only against an isolated/temporary DB
python manage.py collectstatic --noinput
python manage.py test
python -m pip check
```

Current local status: 256 tests OK; `check`, `check --deploy`,
`makemigrations --check`, isolated `migrate`, `collectstatic` and `pip check`
all exit 0.

---

## 11. Preserving the development database and features

- `db.sqlite3` remains the local development database and is git-ignored.
- `media/` remains local for development and is git-ignored.
- No migration file is reset, edited or deleted.
- Production uses Neon and B2 only through environment variables; no model,
  view, template or migration changes are required.
- Keep `DATABASE_URL` empty and `SHOPY_MEDIA_STORAGE=local` in `.env` for local
  development.
- Never run a production `migrate` with `.env` pointing at Neon. Use a temporary
  shell variable, as shown in §8.
- Existing Phase 1–6 features and tests are unchanged.

---

## 12. Known limitations of this free architecture

- Render Free sleeps after 15 minutes idle; first request can take about a
  minute. Files written at runtime are lost on restart (not used here).
- Render Free has 750 instance hours/month, bandwidth/build limits, no shell, no
  one-off jobs, no persistent disk, and may restart at any time.
- Render may throttle services that make heavy outbound calls to external
  databases/object storage.
- Neon Free scales to zero and has 1 GB storage / 100 CU-hours / 5 GB egress.
- B2 Free covers 10 GB storage and egress up to 3× stored data; confirm signup
  requirements.
- Razorpay webhooks may time out while Render is asleep; use the callback for the
  demo.
- No end-to-end external verification has been performed: Neon connectivity,
  B2 uploads, Render deploy and Razorpay Test Mode payment are all still
  untested until the owner performs the manual steps.
- Linux `psycopg[binary]` wheel availability, Gunicorn memory use and B2
  throughput on Render Free are expected but unverified until the first deploy.
- Razorpay **Test Mode only**; Live Mode is intentionally refused.

---

## 13. Remaining manual steps (summary)

1. Approve the plan and create the first commit/push (owner).
2. Create the Neon Free project and copy the **direct** connection string.
3. Create the B2 bucket and S3-compatible application key; confirm free limits.
4. Create the Render Free web service with the build/start commands above.
5. Add all environment variables from §3.
6. Deploy and confirm build, migrations, static files and HTTPS.
7. Create the administrator locally against Neon (Render Free has no shell).
8. Add Razorpay Test Mode keys and the webhook URL.
9. Run the deployed smoke test, including a B2 image upload and a Test Mode
   payment.
10. Add screenshots, update README links, and submit/publish only after owner
    approval.

No step above has been performed by the agent.
