# SHOPY — CodeAlpha submission checklist

Phase 7 preparation only. No GitHub remote, deployment, form submission or
public post has been created.

## Project

- [x] Django project and all four apps are present.
- [x] Phase 1–6 functionality is preserved.
- [x] No secrets, real credentials or live payment keys are committed.
- [x] Razorpay remains in Test Mode only.
- [x] No fake customers, products, orders, payments, metrics or reviews exist.
- [x] `db.sqlite3` and uploaded media are local-only and git-ignored.

## Documentation

- [x] `README.md` covers features, stack, structure, installation, environment,
  migrations, running, tests, uploads, Test Mode, deployment architecture,
  limitations and screenshots.
- [x] `.env.example` documents every supported setting with safe placeholders.
- [x] Deployment uses free services and free tiers where possible.
- [x] PostgreSQL and object-storage configuration is environment-driven.

## Verification

- [x] `python manage.py check`
- [x] `python manage.py check --deploy` (production-like environment)
- [x] `python manage.py makemigrations --check --dry-run`
- [x] `python manage.py migrate` against an isolated SQLite database
- [x] `python manage.py collectstatic --noinput`
- [x] `python manage.py test`
- [x] `python -m pip check`
- [x] Secret scan of project files
- [x] Git ignore checks for `.env`, `db.sqlite3`, `media/`, `staticfiles/` and
  `.venv/`

## GitHub (owner action)

- [ ] Review the Phase 7 changes.
- [ ] Confirm the repository name (`CodeAlpha_Ecommerce_Store` preferred).
- [ ] Create the first commit.
- [ ] Create the GitHub repository.
- [ ] Push `master`.
- [ ] Add the repository URL to the README and LinkedIn draft.

## Deployment (owner action)

Approved architecture: **Render Free + Neon Free PostgreSQL + Backblaze B2 +
WhiteNoise + Razorpay Test Mode**. Full steps are in
`docs/DEPLOYMENT_RENDER_NEON_B2.md`.

- [ ] Create the Neon Free project; copy the **direct** connection string.
- [ ] Create the Backblaze B2 bucket and S3-compatible application key;
  confirm the free allowance.
- [ ] Create the Render Free web service with Build `bash build.sh` and the
  Gunicorn Start Command.
- [ ] Add production environment variables (see the deployment plan).
- [ ] Run the first deploy; confirm build, migrations and static files.
- [ ] Create the administrator locally against Neon (Render Free has no shell).
- [ ] Add Razorpay Test Mode keys and the webhook URL.
- [ ] Run a deployed smoke test (storefront, admin, test order, Test Mode
  payment).
- [ ] Verify a B2 image upload and persistence after a redeploy.
- [ ] Record the live URL.

## Presentation (owner action)

- [ ] Add real screenshots under `docs/screenshots/`.
- [ ] Replace the screenshot placeholders in the README.
- [ ] Review and publish the LinkedIn draft in
  `docs/LINKEDIN_POST_DRAFT.md`.
- [ ] Submit the repository/live links through the CodeAlpha process.

## Explicitly not included

- Live Mode payments or real payment collection
- Refunds, subscriptions, payouts, delivery tracking or coupons
- Real customer, product, order or review data
- A CI/CD pipeline
- A committed database, media files or secrets
