# BidAtlas on Vercel

The root `vercel.json` selects the Django preset and enables Git deployments on `main`. Vercel detects `manage.py`, uses `portal.wsgi:application`, resolves Python 3.12 dependencies from `pyproject.toml` and `uv.lock`, and runs static collection. Leave the build command and output directory on automatic settings. The application does not require Supabase.

## Deploy an existing GitHub project

In the Vercel project settings, confirm the connected repository is `studioavedaofficial-web/ai-bidding`, the production branch is `main`, and the root directory is the repository root. These values belong to the Vercel account. The repository file cannot connect a project, grant GitHub permissions, or promote a branch.

For the initial deployment, open Deployments and choose Create Deployment from the menu. Select `main` or paste the latest commit SHA. Check the source, commit and production domain on the resulting deployment. If no deployment appears after a push, check the Git integration's repository access and the team's activity log before debugging the build. If a deployment appears with an error, inspect its build log.

## Public index

Without a database URL or a stable secret key, the Vercel environment exposes only a read-only public index. It uses six fixed HTTPS government or issuer sources and omits the legacy HTTP archive. It loads the first page of each source and the first 100 records for Sindh Police. The public Balochistan reader uses the static page. No customer information, user accounts, payments, stored files or private APIs are available in this mode.

The browser requests fresh notices every 15 minutes while the tab is visible. Each source response is cached for 15 minutes per instance and at the CDN. This is demand-driven. The full scheduled worker below runs independently of website traffic.

An optional fallback can be prepared immediately before a CLI deployment with `VERCEL=1 python manage.py public_snapshot`. It reads only the public listing pages. The generated file stays outside Git. When an upstream check fails, the browser labels the earlier results and shows the check time. Results older than 24 hours and elapsed deadlines are excluded. Check official notices before bidding.

## Enable the full workspace

1. Use a dedicated hosted PostgreSQL database. Do not upload a development database or local environment file. Set `DATABASE_URL` (or `POSTGRES_URL`) with TLS, and a long, unique `SECRET_KEY` in Vercel production and on the worker. Keep this key stable because it protects stored documents and MFA configuration. Set `HOSTS` for custom domains, as comma-separated hostnames without schemes. Vercel's deployment and production host variables are recognized.
2. From a trusted machine with the production environment and migration permissions, run `python manage.py migrate --noinput` and `python manage.py createsuperuser` before enabling traffic. Configure `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` and `FROM_EMAIL` for account activation and password recovery. Never use demo mode in production. Use separate settings and data for previews.
3. Connect the GitHub repository to the claimed project and deploy the main branch. Verify HTTPS, login, activation, static files, permissions and recovery. The normal root redirects visitors to login. Wallet payments remain disabled until configured. See the [wallet guide](WALLET_PAYMENTS.md) and [security guide](SECURITY_GUIDE.md).
4. On an always-on worker with Chromium and access to the same database, install `requirements-dev.txt` or use the browser stage in Docker. Initialize with `python manage.py sync_portals --enable --backfill`. Run `python manage.py sync_portals --watch` for recurring tender checks or `python manage.py worker /feeds` for combined jobs. Only one scheduler is necessary. Vercel web requests do not run these persistent processes.
5. Install scanning and OCR dependencies on a separate trusted processing service before offering those features. Plan for serverless upload and execution limits. Review notice reuse terms and operating costs before commercial launch.

## Verification

Run `python manage.py test desk verify_payments` on disposable PostgreSQL with the development dependencies. For public-only verification, set `VERCEL=1`, run `python manage.py check`, then test HTTPS requests to `/`, `/static/public.js` and `/listings/FED/`. Private routes must be unavailable in public-only mode.

A temporary CLI deployment has an expiry. Only the owner should open the private Vercel claim link before the deadline. Keep the link and the entire local `.vercel` directory private. After claiming, check the permanent domain and Git connection in Vercel.
