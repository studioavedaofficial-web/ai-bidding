# JazzCash and Easypaisa payments

[Desktop example](checkout-1360.png) · [Mobile example](checkout-390.png) · [Deployment guide](DEPLOYMENT_GUIDE.md)

The examples use fictitious details and a plain text test QR. Never send money to the example number. Both receiving wallets start unconfigured. Merchant processing is disabled. No real payment has been made during testing.

## Personal wallet setup

1. Confirm that each provider allows subscription receipts on the account and that the limits fit your use. If business receipts require a merchant account, leave that method disabled until approved.
2. In the wallet app, save its reusable **Receive money** QR. Crop to the code and its white margin. Keep PINs, OTPs, balances, ID documents and transaction history out of the image. Use PNG or JPEG up to 2 MB.
3. Sign in as the platform superuser. Go to **Admin → Receiving wallets → Add** at `/admin/desk/receivingwallet/add/`. Select JazzCash, enter the exact account title and 11-digit wallet number, and upload its QR. Save it disabled first.
4. Reopen the record. Scan the saved preview with a separate phone and inspect the destination without confirming a payment. Verify both name and number. Check the confirmation box and enable the wallet. Repeat for Easypaisa. The software checks image readability. Only the provider can confirm ownership and the destination.
5. Under **Subscriptions**, create the correct plan and dates for the vendor. Use **Past due** for a plan awaiting payment. Under **Charges**, issue the invoice with a unique number, positive PKR amount and due date. Leave the paid date and transaction reference blank. The channel on the charge is updated when payment is confirmed. No plan prices are preselected by this release.
6. A signed-in **Vendor Admin** can open **Billing → Pay invoice**, choose either enabled wallet, scan or save the QR and enter the exact invoice amount in the wallet app. The QR is static. The app may require manual amount entry. After paying, submit the transaction ID, date and sender mobile’s last four digits. No screenshot or PIN is needed. Demo sessions cannot submit payments.

## Approve or reject

Open **Admin → Payments → Pending → Review** at `/admin/desk/payment/`. Check the actual incoming wallet ledger against the captured receiver, sender digits, transfer date, transaction ID and exact PKR amount. Enter the ID and amount from the wallet and confirm the check. Only an independent superuser can approve. Never rely on a screenshot. Reject an unmatched claim with a reason the customer can read. Check possible credits before asking anyone to retry.

The invoice remains unpaid while a request is pending. Approval records the reviewer and reference, updates revenue and activates a qualifying Past due or Trial subscription when no other due charge remains. Plan dates are preserved. Cancelled and expired subscriptions stay inactive. Renewals need a new billing period and invoice. Customer history shows the latest 50 submissions. Receipt reuse across invoices is blocked per provider. A QR change invalidates old checkout forms. If someone already transferred, reconcile against the original account before resubmission.

## Merchant integration

The checkout server can initiate one mobile wallet request and verify its status using authenticated server-to-server inquiries. A browser redirect cannot mark an invoice paid. The Easypaisa mobile account client uses the RSA v5 request and inquiry formats in the [official integration guides](https://easypay.easypaisa.com.pk/easypay-merchant/faces/pg/site/IntegrationGuides.jsf). The [JazzCash gateway](https://www.jazzcash.com.pk/business/accept-payments/payment-gateway) adapter assumes mobile wallet v2 purchase, HMAC-SHA256, paisa units and payment inquiry. Its sandbox documentation returned HTTP 503 during development. Confirm these assumptions, including mandatory identity fields, response codes and signature field order, against your merchant contract. Both adapters passed simulated responses only. Provider compatibility, fees, settlement destination and timing remain unverified.

Keep secrets in your deployment secret manager. Each environment value below is a JSON object keyed by `JazzCash` and/or `Easypaisa`. Each provider has its own nested object. Omit providers that are not approved.

| Provider | Required string fields |
|---|---|
| JazzCash | `merchant` (merchant ID), `password`, `salt` (integrity salt) |
| Easypaisa | `merchant` (store ID), `account`, `username`, `password`, `private_key` (merchant RSA-2048 PEM), `provider_key` (provider public RSA-2048 PEM) |

### Sandbox

On an isolated installation, use `GATEWAY_SANDBOX_JSON` with sandbox-only credentials. Set `TEST_WALLET_MOBILE` and for Easypaisa `TEST_WALLET_EMAIL` to the provider’s test identity. Never set the live flag here. The following explicit commands send a PKR 1 test request to a sandbox and return the test order ID. Substitute that ID for TEST_ORDER. These commands do not write invoices or subscriptions.

```sh
python manage.py wallet_sandbox JazzCash --initiate
python manage.py wallet_sandbox JazzCash --inquire TEST_ORDER
python manage.py wallet_sandbox Easypaisa --initiate
python manage.py wallet_sandbox Easypaisa --inquire TEST_ORDER
```

Verify successful, rejected and delayed outcomes with each provider. Check signed inquiry contents and final amount against the provider ledger. Do not enable live payments if any contract, host, signature, status or amount mapping differs. No sandbox credentials are bundled.

### Production

After approval and successful provider tests, set `GATEWAYS_JSON` on the HTTPS web and combined worker services using production credentials. Add `"live_confirmed": true` inside each verified provider object. Set LOCAL=0 and DEMO=0. Rebuild both images, migrate and restart. Remove the provider entry to disable new requests, and reconcile outstanding requests before rotating credentials. Keep all keys outside the project, screenshots and chat.

A verified signed status, matching merchant, order, reference and amount are required for automatic approval. Unknown results stay Processing. The combined `worker` attempts status checks about every five minutes. The tender-only scheduler does not run them. The command `python manage.py reconcile_payments` queries open orders without resending a purchase. A provider outage or missing receipt may require manual provider investigation. Close an unresolved order as failed only after permanent failure is confirmed. Refunds, chargebacks, recurring debits and automatic renewals are outside this release.

## Local verification

Run `python manage.py test desk verify_payments` on a disposable database. The suite uses mocked provider traffic, generated keys and a text-only test QR. The browser check creates the sample images and tests checkout, verification and invoice status in separate sessions.
