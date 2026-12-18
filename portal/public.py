"""Read-only public index for deployments without a persistent account database."""

import json
import logging
from datetime import datetime, time, timedelta
from threading import Lock

import httpx
from django.conf import settings
from django.core.cache import cache
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import path
from django.utils.timezone import localtime, make_aware, now
from django.views.decorators.http import require_safe

from desk.portals import PORTALS, PublicReader, link, parse

SOURCES = {code: source for code, source in PORTALS.items() if code != "SD"}
LOCKS = {code: Lock() for code in SOURCES}


def read_page(code):
    with httpx.Client(
        timeout=9, headers={"User-Agent": "BidAtlas/1.0 (public tender index)"}
    ) as client:
        reader = PublicReader(code, client)
        if code == "BA":
            # Serverless readers have no Chromium. The full worker handles pagination.
            reader.policy()
            rows, skipped = parse(code, reader.document(reader.url))
        else:
            rows, skipped = next(reader.pages(depth=0))
    items = {}
    stamp = now()
    for row in rows:
        closes = make_aware(
            datetime.combine(row["deadline"], row.get("closing_time") or time.max)
        )
        if (
            row.get("cancelled")
            or closes <= stamp
            or row["published"] > localtime(stamp).date()
        ):
            continue
        items[row["reference"]] = dict(
            title=row["title"],
            department=row["department"],
            city=row["city"],
            category=row["category"],
            published=row["published"].isoformat(),
            deadline=closes.isoformat(),
            timed=bool(row.get("closing_time")),
            url=link(code, row["source"]),
        )
    return dict(
        rows=list(items.values()), checked=stamp.isoformat(), partial=bool(skipped)
    )


@require_safe
def feed(request, code):
    if code not in SOURCES or request.GET:
        raise Http404
    key = "public-list-" + code
    with LOCKS[code]:
        data = cache.get(key)
        if data is None:
            try:
                data = read_page(code)
            except (
                httpx.HTTPError,
                ValueError,
                PermissionError,
                IndexError,
                StopIteration,
            ):
                logging.warning("Public listing currently unavailable for %s", code)
                data = {"rows": [], "checked": None}
            cache.set(key, data, 900)
    response = JsonResponse(data)
    response["Vercel-CDN-Cache-Control"] = (
        "public, s-maxage=900, stale-while-revalidate=60"
    )
    response["Cache-Control"] = "public, max-age=60"
    return response


@require_safe
def board(request):
    snapshot = settings.BASE_DIR / "portal" / "public_snapshot.json"
    initial = {}
    if snapshot.exists():
        cutoff = now() - timedelta(hours=24)
        for code, record in json.loads(snapshot.read_text()).items():
            if code in SOURCES and datetime.fromisoformat(record["checked"]) >= cutoff:
                initial[code] = record
    return render(request, "public.html", {"sources": SOURCES, "initial": initial})


urlpatterns = [
    path("", board),
    path("tenders/", board),
    path("listings/<str:code>/", feed),
]
