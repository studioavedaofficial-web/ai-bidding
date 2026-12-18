# Staging runbook

Use a separate non-production machine for initial verification. Docker Compose binds web to 127.0.0.1 port 3000. Set unique PGPASSWORD and SECRET_KEY through a secret manager. Use HOSTS for a comma-separated exact hostname list. Set LOCAL=1 and DEMO=1 only for a disposable local Compose trial. The default TLS profile requires a reverse proxy. Set TRUST_PROXY=1 only behind a trusted TLS terminator that overwrites X-Forwarded-Proto.

```sh
mkdir -p feeds
docker compose build web worker
docker compose up -d db
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py createsuperuser
docker compose up -d web worker
docker compose run --rm web python manage.py check --deploy
```

The bundled database image creates an administrative database user for local staging. For production provide a least-privilege managed database and separate migration identity. Native settings use PGHOST, PGPORT, PGPASSWORD and database/user bidatlas. Configure SMTP_HOST, SMTP_USER, SMTP_PASSWORD and FROM_EMAIL for TLS port 587. A scanner socket and OCR binaries need separate provisioning. The web image includes no system OCR tools.

Before a release, capture an encrypted PostgreSQL backup with pg_dump in custom format, retain key material separately, restore with pg_restore into a fresh isolated database and verify counts and document recovery. Disable workers during restoration. Keep the previous image available for compatible rollback. Do not reverse destructive migrations without review, approval and verified backups.

Verify login, reset, two businesses, private downloads, queue activity and reporting after staging deployment. Alert on missed scans, mail failures, disk growth and server errors. HTTPS subdomain coverage and preload must be decided after verifying the entire domain. No public deployment or recovery drill has been performed.

[Payment setup](WALLET_PAYMENTS.md) covers migration 0008, QR configuration and optional merchant credentials.
