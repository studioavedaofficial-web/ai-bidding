# Pakistan tender intelligence platform
> Historical Phase 0 proposal. See [current implementation and gaps](IMPLEMENTATION_STATUS.md) for the delivered build.

**Phase 0 · Architecture decision record · 17 December 2026 · Proposed**

[Gate report](IMPLEMENTATION_STATUS.md) · [Roadmap](DEVELOPMENT_ROADMAP.md) · [Data model](DATABASE_DESIGN.md) · [Security](SECURITY_PLAN.md) · [Verification](TESTING_STRATEGY.md)

## Repository audit

A recursive inventory of /workspace, including hidden paths, found only the uploaded master instruction and empty workspace directories before documentation began. The .git directory was empty. Git could not resolve a working tree, tracked files, branches or remotes. This finding covers the supplied workspace only. If an existing checkout becomes available, repeat discovery and preserve its conventions, including Laravel if present.

| Area inspected | Finding |
|---|---|
| Languages, frameworks, dependencies | No source, manifests, lockfiles or vendored packages. Node 24.22.3, Python 3.12.14 and a Docker CLI were available on the host. |
| Frontend | No pages, layout, components, styles or client state |
| Backend | No routes, workers, API contracts, authentication or authorization |
| Persistence | No database configuration, schema, migrations, seed data or storage bindings |
| Configuration | No project environment variable definitions or deployment files. Host secrets were outside scope. |
| Quality and operations | No tests, test framework, CI, monitoring or runnable build |

All product capabilities remain pending. No portal, provider, payment rail or production environment has been verified.

## Recommended system

Start with a modular monolith. One API owns writes and transaction boundaries. Separate worker processes scale expensive tasks without introducing distributed ownership of tenders, prices or approvals.

```mermaid
flowchart LR
  U[Vendor browser] --> E[TLS reverse proxy]
  E --> W[Next.js]
  E --> A[FastAPI]
  A --> D[(PostgreSQL + pgvector)]
  A --> S[(Private object store)]
  D --> O[Outbox dispatcher]
  O --> Q[Redis broker]
  T[Single scheduler] --> Q
  Q --> C[Celery workers]
  C --> D
  C --> S
  C --> P[Permitted sources and providers]
```

- **Presentation** — Next.js App Router, strict TypeScript, Tailwind CSS and shadcn/ui. Generate typed clients from OpenAPI. Keep authenticated responses private and uncached. Use accessible forms, keyboard navigation, explicit loading, empty, error and retry states. Show PKR and Asia/Karachi deadlines alongside original source time.
- **Domain** — FastAPI, Pydantic, SQLAlchemy and Alembic. Separate identity, vendor, procurement, evaluation, bid, contract, billing and operations modules. Each owns its tables and exposes services. The UI never writes directly to storage.
- **Persistence** — PostgreSQL holds durable state. Start with full-text and indexed filters. Introduce pgvector for semantic retrieval when matching arrives. Store immutable binaries in encrypted S3-compatible storage. Redis holds transient jobs and throttles.
- **Execution** — Separate collection, parsing, AI and delivery queues with per-source concurrency caps. Commit business state and outbox together. Assume repeated delivery, deduplicate by operation and input revision, acknowledge after commit. Retry transient failures with jitter and a ceiling, respect Retry-After, quarantine exhausted jobs for audited replay. Reconcile stalled jobs from PostgreSQL.

## End-to-end decisions

1. Register each official source with documented permitted methods. Prefer APIs. Schedule a central scan every 15 minutes by default, subject to source limits. Use a lease per source, conditional requests and content hashes. Preserve publication, observation and last-success times. A failed scan cannot imply cancellation. No dependency on competitor feeds.
2. Quarantine uploads before parsing. Use PyMuPDF subject to commercial licensing review, OCR with Urdu and English language support for scans, and isolated DOCX/XLSX readers. Preserve page, sheet, cell or paragraph anchors. Route unreadable dates and conflicting amendments to human review.
3. Extract public evidence once per revision. A new amendment invalidates dependent matches, reports and bid approvals. Recheck before sending alerts or exporting. Dashboard results link to the current official notice and show stale sources.
4. Retrieve candidates using keywords, embeddings and normalized units. Evaluate mandatory rules separately. A failed requirement blocks a positive recommendation. Unknown evidence requires review. Explain score components and cite the evidence.
5. Calculate prices with Decimal arithmetic and versioned tax and rounding policies. Separate refundable security cash from expenses. Preserve original inputs and vendor edits. Lock approvals to exact package content. Require official evidence for confirmed submission.

## AI boundary

Use a common interface for extraction, embeddings and drafting with provider capability checks. Start with OpenAI and allow administrator selection of Gemini or Claude for supported tasks. Keep OPENAI_API_KEY, GEMINI_API_KEY and ANTHROPIC_API_KEY in backend secret storage only when needed. Log model, prompt version, token usage, cost by feature and validation outcome. Cap spend before dispatch. Cache public results by content, model, schema and prompt version. Include tenant and input revision for private results. Never share private embeddings or mix model dimensions.

Require schema validation, evidence anchors and explicit unknown values. Separate verified facts, inferences and predictions. On repeated failure use an approved equivalent provider only within consent and budget, otherwise queue review. Conventional collectors and financial calculations run independently of models.

## Proposed HTTP contract

Same-origin /api/v1 over HTTPS. Derive membership from the session and validate the selected vendor on every operation. Public records here mean records permitted for shared use. Source access rights still apply.

| Scope | Representative method and path | Result |
|---|---|---|
| Foundation | POST /auth/register, /auth/login, /auth/logout, /auth/verify, /auth/reset-requests, /auth/resets, /auth/mfa/enroll, /auth/mfa/verify | Session only after required checks, generic recovery response |
| Account | GET /me, PATCH /me, GET /me/notifications, POST /sessions/vendor, GET /vendors/{id}/members | Authorized profile, preferences and membership |
| Catalogue | POST /products, PATCH /products/{id}, POST /imports | Validated record or asynchronous import |
| Discovery | GET /tenders, GET /tenders/{id}/revisions, POST /saved-tenders | Filtered results and private saved state |
| Evaluation | POST /matches, /reports, /price-scenarios, GET /jobs/{id} | Revision-specific evaluation or job status |
| Documents and bids | POST /documents, /bids, /bids/{id}/approvals, /bids/{id}/exports | Scanned version, draft, approval or package |
| Operations | GET /contracts, /analytics, /subscriptions, /admin/sources, POST /billing/webhooks/{provider} | Scoped resources or verified provider event |

Return 201 with Location for creation and 202 with a job URL for deferred work. Use opaque cursors with stable ID tie-breaks and bounded page sizes. Require Idempotency-Key for retryable creation, scoped to actor, tenant, route and payload hash. Use If-Match on mutable revisions. Return RFC 9457 errors with request ID, field issues and safe detail. Distinguish 401, 403, concealed 404, 409 conflicts, 412 stale edits, 422 validation and 429 throttling. Version breaking changes and check OpenAPI diffs in CI.

## Deployment and dependencies

Use Docker Compose locally with disposable services. Promote immutable images through staging to a VPS or managed cloud behind TLS. Keep database, Redis and workers private. Run migrations as a separate release step. Monitor readiness, latency, oldest job age, source freshness, OCR failures, spend and delivery failures. Alert on missed deadlines and restore failures. Start with replicated stateless web/API processes where availability requires them. Size worker pools from measured queue delay.

| Needed by | External decision or dependency |
|---|---|
| 1 | Hosting region, domain, TLS, transactional mail sandbox, database, Redis, secret store and encrypted backups |
| 2–4 | Storage, malware scanner, parser licences, OCR packs, AI consent and provider account, source-specific access evidence |
| 6–8 | pgvector support, embedding model, WhatsApp test account and approved templates, email and web push keys |
| 10–12 | Key management, export fonts and converters, official permissions and authorized test environment for Playwright |
| 13–17 | Award data reuse rights, merchant agreements, sandbox webhooks, observability and recovery infrastructure |

Confirm Pakistani procurement terms, data residency, retention, tax rules and provider processing terms with qualified advisers before relevant live use. No credentials are needed for this review.
