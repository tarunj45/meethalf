# Architecture and initial decisions

```mermaid
flowchart LR
  Browser["Meeting Atlas + PWA"] --> API["FastAPI · REST + WebSocket"]
  API --> Store["SQLite locally / PostgreSQL via DSN"]
  API --> Engine["FairMeet · matrix + constraint ranking"]
  Engine --> Fixture["Deterministic demo graph"]
  Engine --> Live["Configured live provider"]
  API --> Email["Mailpit / SMTP"]
  API --> OIDC["Google OIDC"]
```

## Decisions

1. Start with a single application origin and a modular FastAPI backend. Ship an install-free web client first so the demo runs with the same HTTP contract as rooms. Use client modules and original code-rendered cartography. A Next.js/MapLibre migration depends on measured client requirements and package availability.
2. Use server-owned room transactions and a version counter. Broadcast only invalidations. Each client refetches its own privacy-filtered view. This keeps the WebSocket payload independent from origin consent.
3. Separate browser guest identity, room membership, and registered identity. Session and invite secrets are random; database values are digests.
4. Use a deterministic fixture network for experiments and a separate, clearly labeled estimate for user-supplied points where no live provider is configured.
5. Support persistent SQLite for a credential-free local start. Provide a PostgreSQL path and explicit migrations so hosted storage can be configured separately.
6. Use a compact atlas design with warm paper, obsidian map panels, signal lime and fixed participant colors. Critical actions and metrics are available as text with map interaction optional.

## Initial contracts

Room create and join write membership and an opaque cookie session. Members can read a filtered room projection and update their own origin and mode. The host can rank and finalize. Members can replace their vote. Itinerary and ICS require current membership. Each WebSocket subscription verifies the session, origin and room membership before returning room versions.
