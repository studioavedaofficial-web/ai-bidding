from datetime import timedelta

from django.core.management import BaseCommand
from django.utils.timezone import now

from desk.gateways import reconcile
from desk.models import Payment


class Command(BaseCommand):
    help = (
        "Check unresolved mobile payment statuses without resending purchase requests."
    )

    def handle(self, **kwargs):
        for payment in Payment.objects.filter(
            method="Gateway",
            status="Processing",
            created__lt=now() - timedelta(minutes=1),
        ).iterator():
            reconcile(payment)
