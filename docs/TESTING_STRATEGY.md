# Verification and release policy
> Historical Phase 0 proposal. See [current implementation and gaps](IMPLEMENTATION_STATUS.md) for the delivered build.


## Phase 0

Inspect the available tree, compare findings to the design, verify all required Markdown documents and relative links, check numbered phases and report fields, and inspect the output for secrets and unintended implementation. No executable application exists. Record inapplicable checks explicitly.

## Implementation gates

Run on a clean, pinned environment per change and again on the release candidate. Use synthetic development and test records only. Disable live dispatch by default. Record commit, environment, commands, counts, failures and evidence. Assign each requirement to a test or documented manual check.

| Layer | Planned tooling and checks |
|---|---|
| Static | Ruff, mypy, ESLint, TypeScript strict checking, formatting and OpenAPI compatibility |
| Unit | pytest and Vitest with frozen clocks for policy, dates, arithmetic, retries and component states |
| Database | Real PostgreSQL with pgvector, Alembic from empty and previous release, constraint violations, transaction rollback, pooled session isolation, concurrent updates and query plans |
| Integration | HTTPX against FastAPI with real Redis, Celery worker, disposable storage and local mail capture. Simulate timeouts and redelivery after commit. |
| Frontend | React Testing Library, axe and Playwright across desktop, tablet and mobile. Check focus, keyboard, contrast, validation, navigation, loading, empty and failure states. |
| Security | Secret, dependency and container scans. Verify session lifecycle, access controls, request validation, CSRF, rendered content safety, file restrictions, throttling and log redaction in isolated fixtures. |
| AI quality | Version a human-reviewed multilingual corpus. Measure field accuracy, citation correctness, missing evidence, eligibility false positives, latency and cost. Require reviewed thresholds before rollout. |
| Performance | Load-test representative catalogue sizes, document batches, scans and notifications. Track p95 latency, errors, memory, queue lag and time to drain against agreed budgets. |
| Release | Build production Next.js and API/worker images. Smoke-test health, migration, key journeys and rollback in staging. Restore backups and reconcile before launch. |

## First implementation acceptance matrix

| Exercise | Expected observation |
|---|---|
| Register, repeat email, verify, reuse link | One account, generic response, single-use verification |
| Log in with MFA pending, then complete, log out | Private routes denied until completion. Previous session unusable. |
| Request reset for existing and unknown users | Same public response. Expired or repeated token rejected. Prior sessions revoked. |
| Switch vendors with a pooled connection | List, detail, update, export and background work stay scoped. Missing context denies access. |
| Exercise every role against each protected operation | Only documented grants succeed. Revoked membership loses access immediately. |
| Remove last administrator concurrently | One administrator remains |
| Open dashboard at 360, 768 and 1440 pixels | Navigation, profile, settings and notification states remain usable without clipping |

## Decision rule

PASS requires every applicable criterion to pass. FAIL means a required check failed. Diagnose, fix, rerun that check and run regression before reconsideration. BLOCKED means required credentials, permissions or infrastructure are missing. A mock proves only the simulated path. Track live verification separately. Neither FAIL nor BLOCKED permits advancement. Publish the 17-field report and wait for explicit approval even after PASS.
