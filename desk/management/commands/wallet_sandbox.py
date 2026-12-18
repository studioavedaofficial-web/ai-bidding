"""Merchant onboarding smoke test with sandbox credentials, no invoice writes."""

import os
import re
import secrets
from decimal import Decimal
from types import SimpleNamespace

from django.core.management import BaseCommand, CommandError
from django.utils.timezone import localtime

from desk.gateways import EASY, JAZZ, config, easy_request, jazz_request


class Command(BaseCommand):
    help = "Send a PKR 1 sandbox test to a provider-issued test wallet, or inquire about an existing test order."

    def add_arguments(self, parser):
        parser.add_argument("channel", choices=[EASY, JAZZ])
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--initiate", action="store_true")
        group.add_argument("--inquire", metavar="TEST_ORDER")

    def handle(self, channel, initiate, inquire, **options):
        credentials = config(channel, sandbox=True)
        if not credentials:
            raise CommandError(
                "Set GATEWAY_SANDBOX_JSON with sandbox credentials only."
            )
        mobile = os.getenv("TEST_WALLET_MOBILE") if initiate else None
        email = os.getenv("TEST_WALLET_EMAIL") if initiate else None
        if initiate and (
            not re.fullmatch("03[0-9]{9}", mobile or "")
            or (channel == EASY and not email)
        ):
            raise CommandError("Set provider test wallet details first.")
        order = (
            inquire
            or localtime().strftime("T%y%m%d%H%M%S") + secrets.token_hex(4).upper()
        )
        if not re.fullmatch("T[A-Z0-9]{20}", order):
            raise CommandError("Invalid test order.")
        test = SimpleNamespace(order_id=order, amount=Decimal("1.00"))
        self.stdout.write(f"Sandbox order {order}")
        try:
            if channel == EASY:
                result = easy_request(credentials, test, mobile, email, sandbox=True)
                code = result.get("responseCode")
                status = result.get("transactionStatus", "")
            else:
                result = jazz_request(credentials, test, mobile, sandbox=True)
                code = result.get("pp_ResponseCode")
                status = result.get("pp_PaymentResponseCode", "")
        except Exception:
            raise CommandError(
                "No verified sandbox response. Check the provider record before retrying."
            ) from None
        self.stdout.write(f"Verified sandbox response {code} {status}")
