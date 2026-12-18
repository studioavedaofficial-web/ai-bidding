"""Scheduled public listings. Isolate each source and commit each complete page."""

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from email.utils import parsedate_to_datetime

import httpx
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand
from django.db import close_old_connections, connections, transaction
from django.utils.timezone import now

from desk.models import PortalRun, Source, Tender
from desk.portals import PORTALS, PublicReader


def configure():
    for code, (label, url) in PORTALS.items():
        Source.objects.get_or_create(
            portal=code,
            defaults=dict(
                name=label,
                policy="Public listing only · " + url,
                interval=15,
                enabled=True,
            ),
        )


@transaction.atomic
def claim(pk):
    source = Source.objects.select_for_update().get(pk=pk)
    stamp = now()
    if not source.enabled or not source.policy.strip():
        return None
    if source.next_due and stamp < source.next_due:
        return None
    source.checked = stamp
    source.save(update_fields=["checked"])
    return PortalRun.objects.create(source=source, started=stamp)


@transaction.atomic
def store_page(run, records, failed):
    source = Source.objects.select_for_update().get(pk=run.source_id)
    if source.checked != run.started or not source.enabled:
        raise PermissionError("Disabled or superseded")
    seen = {row["reference"]: row for row in records}
    previous = {
        item.reference: item
        for item in Tender.objects.select_for_update().filter(
            vendor=None, reference__in=seen
        )
    }
    added = changed = 0
    for ref, fields in seen.items():
        item = previous.get(ref)
        if item and item.origin_id != source.pk:
            failed += 1
            continue
        if item and all(getattr(item, k) == v for k, v in fields.items()):
            continue
        if item:
            for k, v in fields.items():
                setattr(item, k, v)
            item.revision += 1
        else:
            item = Tender(origin=source, **fields)
        try:
            item.full_clean(exclude=["origin"], validate_constraints=False)
        except ValidationError:
            failed += 1
            continue
        if ref in previous:
            item.save()
            changed += 1
        else:
            item.save()
            added += 1
    run.added += added
    run.changed += changed
    run.skipped += failed
    run.seen += len(records)
    run.pages += 1
    run.save()


def backoff(response):
    value = response.headers.get("Retry-After", "")
    if value.isdigit():
        return now() + timedelta(seconds=min(int(value), 31536000))
    if value:
        try:
            return parsedate_to_datetime(value)
        except (ValueError, TypeError, OverflowError):
            pass
    return now() + timedelta(hours=1)


def refresh(pk, backfill=False):
    run = claim(pk)
    if not run:
        return
    source = run.source
    code = source.portal
    retry = None
    try:
        with httpx.Client(
            timeout=20, headers={"User-Agent": "BidAtlas/1.0 (public tender index)"}
        ) as client:
            reader = PublicReader(code, client)
            depth = (
                55
                if backfill or (code == "PB" and source.cursor == 3)
                else {"KP": 5, "PB": 3, "FED": 3, "BA": 0, "SD": 0, "SB": 0, "SP": 0}[
                    code
                ]
            )
            for rows, failed in reader.pages(3 if backfill else source.cursor, depth):
                store_page(run, rows, failed)
            if code == "PB":
                source.cursor = 4 if backfill else 3 + (source.cursor - 2) % 16
            if code == "FED":
                following = (3 if backfill else source.cursor) + depth
                source.cursor = following if following <= reader.total else 3
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        run.error = f"HTTP {status} · {reader.stage}"
        if (
            status in (403, 429)
            or (status == 503 and code != "PB")
            or "Retry-After" in exc.response.headers
        ):
            retry = backoff(exc.response)
    except httpx.TransportError as exc:
        run.error = f"{type(exc).__name__} · {reader.stage}"
    except (ValueError, PermissionError) as exc:
        run.error = str(exc)[:170]
    except Exception as exc:
        run.error = type(exc).__name__
        logging.exception("Listing failure %s", code)
    run.finished = now()
    run.save()
    values = dict(error=run.error, retry_after=retry, cursor=source.cursor)
    if run.pages and run.skipped and not run.error:
        values["error"] = f"Partial scan · {run.skipped} skipped"
    if not run.error and run.pages and (run.seen or code in ("SB", "SP")):
        values["success"] = run.finished
    Source.objects.filter(pk=pk, checked=run.started).update(**values)
    return f"{code} · {run.pages} pages · {run.seen} rows · {run.added} added · {run.changed} changed · {run.skipped} skipped · {run.error or 'OK'}"


def isolated(pk, backfill):
    try:
        return refresh(pk, backfill)
    finally:
        connections.close_all()


class Command(BaseCommand):
    help = "Refresh due public portals. --enable initializes the public subscriptions once."

    def add_arguments(self, p):
        p.add_argument("--enable", action="store_true")
        p.add_argument("--watch", action="store_true")
        p.add_argument("--backfill", action="store_true")

    def handle(self, enable, backfill, watch, **kw):
        if enable:
            configure()
        if watch:
            self.stdout.write(
                "BidAtlas scheduler active · checking due portals every 10 seconds"
            )
        while True:
            close_old_connections()
            self.tick(backfill)
            if not watch:
                break
            backfill = False
            time.sleep(10)

    def tick(self, backfill):
        ids = list(
            Source.objects.filter(enabled=True, portal__in=PORTALS.keys()).values_list(
                "pk", flat=True
            )
        )
        with ThreadPoolExecutor(max_workers=len(PORTALS)) as pool:
            jobs = [pool.submit(isolated, pk, backfill) for pk in ids]
            for job in jobs:
                result = job.result()
                if result:
                    self.stdout.write(result)
