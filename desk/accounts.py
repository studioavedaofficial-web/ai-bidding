import base64
import hashlib
import secrets
import time
from datetime import timedelta

import pyotp
from cryptography.fernet import Fernet
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.timezone import localdate, now

from .models import Bid, Member, Product, Saved, Tender, Vendor


def cipher(purpose):
    return Fernet(
        base64.urlsafe_b64encode(
            hashlib.sha256((settings.SECRET_KEY + purpose).encode()).digest()
        )
    )


class Register(UserCreationForm):
    company = forms.CharField(max_length=150)
    username = forms.EmailField(label="Email", max_length=150)

    def clean_username(self):
        self.cleaned_data["username"] = self.cleaned_data["username"].lower()
        return super().clean_username()


class Signin(AuthenticationForm):
    username = forms.EmailField(label="Email")
    code = forms.CharField(label="Authenticator code (if enabled)", required=False)

    def clean_username(self):
        return self.cleaned_data["username"].lower()

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        member = Member.objects.filter(user=user).first()
        if not member:
            raise forms.ValidationError("Use the staff login.")
        if member.factor and not verify(member, self.cleaned_data.get("code", "")):
            raise forms.ValidationError("Enter a fresh authenticator code.")


def verify(member, code):
    member = Member.objects.select_for_update().get(pk=member.pk)
    if member.locked_until and member.locked_until > now():
        return False
    step = int(time.time() / 30)
    secret = cipher("otp").decrypt(member.factor.encode()).decode()
    if (
        len(code) == 6
        and code.isascii()
        and code.isdigit()
        and pyotp.TOTP(secret).verify(code)
        and member.last_code < step
    ):
        member.last_code = step
        member.failed_codes = 0
        member.locked_until = None
        member.save()
        return True
    member.failed_codes += 1
    if member.failed_codes >= 5:
        member.locked_until = now() + timedelta(minutes=15)
        member.failed_codes = 0
    member.save()
    return False


@transaction.atomic
def account(request, mode="login", token=""):
    form: Register | Signin | forms.Form
    if mode == "verify":
        try:
            uid = signing.loads(token, salt="activation", max_age=86400)
        except signing.BadSignature:
            uid = None
        user = get_object_or_404(User, pk=uid, is_active=False)
        if request.method == "POST":
            user.is_active = True
            user.save()
            return redirect("/login/")
        form = forms.Form()
    elif mode == "register":
        form = Register(request.POST or None)
        if form.is_valid():
            user = form.save(commit=False)
            user.email = user.username
            user.is_active = False
            user.save()
            Member.objects.create(
                vendor=Vendor.objects.create(name=form.cleaned_data["company"]),
                user=user,
                role="Vendor Admin",
            )
            link = request.build_absolute_uri(
                "/verify/" + signing.dumps(user.pk, salt="activation") + "/"
            )
            user.email_user("Activate BidAtlas", link)
            messages.success(request, "Check your email to activate your account.")
            return redirect("/login/")
    else:
        form = Signin(request, data=request.POST or None)
        if form.is_valid():
            login(request, form.get_user())
            return redirect("/")
    return render(request, "auth.html", dict(form=form, title=mode.title()))


@transaction.atomic
def demo(request):
    if not settings.DEMO:
        return redirect("/login/")
    v = Vendor.objects.create(name="Atlas Solutions", plan="Professional")
    user = User.objects.create_user(
        "sample-" + secrets.token_hex(12), first_name="Ayesha", last_name="Khan"
    )
    Member.objects.create(user=user, vendor=v, role="Vendor Admin")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    from .models import Source

    if Source.objects.filter(portal__isnull=False).exists():
        return redirect("/")
    topics = [
        (
            "Supply of IT equipment",
            "Higher Education Commission",
            "Islamabad",
            "Technology",
        ),
        (
            "Road rehabilitation works",
            "Punjab Highways Department",
            "Lahore",
            "Construction",
        ),
        (
            "Procurement of medical supplies",
            "Health Department",
            "Karachi",
            "Healthcare",
        ),
        ("Installation of solar systems", "Energy Department", "Multan", "Energy"),
        ("Supply of office furniture", "Education Department", "Peshawar", "Furniture"),
        (
            "Maintenance of water pumps",
            "Water & Sanitation Agency",
            "Rawalpindi",
            "Mechanical",
        ),
        (
            "Supply of network switches",
            "Information Technology Board",
            "Quetta",
            "Technology",
        ),
        (
            "HVAC maintenance services",
            "Public Works Department",
            "Faisalabad",
            "Mechanical",
        ),
    ]
    n = 0
    for day, count in enumerate(
        [
            8,
            13,
            11,
            18,
            14,
            20,
            15,
            11,
            16,
            14,
            21,
            19,
            26,
            22,
            19,
            23,
            16,
            13,
            17,
            15,
            24,
            21,
            28,
            25,
            22,
            29,
            24,
            32,
            28,
            34,
        ]
    ):
        for j in range(count):
            topic, department, city, category = topics[n % 8]
            t = Tender.objects.create(
                vendor=v,
                title=topic + (" · Lot " + str(n // 8 + 1) if n >= 8 else ""),
                department=department,
                city=city,
                category=category,
                reference=f"DEMO-{n + 1000}",
                published=localdate() - timedelta(days=day),
                deadline=localdate()
                + timedelta(
                    days=n + 1
                    if n < 5
                    else (8 + n % 30 if day < 20 or n % 4 else -1 - n % 10)
                ),
                value=(12 + n % 39) * 100000,
                requirements="Illustrative record for workspace training only.",
            )
            if n % 3 == 0 and n < 54:
                Saved.objects.create(vendor=v, tender=t)
            if n < 6:
                Bid.objects.create(
                    vendor=v,
                    tender=t,
                    quantity=1,
                    proposal="Training draft",
                    compliance="Review required",
                )
            n += 1
    Product.objects.create(
        vendor=v, name="IT equipment", category="Technology", sku="IT-01", stock=20
    )
    return redirect("/")
