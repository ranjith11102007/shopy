# Local production-mode smoke test

**Date:** 2026-12-12
**Scope:** local only — no Render, Neon, B2 or Razorpay contact
**Result:** **PASS** (18/18 checks; development database and media unchanged)

## What was run

The real Django application was started with production-like settings against a
**temporary SQLite database**, so `db.sqlite3` was never opened for the test.

| Setting | Test value |
| --- | --- |
| `DJANGO_DEBUG` | `False` |
| `DATABASE_URL` | temporary `smoke.sqlite3` |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` |
| `SHOPY_MEDIA_STORAGE` | `local` |
| `DJANGO_SECURE_SSL_REDIRECT` | `False` (only to allow local HTTP) |
| Secure cookies / HSTS | disabled for local HTTP |
| `DJANGO_TRUST_X_FORWARDED_PROTO` | `False` (direct local connection) |
| Static serving | WhiteNoise + `collectstatic` |
| Server | `manage.py runserver --noreload` |

`migrate` and `collectstatic` were run first. A single category and product were
seeded into the temporary database only. No image was uploaded.

## Checks and results

| Check | Path | Expected | Actual | Result |
| --- | --- | --- | --- | --- |
| Homepage | `/` | 200 | 200 | Pass |
| Shop list | `/shop/` | 200 | 200 | Pass |
| Product detail | `/shop/smoke-product/` | 200 | 200 | Pass |
| Cart | `/cart/` | 200 | 200 | Pass |
| Login page | `/accounts/login/` | 200 | 200 | Pass |
| Register page | `/accounts/register/` | 200 | 200 | Pass |
| Admin login | `/admin/login/` | 200 | 200 | Pass |
| Owner-only redirect | `/orders/my-orders/` | 302 | 302 | Pass |
| Custom 404 | `/definitely-not-a-real-page/` | 404 | 404 | Pass |
| Static CSS | `/static/css/main.css` | 200 | 200 | Pass |
| Static JS | `/static/js/main.js` | 200 | 200 | Pass |
| Placeholder SVG | `/static/img/product-placeholder.svg` | 200 | 200 | Pass |
| `X-Frame-Options` | `/` | `DENY` | `DENY` | Pass |
| `X-Content-Type-Options` | `/` | `nosniff` | `nosniff` | Pass |
| `Referrer-Policy` | `/` | `same-origin` | `same-origin` | Pass |
| `Cross-Origin-Opener-Policy` | `/` | `same-origin` | `same-origin` | Pass |
| Disallowed host rejected | `/` with `Host: evil.example.com` | 400 | 400 | Pass |
| Static compression | `/static/css/main.css` with gzip | gzip/br | gzip | Pass |

`collectstatic` result: **134 static files post-processed**.

## Preservation proof

| Item | Result |
| --- | --- |
| `db.sqlite3` SHA-256 before vs after | **Unchanged** |
| `media/` file list before vs after | **Unchanged** |
| Temporary smoke database | Deleted after the test |

The only traceback in the server log was the **intentional** `DisallowedHost`
400 caused by the `evil.example.com` host-header test.

## What this proves

- `DEBUG=False` pages render correctly.
- WhiteNoise serves collected static files in production mode.
- Security headers are present.
- `ALLOWED_HOSTS` rejects an unknown host.
- Custom 404 and login-required redirects work with `DEBUG=False`.
- Running production-mode commands does not modify the development database or
  local media.

## What this does not prove

- Real Neon PostgreSQL connectivity or migrations.
- Real B2 uploads, URLs or persistence.
- Gunicorn on Linux / Render's build and runtime.
- HTTPS redirect, secure cookies and HSTS over a real TLS proxy.
- Razorpay Test Mode payment or webhook delivery.

Those require the owner's provider accounts and credentials. In production,
uploaded media is expected to be served from B2; local `runserver` does not serve
`/media/` when `DEBUG=False`, which is expected and not a defect.
