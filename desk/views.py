import csv
import hashlib
import io
import json
import re
import time
from datetime import timedelta
from typing import Any

import pyotp
from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.forms.models import model_to_dict
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.timezone import localdate, localtime
from django.views.decorators.cache import never_cache

from .accounts import cipher, demo
from .models import (
    Award,
    Bid,
    Contract,
    Document,
    Event,
    History,
    Member,
    Product,
    Saved,
    Source,
    Subscription,
    Tender,
    Vendor,
)
from .reports import approval_digest, report
from .scanning import clean_blob

nav = [
    ("dashboard", "layout-dashboard", "Overview"),
    ("tenders", "file-search", "Tender explorer"),
    ("saved", "bookmark", "Saved tenders"),
    ("bids", "briefcase-business", "My bids"),
    ("products", "package", "Products"),
    ("vault", "folder-lock", "Document vault"),
    ("contracts", "file-check-2", "Contracts"),
    ("analytics", "chart-no-axes-combined", "Analytics"),
    ("alerts", "bell", "Notifications"),
    ("billing", "wallet", "Billing"),
    ("settings", "settings", "Settings"),
]
titles = {k: t for k, i, t in nav}
models = {
    "products": Product,
    "bids": Bid,
    "contracts": Contract,
    "vault": Document,
    "tenders": Tender,
    "company": Vendor,
    "settings": Member,
}
rights = {
    "Vendor Admin": set(models),
    "Tender Manager": {"bids", "tenders", "settings"},
    "Vendor Employee": {"products", "settings"},
    "Accountant": {"contracts", "bids", "settings"},
}


def snapshot(obj, v):
    data = model_to_dict(obj, exclude=["origin", "vendor"])
    History.objects.create(
        vendor=v,
        kind=obj.__class__.__name__,
        target=obj.pk,
        payload=json.loads(json.dumps(data, default=str)),
    )


def num(x):
    return f"{x:,}"


def chart(ts, days):
    start = localdate() - timedelta(days=days - 1)
    totals = {
        x["published"]: x["n"]
        for x in ts.filter(published__gte=start)
        .order_by()
        .values("published")
        .annotate(n=Count("pk"))
    }
    vals = [totals.get(start + timedelta(days=i), 0) for i in range(days)]
    unit = max(1, (max(vals) + 3) // 4)
    points = [
        (36 + 548 * i / (days - 1), 165 - 156 * n / (unit * 4))
        for i, n in enumerate(vals)
    ]
    line = "M36 " + str(points[0][1])
    for (x, y), (xx, yy) in zip(points, points[1:]):
        mid = (x + xx) / 2
        line += f" C{mid} {y} {mid} {yy} {xx} {yy}"
    return dict(
        line=line,
        grid=[(165 - i * 39, i * unit) for i in range(5)],
        ticks=[
            (
                x,
                (start + timedelta(days=i)).strftime("%d %b"),
                y,
                vals[i],
                i in [round(a * (days - 1) / 6) for a in range(7)],
            )
            for i, (x, y) in enumerate(points)
        ],
        days=days,
    )


def match(t, v):
    words = set(re.findall(r"\w+", t.title.lower()))
    return sorted(
        [
            (
                min(
                    100,
                    40 * int(p.category.lower() == t.category.lower())
                    + round(
                        60
                        * len(words.intersection(p.name.lower().split()))
                        / max(1, len(p.name.split()))
                    ),
                ),
                p,
            )
            for p in Product.objects.filter(vendor=v)
        ],
        key=lambda x: -x[0],
    )[:3]


class Upload(forms.Form):
    file = forms.FileField()

    def clean_file(self):
        f = self.cleaned_data["file"]
        if f.size > 5000000:
            raise ValidationError("Maximum 5 MB")
        return f


def bulk(f, v):
    reader: Any
    if not clean_blob(f.read()):
        raise ValueError
    f.seek(0)
    if f.name.lower().endswith(".xlsx"):
        import zipfile

        from openpyxl import load_workbook

        try:
            with zipfile.ZipFile(f) as z:
                if sum(i.file_size for i in z.infolist()) > 10000000:
                    raise ValueError
            book = load_workbook(f, read_only=True, data_only=True, keep_links=False)
            sheet = book.active
            if not sheet or (sheet.max_column or 0) > 50 or (sheet.max_row or 0) > 501:
                raise ValueError
            cells = sheet.iter_rows(values_only=True, max_col=6, max_row=502)
            headers = next(cells)
            reader = [dict(zip(headers, r)) for r in cells if any(r)]
        except Exception as e:
            raise ValueError from e
    else:
        reader = csv.DictReader(io.StringIO(f.read().decode("utf-8-sig")))
    rows: list[Product] = []
    for row in reader:
        p = Product(
            vendor=v,
            **{
                k: row[k] for k in ("name", "sku", "category", "stock", "cost", "price")
            },
        )
        p.full_clean()
        if (
            p.price < 0
            or p.cost < 0
            or len(rows) >= 500
            or any(r.sku == p.sku for r in rows)
        ):
            raise ValueError
        rows.append(p)
    if not rows:
        raise ValueError
    Product.objects.bulk_create(rows)


@never_cache
@transaction.atomic
def desk(request, page="dashboard", pk=None, action=""):
    form: Any
    if not request.user.is_authenticated:
        if settings.DEMO and page == "dashboard":
            return demo(request)
        return redirect("/login/")
    m = get_object_or_404(Member, user=request.user)
    v = m.vendor
    can = rights[m.role]
    if page not in {
        *titles,
        "company",
        "billing",
        "security",
        "reports",
        "profile",
        "api",
    }:
        raise Http404
    if page in ("vault", "contracts", "bids", "company") and page not in can:
        raise PermissionDenied
    post = request.method == "POST"

    def log(text):
        Event.objects.create(vendor=v, actor=request.user.username, action=text)
        messages.success(request, text)

    portals = list(Source.objects.filter(portal__isnull=False).order_by("pk"))
    ts = (
        Tender.objects.filter(Q(vendor=v) | Q(vendor=None))
        .select_related("origin")
        .order_by("-published", "id")
    )
    bids = Bid.objects.filter(vendor=v).select_related("tender").order_by("-id")
    saved = Saved.objects.filter(vendor=v)
    if portals and settings.DEMO and not request.user.email:
        ts = ts.exclude(reference__startswith="DEMO-", vendor=v)
        bids = bids.exclude(tender__reference__startswith="DEMO-")
        saved = saved.exclude(tender__reference__startswith="DEMO-")
    today = localdate()
    past = Q(deadline__lt=today) | Q(
        deadline=today, closing_time__lte=localtime().time()
    )
    active = ts.filter(cancelled=False).exclude(past)
    soon = active.filter(deadline__lte=today + timedelta(days=7)).order_by(
        "deadline", "closing_time", "id"
    )
    ids = set(saved.values_list("tender_id", flat=True))
    events = Event.objects.filter(vendor=v).order_by("-id")
    docs = Document.objects.filter(vendor=v)
    ctx = dict(
        page=page,
        portals=portals,
        portal=request.GET.get("portal", ""),
        nav=[
            n for n in nav if n[0] not in ("vault", "contracts", "bids") or n[0] in can
        ],
        title=titles.get(page, page.title()),
        m=m,
        v=v,
        can=can,
        ids=ids,
        soon=soon[:4],
        today=today,
        demo=settings.DEMO and not m.user.email,
        alerts=soon.count() if m.alerts else 0,
    )

    def show(view="page", **kw):
        return render(request, view + ".html", ctx | kw)

    sub = (
        Subscription.objects.filter(vendor=v, starts__lte=today)
        .order_by("-starts", "-id")
        .first()
    )
    subscribed = sub and sub.ends >= today and sub.status in ("Trial", "Active")
    limit = sub.report_limit if sub and subscribed else 5
    ctx["plan"] = sub.tier if sub and subscribed else "Free"
    if page == "profile":
        from django.contrib.auth.models import User

        Profile = forms.modelform_factory(User, fields=["first_name", "last_name"])
        form = Profile(request.POST or None, instance=request.user)
        if form.is_valid():
            form.save()
            log("Profile updated")
            return redirect("/settings/")
        return show("form", form=form)
    if page == "billing":
        from .payments import billing

        return billing(request, m, show, sub, limit)
    if page == "reports" and pk:
        r = get_object_or_404(History, vendor=v, kind="Report", pk=pk)
        return show("report", report=r, t=get_object_or_404(ts, pk=r.target))
    if page == "security":
        if not m.factor:
            request.session.setdefault("seed", pyotp.random_base32())
        if post:
            seed = request.session.get("seed", "")
            if (
                not m.factor
                and seed
                and pyotp.TOTP(seed).verify(request.POST.get("code", ""))
            ):
                m.factor = cipher("otp").encrypt(seed.encode()).decode()
                m.last_code = int(time.time() / 30)
                m.save()
                del request.session["seed"]
                log("Two-factor authentication enabled")
                return redirect("/settings/")
            messages.error(request, "Check the authenticator code.")
        return show(seed=request.session.get("seed"))
    if page == "api":
        return JsonResponse(
            {
                "results": list(
                    ts.values(
                        "id",
                        "title",
                        "deadline",
                        "reference",
                        "revision",
                        "origin__name",
                        "source",
                        "closing_time",
                        "published",
                    )[:100]
                )
            }
        )
    if page == "contracts" and pk and action == "invoice":
        c = get_object_or_404(Contract, vendor=v, pk=pk)
        return show("invoice", c=c)
    if page == "vault" and pk:
        doc = get_object_or_404(docs, pk=pk)
        log("Downloaded document #" + str(pk))
        return HttpResponse(
            cipher("files").decrypt(bytes(doc.data)),
            content_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="record-{pk}.pdf"'},
        )
    if page == "tenders" and pk and action != "edit":
        t = get_object_or_404(ts, pk=pk)
        reports = History.objects.filter(vendor=v, kind="Report")
        if post and action == "report":
            Vendor.objects.select_for_update().get(pk=v.pk)
            if (
                reports.filter(
                    created__year=today.year, created__month=today.month
                ).count()
                >= limit
                and not ctx["demo"]
            ):
                messages.error(
                    request, "Monthly report limit reached. Check your subscription."
                )
                return redirect(f"/tenders/{pk}/")
            r = report(t, v, match(t, v))
            log("Analysis report created")
            return redirect(f"/reports/{r.pk}/")
        if post:
            item, created = saved.get_or_create(vendor=v, tender=t)
            if not created:
                item.delete()
            log("Tender saved" if created else "Bookmark removed")
            return redirect(
                request.path
                if request.POST.get("detail")
                else "/" + request.POST.get("back", "tenders").strip("/") + "/"
                if request.POST.get("back") in titles
                else "/"
            )
        from .intelligence import evaluate

        return show(
            t=t,
            awards=Award.objects.filter(category__iexact=t.category).order_by(
                "-published"
            )[:5],
            reports=reports.filter(target=pk).order_by("-id"),
            review=evaluate(t, v),
            evidence=t.evidence_set.filter(revision=t.revision),
            matches=match(t, v),
            history=History.objects.filter(vendor=v, kind="Tender", target=pk).order_by(
                "-id"
            ),
        )
    if page == "bids" and pk and action != "edit":
        b = get_object_or_404(bids.select_for_update(), pk=pk)
        if post:
            if (
                m.role != "Vendor Admin"
                or b.tender.expired
                or b.tender.cancelled
                or b.stage == "Receipt recorded"
            ):
                raise PermissionDenied
            if request.POST.get("version") != str(
                b.tender.revision
            ) or request.POST.get("digest") != signing_digest(b):
                return HttpResponse(
                    "Changed since review. Reload this page.", status=409
                )
            if request.POST.get("approve") and b.sale > 0:
                if b.minimum_margin is not None and b.margin < b.minimum_margin:
                    messages.error(request, "Offer is below your minimum margin.")
                    return redirect(request.path)
                b.fingerprint = approval_digest(b)
                b.approved = b.tender.revision
                b.stage = "Approved"
            elif b.valid and request.POST.get("receipt", "").strip():
                b.receipt = request.POST["receipt"].strip()[:180]
                b.stage = "Receipt recorded"
            else:
                raise PermissionDenied
            b.save()
            log(f"Bid #{pk} · {b.stage}")
            return redirect(request.path)
        if action == "export":
            if not b.valid:
                raise PermissionDenied
            from .exports import package

            return package(b, v)
        return show(
            b=b,
            digest=signing_digest(b),
            alternatives=bids.filter(tender=b.tender).exclude(pk=b.pk),
        )
    if page == "products" and action == "import":
        if page not in can:
            raise PermissionDenied
        form = Upload(request.POST or None, request.FILES or None)
        if form.is_valid():
            try:
                bulk(form.cleaned_data["file"], v)
            except (ValueError, ValidationError, KeyError, csv.Error, TypeError):
                form.add_error(
                    "file",
                    "Check CSV headers, unique SKUs, positive values and the 500 row limit.",
                )
            else:
                log("Catalogue imported")
                return redirect("/products/")
        return show(
            "form",
            form=form,
            title="Import products",
            hint="CSV or XLSX columns in order: name,sku,category,stock,cost,price",
        )
    if action in ("new", "edit") or page in ("company", "settings"):
        if page not in can:
            raise PermissionDenied
        model: Any = models[page]
        obj: Any = (
            v
            if page == "company"
            else m
            if page == "settings"
            else get_object_or_404(model.objects.select_for_update(), vendor=v, pk=pk)
            if pk
            else model(vendor=v)
        )
        if isinstance(obj, Bid) and obj.receipt:
            raise PermissionDenied
        exclude = [
            "origin",
            "vendor",
            "revision",
            "approved",
            "stage",
            "receipt",
            "plan",
            "user",
            "role",
            "factor",
            "last_code",
            "digest",
        ]
        Form = forms.modelform_factory(
            model,
            exclude=exclude,
            fields=["alerts", "email_alerts"] if page == "settings" else None,
        )
        if page == "vault":
            Form.base_fields["file"] = Upload.base_fields["file"]
        if pk and page in ("tenders", "products", "bids", "contracts") and post:
            snapshot(obj, v)
        if page == "products" and pk:
            ctx["versions"] = History.objects.filter(
                kind="Product", target=pk, vendor=v
            ).order_by("-id")
        form = Form(
            request.POST or None,
            request.FILES or None,
            instance=obj,
            initial={"tender": request.GET.get("tender")} if not pk else {},
        )
        for key, f in form.fields.items():
            if isinstance(f, forms.DateField):
                f.widget = forms.DateInput(attrs={"type": "date"})
            if (
                isinstance(f, forms.DecimalField) and key != "estimated_profit"
            ) or key == "quantity":
                f.validators.append(nonnegative)
        if page == "bids":
            form.fields["tender"].queryset = active
        if form.is_valid():
            if page == "contracts" and obj.paid > obj.value:
                form.add_error("paid", "Amount received exceeds the invoice.")
            if page == "vault":
                f = form.cleaned_data["file"]
                raw = f.read()
                if len(raw) > 5000000 or not raw.startswith(b"%PDF-"):
                    form.add_error("file", "Choose a PDF under 5 MB.")
                elif not clean_blob(raw):
                    form.add_error("file", "File blocked or scanner unavailable.")
                else:
                    obj.data = cipher("files").encrypt(raw)
                    obj.digest = hashlib.sha256(raw).hexdigest()
            if page == "bids":
                obj.approved = 0
                obj.stage = "Draft"
                if not obj.quantity:
                    form.add_error("quantity", "Enter a positive quantity.")
            if page == "tenders":
                if obj.deadline < obj.published:
                    form.add_error("deadline", "Check publication date.")
                if pk:
                    obj.revision += 1
            if page in ("products", "tenders"):
                key = "sku" if page == "products" else "reference"
                if (
                    model.objects.filter(vendor=v, **{key: getattr(obj, key)})
                    .exclude(pk=pk)
                    .exists()
                ):
                    form.add_error(key, "Already in use.")
            if not form.errors:
                form.save()
                log(f"{model.__name__} #{obj.pk} saved")
                return redirect(
                    f"/{page}/{obj.pk}/"
                    if page in ("bids", "tenders")
                    else "/settings/"
                    if page in ("settings", "company")
                    else f"/{page}/"
                )
        if form.errors and pk:
            transaction.set_rollback(True)
        return show(
            "form",
            form=form,
            title=("Edit " if obj.pk else "Add ") + model.__name__
            if page != "settings"
            else "Account settings",
        )
    days = 7 if request.GET.get("range") == "7" else 30
    q = request.GET.get("q", "").strip()
    city = request.GET.get("city", "")
    category = request.GET.get("category", "")
    state = request.GET.get("state", "")
    results = ts.filter(pk__in=ids) if page == "saved" else ts
    if request.GET.get("portal"):
        results = results.filter(origin__portal=request.GET["portal"])
    if q:
        results = results.filter(
            Q(title__icontains=q)
            | Q(reference__icontains=q)
            | Q(department__icontains=q)
            | Q(city__icontains=q)
        )
    if city:
        results = results.filter(city=city)
    extra = NoticeFilters(request.GET)
    if extra.is_valid():
        for key, value in extra.cleaned_data.items():
            if value is not None and value != "":
                results = results.filter(**{key: value})
    else:
        results = results.none()
    if category:
        results = results.filter(category=category)
    if state == "Open":
        results = results.filter(cancelled=False).exclude(past)
    if state == "Closing soon":
        results = results.filter(pk__in=soon)
    if state == "Closed":
        results = results.filter(past, cancelled=False)
    if state == "Cancelled":
        results = results.filter(cancelled=True)
    if request.GET.get("sort") == "deadline":
        results = results.order_by("deadline", "id")
    if action == "export":
        response = HttpResponse(
            content_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=tenders.csv"},
        )
        writer = csv.writer(response)
        fields = [
            "reference",
            "title",
            "department",
            "city",
            "deadline",
            "value",
            "closing_time",
            "origin__name",
            "source",
        ]
        writer.writerow(fields)
        for row in results.values_list(*fields):
            writer.writerow(
                [
                    "'" + s
                    if isinstance(s, str)
                    and s.lstrip().startswith(("=", "+", "-", "@"))
                    else s
                    for s in row
                ]
            )
        return response
    params = request.GET.copy()
    params.pop("p", None)
    return show(
        **chart(ts, days),
        cards=[
            ("Open tenders", num(active.count()), "files", "tenders/?state=Open"),
            ("Saved tenders", len(ids), "bookmark", "saved/"),
            (
                "Active bids",
                bids.exclude(stage="Receipt recorded").count()
                if "bids" in can
                else "—",
                "briefcase-business",
                "bids/" if "bids" in can else "settings/",
            ),
            ("Closing soon", soon.count(), "clock-3", "tenders/?state=Closing+soon"),
        ],
        rows=Paginator(
            active if page == "dashboard" and portals else results,
            6 if page == "dashboard" else 15,
        ).get_page(request.GET.get("p")),
        cities=ts.order_by().values_list("city", flat=True).distinct(),
        categories=ts.order_by().values_list("category", flat=True).distinct(),
        extra=extra,
        awards=Award.objects.order_by("-published")[:50] if page == "analytics" else [],
        q=q,
        city=city,
        category=category,
        state=state,
        params=params.urlencode(),
        states=["Open", "Closing soon", "Closed", "Cancelled"],
        bids=bids,
        products=Product.objects.filter(vendor=v).filter(
            Q(name__icontains=q) | Q(sku__icontains=q)
        ),
        contracts=Contract.objects.filter(vendor=v),
        docs=docs.filter(name__icontains=q).defer("data").order_by("-id"),
        events=events[:30],
        stats=ts.values("category")
        .annotate(count=Count("id"), total=Sum("value"))
        .order_by("-count"),
        expiring=docs.filter(expiry__lte=today + timedelta(days=30))
        if "vault" in can
        else [],
    )


def signing_digest(b):
    return approval_digest(b)


def nonnegative(value):
    if value < 0:
        raise ValidationError("Must be zero or greater.")


class NoticeFilters(forms.Form):
    department__icontains = forms.CharField(label="Department", required=False)
    province__iexact = forms.CharField(label="Province", required=False)
    industry__iexact = forms.CharField(label="Industry", required=False)
    procurement_type__iexact = forms.CharField(label="Procurement type", required=False)
    value__gte = forms.DecimalField(
        label="Minimum PKR", required=False, max_digits=16, decimal_places=2
    )
    value__lte = forms.DecimalField(
        label="Maximum PKR", required=False, max_digits=16, decimal_places=2
    )
    published__gte = forms.DateField(
        label="Published since",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    deadline__lte = forms.DateField(
        label="Closing by",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
