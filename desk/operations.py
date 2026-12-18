from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from .models import (
    Charge,
    Delivery,
    Evidence,
    Member,
    PortalRun,
    Source,
    Tender,
    Vendor,
)


@staff_member_required
@never_cache
def operations(request):
    if not request.user.is_superuser:
        raise PermissionDenied
    metrics = {
        "Registered vendors": Vendor.objects.count(),
        "Vendors with enabled users": Member.objects.filter(user__is_active=True)
        .values("vendor")
        .distinct()
        .count(),
        "Subscription receipts (PKR)": Charge.objects.filter(
            paid_at__isnull=False
        ).aggregate(total=Sum("amount"))["total"]
        or 0,
        "Shared tenders": Tender.objects.filter(vendor=None).count(),
        "Enabled feeds": Source.objects.filter(enabled=True).count(),
        "Feeds with errors": Source.objects.exclude(error="").count(),
        "Extraction tokens": Evidence.objects.aggregate(total=Sum("tokens"))["total"]
        or 0,
        "Delivered emails": Delivery.objects.filter(sent__isnull=False).count(),
        "Exhausted deliveries": Delivery.objects.filter(
            sent__isnull=True, attempts__gte=3
        ).count(),
    }
    return render(
        request,
        "operations.html",
        dict(
            metrics=metrics,
            sources=Source.objects.all(),
            checks=PortalRun.objects.select_related("source").order_by("-started")[:20],
            usage=Evidence.objects.values("provider").annotate(
                records=Count("pk"), tokens=Sum("tokens")
            ),
        ),
    )
