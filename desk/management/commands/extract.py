from hashlib import sha256
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from desk.intelligence import analyze, pages
from desk.models import Evidence, Tender


class Command(BaseCommand):
    help = "Extract a reviewed public notice offline. External AI requires explicit authorization."

    def add_arguments(self, p):
        p.add_argument("reference")
        p.add_argument("file", type=Path)
        p.add_argument("--provider", choices=["openai", "gemini", "anthropic"])
        p.add_argument("--model")
        p.add_argument("--authorized-public", action="store_true")

    def handle(self, reference, file, provider, model, authorized_public, **kw):
        t = Tender.objects.get(vendor=None, reference=reference)
        if file.stat().st_size > 10000000:
            raise CommandError("Size limit")
        key = dict(
            tender=t,
            revision=t.revision,
            digest=sha256(file.read_bytes()).hexdigest(),
            provider=f"{provider}/{model}" if provider else "local",
        )
        if Evidence.objects.filter(**key).exists():
            return
        data = dict(pages(file))
        if not any(s.strip() for s in data.values()):
            raise CommandError("No evidence extracted")
        findings, tokens = [], 0
        if provider:
            if not authorized_public or not model:
                raise CommandError("Specify approved model and --authorized-public")
            findings, tokens = analyze(data, provider, model)
        Evidence.objects.create(**key, pages=data, findings=findings, tokens=tokens)
