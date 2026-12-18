import logging
import time
from pathlib import Path

from django.core.management import BaseCommand, call_command
from django.db import close_old_connections


class Command(BaseCommand):
    help = (
        "Check public and local sources and deliver notifications in a separate process"
    )

    def add_arguments(self, p):
        p.add_argument("folder", type=Path)
        p.add_argument("--once", action="store_true")

    def handle(self, folder, once, **options):
        next_check = 0.0
        while True:
            start = time.monotonic()
            close_old_connections()
            settlement: list[tuple[str, list[Path]]] = []
            if start >= next_check:
                settlement.append(("reconcile_payments", []))
                next_check = start + 300
            for command, args in [
                *settlement,
                ("sync_portals", []),
                ("scan", [folder]),
                ("notify", []),
            ]:
                try:
                    call_command(command, *args)
                except Exception:
                    if once:
                        raise
                    logging.exception("Scheduled job failed: %s", command)
            if once:
                return
            time.sleep(max(1, 10 - (time.monotonic() - start)))
