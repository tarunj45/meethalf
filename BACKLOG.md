# Backlog

| ID | Priority | Status | Dependency and acceptance |
| --- | --- | --- | --- |
| MH-01 | P0 | Implemented | Two-browser room creation, invite, private origin, ranking, vote, final and export. |
| MH-02 | P0 | Credential-gated | Google test account and Gmail SMTP credentials. Test complete production-like flows. |
| MH-03 | P0 | Environment-gated | Verify PostGIS migrations on a fresh database and run real room/test mail through Compose. |
| MH-04 | P0 | Live | Both components run on Vercel with Supabase PostgreSQL. The free openrouteservice key enables road routing. SMTP credentials are tracked in MH-02. |
| MH-05 | P1 | Implemented | Live street map, road geometry, reverse geocoding, corridor searches, nearby venue categories, published accessibility tags, caching and quotas. Accessibility depends on source coverage. |
| MH-06 | P1 | Implemented | Multiple private availability windows, shared options, configurable arrival buffer and personal departure timeline. |
| MH-07 | P1 | Implemented | Private profile preferences and saved places, guest/account handling, online presence, host reopening for unfinalized rooms, and repeat rooms with the same group. |
| MH-08 | P2 | Partial | Mixed road and metro ranking using scheduled trips and same-stop transfers in Jaipur, Delhi NCR, and Bengaluru. Venue filters use known weekly opening hours, indoor seating, wheelchair access and entry fees. Wider coverage, maps for transfers between stations, and meal-price datasets remain. |
| MH-09 | P2 | Partial | PWA installation prompt. Cross-device, broader accessibility and operational load testing remain. |
| MH-10 | P2 | Partial | Public venue ingestion and fallback lookup using PostGIS. Migration history, application connection pooling and distributed cache metrics remain. |
| MH-11 | P2 | Partial | Fairness Radar, weight exploration, recommendation pipeline, replay of a participant’s own route and mobile section shortcuts. A draggable room drawer remains. |
| MH-12 | Future | Partial | Weekly recurrence, host rescheduling before the first occurrence, shareable itineraries, English/Hindi core workflows, read-only calendar subscriptions, and traffic links. In-app traffic previews require a free TomTom key. Two-way calendar sync and traffic-aware group ranking remain. |
