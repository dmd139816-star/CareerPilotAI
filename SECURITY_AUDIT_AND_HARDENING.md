# CareerPilot AI — Security Audit & Hardening Plan

Audit basis: repository source on 2027-01-01 (backend/app/main.py, backend/requirements.txt, README.md).
This is a source review, not a penetration test or production certification.

## Existing protections observed
- Passwords are stored as salted PBKDF2-HMAC-SHA256 hashes (180,000 iterations) using constant-time digest comparison.
- SQL statements shown use SQLite parameter placeholders rather than string interpolation.
- Authenticated endpoints resolve the current user from a signed session token.
- History queries are scoped to the authenticated user's ID.
- Resume upload has a 5 MiB size limit and accepts only .pdf/.docx filename extensions.
- CORS origins are configurable through CORS_ORIGINS.

## Important gaps / risks observed
- SECRET_KEY falls back to the public development value "dev-only-change-me"; production must fail closed if a strong secret is not configured.
- Session tokens are custom-built; replace with a maintained JWT implementation, short-lived access tokens, refresh/revocation strategy, and secure storage.
- No 2FA enrollment/challenge flow is present.
- No role column or role-based authorization is present.
- No login/register/API rate limiting or account lockout is present.
- No application-level encryption for sensitive stored fields is present. HTTPS and encrypted persistent storage must also be configured at the hosting/database layer.
- Upload validation relies on filename extension and size; MIME/signature checks, safe parsing limits, malware scanning/quarantine, and stricter parser error handling are needed.
- CORS currently allows all methods and headers; narrow these to what the frontend needs.
- Security headers, CSRF strategy (if cookie auth is adopted), audit logging, dependency scanning, and automated security tests are not present in the reviewed source.
- Resume analysis text/results are stored in SQLite. Production persistence, access controls, backups, and retention/deletion policy need review.

## Required implementation sequence
1. Production configuration: mandatory high-entropy SECRET_KEY, fail startup if missing/weak, strict CORS, HTTPS-only deployment.
2. Authentication: use Argon2id (or a reviewed password-hashing library), add login throttling, password reset/email verification, secure token lifecycle.
3. 2FA: TOTP authenticator enrollment, recovery codes stored hashed, challenge required at login when enabled.
4. RBAC: add roles with least privilege; enforce authorization on every admin route and data operation. Do not expose a public self-service role escalation.
5. API abuse controls: distributed rate limiting (Redis-backed for multi-instance deployments), request size/time limits, generic auth errors.
6. Upload security: extension + MIME + file signature checks, random server-side names if storing, parser limits, malware scanning, never trust client filenames.
7. Data protection: TLS in transit, encrypted database/storage volumes, field-level encryption only where justified, managed keys and rotation.
8. Frontend/API hardening: output escaping, safe rendering (no unsafe HTML), CSP and security headers, strict CORS, dependency updates.
9. Testing: unit/integration tests for auth, role boundaries, upload validation, injection payloads, XSS payloads, rate limits; run dependency and static analysis scans.

## Deployment warning
Do not deploy this plan as if it were implementation. No security feature is marked complete merely because it appears in this checklist. Verify each change with tests and production configuration. Back up the database before schema migrations. Changing the session signing secret invalidates existing sessions.
