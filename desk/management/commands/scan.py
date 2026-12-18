import json
from datetime import timedelta
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils.timezone import now

from desk.models import Source, Tender


class Command(BaseCommand):
    help = "Poll normalized JSON files supplied by approved source adapters"

    def add_arguments(self, p):
        p.add_argument("folder", type=Path)

    def handle(self, folder, **opts):
        for pk in Source.objects.filter(enabled=True, portal__isnull=True).values_list(
            "pk", flat=True
        ):
            with transaction.atomic():
                source = Source.objects.select_for_update().get(pk=pk)
                if (
                    not source.policy.strip()
                    or source.checked
                    and now() - source.checked
                    < timedelta(minutes=max(1, source.interval))
                ):
                    continue
                source.checked = now()
                try:
                    with transaction.atomic():
                        file = folder / f"{pk}.json"
                        if file.stat().st_size > 5000000:
                            raise ValueError
                        records = json.loads(file.read_text())
                        if not isinstance(records, list):
                            raise ValueError
                        for row in records:
                            ref = str(pk) + "-" + row["reference"]
                            obj = (
                                Tender.objects.select_for_update()
                                .filter(vendor=None, reference=ref)
                                .first()
                            )
                            fields = (
                                "title",
                                "department",
                                "city",
                                "category",
                                "deadline",
                                "published",
                                "source",
                                "requirements",
                                "security",
                                "value",
                                "cancelled",
                            )
                            new = Tender(
                                origin=source,
                                reference=ref,
                                **{k: row[k] for k in fields},
                            )
                            new.full_clean(validate_constraints=False)
                            if (
                                not new.source.startswith("https://")
                                or new.deadline < new.published
                            ):
                                raise ValueError
                            if obj:
                                if obj.origin_id != pk:
                                    raise ValueError
                                if all(
                                    getattr(obj, k) == getattr(new, k) for k in fields
                                ):
                                    continue
                                for key in fields:
                                    setattr(obj, key, getattr(new, key))
                                new = obj
                                new.revision = obj.revision + 1
                            new.save()
                    source.success = now()
                    source.error = ""
                except Exception as e:
                    source.error = type(e).__name__
                    self.stderr.write(f"Feed {pk} failed: {source.error}")
                source.save()
