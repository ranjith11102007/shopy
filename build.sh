#!/usr/bin/env bash
# Provider-agnostic build script for Render, Railway, Heroku-style platforms.
# It installs dependencies, collects static files for WhiteNoise and applies
# database migrations. It never creates seed data, users or payments.
set -o errexit

python -m pip install --upgrade pip
pip install -r requirements.txt

python manage.py collectstatic --noinput

if [ -z "${DATABASE_URL:-}" ]; then
  echo "WARNING: DATABASE_URL is not set; migrations target the ephemeral SQLite file."
fi

python manage.py migrate --noinput
