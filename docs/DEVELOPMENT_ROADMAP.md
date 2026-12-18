# Delivery roadmap
> Historical Phase 0 proposal. See [current implementation and gaps](IMPLEMENTATION_STATUS.md) for the delivered build.

**Phase 0 review · All implementation phases pending**

Each row is a separate release decision. Apply the [testing strategy](TESTING_STRATEGY.md), update the [status report](IMPLEMENTATION_STATUS.md) and stop for explicit owner approval after each phase. Preserve the uploaded master instruction as the detailed scope.

| Phase | Deliverable | Evidence required at the gate |
|---|---|---|
| 0 | Repository audit, architecture, data, risk and verification plans | Check inventory, document links and coverage |
| 1 | Application foundation with registration, verification, recovery, MFA, five roles, isolated vendors, dashboard, navigation, profile, settings and notification centre | Two businesses complete independent sessions. Denied access, reset replay and responsive behaviour verified. |
| 2 | Vendor digital twin with company credentials, catalogue, price history, inventory, bulk editing, Excel, CSV and assisted PDF import | Reconcile accepted and rejected rows, duplicates, invalid files, stock alerts and private media access |
| 3 | Central adapters for federal EPADS, Punjab, Sindh, KPK, Balochistan and departments | Record access policy per source. Test scheduling, backoff, deduplication, amendments and outage recovery on controlled sources. |
| 4 | Extraction for native and scanned PDFs, Word, Excel and complex BOQs | Compare dates, tables, securities and eligibility against annotated pages. Flag ambiguity and corruption. |
| 5 | Search, dashboard, saves, details, originals and amendment history | Check all filters, counts, stable sorting, pagination and device sizes. Identify unavailable downstream metrics. |
| 6 | Product matching, hard eligibility and bid recommendations | Test model mismatch, units, expired credentials, stock and missing evidence. No similarity override. |
| 7 | Email, WhatsApp, browser push and in-app alerts | Verify opt-outs, deadline changes, cancellation, retries and deduplication in sandboxes |
| 8 | Cited analysis reports with history, regeneration and PDF | Compare all 17 report sections to reviewed references. Reject unsupported claims. |
| 9 | Deterministic pricing scenarios and sourced historic prices | Reconcile margins, guarantees, tax, rounding, missing costs, currency and break-even against independent calculations |
| 10 | Encrypted vault, OCR, previews, versioning, reminders and document selection | Verify scanner failures, expiry, denied downloads, logging and version recovery |
| 11 | Editable BOQ, proposals, compliance matrix, declarations and package approvals | Reopen PDF, DOCX, XLSX and ZIP outputs. Verify totals, missing evidence and approval invalidation. |
| 12 | Authorized EPADS assistance or guided manual submission | Document permission before automation. Use synthetic sandbox bids only. Require official confirmation and handle unknown outcomes. |
| 13 | Public awards, trends, performance, calendar and forecasts | Reconcile sources, currencies and duplicates. Label estimates explicitly. |
| 14 | Contracts, orders, dispatch, warranties, guarantees, receivables and realized profit | Reconcile partial payments, overdue reminders, completion and estimated versus actual costs |
| 15 | Free, Starter, Professional and Business entitlements, trials and billing | Verify concurrent limits, failed renewals, cancellations and duplicate events. Gate JazzCash, Easypaisa, bank and card activation separately. |
| 16 | Operations console, source health, provider costs, categories, support and suspensions | Reconcile metrics to ledgers. Confirm restricted administration and audit coverage. |
| 17 | Production readiness and handover | Full regression, security, load, accessibility, migration, restore and rollback drills. Deliver README, user, admin, API, deployment, security and integration guides. |

## Decisions before implementation

Confirm the supplied workspace is the intended starting point and review the proposed role boundaries. Phase 1 would establish the repository structure, pinned toolchains, CI and local services first, then identity and isolation, then the responsive shell. Keep later modules disabled until their own gates. Phase 2 needs basic upload security before the complete vault arrives. Public historical prices in Phase 9 require verified award evidence even before full analytics.
