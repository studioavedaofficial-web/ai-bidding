# Public tender monitoring
**BidAtlas · Pakistan · 18 December 2026**

[Dashboard screenshot](live-dashboard.png) · [Deployment](DEPLOYMENT_GUIDE.md) · [Integration register](INTEGRATION_STATUS.md)

## What the application checks

The portal worker reads anonymous government listings into shared PostgreSQL records. It does not use vendor cookies, enter a government account, send bids, or download the contents of linked files. Each link opens the original detail or notice where available. A fallback leads to the provider's listing if there is no usable notice link. The application keeps vendor-entered notices private.

| Authority | Public listing | Latest pages | Stored records | Routine coverage |
|---|---|---:|---:|---|
| Federal PPRA | https://epms.ppra.gov.pk/public/tenders/active-tenders | 5 | 2,333 | First two pages and up to three rotating pages |
| Punjab PPRA | https://eproc.punjab.gov.pk/Admin_Tender_Search.aspx | 4 | 861 | Public search for the next 90 days, first four pages, expanded scan every 16 cycles |
| KP PPRA | https://kppra.gov.pk/activetenders | 5 | 111 | First page and up to five linked additional pages |
| Balochistan PPRA | https://bpptwo.vdc.services:5451/Tenders | 4 | 355 | Active Tenders via the public grid, with up to 100 rows per page |
| Sindh Bank | https://www.sindhbank.com.pk/tenders/ | 1 | 16 | Bank notices linked to SPPRA identifiers |
| Sindh Police | https://sindhpolice.gov.pk/tenders | 1 | 15 | First 100 entries in the public tender table |
| Sindh PPRA | http://e.pprasindh.gov.pk/tenderlst | 1 | 15 | Historical records only. Current notices unavailable. |

The Balochistan listing is linked from https://bppra.gob.pk/. Federal EPMS is the public PPRA index, separate from the EPADS bidding service. These are listing records, including amendments, auctions, expired records and other notices. They do not represent unique open contracts. Stored counts are cumulative. The latest pages column covers the last check only. Figures were recorded at 10:59 PKT on 18 December 2026.

## Punjab and Sindh · 18 December 2026

The Punjab search and second page returned HTTP 200 during direct verification. The previous worker also had a separate network connection failure after the workspace resumed. The replacement uses the current proxy hostname. At 10:56 PKT, the scheduled search read 200 rows from four pages, added five references and skipped none. The dashboard showed 810 open Punjab listings.

The Punjab reader retries a failed read after 5 and 10 seconds for HTTP 502, 503, 504 and transient network errors. This covers policy checks, the search form and read-only pagination. A server wait instruction, 403 or 429 ends the attempt. When a 503 persists without a server wait instruction, the next check follows the normal 15-minute interval. The last successful records remain visible, and the run identifies the failed step. The application cannot guarantee public service uptime.

[Open notices with original documents](SINDH_NOTICES.md) lists ten Sindh Bank and six Sindh Police entries with future deadlines. All 16 document links returned HTTP 200 and a PDF content type on the check date. Listing dates and times should be confirmed against the notices and subsequent amendments.

- Sindh Bank uses the SPPRA NIT number. A correction above an original takes priority. A cancellation with the same number flags the notice. Evaluation reports and rule compliance rows without both dates are excluded. The Sindh label identifies the issuer and can include work outside the province.
- Sindh Police uses the public tender table's listing ID and creation date. The latter is the date added to the site. The order date may differ. Only public tender metadata is saved. The source link falls back to the official tender page if no recognized PDF is available.
- Both adapters include dated listings that closed within the last 30 days to pick up recent corrections. The dashboard source links show only open notices. The two issuers provide partial coverage.

## Coverage update · 17 December 2026

Balochistan now uses a fresh Chromium session to select Active Tenders and read the public pagination controls. The site applies the 100-record page size on the next page click, so the worker reads page 2 before returning to page 1, then follows subsequent pages. It validates the selected filter and displayed range. A repeated page or navigation failure is logged and the original static first page is retained as a fallback. The worker limits each attempt to 40 windows and a nine-minute traversal budget. This is the active grid only. It excludes the full historical archive.

The live grid reported 384 entries. The four displayed windows contained 364 rows. Of these, 18 historical entries lacked an explicit publication or closing date. They were skipped instead of substituting an opening, attendance or evaluation date. The remaining 346 rows yielded 329 unique source references. Of these, 310 were new to the database. The open count changes as deadlines pass. Partial scan status reports skipped records. Repeated source references and missing rows mean the portal headline and the database count can differ.

Sindh's public legacy Search Tender page displayed 15 old notices, with the latest publication dated 31 July 2019. The worker accepts only closed notices from the first page and links to the fixed archive index. The source uses plain HTTP and no downloaded attachment links are trusted. The Sindh PPRA archive link opens the closed list. The archive must not be used to make live bidding decisions. The current PPMS site returned HTTP 503 and the EPADS site displayed an access block. On 18 December the central SPPRA and PPMS tender pages still returned HTTP 503. Province-wide current coverage remains unverified. No access control was bypassed.

## Scheduling and safeguards

- The seven checks are shared across businesses. Every ten seconds the dedicated worker checks the database for due sources. PostgreSQL row locks prevent overlapping workers from claiming the same due interval. Each source has a minimum 15-minute start-to-start interval. Slow responses, backoff, maintenance or a suspended host can delay checks. The worker catches up once when resumed.
- Every cycle checks robots.txt first. Direct readers use fixed public endpoints, bounded responses and no automatic redirects. HTTPS certificates are verified. The legacy Sindh listing is HTTP only. Balochistan uses the public web application and its normal browser resources. Navigation actions are spaced at least two seconds apart. Errors remain visible. Rate limits, Retry-After and source disablement take priority. Public access and a missing robots file do not establish commercial redistribution rights. Confirm applicable terms before external distribution.
- The reference prefix identifies the source. For Punjab the index ID uses a digest of the linked notice path or a fallback based on title, agency, type and date. A replacement file can appear separately. Changes to observed listing fields increment the revision and invalidate prior approvals. A disappearing item does not establish cancellation. Changes inside a PDF are not detected by listing synchronization.
- The dashboard shows the last successful check per portal. Its open count excludes explicit cancellations and elapsed closing dates or times. Where the hour is unavailable the listing remains open through the date in Pakistan time. Verify the official notice before action. Older pages can lag behind the first pages. Open tabs recheck local results each minute without refreshing the government sites.
- The admin page at /operations/ shows the recent per-source run history, next due times, partial results and errors. Use /admin/ to pause a source. Prior records remain visible. The public worker does not send email. The optional combined worker also handles local files and opted-in mail.

## Reproduction

On an authorized deployment use PostgreSQL and a single worker service. The worker image includes Chromium and Playwright. For native use install Chromium and set CHROMIUM if it is outside /usr/bin/chromium. Use a browser-capable worker for backfill. Run migrations first. For a fresh database the following initializes sources, fills the index and then checks when due.

```sh
python manage.py migrate
python manage.py sync_portals --enable --backfill --watch
```

For an existing installation, rebuild both images and run `python manage.py sync_portals --enable` with the updated worker to register new sources. Existing paused sources stay paused. Restart the worker after updating it. If the host changes its network proxy, recreate the worker with the current network settings and trusted CA bundle.

For Compose, follow the deployment guide. After migration, run the following before starting the worker.

```sh
docker compose build worker
docker compose run --rm worker python manage.py sync_portals --enable --backfill
docker compose up -d web worker
```

The project archive intentionally excludes the development database and secrets. Live rows arrive through the worker. For this workspace the dedicated Docker container is bidatlas-seven-worker, connected to bidatlas-db. Both use the unless-stopped restart policy. An always-on host is required for continuous monitoring. A separate commercial deployment has not been made.

## Checks

Run python manage.py test desk.test_portals to verify parsing, safe links, policy denial, pagination, the 15-minute boundary, deduplication, revision updates, outages and backoff with isolated fixtures. Run python verify_portals.py only against a locally running demo with active public sources. This checks dashboard reloading, chart interaction, each filtered list and its outgoing link. It writes docs/live-dashboard.png. It does not submit a bid.

## Observed automatic cycle · 17 December 2026

The Docker worker started Federal, Punjab and Balochistan at 14:41:47 PKT and KP at 14:42:37 PKT. It read 1,211 source rows across 28 pages, inserted eight previously unseen references, changed no existing records and reported no skipped rows or source errors. Four additions came from Balochistan, two from Federal and two from Punjab. A new index entry can reflect a listing moving between pages. It does not prove that the notice was published in the last 15 minutes. The resulting database contained 3,210 shared records.
