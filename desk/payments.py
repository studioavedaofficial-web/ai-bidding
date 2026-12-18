"""Invoice checkout, personal wallet receipts and single-use settlement."""

import base64
import hashlib
import re
import secrets
from io import BytesIO

import zxingcpp
from django import forms
from django.conf import settings
from django.contrib import messages
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Value
from django.db.models.functions import Replace
from django.shortcuts import get_object_or_404, redirect
from django.utils.timezone import localdate, localtime, now
from PIL import Image, ImageOps

from .models import Charge, Event, Member, Payment, ReceivingWallet, Subscription


class WalletForm(forms.ModelForm):
    number = forms.RegexField(
        r"^03[0-9]{9}$", help_text="Wallet number in the format 03XXXXXXXXX"
    )
    image = forms.FileField(
        label="Receive money QR",
        required=False,
        help_text="Upload the static QR from the wallet app as a cropped PNG or JPEG. Up to 2 MB.",
    )
    checked = forms.BooleanField(
        required=False,
        label="I scanned this QR and verified the recipient, number and permitted use with my wallet provider.",
    )

    class Meta:
        model = ReceivingWallet
        fields = ["channel", "account_title", "number", "image", "checked", "enabled"]

    def clean_image(self):
        upload = self.cleaned_data.get("image")
        if not upload:
            if not self.instance.qr or {
                "channel",
                "number",
                "account_title",
            }.intersection(self.changed_data):
                raise ValidationError(
                    "Upload the matching QR when setting or changing the recipient."
                )
            return None
        if upload.size > 2_000_000:
            raise ValidationError("Maximum 2 MB.")
        try:
            with Image.open(upload, formats=["PNG", "JPEG"]) as source:
                if (
                    source.width * source.height > 6000000
                    or getattr(source, "n_frames", 1) != 1
                ):
                    raise ValueError
                image = ImageOps.exif_transpose(source).convert("RGBA")
                out = Image.new("RGB", image.size, "white")
                out.paste(image, mask=image.getchannel("A"))
                codes = zxingcpp.read_barcodes(
                    out, formats=zxingcpp.BarcodeFormats(zxingcpp.BarcodeFormat.QRCode)
                )
                if len(codes) != 1 or not codes[0].valid:
                    raise ValueError
                buf = BytesIO()
                out.save(buf, format="PNG")
                if buf.tell() > 2_000_000:
                    raise ValueError
                self.instance.qr = buf.getvalue()
        except (
            ValueError,
            OSError,
            RuntimeError,
            Image.DecompressionBombError,
            SyntaxError,
        ) as exc:
            raise ValidationError(
                "Upload a clear, cropped image of one readable QR code."
            ) from exc
        return upload

    def clean(self):
        data = super().clean()
        if data and data.get("enabled") and not data.get("checked"):
            self.add_error(
                "checked", "Confirm the wallet recipient before enabling payments."
            )
        return data


def qr_data(wallet):
    return "data:image/png;base64," + base64.b64encode(bytes(wallet.qr)).decode()


class ReceiptForm(forms.Form):
    transaction_id = forms.RegexField(
        r"^[a-zA-Z0-9-]{5,64}$",
        label="Transaction ID",
        help_text="Use the ID on your wallet receipt.",
    )
    sender_last4 = forms.RegexField(
        r"^[0-9]{4}$",
        label="Last 4 digits of sender’s mobile",
        widget=forms.TextInput(attrs={"inputmode": "numeric", "maxlength": 4}),
    )
    sent_on = forms.DateField(
        label="Transfer date",
        initial=localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def clean_sent_on(self):
        day = self.cleaned_data["sent_on"]
        if day > localdate():
            raise ValidationError("Transfer date cannot be in the future.")
        return day


def normalize(value):
    return value.strip().replace("-", "").upper()


def receipt_used(channel, ref):
    return (
        Payment.objects.filter(
            channel=channel, transaction_id=ref, status="Approved"
        ).exists()
        or Charge.objects.filter(channel=channel, paid_at__isnull=False)
        .annotate(normalized=Replace("transaction_ref", Value("-"), Value("")))
        .filter(normalized__iexact=ref)
        .exists()
    )


def check_access(member):
    if member.role != "Vendor Admin" or (settings.DEMO and not member.user.email):
        raise PermissionDenied


def quote(charge, channel, receiver):
    return [
        charge.pk,
        charge.number,
        str(charge.amount),
        charge.subscription_id,
        channel,
        receiver,
    ]


def manual_id(wallet):
    return hashlib.sha256(bytes(wallet.qr)).hexdigest() + wallet.updated.isoformat()


def can_pay(charge):
    sub = charge.subscription
    return (
        not charge.paid_at
        and charge.amount > 0
        and sub.status != "Cancelled"
        and sub.ends >= localdate()
    )


@transaction.atomic
def reserve(member, pk, channel, token, wallet=None, merchant="", **data):
    check_access(member)
    if not re.fullmatch(r"[1-9][0-9]{0,17}", str(pk)):
        raise ValueError("Invalid invoice")
    charge = get_object_or_404(
        Charge.objects.select_for_update(), pk=pk, subscription__vendor=member.vendor
    )
    manual = wallet is not None
    if manual:
        wallet = ReceivingWallet.objects.select_for_update().get(pk=wallet.pk)
        if not wallet.enabled or wallet.channel != channel:
            raise ValueError("This wallet is unavailable.")
    if signing.loads(token, salt="checkout", max_age=3600) != quote(
        charge, channel, manual_id(wallet) if manual else merchant
    ):
        raise ValueError(
            "The invoice or recipient changed. Check the payment before continuing."
        )
    if (
        not can_pay(charge)
        or charge.payment_set.filter(
            status__in=["Pending", "Processing", "Approved"]
        ).exists()
    ):
        raise ValueError("This invoice is paid, unavailable or awaiting review.")
    if manual:
        ref = normalize(data["transaction_id"])
        if (
            len(ref) < 5
            or receipt_used(channel, ref)
            or Payment.objects.filter(
                vendor=member.vendor,
                channel=channel,
                transaction_id=ref,
                status="Pending",
            ).exists()
        ):
            raise ValueError(
                "Check the transaction ID. This receipt is invalid or already recorded."
            )
        data["transaction_id"] = ref
    payment = Payment.objects.create(
        charge=charge,
        vendor=member.vendor,
        channel=channel,
        submitted_by=member.user,
        method="Manual" if manual else "Gateway",
        status="Pending" if manual else "Processing",
        receiver=f"{wallet.number} · {wallet.account_title}"[:180]
        if manual
        else merchant,
        order_id=localtime().strftime("T%y%m%d%H%M%S") + secrets.token_hex(4).upper(),
        amount=charge.amount,
        **data,
    )
    Event.objects.create(
        vendor=member.vendor,
        actor=member.user.username,
        action=f"{channel} payment {payment.order_id} submitted",
    )
    return payment


@transaction.atomic
def decide(pk, approve, *, actor=None, note="", reference="", amount=None):
    payment = Payment.objects.select_for_update().get(pk=pk)
    if payment.status not in ("Pending", "Processing"):
        raise ValueError("This payment has already been decided.")
    manual = payment.method == "Manual"
    if actor is not None:
        if (
            not actor.is_active
            or not actor.is_superuser
            or actor.pk == payment.submitted_by_id
            or Member.objects.filter(user=actor, vendor=payment.vendor).exists()
        ):
            raise PermissionDenied
        if not manual and approve:
            raise ValueError("A gateway payment requires a verified provider response.")
        if not approve and not note.strip():
            raise ValueError("Provide a reason for the customer.")
    elif manual:
        raise PermissionDenied
    if approve:
        ref = normalize(reference)
        charge = Charge.objects.select_for_update().get(pk=payment.charge_id)
        sub = Subscription.objects.select_for_update().get(pk=charge.subscription_id)
        if (
            charge.paid_at
            or charge.amount != payment.amount
            or sub.vendor_id != payment.vendor_id
            or amount != payment.amount
        ):
            raise ValueError("The invoice or received amount does not match.")
        if (
            not re.fullmatch("[A-Z0-9]{5,64}", ref)
            or (manual and ref != payment.transaction_id)
            or receipt_used(payment.channel, ref)
        ):
            raise ValueError(
                "The transaction ID does not match or has already been used."
            )
        payment.transaction_id = ref
        charge.transaction_ref = ref
        charge.paid_at = payment.sent_on or localdate()
        charge.channel = payment.channel
        charge.save(update_fields=["paid_at", "channel", "transaction_ref"])
        if (
            sub.status in ("Past due", "Trial")
            and sub.ends >= localdate()
            and not sub.charge_set.filter(paid_at=None, due__lte=localdate()).exists()
        ):
            sub.status = "Active"
            sub.save(update_fields=["status"])
        payment.status = "Approved"
    else:
        payment.status = "Rejected" if manual else "Failed"
    payment.decided = now()
    payment.note = note.strip()[:180]
    payment.reviewed_by = actor
    payment.save()
    Event.objects.create(
        vendor=payment.vendor,
        actor=actor.username if actor else payment.channel,
        action=f"{payment.channel} payment {payment.order_id} {payment.status.lower()}",
    )
    return payment


def billing(request, member, show, sub, limit):
    from .gateways import available

    if member.role != "Vendor Admin" or (settings.DEMO and not member.user.email):
        if request.method == "POST":
            raise PermissionDenied
        return show(sub=sub, limit=limit)
    charges = (
        Charge.objects.filter(subscription__vendor=member.vendor)
        .select_related("subscription")
        .order_by("-pk")
    )
    payments = Payment.objects.filter(
        vendor=member.vendor, charge__subscription__vendor=member.vendor
    ).select_related("charge")
    locked = set(
        payments.filter(status__in=["Pending", "Processing", "Approved"]).values_list(
            "charge_id", flat=True
        )
    )
    for c in charges:
        c.payable = can_pay(c) and c.pk not in locked
    wallets = list(ReceivingWallet.objects.filter(enabled=True).order_by("-channel"))
    online = available()
    selected = None
    receipt = ReceiptForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        wallet = get_object_or_404(
            ReceivingWallet, channel=request.POST.get("channel"), enabled=True
        )
        if receipt.is_valid():
            try:
                reserve(
                    member,
                    request.POST.get("invoice"),
                    wallet.channel,
                    request.POST.get("quote", ""),
                    wallet=wallet,
                    **receipt.cleaned_data,
                )
            except (
                signing.BadSignature,
                ValueError,
                IntegrityError,
                ReceivingWallet.DoesNotExist,
            ):
                messages.error(
                    request,
                    "Receipt could not be recorded. Check the ID and invoice or contact support before paying again.",
                )
            else:
                messages.success(
                    request,
                    "Receipt submitted. We’ll check it against the receiving wallet. Please don’t pay again.",
                )
            return redirect("/billing/")
    invoice = request.POST.get("invoice") or request.GET.get("invoice", "")
    if invoice:
        selected = next(
            (c for c in charges if str(c.pk) == invoice and c.payable), None
        )
        if selected is None:
            return redirect("/billing/")
        for w in wallets:
            w.png = qr_data(w)
            w.token = signing.dumps(
                quote(selected, w.channel, manual_id(w)), salt="checkout"
            )
        for g in online:
            g["token"] = signing.dumps(
                quote(selected, g["channel"], g["merchant"]), salt="checkout"
            )
    return show(
        sub=sub,
        limit=limit,
        charges=charges,
        payments=payments[:50],
        wallets=wallets,
        online=online,
        invoice=selected,
        receipt=receipt,
        billing_access=True,
        selected_channel=request.POST.get("channel") or request.GET.get("channel", ""),
    )
