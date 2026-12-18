import base64
import json
import os
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

import httpx
import qrcode
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.utils.timezone import localdate

from .gateways import compact, jazz_hash, reconcile
from .models import Charge, Member, Payment, ReceivingWallet, Subscription, Vendor
from .payments import decide

BACKEND = "django.contrib.auth.backends.ModelBackend"


def sample_png():
    buf = BytesIO()
    qrcode.make("BidAtlas checkout test only - no payment").save(buf, format="PNG")
    return buf.getvalue()


def fixture():
    v = Vendor.objects.create(name="Sample vendor")
    u = User.objects.create(username="testvendor", email="test@example.org")
    m = Member.objects.create(user=u, role="Vendor Admin", vendor=v)
    s = Subscription.objects.create(
        vendor=v,
        status="Past due",
        tier="Professional",
        ends=localdate() + timedelta(days=30),
        report_limit=40,
    )
    c = Charge.objects.create(
        subscription=s,
        number="INV-TEST-01",
        amount=Decimal("1250.75"),
        due=localdate(),
        channel="Bank",
    )
    return m, c


@override_settings(DEMO=False)
class Payments(TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"GATEWAYS_JSON": ""})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.member, self.charge = fixture()
        self.client.force_login(self.member.user, backend=BACKEND)
        self.reviewer = User.objects.create(
            username="reviewer", is_staff=True, is_superuser=True
        )
        self.admin = Client()
        self.admin.force_login(self.reviewer, backend=BACKEND)
        self.wallet = ReceivingWallet.objects.create(
            channel="JazzCash",
            number="03000000000",
            qr=sample_png(),
            enabled=True,
            account_title="Test only",
        )

    def checkout(self, channel="JazzCash"):
        return self.client.get(
            "/billing/", {"invoice": self.charge.pk, "channel": channel}
        )

    def receipt(self):
        res = self.checkout()
        self.assertContains(res, "data:image/png;base64,")
        return dict(
            invoice=self.charge.pk,
            channel="JazzCash",
            quote=res.context["wallets"][0].token,
            transaction_id="ABC-12345",
            sender_last4="0102",
            sent_on=localdate().isoformat(),
            amount=1,
        )

    def test_wallet_admin(self):
        path = "/admin/desk/receivingwallet/add/"
        data = dict(
            channel="Easypaisa",
            account_title="Test QR",
            number="03000000001",
            checked="on",
            enabled="on",
        )
        bad = self.admin.post(
            path, dict(data, image=SimpleUploadedFile("qr.png", b"bad"))
        )
        self.assertContains(bad, "one readable QR")
        res = self.admin.post(
            path, dict(data, image=SimpleUploadedFile("qr.png", sample_png()))
        )
        self.assertEqual(res.status_code, 302)
        wallet = ReceivingWallet.objects.get(channel="Easypaisa")
        self.assertContains(self.checkout("Easypaisa"), "Test QR")
        self.assertContains(
            self.admin.get(f"/admin/desk/receivingwallet/{wallet.pk}/change/"),
            "Saved wallet QR",
        )

    def test_approval_and_replay(self):
        data = self.receipt()
        for i in range(2):
            self.client.post("/billing/", data)
        p = Payment.objects.get()
        self.assertEqual(p.amount, self.charge.amount)
        self.assertEqual(p.status, "Pending")
        self.assertIsNone(Charge.objects.get().paid_at)
        url = f"/admin/desk/payment/{p.pk}/review/"
        self.assertContains(self.admin.get(url), "ABC12345")
        review = dict(
            decision="approve", checked="on", amount="1250.75", reference="abc-12345"
        )
        for change in [dict(amount="1"), dict(reference="999999"), dict(checked="")]:
            self.admin.post(url, review | change)
            self.assertIsNone(Charge.objects.get().paid_at)
        self.assertEqual(self.admin.post(url, review).status_code, 302)
        self.assertEqual(Payment.objects.get().reviewed_by, self.reviewer)
        self.assertEqual(Charge.objects.get().paid_at, localdate())
        self.assertEqual(Subscription.objects.get().status, "Active")
        self.assertContains(self.client.get("/billing/"), "40 reports")
        with self.assertRaises(ValueError):
            decide(
                p.pk, True, actor=self.reviewer, reference="ABC12345", amount=p.amount
            )
        self.charge = Charge.objects.create(
            subscription=self.charge.subscription,
            number="SECOND",
            due=localdate(),
            channel="Bank",
            amount=200,
        )
        self.client.post("/billing/", self.receipt())
        self.assertEqual(Payment.objects.count(), 1)

    def test_rejection_retry_and_separation(self):
        self.client.post("/billing/", self.receipt())
        p = Payment.objects.get()
        self.member.user.is_superuser = True
        with self.assertRaises(PermissionDenied):
            decide(p.pk, True, actor=self.member.user)
        with self.assertRaises(ValueError):
            decide(p.pk, False, actor=self.reviewer)
        decide(p.pk, False, actor=self.reviewer, note="Check the receipt")
        self.assertContains(self.client.get("/billing/"), "Check the receipt")
        self.client.post("/billing/", self.receipt())
        self.assertEqual(Payment.objects.filter(status="Pending").count(), 1)
        self.assertIsNone(Charge.objects.get().paid_at)

    def test_stale_qr_and_amount(self):
        data = self.receipt()
        self.wallet.save()
        self.client.post("/billing/", data)
        data = self.receipt()
        Charge.objects.update(amount=3000)
        self.client.post("/billing/", data)
        self.wallet.enabled = False
        self.wallet.save()
        self.assertNotContains(self.checkout(), "data:image/png")
        self.assertFalse(Payment.objects.exists())

    def test_cross_vendor_and_roles(self):
        data = self.receipt()
        self.member.role = "Accountant"
        self.member.save()
        self.assertNotContains(self.checkout(), "INV-TEST")
        self.assertEqual(self.client.post("/billing/", data).status_code, 403)
        self.member.vendor = Vendor.objects.create(name="Other")
        self.member.role = "Vendor Admin"
        self.member.save()
        self.assertEqual(self.client.post("/billing/", data).status_code, 404)
        self.assertFalse(Payment.objects.exists())

    @patch("desk.gateways.post")
    def test_default_off(self, post):
        self.client.post(
            "/billing/gateway/start/",
            {"mobile": "03000000000", "channel": "JazzCash"},
            secure=True,
        )
        post.assert_not_called()
        self.assertFalse(Payment.objects.exists())

    def start(self, channel, c):
        os.environ["GATEWAYS_JSON"] = json.dumps(
            {channel: c | {"live_confirmed": True}}
        )
        page = self.checkout(channel + "Online")
        self.assertNotContains(page, c["password"])
        data = dict(
            channel=channel,
            invoice=self.charge.pk,
            quote=page.context["online"][0]["token"],
            mobile="03000000000",
        )
        for _ in range(2):
            self.client.post("/billing/gateway/start/", data, secure=True)
        return Payment.objects.get()

    @patch("desk.gateways.post")
    def test_jazz_signed_inquiry(self, post):
        def answer(url, body, headers):
            self.assertEqual(body["pp_SecureHash"], jazz_hash(body, "test-salt"))
            result = dict(
                pp_MerchantID="MERCHANT",
                pp_TxnRefNo=body["pp_TxnRefNo"],
                pp_ResponseCode="000",
                pp_PaymentResponseCode="000",
                pp_Amount="125075",
                pp_TxnCurrency="PKR",
                pp_RetreivalReferenceNo="99887766",
            )
            result["pp_SecureHash"] = jazz_hash(result, "test-salt")
            return result

        post.side_effect = answer
        p = self.start(
            "JazzCash",
            dict(merchant="MERCHANT", salt="test-salt", password="demo-password"),
        )
        self.assertEqual(post.call_count, 2)
        self.assertEqual(p.status, "Approved")
        self.assertEqual(p.transaction_id, "99887766")

    @patch("desk.gateways.post")
    def test_timeout_and_forgery_do_not_settle(self, post):
        post.side_effect = httpx.ReadTimeout("timeout")
        p = self.start(
            "JazzCash",
            dict(merchant="MERCHANT", salt="test-salt", password="demo-password"),
        )
        self.assertEqual(p.status, "Processing")
        self.assertEqual(post.call_count, 1)
        post.side_effect = None
        post.return_value = {"pp_SecureHash": "invalid", "pp_ResponseCode": "000"}
        reconcile(p)
        self.assertTrue(post.call_args.args[0].endswith("Inquire"))
        self.assertIsNone(Charge.objects.get().paid_at)

    @patch("desk.gateways.post")
    def test_easy_inquiry_amount_and_signature(self, post):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        public = (
            key.public_key()
            .public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            .decode()
        )
        amount = "1.00"

        def response(url, body, headers):
            req = body["request"]
            key.public_key().verify(
                base64.b64decode(body["signature"]),
                compact(req),
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
            reply = dict(orderId=req["orderId"], storeId="123", responseCode="0000")
            if "inquire" in url:
                reply.update(
                    accountNum="TEST",
                    transactionStatus="PAID",
                    transactionAmount=amount,
                    paymentMode="MA",
                )
            else:
                reply.update(transactionId="102030405")
            sig = key.sign(compact(reply), padding.PKCS1v15(), hashes.SHA256())
            return dict(response=reply, signature=base64.b64encode(sig).decode())

        post.side_effect = response
        p = self.start(
            "Easypaisa",
            dict(
                merchant="123",
                username="test",
                password="sample-pass",
                account="TEST",
                private_key=private,
                provider_key=public,
            ),
        )
        self.assertEqual(p.status, "Processing")
        self.assertIsNone(Charge.objects.get().paid_at)
        amount = "1250.75"
        reconcile(p)
        self.assertEqual(Payment.objects.get().status, "Approved")
        self.assertEqual(post.call_count, 3)

    @patch("desk.gateways.post")
    def test_sandbox_isolated_from_billing(self, post):
        from django.core.management import call_command

        os.environ["GATEWAY_SANDBOX_JSON"] = json.dumps(
            {"JazzCash": {"merchant": "TEST", "password": "test", "salt": "salt"}}
        )
        os.environ["TEST_WALLET_MOBILE"] = "03000000000"

        def reply(url, body, headers):
            self.assertTrue(url.startswith("https://sandbox.jazzcash.com.pk/"))
            result = dict(
                pp_ResponseCode="000",
                pp_MerchantID="TEST",
                pp_TxnRefNo=body["pp_TxnRefNo"],
            )
            result["pp_SecureHash"] = jazz_hash(result, "salt")
            return result

        post.side_effect = reply
        call_command("wallet_sandbox", "JazzCash", "--initiate")
        call_command(
            "wallet_sandbox",
            "JazzCash",
            "--inquire",
            post.call_args.args[1]["pp_TxnRefNo"],
        )
        self.assertEqual(post.call_count, 2)
        self.assertFalse(Payment.objects.exists())
        self.assertIsNone(Charge.objects.get().paid_at)

    def test_cancelled_plan_is_not_reactivated(self):
        self.client.post("/billing/", self.receipt())
        Subscription.objects.update(status="Cancelled")
        p = Payment.objects.get()
        decide(
            p.pk, True, actor=self.reviewer, reference=p.transaction_id, amount=p.amount
        )
        self.assertEqual(Subscription.objects.get().status, "Cancelled")
        self.assertContains(self.client.get("/billing/"), "Free plan")
