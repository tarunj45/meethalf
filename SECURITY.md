# Security policy

Report suspected vulnerabilities privately to the repository maintainer. Include affected versions and the expected behavior, with invitations, route coordinates and authentication data removed.

| Threat | Control |
| --- | --- |
| Cross-room access | Membership checks and room-scoped guest sessions on HTTP, WebSocket and event stream. |
| Session disclosure | Random opaque IDs, stored digests, HttpOnly/SameSite cookies, production Secure flag and session expiry. |
| Forged browser mutation | Same-origin enforcement, rejection of browser cross-site requests and JSON-only write endpoints. |
| OTP guessing and replay | Keyed code digest, six digits, five-minute lifetime, cooldown, bounded verification and atomic consumption. |
| OAuth interception | Bound server-side state, PKCE, nonce, short-lived code flow and Google-issued signed token verification. |
| Invitation guessing | 256-bit token material, stored digest, rotation, rate limit and room expiry. |
| Private origin leakage | Member-scoped projection, private route inputs, no precise origin in events, calendar, QR or service-worker cache. |
| Concurrent writers | SQLite immediate transaction / PostgreSQL transactional advisory lock; reject stale recommendation writes. |

Use a configured trusted TLS ingress, protected database, maintained dependencies and an application-specific provider account. The current room aggregate prioritizes consistency over high concurrency. Test service limits and audit dependencies before publication.
