# Implemented interface

This release is session-based. Authenticate with the HTML form at /login/ and send the session cookie. State changes use POST with a valid Django CSRF token. Unauthenticated application requests redirect to login outside demonstration mode. Restricted roles receive 403. Scoped object lookups return 404 for foreign identifiers.

| Route | Method | Behaviour |
|---|---|---|
| /billing/ | GET, POST | Vendor Admin invoice selection and QR transfer claims |
| /billing/gateway/start/ | POST | Explicitly enabled HTTPS merchant checkout with signed invoice quote |
| /admin/desk/payment/{id}/review/ | GET, POST | Independent superuser verifies an incoming credit or rejects the request |
| /api/ | GET | JSON results array of up to 100 visible records ordered by latest publication and ID. Fields include id, title, published, deadline, closing_time, reference, revision, origin__name and source. |
| /tenders/ and /saved/ | GET | HTML with portal (FED, PB, KP, BA, SB, SP or SD for the closed archive), q, city, category, state, sort, p and optional advanced fields |
| /tenders/export/ | GET | Filtered CSV |
| /tenders/{id}/ | GET, POST | Detail and bookmark toggle |
| /tenders/{id}/report/ | POST | Snapshot subject to plan allowance |
| /reports/{id}/ | GET | Scoped printable report |
| /products/import/ | POST | Multipart file field for CSV or XLSX |
| /bids/{id}/ | GET, POST | Review and approval with digest and revision, or manual receipt entry |
| /bids/{id}/export/ | GET | Validated DOCX and XLSX package |
| /vault/{id}/ | GET | Authorized encrypted record download |
| /contracts/{id}/invoice/ | GET | Printable invoice |

The form endpoints are for first-party use. No public token API, third-party webhook endpoint or compatibility guarantee is offered yet.
