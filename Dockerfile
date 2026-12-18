FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN --mount=type=secret,id=ca if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; grep -Ev '^(playwright|greenlet|ruff|mypy|django-stubs|librt|pathspec|ast-serialize|types-pyyaml)' requirements.txt >/tmp/runtime.txt && pip install --no-cache-dir -r /tmp/runtime.txt
FROM base AS browser
RUN --mount=type=secret,id=ca,mode=0444 set -e; \
    if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; echo 'Acquire::https::CaInfo "/run/secrets/ca";' > /etc/apt/apt.conf.d/99build; fi; \
    sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources; \
    apt-get update; apt-get install -y --no-install-recommends chromium libnss3-tools; \
    rm -f /etc/apt/apt.conf.d/99build; rm -rf /var/lib/apt/lists/*; \
    grep -E '^(playwright|greenlet)' requirements.txt >/tmp/browser.txt; pip install --no-cache-dir -r /tmp/browser.txt
ENV HOME=/tmp/bidatlas-worker CHROMIUM=/usr/bin/chromium
COPY . .
RUN chmod -R a+rX /app
USER 10001
CMD ["python","manage.py","sync_portals","--watch"]

FROM base AS web
COPY . .
RUN LOCAL=1 python manage.py collectstatic --noinput && chmod -R a+rX /app
USER 10001
EXPOSE 8000
CMD ["gunicorn","portal.wsgi","--bind","0.0.0.0:8000","--workers","3","--access-logfile","-","--access-logformat","%(m)s %(s)s %(L)s"]
