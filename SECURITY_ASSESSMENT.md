# Security Assessment

This assessment covers the current local FastAPI and React application. It is not a production security audit.

| Area | Classification | Evidence and limitations |
| --- | --- | --- |
| Authentication | Already protected, within current scope | Login uses Argon2 verification, dummy verification for unknown users, and signed expiring JWTs. Protected routes look up an active user for each request. The React login keeps the token in memory; accounts are not automatically seeded. |
| Authorization | Already protected, within current scope | Admin and viewer can read devices, alerts, analytics and simulated probes; only admins can register or update devices. Only the active `cult_12` admin can create accounts through the API. React hides unavailable controls, while FastAPI remains the enforcement boundary. Role is read from the database, not trusted from a token. Local users with host and database access can provision accounts separately. |
| Validation | Already protected, within current scope | Pydantic validates device and login inputs; route parameters and JSON media types are checked. Invalid JSON can return 422 before authentication. |
| SQL queries | Already protected, within current scope | Repository queries use SQLAlchemy expressions and migration SQL uses bound parameters. Review new queries as they are added. |
| XSS | Already protected, within inspected views | React renders device values as text, and the inspected components do not use `dangerouslySetInnerHTML`. Future HTML or URL handling needs review. |
| Error handling | Already protected, within current scope | Unexpected errors return a generic response and validation responses omit submitted input. External server logs still need review. |
| Secrets | Requires review | `.env` and the generated local signing-key file are ignored by Git. Configure strong production secrets separately and never commit credentials. |
| Logging | Requires review | Structured logs mask selected top-level sensitive keys and sanitize stack frames, but nested fields and external logs are not covered. Never log credentials or tokens. |
| CORS | Already protected, within current scope | Explicit localhost and 127.0.0.1 port 5173 origins, limited methods, and required headers are configured. Review the allowlist for each deployment. |

Responses include nosniff, frame denial, and a strict referrer policy. The probe is simulated and does not change device status or create alerts. Local HTTP, MFA, token refresh or revocation, password reset, production rate limiting, and deployment security remain unresolved. Passwords and signed tokens must not be logged, placed in URLs, or shown in evidence screenshots.