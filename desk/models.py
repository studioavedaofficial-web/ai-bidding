from decimal import Decimal as D

from django.contrib.auth.models import User
from django.db import models as m
from django.utils.timezone import localdate, localtime

from . import boq


def field(label=None, **kwargs):
    return m.CharField(label, max_length=180, **kwargs)


def money(label):
    return m.DecimalField(label, max_digits=16, decimal_places=2, default=0)


def fk(model):
    return m.ForeignKey(model, on_delete=m.PROTECT)


class Vendor(m.Model):
    registration = field(blank=True)
    established = m.DateField(null=True, blank=True)
    licences = m.TextField(blank=True)
    experience = m.TextField(blank=True)
    dealerships = m.TextField(blank=True)
    name = field()
    address = field(blank=True)
    ntn = field("NTN", blank=True)
    gst = field("GST", blank=True)
    categories = field(blank=True)
    contact = field(blank=True)
    turnover = money("Annual turnover")
    credentials = m.TextField(blank=True)
    plan = field(default="Free")

    def __str__(self):
        return self.name


class Member(m.Model):
    failed_codes = m.PositiveIntegerField(default=0, editable=False)
    locked_until = m.DateTimeField(null=True, editable=False)
    email_alerts = m.BooleanField(default=False)
    user = m.OneToOneField(User, on_delete=m.CASCADE)
    vendor = fk(Vendor)
    role = field(
        choices=[
            (i, i)
            for i in ["Vendor Admin", "Vendor Employee", "Accountant", "Tender Manager"]
        ]
    )
    factor = m.TextField(blank=True)
    last_code = m.BigIntegerField(default=-1)
    alerts = m.BooleanField(default=True)


class Owned(m.Model):
    vendor = fk(Vendor)

    class Meta:
        abstract = True


class Product(Owned):
    manufacturer = field(blank=True)
    description = m.TextField(blank=True)
    threshold = m.PositiveIntegerField(default=0)
    name = field()
    sku = field("SKU")
    category = field()
    brand = field(blank=True)
    model = field(blank=True)
    specifications = m.TextField(blank=True)
    stock = m.PositiveIntegerField()
    cost = money("Unit cost")
    price = money("Selling price")
    delivery_days = m.PositiveIntegerField(default=0)
    warranty = field(blank=True)

    class Meta:
        constraints = [m.UniqueConstraint(fields=["vendor", "sku"], name="unique_sku")]


class Tender(m.Model):
    province = field(blank=True)
    procurement_type = field(blank=True)
    industry = field(blank=True)
    origin = m.ForeignKey("Source", null=True, blank=True, on_delete=m.PROTECT)
    minimum_turnover = money("Mandatory minimum turnover")
    requires_gst = m.BooleanField(default=False)
    requires_ntn = m.BooleanField(default=False)
    required_quantity = m.PositiveIntegerField(default=0)
    vendor = m.ForeignKey(Vendor, null=True, blank=True, on_delete=m.PROTECT)
    title = m.CharField(max_length=2000)
    closing_time = m.TimeField(blank=True, null=True)
    department = m.CharField(max_length=600)
    city = field()
    category = field()
    reference = field()
    published = m.DateField(default=localdate)
    deadline = m.DateField()
    value = money("Estimated value (PKR)")
    security = money("Bid security")
    source = m.URLField(blank=True)
    requirements = m.TextField(blank=True)
    cancelled = m.BooleanField(default=False)
    revision = m.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            m.UniqueConstraint(fields=["vendor", "reference"], name="ref_vendor"),
            m.UniqueConstraint(
                fields=["reference"], condition=m.Q(vendor=None), name="public_ref"
            ),
        ]

    def __str__(self):
        return self.title

    @property
    def days(self):
        return (self.deadline - localdate()).days

    @property
    def expired(self):
        return self.days < 0 or bool(
            self.days == 0
            and self.closing_time
            and self.closing_time <= localtime().time()
        )

    @property
    def status(self):
        return (
            "Cancelled"
            if self.cancelled
            else "Closed"
            if self.expired
            else "Closing soon"
            if self.days <= 7
            else "Open"
        )


class Saved(Owned):
    tender = fk(Tender)

    class Meta:
        constraints = [m.UniqueConstraint(fields=["vendor", "tender"], name="one_save")]


class Bid(Owned):
    item_name = field("Primary item", blank=True)
    extra_lines = m.TextField(
        "Additional BOQ items",
        blank=True,
        validators=[boq.validate],
        help_text="Optional CSV rows without headers. Each line takes description, unit, quantity, internal cost and offer per unit.",
    )
    declarations = m.TextField(blank=True)
    cover_letter = m.TextField(blank=True)
    minimum_margin = m.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True
    )

    @property
    def items(self):
        return [
            boq.Item(
                self.item_name or self.tender.title,
                "unit",
                self.quantity,
                self.purchase,
                self.sale,
            ),
            *boq.parse(self.extra_lines),
        ]

    fingerprint = field(blank=True, editable=False)
    tender = fk(Tender)
    quantity = m.PositiveIntegerField(default=1)
    purchase = money("Purchase per unit")
    sale = money("Offer per unit")
    transport = money("Freight & installation")
    labour = money("Labour & overhead")
    financing = money("Financing & guarantee fees")
    tax = money("Tax amount")
    other = money("Contingency")
    proposal = m.TextField()
    compliance = m.TextField("Mandatory requirements and evidence")
    approved = m.PositiveIntegerField(default=0)
    stage = field(default="Draft")
    receipt = field(blank=True)

    @property
    def revenue(self):
        return self.quantity * self.sale + sum(
            i.revenue for i in boq.parse(self.extra_lines)
        )

    @property
    def total(self):
        return (
            self.purchase * self.quantity
            + sum(i.cost * i.quantity for i in boq.parse(self.extra_lines))
            + self.transport
            + self.labour
            + self.financing
            + self.tax
            + self.other
        )

    @property
    def profit(self):
        return self.revenue - self.total

    @property
    def margin(self):
        return round(self.profit * 100 / self.revenue, 2) if self.revenue else None

    @property
    def valid(self):
        from .reports import approval_digest

        return (
            self.approved == self.tender.revision
            and not self.tender.cancelled
            and self.fingerprint == approval_digest(self)
        )

    @property
    def breakeven(self):
        return (
            round(
                (self.total - sum(i.revenue for i in boq.parse(self.extra_lines)))
                / D(self.quantity),
                2,
            )
            if self.quantity
            else None
        )


class Contract(Owned):
    dispatch = m.DateField(null=True, blank=True)
    invoice_due = m.DateField(null=True, blank=True)
    guarantee = m.DateField(null=True, blank=True)
    complete = m.BooleanField(default=False)
    estimated_profit = money("Estimated profit")
    title = field()
    order = field("Purchase order")
    deadline = m.DateField()
    invoice = field()
    value = money("Invoice amount")
    paid = money("Received")
    cost = money("Actual expenses")
    warranty = m.DateField(null=True, blank=True)
    notes = m.TextField(blank=True)

    @property
    def due(self):
        return self.value - self.paid

    @property
    def profit(self):
        return self.value - self.cost


class Document(Owned):
    name = field()
    category = field()
    expiry = m.DateField(blank=True, null=True)
    data = m.BinaryField()
    digest = field()
    created = m.DateTimeField(auto_now_add=True)


class Event(Owned):
    actor = field()
    action = field()
    created = m.DateTimeField(auto_now_add=True)


class History(Owned):
    kind = field()
    target = m.PositiveIntegerField()
    payload = m.JSONField()
    created = m.DateTimeField(auto_now_add=True)


class Source(m.Model):
    portal = m.CharField(max_length=3, null=True, unique=True, editable=False)
    cursor = m.PositiveIntegerField(default=3, editable=False)
    retry_after = m.DateTimeField(null=True, editable=False)

    @property
    def next_due(self):
        from datetime import timedelta

        if not self.checked:
            return self.retry_after
        due = self.checked + timedelta(
            minutes=max(15 if self.portal else 1, self.interval)
        )
        return max(due, self.retry_after) if self.retry_after else due

    @property
    def stale(self):
        from datetime import timedelta

        from django.utils.timezone import now

        return not self.success or now() - self.success > timedelta(
            minutes=2 * max(15 if self.portal else 1, self.interval)
        )

    name = field(unique=True)
    policy = field("Permission reference")
    enabled = m.BooleanField(default=False)
    interval = m.PositiveIntegerField(default=15)
    checked = m.DateTimeField(null=True, editable=False)
    success = m.DateTimeField(null=True, editable=False)
    error = field(blank=True, editable=False)

    def __str__(self):
        return self.name


class Evidence(m.Model):
    tender = fk(Tender)
    revision = m.PositiveIntegerField()
    digest = field()
    pages = m.JSONField()
    findings = m.JSONField(default=list)
    provider = field(blank=True)
    tokens = m.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["tender", "revision", "digest", "provider"],
                name="one_extraction",
            )
        ]


class Delivery(m.Model):
    member = fk(Member)
    tender = fk(Tender)
    revision = m.PositiveIntegerField()
    kind = field()
    sent = m.DateTimeField(null=True)
    attempts = m.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["member", "tender", "revision", "kind"], name="one_alert"
            )
        ]


class Subscription(Owned):
    tier = field(
        choices=[(p, p) for p in ["Free", "Starter", "Professional", "Business"]]
    )
    starts = m.DateField(default=localdate)
    ends = m.DateField()
    status = field(
        choices=[(p, p) for p in ["Trial", "Active", "Cancelled", "Past due"]]
    )
    report_limit = m.PositiveIntegerField(default=5)

    def __str__(self):
        return f"{self.vendor} · {self.tier}"


class Charge(m.Model):
    payable: bool
    subscription = fk(Subscription)
    number = field(unique=True)
    amount = money("Amount PKR")
    due = m.DateField()
    paid_at = m.DateField(null=True, blank=True)
    channel = field(choices=[(p, p) for p in ["Bank", "JazzCash", "Easypaisa", "Card"]])
    transaction_ref = field(blank=True)


class Award(m.Model):
    reference = field(unique=True)
    department = field()
    category = field()
    published = m.DateField()
    title = field()
    value = money("Published award PKR")
    source = m.URLField()


class PortalRun(m.Model):
    source = fk(Source)
    started = m.DateTimeField()
    finished = m.DateTimeField(null=True)
    pages = m.PositiveIntegerField(default=0)
    added = m.PositiveIntegerField(default=0)
    changed = m.PositiveIntegerField(default=0)
    seen = m.PositiveIntegerField(default=0)
    skipped = m.PositiveIntegerField(default=0)
    error = field(blank=True)


WALLETS = [(name, name) for name in ("JazzCash", "Easypaisa")]


class ReceivingWallet(m.Model):
    png: str
    token: str
    channel = field(choices=WALLETS, unique=True)
    account_title = field()
    number = m.CharField(max_length=11)
    qr = m.BinaryField(editable=False)
    enabled = m.BooleanField(default=False)
    updated = m.DateTimeField(auto_now=True)

    def __str__(self):
        return self.channel


class Payment(m.Model):
    charge = fk(Charge)
    vendor = fk(Vendor)
    submitted_by = fk(User)
    channel = field(choices=WALLETS)
    method = field(choices=[("Manual", "Manual"), ("Gateway", "Gateway")])
    amount = money("Amount PKR")
    order_id = field(unique=True)
    receiver = field()
    transaction_id = m.CharField(max_length=64, blank=True)
    sender_last4 = m.CharField(max_length=4, blank=True)
    sent_on = m.DateField(null=True)
    status = field(
        choices=[
            (s, s) for s in ("Pending", "Processing", "Approved", "Rejected", "Failed")
        ]
    )
    created = m.DateTimeField(auto_now_add=True)
    reviewed_by = m.ForeignKey(
        User, null=True, on_delete=m.PROTECT, related_name="reviews"
    )
    decided = m.DateTimeField(null=True)
    note = field(blank=True)

    class Meta:
        ordering = ["-created"]
        constraints = [
            m.UniqueConstraint(
                fields=["charge"],
                condition=m.Q(status__in=["Pending", "Processing", "Approved"]),
                name="one_open_or_paid_attempt",
            ),
            m.UniqueConstraint(
                fields=["channel", "transaction_id"],
                condition=m.Q(status="Approved"),
                name="wallet_receipt_once",
            ),
            m.CheckConstraint(condition=m.Q(amount__gt=0), name="payment_positive"),
        ]

    def __str__(self):
        return self.order_id
