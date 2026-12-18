"""Opt-in mobile-wallet purchases. Never accept a browser success page as payment."""

import base64
import hashlib
import hmac
import json
import logging
import os
import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation

import httpx
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.db import IntegrityError
from django.shortcuts import get_object_or_404, redirect
from django.utils.timezone import localtime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import WALLETS, Member, Payment
from .payments import check_access, decide, reserve

JAZZ = "JazzCash"
EASY = "Easypaisa"


def config(channel, *, sandbox=False):
    if ((settings.DEMO or settings.DEBUG) and not sandbox) or channel not in dict(
        WALLETS
    ):
        return None
    try:
        source = "GATEWAY_SANDBOX_JSON" if sandbox else "GATEWAYS_JSON"
        c = json.loads(os.environ.get(source, "{}"))[channel]
        if sandbox and c.get("live_confirmed"):
            return None
        if not sandbox and c.get("live_confirmed") is not True:
            return None
        fields = (
            ["merchant", "password", "salt"]
            if channel == JAZZ
            else [
                "merchant",
                "username",
                "password",
                "account",
                "private_key",
                "provider_key",
            ]
        )
        if any(not isinstance(c[k], str) or not c[k].strip() for k in fields):
            return None
        if channel == EASY:
            private = serialization.load_pem_private_key(
                c["private_key"].encode(), password=None
            )
            public = serialization.load_pem_public_key(c["provider_key"].encode())
            if (
                not isinstance(private, rsa.RSAPrivateKey)
                or not isinstance(public, rsa.RSAPublicKey)
                or private.key_size != 2048
                or public.key_size != 2048
            ):
                return None
            c.update(private=private, public=public)
        return c
    except (ValueError, KeyError, TypeError, AttributeError, UnsupportedAlgorithm):
        return None


def available():
    result = []
    for channel, _ in WALLETS:
        c = config(channel)
        if c:
            result.append(
                dict(channel=channel, key=channel + "Online", merchant=c["merchant"])
            )
    return result


def compact(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()


def unique_pairs(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError
    return dict(pairs)


def post(url, body, headers):
    # These endpoints are fixed. No merchant secret goes to the browser.
    with httpx.stream(
        "POST",
        url,
        headers={"Content-Type": "application/json", **headers},
        content=compact(body),
        timeout=25,
        follow_redirects=False,
    ) as r:
        r.raise_for_status()
        buf = bytearray()
        for chunk in r.iter_bytes():
            buf.extend(chunk)
            if len(buf) > 65000:
                raise ValueError
    result = json.loads(buf, object_pairs_hook=unique_pairs)
    if not isinstance(result, dict):
        raise ValueError
    return result


def easy_request(c, p, mobile=None, email=None, *, sandbox=False):
    payload = dict(orderId=p.order_id, storeId=c["merchant"])
    if mobile:
        endpoint = "initiate-ma-transaction"
        payload.update(
            transactionAmount=str(p.amount),
            transactionType="MA",
            mobileAccountNo=mobile,
            emailAddress=email,
        )
    else:
        endpoint = "inquire-transaction"
        payload.update(accountNum=c["account"])
    signature = c["private"].sign(compact(payload), padding.PKCS1v15(), hashes.SHA256())
    credentials = base64.b64encode(
        (c["username"] + ":" + c["password"]).encode()
    ).decode()
    host = "easypaystg.easypaisa.com.pk" if sandbox else "easypay.easypaisa.com.pk"
    out = post(
        f"https://{host}/easypay-service/rest/v5/" + endpoint,
        dict(request=payload, signature=base64.b64encode(signature).decode()),
        {"Credentials": credentials},
    )
    result = out["response"]
    c["public"].verify(
        base64.b64decode(out["signature"], validate=True),
        compact(result),
        padding.PKCS1v15(),
        hashes.SHA256(),
    )
    if result["orderId"] != p.order_id or str(result["storeId"]) != c["merchant"]:
        raise ValueError
    return result


def jazz_hash(fields, salt):
    pieces = [salt] + [
        str(fields[k])
        for k in sorted(fields)
        if k.startswith("pp") and k != "pp_SecureHash" and fields[k] not in ("", None)
    ]
    return (
        hmac.new(salt.encode(), "&".join(pieces).encode(), hashlib.sha256)
        .hexdigest()
        .upper()
    )


def jazz_request(c, p, mobile=None, *, sandbox=False):
    fields = dict(
        pp_MerchantID=c["merchant"], pp_Password=c["password"], pp_TxnRefNo=p.order_id
    )
    endpoint = "PaymentInquiry/Inquire"
    if mobile:
        endpoint = "2.0/Purchase/DoMWalletTransaction"
        stamp = localtime()
        fields.update(
            pp_Language="EN",
            pp_Amount=str(int(p.amount * 100)),
            pp_TxnCurrency="PKR",
            pp_MobileNumber=mobile,
            pp_TxnDateTime=stamp.strftime("%Y%m%d%H%M%S"),
            pp_TxnExpiryDateTime=(stamp + timedelta(minutes=15)).strftime(
                "%Y%m%d%H%M%S"
            ),
            pp_BillReference=p.order_id,
            pp_Description="BidAtlas subscription",
        )
    fields["pp_SecureHash"] = jazz_hash(fields, c["salt"])
    host = "sandbox.jazzcash.com.pk" if sandbox else "payments.jazzcash.com.pk"
    result = post(f"https://{host}/ApplicationAPI/API/" + endpoint, fields, {})
    if not hmac.compare_digest(
        jazz_hash(result, c["salt"]), result["pp_SecureHash"].upper()
    ):
        raise ValueError
    if result["pp_TxnRefNo"] != p.order_id or result["pp_MerchantID"] != c["merchant"]:
        raise ValueError
    return result


def inquire(p, c):
    if p.method != "Gateway" or p.status != "Processing" or c["merchant"] != p.receiver:
        return
    if p.channel == EASY:
        result = easy_request(c, p)
        if (
            result["responseCode"] != "0000"
            or result["transactionStatus"] != "PAID"
            or result["accountNum"] != c["account"]
            or result["paymentMode"] != "MA"
            or result.get("currency", "PKR") != "PKR"
        ):
            return
        amount = Decimal(str(result["transactionAmount"]))
        reference = result.get("transactionId") or p.transaction_id
    else:
        result = jazz_request(c, p)
        if (
            result["pp_ResponseCode"] != "000"
            or result["pp_PaymentResponseCode"] != "000"
            or result["pp_TxnCurrency"] != "PKR"
        ):
            return
        amount = Decimal(str(result["pp_Amount"])) / 100
        reference = result["pp_RetreivalReferenceNo"]
    if not reference or (p.transaction_id and p.transaction_id != str(reference)):
        return
    decide(p.pk, True, reference=str(reference), amount=amount)


def reconcile(payment, mobile=None, email=None):
    c = config(payment.channel)
    if (
        not c
        or c["merchant"] != payment.receiver
        or payment.status != "Processing"
        or payment.method != "Gateway"
    ):
        return
    try:
        if mobile:
            if payment.channel == EASY:
                reply = easy_request(c, payment, mobile, email)
                if reply.get("responseCode") in {
                    "0013",
                    "0014",
                    "0002",
                    "0005",
                    "0006",
                    "0007",
                    "0008",
                }:
                    decide(
                        payment.pk,
                        False,
                        note="Wallet request declined. Check your account before retrying.",
                    )
                    return
                ref = str(reply.get("transactionId", ""))
                if reply.get("responseCode") == "0000" and re.fullmatch(
                    "[a-zA-Z0-9-]{5,64}", ref
                ):
                    Payment.objects.filter(pk=payment.pk, status="Processing").update(
                        transaction_id=ref
                    )
                    payment.transaction_id = ref
            else:
                jazz_request(c, payment, mobile)
        inquire(payment, c)
    except (
        InvalidSignature,
        httpx.HTTPError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        InvalidOperation,
        IntegrityError,
    ):
        # No purchase retries on timeout. Only a later status lookup can settle it.
        logging.warning("Unconfirmed wallet request %s", payment.order_id)


@login_required
@never_cache
@require_POST
def start(request):
    member = get_object_or_404(Member, user=request.user)
    check_access(member)
    data = request.POST
    channel = data.get("channel", "")
    c = config(channel)
    mobile = data.get("mobile", "")
    if (
        not c
        or not request.is_secure()
        or not re.fullmatch("03[0-9]{9}", mobile)
        or (channel == EASY and not request.user.email)
    ):
        messages.error(
            request,
            "Mobile checkout unavailable. Check your wallet number and account settings.",
        )
        return redirect("/billing/")
    try:
        p = reserve(
            member,
            data.get("invoice"),
            channel,
            data.get("quote", ""),
            merchant=c["merchant"],
            sender_last4=mobile[-4:],
        )
    except (ValueError, IntegrityError, signing.BadSignature):
        messages.error(
            request, "Check your invoice and payment history before trying again."
        )
    else:
        reconcile(p, mobile, request.user.email)
        messages.info(
            request,
            "See payment history for the latest status. Approve only the matching request in your app.",
        )
    return redirect("/billing/")
