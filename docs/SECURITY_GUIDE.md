# Security boundaries

This development release uses Argon2 passwords, signed activation links, Django reset tokens, server-side sessions, CSRF, login throttling, optional TOTP with replay checks, role checks and vendor-filtered queries. The deployment profile requires HTTPS. Vault bytes and TOTP seeds use Fernet with separate purpose-derived keys. Loss or replacement of SECRET_KEY prevents recovery of encrypted records. Preserve the key separately under encrypted escrow and plan re-encryption before rotation.

Do not expose the debug server. Disable LOCAL and DEMO, use an exact host allowlist, configure trusted proxy headers only behind a proxy that replaces inbound forwarding headers and enforce edge throttles on registration, recovery and authentication. Keep tokens, uploads, prices and document text out of logs. Mount a restricted local ClamAV socket via CLAMD_SOCKET. Scanner errors block production uploads. Debug runs without a socket bypass scanning.

Isolation is application-level. Remaining requirements include database RLS, identity recovery, stronger signing delegation, mandatory staff MFA, tamper-resistant audit storage, sandboxed document processing, retention review, secret rotation drills and independent security review. An extracted quote can still be misleading. Verify context manually. No API may send a binding bid.

For incidents, disable the affected source, worker or user, isolate the service, preserve logs, revoke sessions and provider keys as appropriate, assess impact with counsel and restore only after validating access boundaries.
