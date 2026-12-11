# MeetHalf interview guide

**30 seconds.** MeetHalf helps a group find a venue by comparing their actual journey constraints. Hosts invite participants to a live room. Each person submits a private origin and mode. FairMeet ranks feasible venues and explains the trade-offs before the group votes.

**Two minutes.** Explain why a physical midpoint can be unfair. Compare graph routing and the three ranking metrics. Show the Algorithm Lab and explain where fixture data ends. Open a live room in two browsers and point to the vote and group state changing. Describe how exact origins stay out of events and calendars.

**Five minutes.** Follow the request from browser to membership-authorized FastAPI handler and transaction. Walk through the matrix adapter, hard feasibility filter, normalization and Pareto membership. Use the tests to explain the concurrency and privacy guarantees. End with the measured fixture benchmark and the trade-offs in the initial storage and WebSocket design.

| Question | Answer |
| --- | --- |
| 1. What problem are you solving? | A group needs one feasible venue despite unequal route access. |
| 2. Why compare venues? | A destination has to be usable and reachable. A mathematical point may not correspond to one. |
| 3. Why three metrics? | The longest trip measures the most burdened traveler. The total measures aggregate effort. The spread measures simple disparity. |
| 4. Why minimize a weighted score? | It gives an interpretable knob for how the group trades the three objectives. |
| 5. What is Pareto optimality? | No other feasible candidate wins on one metric while matching or winning on the rest. |
| 6. What can a weight change? | It may change the ordering of feasible candidates; hard constraints remain independent. |
| 7. What is a hard constraint? | A condition that removes a venue, such as an unreachable walking trip. |
| 8. How do you treat uncertain accessibility? | Exclude it when the filter requests verified access. |
| 9. Why normalize? | Minutes of total travel can otherwise dominate minutes of spread as group size grows. |
| 10. What if normalization divides by zero? | Equal-valued metrics contribute zero. |
| 11. Is the ranking deterministic? | Yes for fixed provider input, with score, maximum, total and identifier as ties. |
| 12. What causes a rank reversal? | Candidate-set min/max scaling can change when the alternatives change. |
| 13. What is the matrix shape? | One row per participant and one column per candidate. |
| 14. How do modes alter travel? | Each demo mode has its own graph weights and access rules. The live adapter batches by Valhalla costing. |
| 15. What makes the demo repeatable? | Bundled fixtures, deterministic edge generation and venue placement. |
| 16. How do you handle a one-way street? | Omit the directed edge in the disallowed direction. |
| 17. What data does Dijkstra return? | Shortest costs and predecessor links. |
| 18. Why a binary heap? | It selects the least known tentative cost efficiently for sparse graphs. |
| 19. What is A*’s heuristic? | Great-circle distance divided by the fastest allowable graph speed. |
| 20. Why is it admissible? | Straight-line maximum-speed time is a lower bound on a road path. |
| 21. How do you validate A*? | Verify equal costs against Dijkstra on the fixed benchmark pairs. |
| 22. Why a spherical centroid? | Unit vectors handle the antimeridian and avoid averaging raw longitudes. |
| 23. How do you handle coincident median points? | Modified Weiszfeld includes the count at the current iterate before stepping. |
| 24. Which mapping code is original? | The Canvas atlas, animation and numerical receipt. |
| 25. Which routing code is external? | Valhalla calculates configured real road paths and matrices. |
| 26. What is stored in the room aggregate? | Membership, private origins, available options, votes and finalization. |
| 27. Why SQLite for local runs? | It gives a persistent database with no separately provisioned service. |
| 28. Why PostGIS? | It supports a geography-aware venue index and future radius queries. |
| 29. How do parallel votes stay safe? | Updates happen inside serialized transactions. |
| 30. What if an origin changes during routing? | The version no longer matches, so the API discards the stale ranking. |
| 31. What goes over the socket? | Versions and heartbeats. The client refetches its own view. |
| 32. How does a guest authenticate? | The invite creates a unique opaque session scoped to the room. |
| 33. How is a room protected? | Both current session and membership are checked server-side. |
| 34. How is OTP protected? | A keyed digest, resend cooldown, expiration, verification cap and one-time redemption. |
| 35. Why use OpenID Connect? | It supplies a securely verifiable ID token for sign-in. |
| 36. Where can an origin appear? | In its owner’s authenticated view and as an input to the configured routing provider. |
| 37. What does the PWA cache? | Public static assets and an offline fallback. |
| 38. How is calendar data encoded? | The API emits UTC timestamps, escaped fields and line-folded iCalendar text. |
| 39. What did you measure? | Fixture shortest-path and ranking latency, plus equal optimal costs for Dijkstra and A*. |
| 40. What did you leave for scaling? | Database pooling, push-driven multi-instance invalidation, provider caching and a more relational venue catalog. |
| 41. What happens without a live router? | The room uses explicitly labeled straight-line travel estimates. |
| 42. What would you test before public release? | HTTPS sign-in, Gmail delivery, live provider failure behavior, persistent PostgreSQL, and a cross-device room session. |
