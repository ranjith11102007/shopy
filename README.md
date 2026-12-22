# SHOPY

**Your World. Your Shopping.**

SHOPY is a Django e-commerce marketplace built for the **CodeAlpha Full Stack
Development Internship**. It includes authentication, a database-driven
storefront, a session cart, atomic orders, **Cash on Delivery**, **Stripe Test
Mode** checkout, and reusable CSV/ZIP catalog importers.

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.2%20LTS-092E20?logo=django&logoColor=white)
![Database](https://img.shields.io/badge/Database-SQLite%20%7C%20PostgreSQL-003B57?logo=postgresql&logoColor=white)
![Static](https://img.shields.io/badge/Static-WhiteNoise-6C3CE9)
![Status](https://img.shields.io/badge/Status-Live%20on%20Render-2ea44f)

> **Live site:** <https://shopy-fmr2.onrender.com>
> **Admin:** <https://shopy-fmr2.onrender.com/admin/>
> **Repository:** <https://github.com/ranjith11102007/shopy> (branch `main`)
>
> Production stack: **Render Free + Neon PostgreSQL + Backblaze B2 (S3 API) +
> WhiteNoise + Gunicorn**. No paid services are required.

---

## Project status

| Phase | Scope | Status |
| --- | --- | --- |
| Phase 1 | Foundation, layout, branding, admin and authentication | Complete |
| Phase 2 | Categories, products, images, catalogue, search and detail pages | Complete |
| Phase 3 | Session cart, stock checks and live totals | Complete |
| Phase 4 | Checkout, review, atomic orders, history and admin | Complete |
| Phase 5 | Online payments: Stripe Test Mode + Cash on Delivery | Complete |
| Phase 6 | Testing, bug fixing and security audit | Complete |
| Phase 7 | Production configuration and deployment | Complete; app is live on Render |
| Phase 8 | CSV/ZIP catalog import, export and automatic image assignment | Complete |

The storefront is populated through the admin or the ZIP importer; no demo
customer, order or payment data is seeded by the application. All automated
payment tests mock the gateway; no real card data is ever handled or stored.

---

## Features

### Accounts

- Registration with duplicate-email protection and password validation
- Login, POST-only logout and an account dashboard
- CSRF protection, safe local redirects and password hashing

### Catalogue

- Category and Product models with safe, unique slugs
- Admin product management with search, filters and image previews
- JPG/JPEG/PNG/WebP uploads verified by content, size and dimensions
- Database-driven homepage with categories, featured and latest products
- Catalogue search, category filter, price-band and in-stock filters, sorting and
  pagination
- Custom min/max price filter with removable active-filter chips and clear-all
- Product detail pages with related products and a branded placeholder
- Session-based "recently viewed" products (no database field or migration)

### Storefront design

- Search-first marketplace header with a utility bar and a real-category rail
- Flat gradient search graphic instead of a solid button box
- Category mega menu with live active-product counts
- Light / Dark / System theme switch saved in the browser (default: System)
- Hero promo slider built only from real in-stock featured products
- Product image lightbox and a sticky mobile "Add to cart" bar
- Quick view modal on product cards using real catalogue data
- Mobile bottom navigation bar and a back-to-top button
- Skeleton image loading, improved empty states and stronger focus/tap targets
- Compact grid listings with a sidebar filter panel and sticky filter toolbar
- Horizontal featured/latest product rails on the homepage
- Sticky buy box on product detail and sticky summaries on cart and checkout
- Order progress timeline derived from the saved order status
- SHOPY palette and branding throughout; no copied marketplace logos or assets
- No invented ratings, reviews or strike-through prices — only real catalogue data

> Deliberately not included: wishlists, real coupon codes, saved addresses,
> reviews/ratings and multi-image galleries. These need new models/migrations or
> admin workflows and are outside this UI-only enhancement pass.

### Cart and checkout

- Session cart for guests and signed-in users; server-side prices and stock checks
- Validated shipping form and review step
- Atomic order creation with locked stock and `Decimal` totals
- Duplicate-submission protection; cart cleared only after success
- Confirmation, paginated history and owner-only order details
- Historical item snapshots that survive product changes
- Read-only order and payment admin with search and filters

### Payments

- **Cash on Delivery** and **Stripe Test Mode** at checkout
- Server-calculated amounts; browser totals are never trusted
- Stripe Checkout Session creation, signed webhooks and session re-verification
- Missing Stripe keys disable only online payment; COD and the rest of the site
  keep working
- Live Stripe keys are rejected while `STRIPE_TEST_MODE=True`

### Bulk catalog import (universal)

- Admin **Products → Import** for CSV with optional public `image_url` values
- Admin **Categories → Import** for `categories.csv`
- Admin **Products → Import products from ZIP** for categories, products and
  images together
- CSV import/export remains available alongside the ZIP importer
- Dynamic ZIP image matching: explicit path first, then automatic one-to-one
  assignment in natural filename order
- See [Bulk catalog import](#bulk-catalog-import) and
  [`docs/ZIP_PRODUCT_IMPORT_GUIDE.md`](docs/ZIP_PRODUCT_IMPORT_GUIDE.md)

### Deployment

- Environment-driven PostgreSQL through `DATABASE_URL`
- WhiteNoise static-file serving with compressed storage
- S3-compatible media storage through `SHOPY_MEDIA_STORAGE=s3`
- Configurable HTTPS, secure cookies, HSTS and proxy-header trust
- `Procfile` and `build.sh` for standard Python hosts

---

## Technology stack

| Layer | Choice |
| --- | --- |
| Backend | Python 3.11, Django 5.2 LTS |
| Database | SQLite locally; Neon PostgreSQL via `DATABASE_URL` in production |
| Frontend | HTML5, CSS3 and vanilla JavaScript (no build step) |
| Authentication | Django's built-in authentication system |
| Images | Pillow 12.3.0 with Django `ImageField` |
| Payments | Stripe Python SDK 14.4.1 (Test Mode) + Cash on Delivery |
| Static files | WhiteNoise 6.12.0 with compressed static storage |
| Media | Local filesystem by default; S3-compatible storage (Backblaze B2) in production |
| CSV/ZIP import | `django-import-export` 4.4.7 + in-repo safe ZIP importer |
| Production server | Gunicorn 27.0.1 |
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
│   ├── tests_deployment.py        # deployment-readiness tests
│   ├── asgi.py
│   └── wsgi.py
│
├── accounts/                      # authentication app
├── products/                      # catalogue, validation, CSV/ZIP importers
│   ├── zip_import.py              # universal ZIP parser and image assigner
│   ├── test_zip_import.py         # ZIP import tests
│   ├── test_csv_import.py         # CSV import/export tests
│   ├── products.csv               # sample CSV (import first)
│   └── categories.csv             # sample categories (import first)
├── cart/                          # session shopping cart
├── orders/                        # checkout, orders, Stripe + COD, webhooks
├── templates/                     # shared, page, error and admin templates
│   └── admin/products/product/
│       ├── import_zip.html        # ZIP upload / preview / summary page
│       └── change_list.html       # ZIP import button on Products changelist
├── static/                        # CSS, JavaScript and brand images
├── media/                         # uploaded product images, git-ignored
├── staticfiles/                   # collectstatic output, git-ignored
└── docs/
    ├── ZIP_PRODUCT_IMPORT_GUIDE.md
    ├── CSV_PHOTO_IMPORT_GUIDE.md
    ├── DEPLOYMENT_RENDER_NEON_B2.md
    ├── RENDER_ENVIRONMENT_VARIABLES.md
    ├── LOCAL_PRODUCTION_SMOKE_TEST.md
    ├── SUBMISSION_CHECKLIST.md
    ├── LINKEDIN_POST_DRAFT.md
    └── screenshots/README.md
```

Each application keeps its own `migrations/`, `admin.py` and tests. Existing
migrations are unchanged; no migration history is reset.

---

## Getting started

### 1. Prerequisites

- Python **3.11 or newer**
- pip
- Git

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

### 4. Configure the environment

```powershell
Copy-Item .env.example .env
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Paste the generated value into `.env` as `DJANGO_SECRET_KEY`. Never commit
`.env`; it is git-ignored.

For local development keep `DJANGO_DEBUG=True`. Leave `DATABASE_URL` empty to use
`db.sqlite3` and `SHOPY_MEDIA_STORAGE=local` to use `media/`.

### 5. Apply migrations, create an admin, and run

```bash
python manage.py migrate
python manage.py createsuperuser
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
   update fulfilment status; financial and snapshot fields are read-only.

Admin protections:

- Orders and payment records cannot be added or bulk-deleted through admin.
- Items and totals are historical snapshots, not live product values.
- Payment attempts and webhook events are read-only.
- No secrets or card data are stored.

---

## Bulk catalog import

### CSV import

- **Admin → Categories → Import** accepts `categories.csv` (`name,slug`).
- **Admin → Products → Import** accepts `products.csv` with headers
  `name,price,description,stock_quantity,category,slug,image_url`.
- `image_url` is optional and must be a public HTTP(S) image URL; blank leaves
  the existing image unchanged. Products are matched by name.
- Full guide: [`docs/CSV_PHOTO_IMPORT_GUIDE.md`](docs/CSV_PHOTO_IMPORT_GUIDE.md).

### ZIP import (recommended)

**Admin → Products → Import products from ZIP** — or directly at
`/admin/products/product/import-zip/`.

A ZIP contains `products.csv` (required), optional `categories.csv`, and image
files in **any folder**, including nested folders. Nothing is hardcoded: any
category name, product name, slug, image filename or product count is accepted
within the documented safety limits.

Image assignment priority:

1. An explicit valid ZIP path or HTTPS URL in `image_url` wins.
2. A blank `image_url` receives the next unused image automatically.
3. If no image is available, the product still imports without an image.

Images are sorted naturally and deterministically (`image1`, `image2`,
`image10`). Explicit references are reserved first, so an image is never handed
to two products automatically. Extra images are reported as **unused**.

ZIP imports are **add-only**: existing products, their fields and their images
are never updated, overwritten or deleted; existing categories are reused;
products absent from a ZIP are never deleted. Rows whose product name already
exists are skipped so repeated imports never create accidental duplicates. A
genuinely new product whose requested slug already exists gets a unique slug
(`product-name-2`, `product-name-3`, ...).

Workflow: **Validate and preview** → review the planned assignments → **Import
now** → review the summary (categories created/reused, products added/skipped/failed,
images saved/failed/unused, and existing products preserved). Image bytes are
validated with Pillow and saved through the configured `ImageField` storage
backend; no temporary filesystem path is stored in the database.

Full guide: [`docs/ZIP_PRODUCT_IMPORT_GUIDE.md`](docs/ZIP_PRODUCT_IMPORT_GUIDE.md).

---

## Catalogue, cart and order behaviour

### Catalogue

- Only active products appear in public queries.
- Search, category, price-band, in-stock filters, sorting and pagination work
  together.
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
- **Place order** locks products inside a transaction, recalculates totals with
  `Decimal` and deducts stock atomically.
- A checkout token and unique submission token prevent duplicate orders.
- Confirmation, history and details are authenticated and owner-only.

---

## Payments (Cash on Delivery + Stripe Test Mode)

Checkout offers **Pay online (Stripe – Test Mode)** and **Cash on Delivery**.
COD orders need no payment step and remain available even when Stripe keys are
empty.

For Stripe orders:

1. After placing an order, open the payment page at
   `/orders/payment/<order_number>/`.
2. The server creates a Stripe Checkout Session and recalculates the amount from
   the stored order total. The browser receives only the public key and session
   information.
3. Stripe Checkout collects payment details. SHOPY never renders or stores card,
   UPI, OTP or PIN data.
4. The success callback re-fetches the session from Stripe and verifies the
   order, amount, currency and payment status before marking the order paid.
5. The webhook verifies the Stripe signature against the raw body, deduplicates
   event IDs, and cannot downgrade a paid order with out-of-order events.

Webhook URL: `https://<service>.onrender.com/orders/payment/stripe/webhook/`
(the legacy `/orders/payment/webhook/` path is kept for compatibility).

Payment states:

- Orders: `payment_pending`, `payment_successful`, `payment_failed`,
  `payment_cancelled`
- Attempts record provider, status, verification and failure details.

An order remains **Payment pending** until the server verifies a paid session.
Fulfilment status is separate from payment status. Use Stripe **Test Mode** card
`4242 4242 4242 4242` for a test payment.

---

## Image upload rules

- Formats: **JPG, JPEG, PNG and WebP**.
- Maximum file size: **5 MB**; maximum dimensions: **8000 pixels** per side.
- Content is verified with Pillow, not just the file extension.
- Corrupted files and unsupported formats are rejected.
- Local uploads are stored under `media/products/`.
- Development media serving is enabled automatically while `DEBUG=True`.
- In production, media uses the configured S3-compatible backend so images
  survive redeploys; see [Deployment](#deployment).

---

## Environment variables

Copy `.env.example` to `.env` and set only the values you need. Never commit
real credentials. Full Render reference:
[`docs/RENDER_ENVIRONMENT_VARIABLES.md`](docs/RENDER_ENVIRONMENT_VARIABLES.md).

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `DJANGO_SECRET_KEY` | Yes | — | Django signing key; startup fails without it |
| `DJANGO_DEBUG` | No | `False` | `True` enables local development mode |
| `DJANGO_ALLOWED_HOSTS` | No | `localhost,127.0.0.1,[::1]` | Comma-separated accepted hosts |
| `CSRF_TRUSTED_ORIGINS` | No | empty | Comma-separated trusted HTTPS origins |
| `SHOPY_CURRENCY_SYMBOL` | No | `₹` | Currency symbol used by templates |
| `DJANGO_SECURE_SSL_REDIRECT` | No | `True` when `DEBUG=False` | Redirect HTTP to HTTPS |
| `DJANGO_SESSION_COOKIE_SECURE` | No | `True` when `DEBUG=False` | HTTPS-only session cookie |
| `DJANGO_CSRF_COOKIE_SECURE` | No | `True` when `DEBUG=False` | HTTPS-only CSRF cookie |
| `DJANGO_SECURE_HSTS_SECONDS` | No | `31536000` | HSTS lifetime in seconds |
| `DJANGO_TRUST_X_FORWARDED_PROTO` | No | `False` | Trust proxy `X-Forwarded-Proto` |
| `DJANGO_LOG_LEVEL` | No | `INFO` | Root logging level |
| `DATABASE_URL` | No | empty | PostgreSQL URL; empty uses local SQLite |
| `DATABASE_CONN_MAX_AGE` | No | `600` | Persistent database connection age |
| `DATABASE_SSL_REQUIRE` | No | `False` | Require `sslmode=require` for PostgreSQL |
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
| `STRIPE_PUBLISHABLE_KEY` | For online pay | empty | Stripe **Test Mode** publishable key |
| `STRIPE_SECRET_KEY` | For online pay | empty | Stripe Test Mode secret key |
| `STRIPE_WEBHOOK_SECRET` | For webhooks | empty | Stripe webhook signing secret |
| `STRIPE_TEST_MODE` | No | `True` | Live keys are rejected while `True` |

---

## Deployment

### Deployment architecture

```text
Browser
   │ HTTPS
   ▼
Render Free Web Service  (https://shopy-fmr2.onrender.com)
   ├── Gunicorn + Django
   ├── WhiteNoise  ──►  collected static files
   ├── Neon Free PostgreSQL  ◄── DATABASE_URL
   └── Backblaze B2 (S3 API)  ◄── SHOPY_MEDIA_STORAGE=s3
```

| Component | Service | Notes |
| --- | --- | --- |
| Django web app | Render Free web service | Build `bash build.sh`; explicit Gunicorn start command |
| Database | Neon Free PostgreSQL | Use the **direct** connection string (no `-pooler`) |
| Media | Backblaze B2 | S3-compatible application key; not the master key |
| Static files | WhiteNoise | Collected during build; no separate static host |

Full provider notes:
[`docs/DEPLOYMENT_RENDER_NEON_B2.md`](docs/DEPLOYMENT_RENDER_NEON_B2.md).

### Free-tier comparison

| Host | Django/WSGI | Persistent DB | Persistent media | Verdict |
| --- | --- | --- | --- | --- |
| **Render Free** | Yes | Neon Free via `DATABASE_URL` | Backblaze B2 via `SHOPY_MEDIA_STORAGE=s3` | **Chosen** — no paid services required |
| Railway | Yes | PostgreSQL add-on usually billed after trial | Object storage usually billed | Viable but not free long-term |
| Fly.io | Yes | Postgres/Volumes usually billed after allowance | Volumes billed | Viable but not free long-term |
| PythonAnywhere | Yes (WSGI) | Free Postgres is limited | Local files persist but are host-bound | Useful alternative; not the live host |

Render sleeps on inactivity, so cold starts are expected. Neon and B2 remain
persistent across deploys; static files are rebuilt by `collectstatic`.

### Manual deploy

Deployment is deliberately manual — no automatic push/deploy hook is configured.

1. Confirm `main` is pushed to <https://github.com/ranjith11102007/shopy>.
2. In Render, open the SHOPY service → **Manual Deploy** → **Deploy latest commit**.
3. Watch the build: install → `collectstatic` → `migrate` → Gunicorn start.
4. Smoke test the storefront, admin, a ZIP import, a COD order, media URLs, and
   (with Test Mode keys set) a Stripe test payment.

Production values are set in the Render dashboard, never in Git:

```dotenv
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<long random value>
DJANGO_ALLOWED_HOSTS=shopy-fmr2.onrender.com
CSRF_TRUSTED_ORIGINS=https://shopy-fmr2.onrender.com
DJANGO_TRUST_X_FORWARDED_PROTO=True
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require
DATABASE_SSL_REQUIRE=True
SHOPY_MEDIA_STORAGE=s3
SHOPY_S3_BUCKET_NAME=<bucket>
SHOPY_S3_ACCESS_KEY_ID=<key>
SHOPY_S3_SECRET_ACCESS_KEY=<secret>
SHOPY_S3_ENDPOINT_URL=<endpoint>
SHOPY_S3_REGION_NAME=<region>
SHOPY_S3_LOCATION=media
STRIPE_PUBLISHABLE_KEY=<pk_test_...>
STRIPE_SECRET_KEY=<sk_test_...>
STRIPE_WEBHOOK_SECRET=<webhook secret>
STRIPE_TEST_MODE=True
```

Render Free has no shell; create an administrator locally against Neon with
`DATABASE_URL` set temporarily in the shell. Do not save the Neon URL in `.env`.

### Persistence

| Host type | Database | Media |
| --- | --- | --- |
| Local development | SQLite `db.sqlite3` | Local `media/` |
| Render Free | Neon PostgreSQL via `DATABASE_URL` | S3-compatible bucket via `SHOPY_MEDIA_STORAGE=s3` |

Local SQLite and local media are preserved for development. No database file,
migration, or existing upload is deleted by the deployment configuration.

### Production readiness commands

```bash
python manage.py check
python manage.py check --deploy
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py test
python -m pip check
```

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
| `/orders/payment/<order_number>/` | `orders:payment` | Owner only |
| `/orders/payment/<order_number>/initiate/` | `orders:payment_initiate` | POST only |
| `/orders/payment/<order_number>/success/` | `orders:payment_success` | Stripe return |
| `/orders/payment/<order_number>/cancel/` | `orders:payment_cancel` | Owner only |
| `/orders/payment/stripe/webhook/` | `orders:payment_webhook` | Signed Stripe webhook |
| `/admin/products/product/import-zip/` | ZIP import | Admin only; preview + confirm |
| `/admin/` | Django admin | Staff account required |

CSV import/export uses the standard `django-import-export` admin URLs under
Products and Categories.

---

## Testing

```bash
python manage.py test
```

**Latest result: 258 tests, OK.** Focused suites:

```bash
python manage.py test products.test_zip_import   # 56 ZIP importer tests
python manage.py test products.test_csv_import
python manage.py test products.tests.CatalogueViewTests
python manage.py test orders.test_payments
python manage.py test shopy.tests_deployment
```

| Area | Coverage |
| --- | --- |
| `accounts` | Registration, login, logout, redirects and access control |
| `products` | Models, slugs, validation, uploads, catalogue, detail and admin |
| `products.test_zip_import` | Add-only imports, sequential/natural image assignment, explicit paths, nested folders, formats, unique slug conflicts, preservation, duplicates, storage failures, security, summary and admin flow |
| `products.test_csv_import` | CSV import/export compatibility and image URLs |
| `cart` | Session storage, stock, totals, views, CSRF and redirects |
| `orders` | Checkout, atomic creation, snapshots, history, COD and admin |
| `orders.test_payments` | Stripe Checkout, callbacks, webhooks and failures (mocked) |
| `shopy.tests_deployment` | Production settings, database URL, S3 config, artifacts and secret hygiene |

All payment responses are mocked. Deployment tests do not contact external
databases, object stores, payment gateways or hosting providers.

---

## Security notes

- No secrets are committed. `.env` is git-ignored; `.env.example` has placeholders only.
- CSRF middleware is enabled, forms include `{% csrf_token %}`, cookies are
  `HttpOnly` with `SameSite=Lax`.
- Logout and all state-changing requests require POST.
- Cart prices and order totals are recalculated from the database.
- Passwords are hashed and validated by Django.
- Product images are validated by content, format, dimensions and size.
- Inactive products are excluded from every public catalogue query.
- Production mode enables HTTPS redirect, secure cookies and HSTS.
- Stripe secrets are never rendered, returned to the browser or logged; Stripe
  sessions and webhook signatures are verified server-side.
- ZIP imports validate CSV headers/data, image content, paths, archive size,
  entry counts and compression ratios; no files are extracted to disk.
- Payment attempts and webhook metadata are read-only in admin.
- Deployment tests check for committed live keys and other credentials.

---

## Limitations

- **Stripe Test Mode only.** Live Mode, refunds, subscriptions, payouts,
  delivery tracking, coupons and email notifications are not implemented.
- Online payment is disabled when Stripe keys are absent; **COD still works**.
- **SQLite is local-development storage**; ephemeral hosts require `DATABASE_URL`.
- **Media persistence depends on the host**; ephemeral hosts require
  `SHOPY_MEDIA_STORAGE=s3`.
- **Render Free sleeps after inactivity**; cold starts are expected.
- **No background worker**; webhooks are processed synchronously.
- **No CI/CD pipeline**; checks and deploys are run manually.
- **No custom analytics, reviews or ratings.**
- ZIP imports are admin-only and rate/size limited: 25 MB upload, 250 entries,
  100 MB uncompressed, 10 MB per entry.
- No real customer, order or payment data is seeded.

---

## Screenshots

Add real screenshots after owner review. Placeholders are intentionally empty;
no fabricated screenshots or metrics are included.

| Page | Placeholder |
| --- | --- |
| Homepage | `docs/screenshots/home.png` |
| Catalogue | `docs/screenshots/catalogue.png` |
| Product detail | `docs/screenshots/product-detail.png` |
| Cart | `docs/screenshots/cart.png` |
| Checkout review | `docs/screenshots/checkout-review.png` |
| Order confirmation | `docs/screenshots/order-confirmation.png` |
| Stripe Test Mode payment | `docs/screenshots/payment-test-mode.png` |
| ZIP import summary | `docs/screenshots/zip-import.png` |
| Admin orders | `docs/screenshots/admin-orders.png` |

---

## Repository

- Branch: `main`
- Remote: `https://github.com/ranjith11102007/shopy.git`
- Recent commits:
  - `c068abc` — automatic sequential ZIP image assignment and unused reporting
  - `22a08d9` — universal ZIP image matching, storage and summary accounting
  - `c19200a` — universal ZIP category/product/image importer
  - `7ef5dbe` — Stripe Test Mode checkout with COD

Commits and pushes are owner-approved actions; the application does not deploy
itself. Deploy from Render's **Manual Deploy** using the latest `main`.

---

## License

MIT — see [`LICENSE`](LICENSE).

---

## Submission checklist

| Item | Status |
| --- | --- |
| Phases 1–7 application complete | Complete |
| CSV/ZIP catalog import and automatic image assignment | Complete |
| README with setup, features and limitations | Complete |
| Automated test suite (258 tests) | Complete |
| Deployment-readiness checks | Complete |
| Secret scan and `.gitignore` review | Complete |
| GitHub repository created and pushed | Complete |
| Live deployment on Render | Complete |
| Real screenshots added | Waiting for owner |
| Stripe Test Mode payment smoke test on live site | Recommended |
| CodeAlpha submission form | Owner action |
| LinkedIn post | Draft only; not published |

---

## Roadmap

1. Add real screenshots and finish the live smoke test (ZIP import, COD order,
   Stripe test payment).
2. Later: refunds, delivery tracking, discounts, email notifications,
   accessibility audit, performance tuning and CI/CD.

---

## Troubleshooting

**`DJANGO_SECRET_KEY is missing`**
Create `.env` from `.env.example` and set a generated key.

**PowerShell will not activate the virtual environment**
Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then activate again.

**Product images do not appear locally**
Confirm `DEBUG=True` and that the file exists under `media/products/`.

**Product images do not appear in production**
Set `SHOPY_MEDIA_STORAGE=s3` and all `SHOPY_S3_*` values, or use a persistent
disk with local media storage.

**ZIP import attaches no images**
Leave `image_url` blank for automatic assignment, or supply a valid relative ZIP
path. Check the preview's **Assigned image** column and the summary's
**Images failed / Images unused** counts. Only JPG/JPEG/PNG/WebP are accepted.

**Styles do not load in production**
Run `collectstatic` during the build; WhiteNoise serves `staticfiles/`.

**`check --deploy` warns about HTTPS**
Set `DJANGO_DEBUG=False`, a real host in `DJANGO_ALLOWED_HOSTS`, keep
`DJANGO_SECURE_SSL_REDIRECT=True`, and set
`DJANGO_TRUST_X_FORWARDED_PROTO=True` behind a proxy.

**Database connection fails in production**
Use the provider's direct connection string and run migrations through the build step.

**Payments show "unavailable"**
Set Stripe **Test Mode** keys and keep `STRIPE_TEST_MODE=True`. Live keys are
intentionally rejected. COD remains available without Stripe keys.

---

Built for the **CodeAlpha Full Stack Development Internship**.
