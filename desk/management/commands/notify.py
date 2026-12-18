from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils.timezone import now

from desk.models import Delivery, Member, Saved


class Command(BaseCommand):
    help = "Dispatch opt-in email reminders for saved notices"

    def handle(self, **kwargs):
        for saved in Saved.objects.select_related("tender"):
            t = saved.tender
            if t.vendor_id not in (None, saved.vendor_id):
                continue
            if t.expired and not t.cancelled:
                continue
            kind = (
                "Cancelled"
                if t.cancelled
                else "Deadline near"
                if t.days <= 3
                else "Revision"
                if t.revision > 1
                else "Saved"
            )
            for member in Member.objects.filter(
                vendor=saved.vendor, user__is_active=True, email_alerts=True
            ).exclude(user__email=""):
                with transaction.atomic():
                    item, _ = Delivery.objects.select_for_update().get_or_create(
                        member=member, tender=t, revision=t.revision, kind=kind
                    )
                    if item.sent or item.attempts >= 3:
                        continue
                    item.attempts += 1
                    try:
                        if (
                            send_mail(
                                f"{kind} · {t.reference}",
                                f"{t.title}\n{t.department}\nDeadline {t.deadline}\n{t.source}\nVerify eligibility and requirements manually.",
                                None,
                                [member.user.email],
                            )
                            == 1
                        ):
                            item.sent = now()
                    except OSError:
                        self.stderr.write("Delivery failed")
                    item.save()
