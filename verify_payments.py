"""Run with python manage.py test verify_payments against the disposable test DB."""

import os

from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client, override_settings
from playwright.sync_api import sync_playwright

from desk.models import ReceivingWallet
from desk.test_payments import BACKEND, fixture, sample_png


@override_settings(
    DEMO=False,
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
    SECURE_SSL_REDIRECT=False,
)
class VerifyCheckout(StaticLiveServerTestCase):
    def test_checkout(self):
        member, invoice = fixture()
        reviewer = User.objects.create(
            username="reviewer", is_staff=True, is_superuser=True
        )
        for name in ("JazzCash", "Easypaisa"):
            ReceivingWallet.objects.create(
                channel=name,
                number="03000000000",
                account_title="Sample only · Do not pay",
                enabled=True,
                qr=sample_png(),
            )
        cookies = {}
        for u in (member.user, reviewer):
            client = Client()
            client.force_login(u, backend=BACKEND)
            cookies[u.pk] = client.cookies["sessionid"].value
        with sync_playwright() as api:
            b = api.chromium.launch(
                executable_path=os.getenv("CHROMIUM", "/usr/bin/chromium")
            )

            def session(user):
                context = b.new_context()
                context.add_cookies(
                    [
                        dict(
                            name="sessionid",
                            value=cookies[user.pk],
                            url=self.live_server_url,
                        )
                    ]
                )
                context.set_default_timeout(6000)
                return context.new_page()

            buyer = session(member.user)
            buyer.goto(self.live_server_url + "/billing/")
            buyer.get_by_text("Pay invoice").click()
            for width, method in ((390, "Easypaisa"), (1360, "JazzCash")):
                buyer.set_viewport_size({"width": width, "height": 980})
                buyer.locator(".wallet-link").filter(has_text=method).click()
                buyer.locator(".pay-recipient img").wait_for()
                self.assertTrue(
                    buyer.locator(".pay-recipient img").evaluate(
                        "img=>img.naturalWidth>0"
                    )
                )
                self.assertTrue(
                    buyer.evaluate("document.documentElement.scrollWidth<=innerWidth")
                )
                buyer.screenshot(path=f"docs/checkout-{width}.png", full_page=True)
            buyer.get_by_label("Transaction ID").fill("AB12345")
            buyer.get_by_label("Last 4 digits").fill("5555")
            buyer.get_by_text("Submit for verification").click()
            buyer.get_by_text("Pending", exact=True).wait_for()
            admin = session(reviewer)
            admin.goto(self.live_server_url + "/admin/desk/payment/")
            admin.get_by_role("link", name="Review", exact=True).click()
            admin.get_by_label("Received amount").fill("1250.75")
            admin.get_by_label("Transaction ID from").fill("AB12345")
            admin.get_by_role("checkbox").check()
            admin.get_by_text("Confirm credit and mark paid").click()
            admin.get_by_text("Payment decision saved.").wait_for()
            buyer.reload()
            buyer.get_by_text("Approved", exact=True).wait_for()
            b.close()
        invoice.refresh_from_db()
        self.assertIsNotNone(invoice.paid_at)
