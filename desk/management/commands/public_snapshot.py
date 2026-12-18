"""Prime a Vercel public board from the public listing pages, never from tenant data."""

import json
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from portal.public import SOURCES, read_page


class Command(BaseCommand):
    help = "Save a short-lived public fallback for the next deployment."

    def handle(self, **kwargs):
        data = {}
        with ThreadPoolExecutor(max_workers=len(SOURCES)) as pool:
            jobs = {code: pool.submit(read_page, code) for code in SOURCES}
            for code, job in jobs.items():
                try:
                    data[code] = job.result()
                except Exception as exc:
                    self.stderr.write(f"{code} skipped ({type(exc).__name__})")
        if not data:
            raise CommandError("No public pages available")
        file = settings.BASE_DIR / "portal" / "public_snapshot.json"
        file.write_text(json.dumps(data))
        self.stdout.write(f"Saved {len(data)} public source pages")
