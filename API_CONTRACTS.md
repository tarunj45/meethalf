# API contracts

The authoritative request models are available at `/api/openapi.json`. All state-changing calls take JSON, with the session delivered in an HttpOnly cookie. The default error body carries `detail`. Input validation includes `errors` with the invalid fields. Rate-limit responses use 429. Cross-origin browser mutations are rejected.

| Endpoint under /api/v1 | Authorization and result |
| --- | --- |
| GET /demo, POST /demo | Public scenario list and computed route matrix, rankings, baselines and geometry. |
| GET /providers/status | Capability flags only. |
| POST /geocoding/search?query=… | Explicit search using the configured geocoder, request-limited. |
| POST /auth/otp, POST /auth/verify | Request and redeem email code. Successful redemption sets a session cookie. |
| GET /auth/google, GET /auth/google/callback | Google OIDC redirect and callback when configured. |
| GET /auth/me, POST /auth/logout | Current auth state and session invalidation. |
| POST /auth/delete-account | Registered user. Delete session and account data and purge hosted rooms or remove memberships. |
| POST /rooms, POST /rooms/join | Create an expiring room or join by invite. Guest identities are room-scoped. |
| GET /rooms, GET /rooms/{id} | Return a caller-filtered room list or projection. |
| POST /rooms/{id}/invite | Rotate an active room’s invitation. Host only. |
| POST /rooms/{id}/qr | Render a valid host invite or a finalized member itinerary URL as SVG data. |
| PATCH /rooms/{id}/participants/me | Submit or clear own private origin, mode and time limit. Origin submission requires consent. |
| POST /rooms/{id}/venues | Add a manually placed candidate. Host only. |
| POST /rooms/{id}/recommendations | Run the configured recommendation path. Host only. |
| POST /rooms/{id}/votes | Set or replace own vote. |
| POST /rooms/{id}/finalize, POST /rooms/{id}/close | Set final venue and date or clear origins and close the room. Host only. |
| GET /rooms/{id}/itinerary, GET /rooms/{id}/calendar | Member-only passport and downloadable ICS after finalization. |
| GET /rooms/{id}/events | Member-only SSE versions and heartbeats. |
| POST /rooms/{id}/socket-ticket | Exchange a member session for a one-use, 30-second WebSocket ticket when the frontend and backend origins differ. |

Send `{ "title": "Saturday coffee", "name": "Tara" }` when creating a room. The create response includes `id`, `self`, `version`, `participants` and a one-time returned invite token. Join with `{ "name": "Dev", "token": "…"}`. Submit a coordinated mutation with `{ "mode": "cycle", "point": [26.91, 75.78], "consent": true, "limit": 35 }`.

WebSocket subscribers connect to `/ws/v1/rooms/{id}` with same-origin cookies, or offer the protocols `meethalf-room` and the ticket when connecting directly to a split backend. The server pushes `{"version": 3}` style invalidations. Clients ignore stale versions and refetch the authorized room snapshot. Send `ping` for `{"type":"pong"}`. Exact origins and OAuth data are excluded from the WebSocket and event stream.
