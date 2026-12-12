# SHOPY

**Your World. Your Shopping.**

SHOPY is a modern, colourful, multi-category e-commerce marketplace built with
Django for the **CodeAlpha Full Stack Development Internship**. It includes
secure authentication, a database-driven storefront, a searchable catalogue,
validated image uploads, a session cart, atomic order processing and
server-verified **Razorpay Test Mode** payments.

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2%20LTS-092E20?logo=django&logoColor=white)
![Database](https://img.shields.io/badge/Database-SQLite%20%7C%20PostgreSQL-003B57?logo=postgresql&logoColor=white)
![Static](https://img.shields.io/badge/Static-WhiteNoise-6C3CE9)
![Status](https://img.shields.io/badge/Phase-7%20Deployment%20readiness-6C3CE9)

> **Deployment status:** Phase 7 prepares and verifies a provider-agnostic
> production configuration. No live deployment, custom domain, external
> database or object-storage account has been created or tested. Online
> payments remain in **Razorpay Test Mode only**.

---

## Project status

| Phase | Scope | Status |
| --- | --- | --- |
| Phase 1 | Foundation, layout, branding, admin and authentication | Complete |
| Phase 2 | Categories, products, images, catalogue, search and detail pages | Complete |
| Phase 3 | Session cart, stock checks and live totals | Complete |
| Phase 4 | Checkout, review, atomic orders, history and admin | Complete |
| Phase 5 | Razorpay Test Mode payments, callbacks and webhooks | Complete |
| Phase 6 | Testing, bug fixing and security audit | Complete |
| Phase 7 | Deployment assessment, production configuration and documentation | Locally complete; live deployment awaits owner approval |

No customers, categories, products, orders, payments or reviews are seeded.
The catalogue is empty until an administrator adds real records. Automated
payment tests mock every gateway response; no real payment has ever been
created.

---

## Features

### Accounts

- Registration with duplicate-email protection and password validation
- Login, POST-only logout and an account dashboard
- CSRF protection, safe local redirects and password hashing

### Catalogue

- Category and Product models with safe, unique slugs
- Admin product management with search, filters and image previews
- JPEG, PNG and WebP uploads verified by content, size and dimensions
- Database-driven homepage with categories, featured and latest products
- Catalogue search, category filter, price/newest sorting and pagination
- Product detail pages with related products and a branded placeholder

### Cart

- Session cart for guests and signed-in users
- Server-side prices, stock checks and active-product checks
- Quantity updates, item removal, stock capping and clear messages
- Live navbar unit count and safe POST-only actions

### Checkout and orders

- Validated shipping form and order review step
- Atomic order creation with locked stock and `Decimal` totals
- Duplicate-submission protection and cart clearing only after success
- Confirmation, paginated history and owner-only order details
- Historical item snapshots that survive product changes
- Read-only order and payment admin with search and filters

### Payments

- Razorpay **Test Mode** order creation and hosted Checkout
- Server-calculated amounts and currency; browser totals are never trusted
- Signature verification, trusted payment lookup and captured-state checks
- Raw-body webhook verification with event-ID deduplication
- Safe handling of failures, cancellations, duplicates and out-of-order events
- Live Mode and Live-Mode keys are rejected at startup

### Deployment readiness

- Environment-driven PostgreSQL support through `DATABASE_URL`
- WhiteNoise static-file serving with compressed storage
- Optional S3-compatible media storage through environment variables
- Configurable HTTPS, secure cookies, HSTS and proxy-header trust
- Provider-agnostic `Procfile` and `build.sh`
- Deployment-readiness tests that run without external services

---

## Technology stack

| Layer | Choice |
| --- | --- |
| Backend | Python 3.11, Django 5.2 LTS |
| Database | SQLite locally; PostgreSQL through `DATABASE_URL` in production |
| Frontend | HTML5, CSS3 and vanilla JavaScript (no build step) |
| Authentication | Django's built-in authentication system |
| Images | Pillow 12.3.0 with Django `ImageField` |
| Payments | Razorpay Python SDK 2.0.1 (Test Mode only) |
| Static files | WhiteNoise 6.12.0 with compressed static storage |
| Media | Local filesystem by default; optional S3-compatible object storage |
| Production server | Gunicorn 27.0.1 (Linux platforms) |
| Configuration | `python-dotenv` 1.2.4 and `dj-database-url` 3.1.2 |

---

## Brand identity

| Token | Colour |
| --- | --- |
| Purple | `#6C3CE9` |
| Coral | `#FF6B6B` |
| Yellow | `#FFB703` |
| Cyan | `#06B6D4` |
| Background | `#FFFFFF` |
| Text | `#171326` |

Tagline: **Your World. Your Shopping.**

---

## Project structure

```text
task1/
├── manage.py
├── requirements.txt
├── README.md
├── Procfile                       # provider-agnostic Gunicorn command
├── build.sh                       # install, collectstatic and migrate
├── .python-version                # request Python 3.11 on deploy platforms
├── .env.example                   # committed placeholders only
├── .env                           # local secrets, git-ignored
├── .gitignore
├── db.sqlite3                     # local database, git-ignored
│
├── shopy/                         # project package
│   ├── settings.py                # environment-driven configuration
│   ├── urls.py                    # root URL routing
│   ├── views.py                   # storefront homepage and error handlers
│   ├── tests_deployment.py        # Phase 7 deployment-readiness tests
│   ├── asgi.py
│   └── wsgi.py
│
├── accounts/                      # authentication app
├── products/                      # catalogue and image validation
├── cart/                          # session shopping cart
├── orders/                        # checkout, orders, payments and webhooks
├── templates/                     # shared, page and error templates
├── static/                        # CSS, JavaScript and brand images
├── media/                         # uploaded product images, git-ignored
├── staticfiles/                   # collectstatic output, git-ignored
└── docs/                          # submission checklist, LinkedIn draft, screenshots
    ├── SUBMISSION_CHECKLIST.md
    ├── LINKEDIN_POST_DRAFT.md
    └── screenshots/README.md      # screenshot placeholders
```

Each application keeps its own `migrations/`, `admin.py` and tests. Existing
migrations are unchanged; no migration history is reset.

---

## Getting started

### 1. Prerequisites

- Python **3.11 or newer**
- pip
- Git (recommended)

### 2. Create and activate a virtual environment

**Windows (PowerShell):**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, allow it for the current session only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

**macOS / Linux:**

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

`gunicorn` is installed for production platforms. It is not used by the local
Windows development server.

### 4. Configure the environment

Copy the example file and generate a secret key:

```powershell
Copy-Item .env.example .env
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Paste the generated value into `.env` as `DJANGO_SECRET_KEY`. Never commit
`.env`; it is already excluded by `.gitignore`.

For local development keep `DJANGO_DEBUG=True`. Leave `DATABASE_URL` empty to
use `db.sqlite3` and leave `SHOPY_MEDIA_STORAGE=local` to use `media/`.

### 5. Apply migrations

```bash
python manage.py migrate
```

### 6. Create an administrator

```bash
python manage.py createsuperuser
```

### 7. Run the development server

```bash
python manage.py runserver
```

Open <http://127.0.0.1:8000/> for the storefront and
<http://127.0.0.1:8000/admin/> for administration.

---

## Managing the catalogue and orders

1. Sign in to `/admin/` with a superuser account.
2. Create a **Category** and then a **Product** with a positive price,
   non-negative stock and an optional image.
3. Keep **Is active** checked for the product to appear publicly.
4. Orders are created only by checkout. Open **Orders** to search, filter and
   update the fulfilment status; financial and snapshot fields are read-only.

Admin protections:

- Orders and payment records cannot be added or bulk-deleted through admin.
- Items and totals are historical snapshots, not live product values.
- Payment attempts and webhook events are read-only.
- No secrets or payment-authentication data are stored.

---

## Catalogue, cart and order behaviour

### Catalogue

- Only active products appear in public queries.
- Search, category, sorting and pagination work together.
- Nine products are shown per page and filters are preserved.
- Inactive or unknown product slugs return **404**.
- Missing images use `static/img/product-placeholder.svg`.

### Cart

- The cart stores only product IDs and quantities in the Django session.
- Prices, stock and active status are read from the database on every request.
- Quantities are positive whole numbers, capped at available stock.
- Deleted, inactive or out-of-stock lines are removed automatically.
- Cart actions are POST-only and CSRF-protected.

### Checkout and orders

- Checkout requires sign-in and a non-empty cart.
- Shipping fields are validated server-side and valid values are preserved.
- **Place order** reloads and locks products inside a transaction, recalculates
  totals with `Decimal` and deducts stock atomically.
- A checkout token and unique submission token prevent duplicate orders.
- The cart is cleared only after a successful commit.
- Confirmation, history and details are authenticated and owner-only.

---

## Payments (Razorpay Test Mode)

SHOPY supports **Razorpay Test Mode only**. Setting `RAZORPAY_TEST_MODE=False`
raises `ImproperlyConfigured`, and Live-Mode keys are rejected. Missing
credentials do not crash the storefront: payment pages show a safe unavailable
state and payment endpoints return safe errors.

1. After placing an order, the owner opens the payment page at
   `/orders/payment/<order_number>/`.
2. The server creates the gateway order and recalculates the amount from the
   stored order total. The browser receives only the public key ID, gateway
   order ID, currency and amount.
3. Razorpay Checkout collects payment details. SHOPY never renders or stores
   card, UPI, OTP or PIN data.
4. The callback verifies the signature with the official SDK, fetches the
   payment from Razorpay and checks the gateway order, amount, currency and
   captured state before marking the order paid.
5. The webhook verifies `X-Razorpay-Signature` against the raw body using the
   separate webhook secret before parsing or changing anything. Event IDs are
   deduplicated and out-of-order failures cannot downgrade a captured payment.

Payment states:

- Attempts: `created`, `authorized`, `captured`, `failed`, `cancelled`
- Orders: `payment_pending`, `payment_successful`, `payment_failed`,
  `payment_cancelled`

An order remains **Payment pending** until the server verifies a captured
payment. Order fulfilment status is separate from payment status.

---

## Image upload rules

- Formats: **JPEG, PNG and WebP** only.
- Maximum file size: **5 MB**.
- Maximum dimensions: **8000 pixels** on either side.
- Content is verified with Pillow, not just the file extension.
- Corrupted files, SVG files and unsupported formats are rejected.
- Local uploads are stored under `media/products/`.
- Development media serving is enabled automatically while `DEBUG=True`.
- In production, use a persistent local disk or the optional S3-compatible
  media storage; see [Deployment](#deployment).

---

## Environment variables

Copy `.env.example` to `.env` and set only the values you need. Never commit
real credentials.

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `DJANGO_SECRET_KEY` | Yes | — | Django signing key; the app refuses to start without it |
| `DJANGO_DEBUG` | No | `False` | `True` enables local development mode |
| `DJANGO_ALLOWED_HOSTS` | No | `localhost,127.0.0.1,[::1]` | Comma-separated accepted host names |
| `CSRF_TRUSTED_ORIGINS` | No | empty | Comma-separated trusted HTTPS origins |
| `SHOPY_CURRENCY_SYMBOL` | No | `₹` | Currency symbol used by templates |
| `DJANGO_SECURE_SSL_REDIRECT` | No | `True` when `DEBUG=False` | Redirect HTTP to HTTPS |
| `DJANGO_SESSION_COOKIE_SECURE` | No | `True` when `DEBUG=False` | HTTPS-only session cookie |
| `DJANGO_CSRF_COOKIE_SECURE` | No | `True` when `DEBUG=False` | HTTPS-only CSRF cookie |
| `DJANGO_SECURE_HSTS_SECONDS` | No | `31536000` | HSTS lifetime in seconds |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | No | `True` | Include subdomains in HSTS |
| `DJANGO_SECURE_HSTS_PRELOAD` | No | `True` | Request HSTS preload |
| `DJANGO_TRUST_X_FORWARDED_PROTO` | No | `False` | Trust proxy `X-Forwarded-Proto` |
| `DJANGO_LOG_LEVEL` | No | `INFO` | Root logging level |
| `DATABASE_URL` | No | empty | PostgreSQL URL; empty uses local SQLite |
| `DATABASE_CONN_MAX_AGE` | No | `600` | Persistent database connection age |
| `DATABASE_SSL_REQUIRE` | No | `False` | Add `sslmode=require` to PostgreSQL |
| `SHOPY_MEDIA_STORAGE` | No | `local` | `local` or `s3` |
| `SHOPY_MEDIA_URL` | No | `media/` | Local media URL prefix |
| `SHOPY_S3_BUCKET_NAME` | For S3 | empty | S3-compatible bucket |
| `SHOPY_S3_ACCESS_KEY_ID` | For S3 | empty | Object-storage access key |
| `SHOPY_S3_SECRET_ACCESS_KEY` | For S3 | empty | Object-storage secret key |
| `SHOPY_S3_ENDPOINT_URL` | For S3 | empty | S3-compatible endpoint URL |
| `SHOPY_S3_REGION_NAME` | No | empty | Bucket region |
| `SHOPY_S3_CUSTOM_DOMAIN` | No | empty | Public CDN/custom domain |
| `SHOPY_S3_LOCATION` | No | `media` | Key prefix inside the bucket |
| `SHOPY_S3_QUERYSTRING_AUTH` | No | `False` | Signed URLs for private buckets |
| `SHOPY_S3_MEDIA_URL` | No | `media/` | Optional media URL override |
| `RAZORPAY_KEY_ID` | For payments | empty | Razorpay **Test Mode** public key |
| `RAZORPAY_KEY_SECRET` | For payments | empty | Razorpay Test Mode secret |
| `RAZORPAY_WEBHOOK_SECRET` | For webhooks | empty | Webhook signing secret |
| `RAZORPAY_TEST_MODE` | No | `True` | Must remain `True` |

Production values are covered in more detail below.

---

## Deployment

### Deployment assessment

The application is deployment-ready but has **not been deployed**. The main
constraint is persistence, not Django itself:

- **SQLite** works only on hosts with a persistent filesystem. Ephemeral hosts
  lose `db.sqlite3` on every redeploy, restart or idle spin-down.
- **Uploaded media** has the same constraint. A host with an ephemeral disk
  needs S3-compatible object storage.
- **Static files** are solved by WhiteNoise after `collectstatic`; no separate
  web server or CDN is required.
- **Free web services** usually sleep after inactivity and have monthly usage
  caps. Cold starts are expected.
- **Free PostgreSQL** options differ significantly: some are permanent, some
  expire or have strict storage/egress limits.

The project therefore keeps SQLite for local development and adds optional
environment-driven PostgreSQL and S3-compatible media support. No application
code, model or migration changes when switching providers.

### Deployment architecture

**Recommended free architecture (persistent):**

```text
Browser
   │  HTTPS
   ▼
Render Free Web Service
   ├── Gunicorn + Django
   ├── WhiteNoise  ──►  collected static files
   ├── Neon Free PostgreSQL  ◄── DATABASE_URL
   └── Backblaze B2 (S3 API)  ◄── SHOPY_MEDIA_STORAGE=s3
```

| Component | Approved free service | Why |
| --- | --- | --- |
| Django web app | Render Free web service | Native Python support, custom domains, managed TLS, 512 MB RAM |
| Database | Neon Free PostgreSQL | Permanent free plan, 1 GB storage, scale-to-zero |
| Media | Backblaze B2 | S3-compatible; 10 GB storage free; works with `django-storages` |
| Static files | WhiteNoise | No extra service; collected at build time |

The full provider-specific checklist, environment variables and manual steps are
in [`docs/DEPLOYMENT_RENDER_NEON_B2.md`](docs/DEPLOYMENT_RENDER_NEON_B2.md).

Provider-specific points to remember:

- Configure Render with an explicit Gunicorn Start Command; do not rely on the
  `Procfile` (it is kept for Heroku-style platforms).
- Render Free has **no shell**, so create the administrator locally against the
  Neon database.
- Use the Neon **direct** connection string (no `-pooler`) unless server-side
  cursors are disabled.
- B2 needs a manually created **S3-compatible application key**; the master key
  does not work with the S3 API.
- Use Render's default TCP health check, or verify `/` responds within the
  5-second HTTP health-check limit.

**Alternative:** **PythonAnywhere Beginner** is the simplest free option that
keeps SQLite and media on persistent disk and requires no separate database or
object store. The trade-offs are one web worker, a `username.pythonanywhere.com`
URL with no custom domain, 512 MB storage and restricted outbound HTTP(S).
`api.razorpay.com` is on PythonAnywhere's free allowlist, so Test Mode payments
can work, but every other outbound integration must also be allowlisted.

Do not commit provider-specific secrets or dashboards. Provider accounts and
deploy buttons are owner actions.

### Free-tier comparison

Verified against the providers' public documentation in December 2026. Limits
can change; re-check before deployment.

| Option | Django support | Free allowance | Database persistence | Media persistence | Static serving | Custom domain | Sleep / limits | Complexity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Render Hobby** | Native Python web service | 512 MB RAM, 0.1 CPU, 750 instance hours/month | Free Postgres only (1 GB, **expires after 30 days**); no persistent disk on free | **Ephemeral** unless paid persistent disk | WhiteNoise or static site | Yes, with managed TLS | Spins down after 15 min idle; ~1 min cold start; monthly bandwidth/build limits | Medium |
| **PythonAnywhere Beginner** | Native Django web app | 1 web app, 1 web worker, 512 MB file storage | **Persistent** SQLite or MySQL | **Persistent** local files | Built-in static-file mapping | **No** (`username.pythonanywhere.com`) | Always available, but 1 worker; outbound HTTP(S) allowlist only; 100 CPU-seconds/day for consoles/tasks (not web apps) | Low |
| **Neon Free** | Database only | 1 GB Postgres, 100 CU-hours, 5 GB egress per project; 5 GB object storage | **Yes**, permanent; data retained when compute scales to zero | **Yes**, via Object Storage | Not applicable | Not applicable | Compute scales to zero after 5 min; cold resume in under a second | Low–medium (database) |
| **Backblaze B2** | Media only | First **10 GB storage** free; egress free up to **3× average monthly stored**; Class A/B/C calls free, first 2,500 Class D calls/day free | Not applicable | **Yes**, S3-compatible | Not applicable | Via CDN partner only | Storage/egress limits; confirm at signup whether a payment method is required | Low (media only) |
| **Cloudinary Free** | Media only | 25 monthly credits (1 credit = 1 GB storage, 1 GB image bandwidth or 1,000 transformations) | Not applicable | **Yes**, managed media with CDN | Not applicable | Custom domain only on paid plans | Monthly credit limit | Low (media only) |

Notes:

- **Render Free Postgres is not a long-term free database**: it expires 30 days
  after creation. Use Neon Free for a permanent free database.
- **Backblaze B2 publishes 10 GB free storage** with egress up to 3× stored
  data. Its pricing page lists credit card or invoice as the payment method, so
  confirm at signup whether a payment method is required before creating an
  account.
- **Cloudinary** is a strong free media CDN, but this repository's built-in
  remote backend is S3-compatible. Using Cloudinary would require adding a
  Cloudinary storage package; that is intentionally not included.
- **SQLite on Render Free is not persistent.** Do not treat it as production
  storage.

### Production configuration

Set these values on the hosting platform (not in Git):

```dotenv
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<long random value>
DJANGO_ALLOWED_HOSTS=your-app.example.com
CSRF_TRUSTED_ORIGINS=https://your-app.example.com
DJANGO_TRUST_X_FORWARDED_PROTO=True
DJANGO_SECURE_SSL_REDIRECT=True
DJANGO_SESSION_COOKIE_SECURE=True
DJANGO_CSRF_COOKIE_SECURE=True
DJANGO_SECURE_HSTS_SECONDS=31536000
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DATABASE
DATABASE_SSL_REQUIRE=True
DATABASE_CONN_MAX_AGE=600
SHOPY_MEDIA_STORAGE=s3
SHOPY_S3_BUCKET_NAME=<bucket>
SHOPY_S3_ACCESS_KEY_ID=<key>
SHOPY_S3_SECRET_ACCESS_KEY=<secret>
SHOPY_S3_ENDPOINT_URL=<endpoint>
SHOPY_S3_REGION_NAME=<region>
SHOPY_S3_LOCATION=media
RAZORPAY_KEY_ID=<rzp_test_...>
RAZORPAY_KEY_SECRET=<test secret>
RAZORPAY_WEBHOOK_SECRET=<webhook secret>
RAZORPAY_TEST_MODE=True
```

Never put real values in `.env.example`, README, source code or logs.

### Approved deployment steps (Render + Neon + B2)

1. **Push the repository** to GitHub after owner review. Do not commit `.env`,
   `db.sqlite3`, `.venv/`, `media/` or `staticfiles/`.
2. **Create a Neon Free database** and copy the **direct** connection string
   (no `-pooler`) into `DATABASE_URL`. Keep `sslmode=require` and set
   `DATABASE_SSL_REQUIRE=True`.
3. **Create a Backblaze B2 bucket and S3-compatible application key** (the
   master key does not work with the S3 API). Set `SHOPY_MEDIA_STORAGE=s3` and
   the `SHOPY_S3_*` variables. Confirm the 10 GB free allowance at signup.
4. **Create a Render Free web service** and use:
   - Python version: `3.11` (also requested by `.python-version`)
   - Build command: `bash build.sh` (avoids the Windows executable-bit issue)
   - Start command:
     `gunicorn shopy.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120 --log-file -`
   - Health check: leave the default **TCP** check, or verify `/` stays within
     the 5-second HTTP health-check limit
   - Render is configured with an explicit Start Command; do not rely on the
     `Procfile` (it is kept for Heroku-style platforms)
5. **Add all environment variables** listed above. Set
   `DJANGO_ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` to the real
   `<service>.onrender.com` host, and set `DJANGO_TRUST_X_FORWARDED_PROTO=True`.
6. **Run migrations** through `build.sh` or the platform's release command.
   `build.sh` never seeds users, products, orders or payments.
7. **Collect static files** through `build.sh`. WhiteNoise serves
   `staticfiles/`; no separate static host is required.
8. **Create an administrator locally against Neon**, because Render Free has no
   shell: temporarily set `DATABASE_URL` in the shell, run
   `python manage.py createsuperuser`, then unset it. Do not save the Neon URL in
   `.env`; see `docs/DEPLOYMENT_RENDER_NEON_B2.md` for commands.
9. **Configure Razorpay Test Mode** keys and the webhook URL
   `https://<service>.onrender.com/orders/payment/webhook/`. Keep Test Mode only.
10. **Verify** the storefront, admin, a test order, a B2 image upload (including
    persistence after a redeploy) and a Test Mode payment before sharing the link.

The complete provider-specific checklist and environment variable table are in
[`docs/DEPLOYMENT_RENDER_NEON_B2.md`](docs/DEPLOYMENT_RENDER_NEON_B2.md).

### Production readiness commands

Run these locally before deploying:

```bash
python manage.py check
python manage.py check --deploy
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py test
python -m pip check
```

For a production-like deploy check without changing `.env`:

**PowerShell:**

```powershell
$env:DJANGO_DEBUG="False"
$env:DJANGO_ALLOWED_HOSTS="example.com"
$env:CSRF_TRUSTED_ORIGINS="https://example.com"
python manage.py check --deploy
```

**bash:**

```bash
DJANGO_DEBUG=False \
DJANGO_ALLOWED_HOSTS=example.com \
CSRF_TRUSTED_ORIGINS=https://example.com \
python manage.py check --deploy
```

Expected result: no issues and no deployment warnings. `collectstatic` writes to
the git-ignored `staticfiles/` directory.

### Database and media persistence

| Host type | Database | Media |
| --- | --- | --- |
| Local development | SQLite `db.sqlite3` | Local `media/` |
| Render Free | Neon Free PostgreSQL via `DATABASE_URL` | S3-compatible bucket via `SHOPY_MEDIA_STORAGE=s3` |
| PythonAnywhere Beginner | SQLite or MySQL on persistent disk | Local `media/` on persistent disk |
| Any ephemeral host | Managed PostgreSQL required | Object storage required |

Local SQLite and local media are intentionally preserved for development. No
database file, migration or existing upload is deleted by the deployment
configuration.

### Security in production

- `DEBUG=False` by default; HTTPS redirect, secure cookies and HSTS are enabled.
- `X_FRAME_OPTIONS=DENY`, MIME sniffing protection and a same-origin referrer
  policy are always on.
- `SECURE_PROXY_SSL_HEADER` is opt-in through `DJANGO_TRUST_X_FORWARDED_PROTO`
  and should only be enabled behind a trusted proxy.
- CSRF protection, owner-only order access and server-side totals are unchanged.
- Razorpay secrets remain server-side; Live Mode is refused.
- WhiteNoise serves static files without exposing application secrets.
- Logs go to stdout and never include credentials or payment data.

### What is not done yet

- No hosting-provider account has been created.
- No live deployment or custom domain has been configured.
- PostgreSQL connectivity has not been tested against a real external database.
- Object-storage uploads have not been tested against a real bucket.
- No CI/CD pipeline or automated deployment has been added.
- No real payment, customer, order or product data has been created.

---

## URL routes

| URL | Name | Notes |
| --- | --- | --- |
| `/` | `home` | Database-driven storefront |
| `/shop/` | `products:product_list` | Search, filter, sort and paginate |
| `/shop/<slug>/` | `products:product_detail` | Active products only |
| `/cart/` | `cart:detail` | View the session cart |
| `/cart/add/<id>/` | `cart:add` | POST only |
| `/cart/update/<id>/` | `cart:update` | POST only |
| `/cart/remove/<id>/` | `cart:remove` | POST only |
| `/accounts/register/` | `accounts:register` | GET, POST |
| `/accounts/login/` | `accounts:login` | GET, POST |
| `/accounts/logout/` | `accounts:logout` | POST only |
| `/accounts/dashboard/` | `accounts:dashboard` | Login required |
| `/orders/checkout/` | `orders:checkout` | Login required |
| `/orders/checkout/review/` | `orders:checkout_review` | Login required |
| `/orders/checkout/place/` | `orders:place_order` | POST only |
| `/orders/my-orders/` | `orders:order_list` | Login required |
| `/orders/confirmation/<order_number>/` | `orders:confirmation` | Owner only |
| `/orders/<order_number>/` | `orders:order_detail` | Owner only |
| `/orders/payment/<order_number>/` | `orders:payment` | Owner only, TEST MODE page |
| `/orders/payment/<order_number>/initiate/` | `orders:payment_initiate` | POST only, owner only |
| `/orders/payment/callback/` | `orders:payment_callback` | POST only, CSRF protected |
| `/orders/payment/cancel/` | `orders:payment_cancel` | POST only, owner only |
| `/orders/payment/webhook/` | `orders:payment_webhook` | POST only, CSRF exempt, signature verified |
| `/admin/` | Django admin | Staff account required |

---

## Testing

Run the full suite:

```bash
python manage.py test
```

The suite contains the 239 Phase 1–6 tests plus 17 Phase 7 deployment-readiness
tests (256 total):

| Area | Coverage |
| --- | --- |
| `accounts` | Registration, login, logout, redirects and access control |
| `products` | Models, slugs, validation, uploads, catalogue, detail and admin |
| `cart` | Session storage, stock, totals, views, CSRF and redirects |
| `orders` | Checkout, atomic creation, snapshots, history and admin |
| `orders.test_payments` | Razorpay Test Mode, callbacks, webhooks and failures |
| `shopy.tests_deployment` | Production settings, database URL, S3 config, artifacts and secret hygiene |

All payment responses are mocked. The deployment tests do not contact any
external database, object store, payment gateway or hosting provider.

Useful checks:

```bash
python manage.py check
python manage.py check --deploy
python manage.py makemigrations --check --dry-run
python manage.py showmigrations
python manage.py collectstatic --noinput
python -m pip check
```

---

## Security notes

- No secrets are committed. `.env` is git-ignored; `.env.example` contains
  placeholders only.
- CSRF middleware is enabled, forms include `{% csrf_token %}` and cookies are
  `HttpOnly` with `SameSite=Lax`.
- Logout and all state-changing requests require POST.
- Cart prices and order totals are recalculated from the database.
- Cart redirect targets are restricted to safe local URLs.
- Passwords are hashed and validated by Django.
- Product images are validated by content, format, dimensions and size.
- Inactive products are excluded from every public catalogue query.
- Production mode enables HTTPS redirect, secure cookies and HSTS.
- Razorpay secrets are never rendered, returned to the browser or logged.
- Payment signatures are verified server-side; captured payments are re-fetched
  from Razorpay before an order becomes paid.
- Webhooks verify the raw body signature before parsing or changing anything.
- Payment attempts and webhook metadata are read-only in admin.
- The Phase 7 secret scan checks for Live-Mode keys, AWS access keys and other
  committed live credentials.

---

## Limitations

- **No live deployment is included.** This repository prepares deployment but
  does not create provider accounts, deploy the app or configure a domain.
- **SQLite is local-development storage.** It is not suitable for ephemeral
  production hosts. Use `DATABASE_URL` with PostgreSQL for production.
- **Free hosting is not production-grade.** Free services sleep, throttle,
  expire or have strict usage limits. See the comparison above.
- **Render Free Postgres expires after 30 days.** Use a permanent free database
  such as Neon for a long-lived demo.
- **Media persistence depends on the host.** Local media works only on a
  persistent disk; ephemeral hosts require the optional S3-compatible backend.
- **No object storage upload has been verified.** The configuration exists, but
  a real bucket and credentials are owner-provided.
- **No real PostgreSQL connection has been verified.** The URL parsing and
  settings are tested with a synthetic URL; an external database is required for
  an end-to-end check.
- **Razorpay Test Mode only.** Live Mode, refunds, subscriptions, payouts,
  delivery tracking and coupons are not implemented.
- **No email sending.** Password-reset and transactional email flows are not
  included.
- **No background worker or task queue.** Webhooks are processed synchronously.
- **No CI/CD pipeline.** Checks are run manually.
- **No custom analytics, reviews or ratings.** No metrics or testimonials are
  claimed in this README.
- **No seeded demo data.** The storefront is intentionally empty until an admin
  adds records.
- **The free media alternative Cloudinary is not wired in.** The built-in
  remote backend is S3-compatible.

---

## Screenshots

Add real screenshots after the owner reviews the running app. Placeholders are
intentionally empty; no fabricated screenshots or metrics are included.

| Page | Placeholder |
| --- | --- |
| Homepage | `docs/screenshots/home.png` — _add screenshot_ |
| Catalogue | `docs/screenshots/catalogue.png` — _add screenshot_ |
| Product detail | `docs/screenshots/product-detail.png` — _add screenshot_ |
| Cart | `docs/screenshots/cart.png` — _add screenshot_ |
| Checkout review | `docs/screenshots/checkout-review.png` — _add screenshot_ |
| Order confirmation | `docs/screenshots/order-confirmation.png` — _add screenshot_ |
| Razorpay Test Mode payment | `docs/screenshots/payment-test-mode.png` — _add screenshot_ |
| Admin orders | `docs/screenshots/admin-orders.png` — _add screenshot_ |

Suggested embed format once files exist:

```markdown
![SHOPY homepage](docs/screenshots/home.png)
```

---

## GitHub preparation

The local repository already exists on branch `master` with no commits and no
remotes. The preferred public repository name is **`CodeAlpha_Ecommerce_Store`**.
Do not create the remote, push or change public repository settings without the
owner's approval.

Before the first commit, confirm:

- `.env` is ignored and never staged.
- `db.sqlite3` is ignored and never staged.
- `.venv/`, `media/`, `staticfiles/` and `__pycache__/` are ignored.
- `.env.example` contains placeholders only.
- No Live-Mode Razorpay keys, cloud access keys or real passwords are present.
- The README screenshot placeholders are replaced with real screenshots.

Suggested commands after owner approval:

```bash
git status
git add .
git status
git commit -m "Complete SHOPY Phase 7 deployment readiness"
git remote add origin https://github.com/<owner>/CodeAlpha_Ecommerce_Store.git
git push -u origin master
```

The commit and push are **not executed** as part of Phase 7.

---

## Submission checklist

| Item | Status |
| --- | --- |
| Phase 1–6 application complete | Complete |
| Phase 7 production configuration | Complete (local) |
| README with setup, features and limitations | Complete |
| Automated test suite | Complete |
| Deployment-readiness checks | Complete (local) |
| Secret scan and `.gitignore` review | Complete |
| Real screenshots added | Waiting for owner |
| GitHub repository created/pushed | Waiting for owner approval |
| Live deployment and custom domain | Waiting for owner approval |
| Razorpay Test Mode keys configured on the host | Waiting for owner |
| End-to-end PostgreSQL test | Not tested (no external database) |
| End-to-end object-storage upload test | Not tested (no bucket) |
| LinkedIn post | Draft only; not published |
| CodeAlpha submission form | Not submitted |
| Live Mode payments | Not applicable (Test Mode only) |

No external submission, post, repository creation or deployment has been
performed.

---

## Roadmap

1. Owner review of the Phase 7 changes.
2. Create the GitHub repository and push the reviewed commit.
3. Create the free database and media bucket, then deploy.
4. Add real screenshots and run the deployed smoke test.
5. Later: refunds, delivery tracking, discounts, email notifications,
   accessibility audit, performance tuning and CI/CD.

---

## Troubleshooting

**`DJANGO_SECRET_KEY is missing`**
Create `.env` from `.env.example` and set a generated key.

**PowerShell will not activate the virtual environment**
Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then activate
again.

**Product images do not appear locally**
Confirm `DEBUG=True` in `.env` and that the file exists under `media/products/`.

**Product images do not appear in production**
Set `SHOPY_MEDIA_STORAGE=s3` and all required `SHOPY_S3_*` values, or attach a
persistent disk and keep local media storage.

**Styles do not load in production**
Run `python manage.py collectstatic --noinput` during the build. WhiteNoise
serves the collected files from `staticfiles/`.

**`check --deploy` warns about HTTPS**
Set `DJANGO_DEBUG=False`, a real host in `DJANGO_ALLOWED_HOSTS`, and keep
`DJANGO_SECURE_SSL_REDIRECT=True`. Behind a proxy, also set
`DJANGO_TRUST_X_FORWARDED_PROTO=True`.

**Database connection fails in production**
Use the provider's connection string, set `DATABASE_SSL_REQUIRE=True` when
required, and run migrations through the release/build step.

**Payments show "unavailable"**
Set Razorpay **Test Mode** keys and keep `RAZORPAY_TEST_MODE=True`. Live Mode is
intentionally rejected.

---

Built for the **CodeAlpha Full Stack Development Internship**.
