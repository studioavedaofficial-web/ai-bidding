# Relational design
> Historical Phase 0 proposal. See [current implementation and gaps](IMPLEMENTATION_STATUS.md) for the delivered build.

**Phase 0 · Logical model for PostgreSQL · No migration applied**

## Ownership and relationships

Use UUID primary keys, timestamptz in UTC and explicit created/updated timestamps. Preserve raw source dates and zones. Missing deadlines remain null until resolved. Every private aggregate carries vendor_id. References between private tables use composite foreign keys to UNIQUE(vendor_id, id). Membership is the bridge between identities and businesses.

```mermaid
erDiagram
  USERS ||--o{ MEMBERSHIPS : holds
  VENDORS ||--o{ MEMBERSHIPS : grants
  VENDORS ||--o{ PRODUCTS : owns
  SOURCES ||--o{ TENDERS : publishes
  TENDERS ||--|{ REVISIONS : records
  REVISIONS ||--o{ REQUIREMENTS : specifies
  REQUIREMENTS ||--o{ MATCHES : evaluated
  PRODUCTS ||--o{ MATCHES : candidates
  VENDORS ||--o{ BIDS : prepares
  REVISIONS ||--o{ BIDS : governs
  BIDS ||--|{ BID_VERSIONS : contains
  BID_VERSIONS ||--o{ APPROVALS : receives
  BID_VERSIONS ||--o{ CONTRACTS : awarded
  CONTRACTS ||--o{ INVOICES : bills
  INVOICES ||--o{ PAYMENT_ALLOCATIONS : settles
```

## Table families and integrity

| Phase | Relations and key fields | Required invariant |
|---|---|---|
| 1 | users(normalized_email, password_hash, verified_at, status), sessions(user_id, token_hash, selected_vendor_id, expires_at, revoked_at), auth_challenges(user_id, purpose, digest, expires_at, used_at), mfa_factors, recovery_codes | Unique email and token hashes. Single-use challenges. Encrypt factor seeds. |
| 1 | vendors(name, status), memberships(vendor_id, user_id, status), roles, permissions, membership_roles, role_permissions, platform_roles | Unique membership per pair. Platform roles separate. Lock vendor row when removing an admin to preserve one active administrator. |
| 1 | preferences, notifications, audit_events(actor, vendor_id, action, target, request_id, occurred_at), outbox, jobs, idempotency_keys | Explicit global scope for platform events. Unique operation keys. Audit records append-only. |
| 2 | profiles, registrations, licences, dealerships, experience, categories, products(sku, model, specs, unit), inventory_movements, price_history, import_rows | One profile per vendor. Unique normalized SKU when present. Immutable stock deltas and effective prices. |
| 3 | sources(policy_ref, interval, enabled), scans, departments, tenders(source_id, external_key, current_revision_id), revisions(title, department_id, category, location, published_at, closes_at, security, status, url, hash, observed_at) | Unique source and external key. Unique revision sequence per tender. Current pointer must belong to that tender. Compare with latest digest so reversions remain visible. |
| 4 | source_files, revision_files, extraction_runs, requirements(revision_id, kind, mandatory, quantity, unit), evidence(requirement_id, file_id, locator, excerpt, confidence, review_state) | Many files per revision, reusable by digest where permitted. Evidence must reference a file attached to that revision. |
| 5–6 | saved_tenders, product_vectors, requirement_vectors, matches, eligibility_checks | Unique save per vendor, user and tender. Record product version, profile snapshot, rule version and model for reproducibility. |
| 7–8 | subscriptions_to_alerts, deliveries, report_versions, report_citations, ai_runs | Unique recipient, channel, event and revision. Retain attempt history. Link claims to evidence and costs to runs. |
| 9–10 | scenarios, cost_lines, tax_rules, documents, document_versions, document_grants, access_events | Freeze input rates and currencies. Immutable object key, checksum, scan status, expiry and uploader per version. Introduce basic secure storage in Phase 2. |
| 11–12 | bids, bid_versions, boq_lines, package_files, approvals, submission_attempts, receipts | Approval binds actor, revision, version, digest and time. Separate unknown outcome from confirmed receipt. |
| 13–14 | public_awards, forecasts, contracts, purchase_orders, dispatches, warranties, guarantees, invoices, payments, payment_allocations | Cite award source. Separate forecasts. Lock payment and invoice during allocation to prevent double counting. |
| 15–16 | plans, entitlements, subscriptions, usage_ledger, billing_invoices, provider_events, support_cases, provider_settings | Separate SaaS charges from vendor receivables. Unique provider event ID per provider. Store secret references only. |

## Query and transaction plan

- Force row-level security on private tables for reads and writes. Within each transaction set verified user and vendor context locally. Fail closed if absent. Use restricted runtime roles without table ownership or RLS bypass. Resolve initial memberships through user-scoped policies. Test connection reuse and queue processing across vendors.
- Index active membership by user and vendor, sessions by digest and expiry, revisions by status, closing date and ID, and private tables by vendor then common filter and ID. Add GIN for text and validated JSONB queries. Benchmark exact vector search against filtered HNSW for recall before deployment. Use partial indexes for pending jobs and expiring documents.
- Serialize revision promotion under a tender lock. Insert revision, move pointer, mark dependent work stale and enqueue change events atomically. Recheck current revision inside approval transactions. Use an initial deferred pointer constraint during first publication.
- Store money as numeric(20,4) with ISO currency and quantities as numeric(20,6). Require positive ordered quantities and explicit currency conversions with source and date. Round at documented boundaries. Preserve negative profit. Reject undefined margin calculations.
- Use reviewed Alembic expand, backfill, verify and contract releases. Test upgrades on a restored copy. Keep old columns until rollback windows close. Require explicit approval and a verified backup for destructive operations. Restrict deletion of referenced records. Apply documented retention and legal holds to objects, audit trails and backups.
