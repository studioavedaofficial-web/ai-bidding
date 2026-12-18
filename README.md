# BidAtlas
Government tender workspace for Pakistani vendors · Development release, 18 December 2026

[Current scope](docs/IMPLEMENTATION_STATUS.md) · [Live dashboard](docs/live-dashboard.png) · [Public portals and archive](docs/PUBLIC_PORTALS.md) · [Vendor guide](docs/USER_GUIDE.md) · [Administration](docs/ADMIN_GUIDE.md) · [Deployment](docs/DEPLOYMENT_GUIDE.md) · [Vercel setup](docs/VERCEL.md)

[Sindh Police and Sindh Bank notices](docs/SINDH_NOTICES.md) · 18 December 2026 snapshot

[JazzCash and Easypaisa setup](docs/WALLET_PAYMENTS.md) · [Checkout example](docs/checkout-1360.png)

## Run a local demonstration

Use Python 3.12 and a dedicated working directory. These commands start an isolated SQLite development instance. PostgreSQL is used in the main test environment. Never enable demonstration mode on a real vendor database.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
export LOCAL=1 DEMO=1
python manage.py migrate
python manage.py runserver 127.0.0.1:3000
```

Visit http://127.0.0.1:3000/ for a session-specific synthetic workspace on a fresh database. When public sources are configured the demo uses the government listings instead. Visit /register/ for a blank business. Activation and recovery messages go to the local server terminal. Set DEMO=0 before using real sign-in workflows. Every new anonymous dashboard session in demo mode creates persistent test records.

## Verification

Use a disposable PostgreSQL instance with the variables in the deployment guide and test database creation privileges. Install Chromium, Poppler and English Tesseract for browser and OCR checks.

```sh
python manage.py test
python manage.py makemigrations --check
ruff check desk portal browser_test.py verify_documents.py
mypy desk portal
python verify_documents.py
python browser_test.py
```

The last command expects the demo server above on port 3000. Do not point it at production. The repository includes local copies of Lucide and Inter with their licenses in static/.

## Implementation decision

The Phase 0 documents are a proposed target and historical audit. The working release uses a Django 5.2 monolith, server-rendered forms, local CSS and JavaScript, PostgreSQL, database sessions and a periodic management command. This keeps auth, staff administration, form validation and transactions in a single service. Next.js, FastAPI, Redis, Celery, pgvector and database RLS are not installed. The current schema is defined by desk/models.py and its migrations. The proposed full commercial system remains unfinished.
