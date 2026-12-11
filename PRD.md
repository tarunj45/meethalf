# MeetHalf product requirements

Different places. One perfect meeting.

People starting in different places need a venue that accounts for uneven connectivity, modes and personal limits. A student group cares about cost and the longest trip, while teammates value a predictable arrival and a decision they can share.

| Priority | Deliverable | Acceptance |
| --- | --- | --- |
| P0 | Landing, deterministic demo and Algorithm Lab | Anonymous visitors load four starters, change modes, see actual computed alternatives and inspect their scores without a paid API. |
| P0 | Persistent, private meeting rooms | A host creates a room, another browser joins by expiring invite, origins are entered with consent, and exact origins are visible only to the submitting participant. |
| P0 | FairMeet and venue selection | Reject unreachable or infeasible candidates, rank feasible candidates deterministically, and identify estimate source. |
| P0 | Collaborative decision | Participants see updates and change votes. Host finalization is atomic. Calendar export omits origins. |
| P0 | Passwordless auth | Guest membership is room-scoped. OTP is verified through local SMTP. Google and Gmail require environment-specific verification. |
| P1 | Provider-backed maps, venue discovery and routing | Use configured providers with attribution, regional coverage, published usage limits and truthful error states. |
| P1 | Scheduling and richer privacy controls | Intersect time windows, derive departure times and provide self-service deletion. |
| P2 | Time rings, weather, costs, accessibility verification, recurring groups | Label provider coverage and missing data. |
| Future | Transit graph builds, calendar account sync and traffic integration | Require relevant data and consent. |

Success measures are completion of create→join→rank→vote→finalize, latency by participant count, and usability at mobile widths. Track technical measurements without telemetry containing origins or invitations. The design targets keyboard access, text equivalents for maps, visible focus, AA contrast and reduced motion. No payment, background tracking, or production claims are in scope for the local MVP. Main risks are sparse venue metadata, expired links, provider quotas, data retention and hosting sleep.
