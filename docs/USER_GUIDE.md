# Vendor guide

1. Under Settings, complete the company and personal profiles. Turn on two-factor authentication using the setup key and a fresh six-digit code. Securely retain the authenticator. Self-service recovery codes are pending.
2. In Products, enter individual items or import a CSV or XLSX file. The first row contains name,sku,category,stock,cost,price in that order. Use unique SKUs, whole stock counts and decimal prices. Limit each import to 500 rows and 5 MB. A validation error rejects the batch. Edit a product to see prior prices.
3. Open Tender explorer. Search by buyer, reference or title and refine by location, category, value and dates. Bookmark an opportunity to share it with your business. An authorized team member can enter a private tender. Use the [portal cards](PUBLIC_PORTALS.md) to browse indexed open notices.
4. Review the official notice, latest amendments and exact time of closing. Some listings include a closing hour. When missing, verify it on the original notice. Zero-value defaults require confirmation. Generate a report and print it to PDF. The report preserves its revision. Catalogue scores use category and keyword overlap. Treat every suggestion as provisional.
5. Choose Prepare bid. Enter the primary line and optional additional BOQ rows. For example, a training row of “Valve,box,3,10,15” means three boxes costing 10 each and offered for 15 each. Provide actual monetary tax, freight and financing amounts. Security deposits are separate cash requirements. Save another draft for the same notice to compare scenarios. Check profit and the minimum margin before approval.
6. A Vendor Admin reviews the exact contents and approves export. The ZIP contains DOCX and XLSX. Print the customer version to PDF and inspect it. Editing the draft or changing the underlying notice requires another approval. The portal workflow remains manual. Log in directly with the authority, confirm the official submission and record the receipt yourself. A recorded reference is unverified.
7. In Contracts, record orders, dispatch, dates, invoices, actual costs and cumulative receipts. Print the invoice separately from internal costs. Update payments manually.
8. Use the vault only with synthetic files during testing. Production uploads fail closed without the configured scanner. Do not put real confidential records into this development release.

## Subscription payments

Vendor administrators can open Billing, select an unpaid invoice and choose an enabled wallet. Match the recipient and exact amount, pay once, then submit the receipt details for review. Check payment history before retrying. [Wallet guide](WALLET_PAYMENTS.md)
