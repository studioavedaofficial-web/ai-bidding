# Security and authorization plan
> Historical Phase 0 proposal. See [current implementation and gaps](IMPLEMENTATION_STATUS.md) for the delivered build.

**Proposed controls · Verification required before activation**

## Access model

Deny by default. On each request verify account status, active membership, capability and resource ownership. Repeat at job execution and download. UI visibility never grants access.

| Role | Proposed default authority | Boundary |
|---|---|---|
| Super Admin | Operate sources, providers, plans and account status | No routine vendor files, prices or bid access |
| Vendor Admin | Manage own team, catalogue, permissions and approvals | Final approval requires recorded signing authority and fresh MFA |
| Vendor Employee | Maintain assigned products and view opportunities | No financial exports or approval |
| Accountant | Manage authorized cost scenarios, invoices and payments | No team management or submission |
| Tender Manager | Evaluate opportunities and prepare drafts | No final approval or price override by default |

Require time-limited, vendor-authorized and audited support access to private data. Review grants on role change. Revoke affected sessions and outstanding privileged jobs on suspension.

## Threats and controls

| Risk | Prevention and detection |
|---|---|
| Account takeover | Argon2id password hashing, verified email, TOTP, hashed recovery codes, short-lived one-time resets, generic responses and rate limits per account and origin. Alert on unusual failures. |
| Session misuse | Opaque random host-only Secure, HttpOnly, SameSite cookies. Rotate on login, MFA and privilege change. Enforce idle and absolute expiry, origin and CSRF checks, logout revocation and reset invalidation. |
| Cross-vendor disclosure | Composite ownership keys, forced RLS, tenant-scoped cache and search, private storage and short-lived scoped links after authorization. Revoke via a checked download gateway for sensitive files. Log denied access. |
| Unsafe input | Parameterized queries, allowlisted sorts, output encoding, strict CSP and same-origin defaults. Validate types, size and ranges. Escape spreadsheet formulas in exports. |
| Malicious documents | Quarantine, verify signatures and MIME, scan for malware, limit decompression, pages, memory and CPU. Disable macros, external links and parser network access. Reject failed scans and serve sanitized previews. |
| Collection abuse | Approve exact hosts, methods and rates. Restrict egress, validate redirects and reject private network destinations. Disable sources when policy changes. |
| AI disclosure or manipulation | Treat documents as evidence only. No executable tools for extraction. Minimize inputs, redact identifiers and require informed authorization before external private processing. Validate citations. Log consent scope and provider. |
| Unauthorized bids | Require review of specs, quantities, declarations, prices, company details and package hash. Invalidate approval on change. Use vendor-controlled portal login. Never retain passwords or bypass OTP or CAPTCHA. No blind submission retries. |
| Billing errors | Hosted payment entry, verified signed events, replay protection, ledger reconciliation and atomic quota reservation. No card details in logs or storage. |

## Operations and recovery

Use TLS, encrypted disks, object encryption with managed keys and separate deployment identities. Inject secrets at runtime per environment. Rotate keys and audit access. Exclude tokens, raw documents, private prices and prompt contents from telemetry. Forward redacted append-only events to restricted immutable storage. Alert on privilege changes, anomalous downloads, queue failures and stale sources.

Proposed recovery objectives require owner approval and a timed drill. Target at most 15 minutes of lost database writes and service restoration within four hours. Archive PostgreSQL WAL continuously, take encrypted daily backups and version private objects. Restore into isolation, reconcile object hashes, session revocations, jobs and payment events, then validate tenant boundaries before reopening. Keep dispatch disabled during recovery.

For suspected exposure, isolate affected services, pause outbound actions, revoke compromised access, preserve evidence and identify impacted tenants. Assign an incident lead, assess notification duties with counsel, restore trusted state and add a regression test before closure. Define retention, data location and deletion schedules before collecting real vendor records.
