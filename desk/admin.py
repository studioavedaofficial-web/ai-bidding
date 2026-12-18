from decimal import Decimal, InvalidOperation

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path
from django.utils.html import format_html

from .models import (
    Award,
    Charge,
    Delivery,
    Evidence,
    Member,
    Payment,
    PortalRun,
    ReceivingWallet,
    Source,
    Subscription,
    Tender,
    Vendor,
)
from .payments import WalletForm, decide, qr_data

admin.site.site_header = "BidAtlas operations"
admin.site.register(Vendor)


@admin.register(Member)
class Membership(admin.ModelAdmin):
    fields = ["user", "vendor", "role", "alerts"]
    list_display = ["user", "vendor", "role"]


@admin.register(Tender)
class Notices(admin.ModelAdmin):
    def get_queryset(self, request):
        return super().get_queryset(request).filter(vendor=None)

    exclude = ["vendor", "revision", "origin"]

    def save_model(self, request, obj, form, change):
        if change:
            obj.revision += 1
        super().save_model(request, obj, form, change)


@admin.register(Source)
class Sources(admin.ModelAdmin):
    list_display = ["name", "enabled", "checked", "success", "error"]


@admin.register(Delivery, Evidence)
class Monitor(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Subscription)
class Plans(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        if obj and obj.charge_set.filter(payment__isnull=False).exists():
            return ["vendor"]
        return []

    list_display = ["vendor", "tier", "starts", "ends", "status"]


@admin.register(Charge)
class Invoices(admin.ModelAdmin):
    list_display = ["number", "subscription", "amount", "due", "paid_at"]

    def has_change_permission(self, request, obj=None):
        if (
            obj
            and obj.payment_set.filter(
                status__in=["Pending", "Processing", "Approved"]
            ).exists()
        ):
            return False
        return super().has_change_permission(request, obj)


@admin.register(Award)
class Awards(admin.ModelAdmin):
    list_display = ["reference", "title", "published", "value"]


@admin.register(PortalRun)
class PortalLogs(Monitor):
    list_display = [
        "source",
        "started",
        "finished",
        "pages",
        "seen",
        "added",
        "changed",
        "skipped",
        "error",
    ]
    list_filter = ["source"]


@admin.register(ReceivingWallet)
class WalletAdmin(admin.ModelAdmin):
    form = WalletForm
    list_display = ["channel", "account_title", "number", "enabled", "updated"]
    readonly_fields = ["preview"]
    fields = [
        "channel",
        "account_title",
        "number",
        "preview",
        "image",
        "checked",
        "enabled",
    ]

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    has_change_permission = has_view_permission
    has_delete_permission = has_view_permission

    def has_add_permission(self, request):
        return request.user.is_superuser

    def preview(self, obj):
        if obj.qr:
            return format_html(
                '<img width="190" src="{}" alt="Saved wallet QR">', qr_data(obj)
            )
        return "No QR saved"


@admin.register(Payment)
class PaymentAdmin(Monitor):
    list_display = [
        "order_id",
        "vendor",
        "channel",
        "method",
        "amount",
        "transaction_id",
        "status",
        "created",
        "review",
    ]
    list_filter = ["status", "channel", "method"]
    search_fields = ["order_id", "transaction_id", "charge__number", "vendor__name"]
    readonly_fields = ["review"]

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def get_urls(self):
        return [
            path("<int:pk>/review/", self.admin_site.admin_view(self.review_page))
        ] + super().get_urls()

    def review(self, obj):
        if obj.status in ("Pending", "Processing"):
            return format_html(
                '<a href="/admin/desk/payment/{}/review/">Review</a>', obj.pk
            )
        return obj.decided

    def review_page(self, request, pk):
        if not request.user.is_superuser:
            raise PermissionDenied
        payment = get_object_or_404(Payment, pk=pk)
        if request.method == "POST":
            data = request.POST
            try:
                if data.get("decision") not in ("approve", "reject") or not data.get(
                    "checked"
                ):
                    raise ValueError("Confirm you checked the receiving account.")
                approve = data["decision"] == "approve"
                decide(
                    pk,
                    approve,
                    actor=request.user,
                    note=data.get("note", ""),
                    reference=data.get("reference", ""),
                    amount=Decimal(data.get("amount", "")) if approve else None,
                )
            except (InvalidOperation, IntegrityError):
                messages.error(
                    request,
                    "Check the amount and receipt. This transaction may already be recorded.",
                )
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, "Payment decision saved.")
                return redirect("/admin/desk/payment/")
        return render(
            request,
            "admin/receipt.html",
            self.admin_site.each_context(request)
            | dict(title="Review payment", p=payment),
        )
