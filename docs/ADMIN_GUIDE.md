# Operations guide

Create a dedicated staff identity with python manage.py createsuperuser. Use /admin/ and /operations/ for aggregate monitoring. Keep platform identities separate from business users. Do not grant vendor employees staff or superuser access.

- Register businesses through /register/. For additional employees, provision a non-staff user with an email as username and add one Member for the appropriate business. Assign Vendor Employee for products, Accountant for contracts and bids, Tender Manager for notices and bids, or Vendor Admin for full business control. Verify team membership externally. Only the admin can approve exports. Protect the last admin manually.
- Add public notices and awards only with verified publication and reuse rights. A Source requires a permission reference. The scanner checks enabled files on the source interval. Last success remains unchanged after failure. Disable the source when terms change.
- Use Subscriptions for trials, tier, dates, status and report allowance. The latest started record takes precedence. Expired or cancelled subscriptions revert to five reports per calendar month. Record charges and bank-confirmed receipts manually. A channel label never charges a customer. No bank or card secrets belong in these records.
- Review failed deliveries before resending. Limit admin identities and inspect the Django change log. Operational counts reflect the selected database, including sample tenants in development. Use a separate database for production.

See [wallet setup and review](WALLET_PAYMENTS.md) for QR transfers and merchant processing.
