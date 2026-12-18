# Integration register

| Component | Verified evidence | Remaining activation work |
|---|---|---|
| Government notices | [Public portals and archive](PUBLIC_PORTALS.md) including Sindh Police and Sindh Bank, plus scheduled JSON ingestion | Commercial reuse review, current central SPPRA notices and further department sources |
| Extraction | Local DOCX, XLSX, text PDF and English scanned PDF | Urdu language pack, sandboxing and accuracy evaluation |
| OpenAI, Gemini and Anthropic | Client code and mocked OpenAI invalid quote rejection only | Approved models, processing consent, budget controls, live contract tests and server secrets |
| Email | Django test mailbox with opt-in and duplicate prevention | Verified sender domain, SMTP delivery and bounce testing |
| WhatsApp and push | Pending | Provider onboarding, templates, VAPID configuration, clients and delivery tests |
| Vault | Test encryption, permission checks and unavailable-scanner rejection | Live ClamAV socket, scanning verification, managed keys and storage lifecycle |
| Payments | [Wallet QR checkout and manual receipt approval](WALLET_PAYMENTS.md), mocked gateway and inquiry tests | Actual receiving QRs, merchant onboarding, provider sandbox verification, settlement and refund handling |
| Submission | Vendor-guided manual steps only | Official written authorization and sandbox before any portal automation |

## Source file contract

Place an authorized UTF-8 JSON array in the worker directory under the numeric source ID with a .json extension. Each object needs reference, title, department, city, category, deadline, published, source, requirements, security, value and cancelled. Use ISO dates, HTTPS source URLs, decimal strings and JSON booleans. The importer adds a source ID prefix to each reference. Replace feeds atomically. Absence from a file never implies cancellation. This file-based path runs separately from the public readers.

Run python manage.py scan feeds for one cycle. The worker command checks source timing every minute and dispatches email for saved notices. Use python manage.py extract REFERENCE FILE on an isolated processing host for a reviewed shared notice. All resulting text is visible to vendors. Never pass confidential documents. Local mode performs no external inference. Only after authorization use --provider with openai, gemini or anthropic, --model and --authorized-public. Provide only the corresponding OPENAI_API_KEY, GEMINI_API_KEY or ANTHROPIC_API_KEY through backend secret injection. OCR needs pdftoppm and tesseract on the worker PATH. Set OCR_LANG only for installed languages.
