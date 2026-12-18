import json
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

import pyotp
from django.contrib.auth.models import User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.forms.models import model_to_dict
from django.test import Client, TestCase, override_settings
from django.utils.timezone import localdate
from docx import Document as Word
from openpyxl import load_workbook

from .intelligence import analyze, evaluate
from .models import (
    Bid,
    Contract,
    Document,
    Evidence,
    Member,
    Product,
    Saved,
    Source,
    Tender,
    Vendor,
)
from .views import chart, signing_digest


@override_settings(DEMO=False)
class Flow(TestCase):
    def setUp(self):
        self.v = Vendor.objects.create(name="First")
        self.other = Vendor.objects.create(name="Second")
        self.u = User.objects.create_user(
            "a@example.org", "a@example.org", "A-long-sample-123!"
        )
        self.m = Member.objects.create(vendor=self.v, user=self.u, role="Vendor Admin")
        self.client.force_login(
            self.u, backend="django.contrib.auth.backends.ModelBackend"
        )
        self.t = Tender.objects.create(
            vendor=self.v,
            reference="X",
            title="Pumps",
            category="Water",
            department="Test",
            city="Lahore",
            deadline=localdate() + timedelta(days=2),
        )

    def test_registration(self):
        c = Client()
        password = "Best-long-sample-332!"
        response = c.post(
            "/register/",
            dict(
                company="Example",
                username="new@example.org",
                password1=password,
                password2=password,
            ),
        )
        self.assertEqual(response.status_code, 302)
        link = mail.outbox[0].body
        self.assertEqual(c.post(link).status_code, 302)
        self.assertEqual(c.post(link).status_code, 404)
        self.assertEqual(
            c.post(
                "/login/", dict(username="new@example.org", password=password)
            ).status_code,
            302,
        )
        self.assertEqual(c.get("/").status_code, 200)
        c.post("/accounts/logout/")
        self.assertEqual(c.get("/").status_code, 302)

    def test_recovery(self):
        c = Client()
        c.post("/accounts/password_reset/", {"email": self.u.email})
        link = next(x for x in mail.outbox[0].body.splitlines() if x.startswith("http"))
        url = c.get(link)["Location"]
        pw = "Fresh-password-312!"
        self.assertEqual(
            c.post(url, dict(new_password1=pw, new_password2=pw)).status_code, 302
        )
        self.assertEqual(self.client.get("/").status_code, 302)
        self.assertNotContains(c.get(link), "new_password1")

    def test_mfa(self):
        self.client.get("/security/")
        code = pyotp.TOTP(self.client.session["seed"]).now()
        self.client.post("/security/", {"code": code})
        self.m.refresh_from_db()
        self.assertTrue(self.m.factor)
        c = Client()
        self.assertEqual(
            c.post(
                "/accounts/login/",
                dict(
                    username=self.u.username, password="A-long-sample-123!", code=code
                ),
            ).status_code,
            200,
        )
        self.assertEqual(c.get("/").status_code, 302)

    def test_csrf(self):
        c = Client(enforce_csrf_checks=True)
        self.assertEqual(c.post("/login/", {}).status_code, 403)

    def test_roles(self):
        for role, denied in [
            ("Vendor Employee", "bids"),
            ("Accountant", "products/new"),
            ("Tender Manager", "vault"),
        ]:
            self.m.role = role
            self.m.save()
            self.assertEqual(self.client.get("/" + denied + "/").status_code, 403)

    def test_isolation(self):
        self.m.vendor = self.other
        self.m.save()
        for url in ["/tenders/", "/api/", "/tenders/export/"]:
            self.assertNotContains(self.client.get(url), "Pumps")
        self.assertEqual(self.client.post(f"/tenders/{self.t.pk}/").status_code, 404)
        self.assertEqual(
            self.client.get(f"/tenders/{self.t.pk}/edit/").status_code, 404
        )
        self.assertFalse(Saved.objects.exists())

    def test_chart(self):
        self.t.pk = None
        self.t.reference = "Y"
        self.t.save()
        self.assertEqual(chart(Tender.objects.order_by("id"), 7)["ticks"][-1][3], 2)

    @override_settings(DEBUG=True)
    def test_catalogue(self):
        def upload(data):
            return self.client.post(
                "/products/import/",
                {
                    "file": SimpleUploadedFile(
                        "test.csv", b"name,sku,category,stock,cost,price\n" + data
                    )
                },
            )

        self.assertEqual(upload(b"Pump,A,Water,1,4,5").status_code, 302)
        self.assertEqual(
            upload(b"Pump,B,Water,2,3,4\nPump,A,Water,1,4,5").status_code, 200
        )
        self.assertEqual(Product.objects.count(), 1)

    def test_eligibility(self):
        self.v.turnover = 2
        self.t.minimum_turnover = 5
        self.assertEqual(evaluate(self.t, self.v)["outcome"], "No bid")

    def test_bid(self):
        offer = Bid(
            tender=self.t,
            vendor=self.v,
            quantity=3,
            purchase=20,
            sale=35,
            tax=5,
            transport=4,
            proposal="A",
            compliance="B",
        )
        data = model_to_dict(offer, exclude=["id", "vendor", "minimum_margin"])
        response = self.client.post("/bids/new/", data)
        self.assertEqual(response.status_code, 302)
        b = Bid.objects.get()
        self.assertEqual(b.profit, 36)
        self.assertEqual(b.breakeven, 23)
        url = f"/bids/{b.pk}/"
        self.assertEqual(self.client.get(url + "export/").status_code, 403)
        check = {"approve": "yes", "version": "1", "digest": signing_digest(b)}
        self.client.post(url, check)
        z = ZipFile(BytesIO(self.client.get(url + "export/").content))
        self.assertEqual(
            load_workbook(BytesIO(z.read("offer.xlsx"))).active["C2"].value, 105
        )
        self.assertNotIn(
            "purchase", str(Word(BytesIO(z.read("proposal.docx"))).paragraphs)
        )
        self.t.revision += 1
        self.t.save()
        self.assertEqual(self.client.get(url + "export/").status_code, 403)
        self.assertEqual(self.client.post(url, check).status_code, 409)

    def test_zero(self):
        self.assertIsNone(Bid().margin)

    def test_contract(self):
        self.assertEqual(Contract(value=100, paid=25).due, 75)

    @override_settings(DEBUG=True)
    def test_files(self):
        data = b"%PDF-1.4\ntest"
        self.client.post(
            "/vault/new/",
            {
                "name": "A",
                "category": "B",
                "file": SimpleUploadedFile("example.pdf", data),
            },
        )
        d = Document.objects.get()
        self.assertNotEqual(bytes(d.data), data)
        self.assertEqual(self.client.get(f"/vault/{d.pk}/").content, data)
        self.m.vendor = self.other
        self.m.save()
        self.assertEqual(self.client.get(f"/vault/{d.pk}/").status_code, 404)

    def test_alert(self):
        Saved.objects.create(vendor=self.v, tender=self.t)
        call_command("notify")
        self.assertFalse(mail.outbox)
        self.m.email_alerts = True
        self.m.save()
        for _ in range(2):
            call_command("notify")
        self.assertEqual(len(mail.outbox), 1)

    def test_scan(self):
        source = Source.objects.create(name="Test", enabled=True, policy="fixture")
        with TemporaryDirectory() as name:
            folder = Path(name)
            f = folder / f"{source.pk}.json"
            row = model_to_dict(self.t)
            row["source"] = "https://example.org"
            for i, title in enumerate(["A", "A", "B"]):
                row["title"] = title
                f.write_text(json.dumps([row], default=str))
                Source.objects.update(checked=None)
                call_command("scan", folder)
                self.assertEqual(
                    Tender.objects.get(origin=source).revision, 1 if i < 2 else 2
                )
            word = Word()
            word.add_paragraph("test clause")
            path = folder / "test.docx"
            word.save(str(path))
            call_command("extract", f"{source.pk}-X", path)
            self.assertEqual(Evidence.objects.get().pages["Paragraph 1"], "test clause")

    @patch.dict("os.environ", OPENAI_API_KEY="local-test")
    @patch("desk.intelligence.httpx.post")
    def test_ai(self, http):
        http.return_value.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            [{"kind": "security", "locator": "p", "quote": "invented"}]
                        )
                    }
                }
            ],
            "usage": {"total_tokens": 1},
        }
        with self.assertRaises(ValueError):
            analyze({"p": "test"}, "openai", "mock")

    def test_report(self):
        from .models import History

        path = f"/tenders/{self.t.pk}/report/"
        for _ in range(6):
            self.client.post(path)
        self.assertEqual(History.objects.count(), 5)
        report = History.objects.first()
        assert report
        self.assertEqual(len(report.payload["sections"]), 17)
        self.assertContains(self.client.get(f"/reports/{report.pk}/"), "Manual review")
        self.m.vendor = self.other
        self.m.save()
        self.assertEqual(self.client.get(f"/reports/{report.pk}/").status_code, 404)

    def test_trial(self):
        from .models import Subscription

        sub = Subscription.objects.create(
            vendor=self.v,
            status="Trial",
            tier="Business",
            ends=localdate(),
            report_limit=11,
        )
        self.assertContains(self.client.get("/billing/"), "11 reports")
        sub.status = "Cancelled"
        sub.save()
        self.assertContains(self.client.get("/billing/"), "Free plan")

    def test_search(self):
        self.assertContains(self.client.get("/tenders/?city=Lahore"), "Pumps")
        self.assertNotContains(self.client.get("/tenders/?value__gte=4"), "Pumps")
        self.assertContains(
            self.client.get("/tenders/?value__gte=invalid"), "Enter a number"
        )

    def test_profile(self):
        self.client.post("/profile/", {"first_name": "Example", "last_name": "Vendor"})
        self.u.refresh_from_db()
        self.assertEqual(self.u.first_name, "Example")

    def test_encrypted_file_fail_closed(self):
        from .scanning import clean_blob

        with patch.dict("os.environ", CLAMD_SOCKET="/tmp/nonexistent-scan.sock"):
            self.assertFalse(clean_blob(b"sample"))

    @override_settings(DEBUG=True)
    def test_excel(self):
        from openpyxl import Workbook

        book = Workbook()
        book.active.append(["name", "sku", "category", "stock", "cost", "price"])
        book.active.append(["Valve", "V01", "Water", 10, 40, 50])
        buf = BytesIO()
        book.save(buf)
        self.client.post(
            "/products/import/",
            {"file": SimpleUploadedFile("catalogue.xlsx", buf.getvalue())},
        )
        self.assertEqual(Product.objects.get().sku, "V01")

    def test_invoice(self):
        contract = Contract.objects.create(
            vendor=self.v,
            title="Example",
            order="A",
            deadline=localdate(),
            invoice="B",
            value=400,
            paid=200,
            cost=100,
        )
        self.assertContains(
            self.client.get(f"/contracts/{contract.pk}/invoice/"), "Balance PKR 200"
        )
        self.m.vendor = self.other
        self.m.save()
        self.assertEqual(
            self.client.get(f"/contracts/{contract.pk}/invoice/").status_code, 404
        )

    def test_negative_margin(self):
        b = Bid(quantity=10, purchase=20, sale=10)
        self.assertEqual(b.margin, -100)

    def test_scanner_retry(self):
        source = Source.objects.create(name="Failure", enabled=True, policy="fixture")
        with TemporaryDirectory() as name:
            call_command("scan", Path(name))
            source.refresh_from_db()
            self.assertIsNone(source.success)
            self.assertTrue(source.error)
            (Path(name) / f"{source.pk}.json").write_text("[]")
            call_command("scan", Path(name))
            source.refresh_from_db()
            self.assertIsNone(source.success)

    def test_boq(self):
        from django.core.exceptions import ValidationError

        from .boq import parse

        b = Bid(
            tender=self.t,
            quantity=2,
            purchase=20,
            sale=25,
            extra_lines="Valve,box,3,10,15",
        )
        self.assertEqual(b.profit, 25)
        self.assertEqual(b.revenue, 95)
        self.assertEqual(b.breakeven, 12.5)
        with self.assertRaises(ValidationError):
            parse("Valve,box,-1,10,15")

    def test_operations(self):
        self.assertEqual(self.client.get("/operations/").status_code, 302)
        self.u.is_staff = True
        self.u.save()
        self.assertEqual(self.client.get("/operations/").status_code, 403)
        self.u.is_superuser = True
        self.u.save()
        self.assertContains(self.client.get("/admin/"), "Open operations")
        self.assertContains(self.client.get("/operations/"), "Registered vendors")
        self.assertNotContains(self.client.get("/operations/"), "Pumps")

    def test_approval_contents(self):
        b = Bid.objects.create(
            tender=self.t,
            vendor=self.v,
            sale=15,
            proposal="Draft",
            compliance="Evidence",
        )
        b.fingerprint = signing_digest(b)
        b.approved = 1
        self.assertTrue(b.valid)
        self.v.name = "Changed company"
        self.assertFalse(b.valid)
