# Research · 11 December 2026

| Project | License | Integration assessment |
| --- | --- | --- |
| [OSRM](https://github.com/Project-OSRM/osrm-backend) | BSD-2-Clause | C++ extract and preprocess OSM by profile. Table + route APIs. Separate datasets/endpoints for different profiles. Public demo has no production SLA. |
| [Valhalla](https://github.com/valhalla/valhalla) | MIT | C++ tiled graph with runtime costing, matrix, geometry and isochrones. Transit requires appropriate transit data. Regional self-hosting needs extract builds, RAM and disk. |
| [OSMnx](https://github.com/gboeing/osmnx) | MIT | Python downloads and models OSM street networks. Useful for offline experiments with reproducible extracts. |
| [MapLibre GL JS](https://github.com/maplibre/maplibre-gl-js) | BSD-3-Clause | TypeScript/WebGL vector styling and overlays. Requires a compatible tile source, attribution and a fallback for unavailable WebGL. |
| [GraphHopper](https://github.com/graphhopper/graphhopper) | Apache-2.0 | JVM-based graph import and routing. Hosted matrix and self-hosted features differ. Verify quotas with hosting choice. |
| [openrouteservice](https://github.com/GIScience/openrouteservice) | GPL-3.0 | JVM service supporting profiles, matrix and isochrones. Hosted quota and self-hosted graph requirements differ. |
| [NetworkX](https://github.com/networkx/networkx) | BSD-3-Clause | Python reference for graph experiments and independent cross-checks. |
| [pgRouting](https://github.com/pgRouting/pgrouting) | GPL-2.0-or-later | Routes SQL edge tables in PostgreSQL. Import and profile management remain application responsibilities. |
| [Leaflet](https://github.com/Leaflet/Leaflet) | BSD-2-Clause | Lightweight maps and attribution controls. Good raster-map alternative to vector rendering. |
| [PROJ](https://github.com/OSGeo/PROJ) | MIT-style | CRS transforms and geodesy. Useful when adding metric projected spatial operations. |

Repository front pages were checked. Release cadence, workload performance and exact production cost still need a deployment-specific evaluation. [Routing capability comparison](https://makewithmaplibre.com/routing/).

Use a deterministic synthetic network for reproducible demonstrations. Model road constraints explicitly, test heap-based shortest paths independently, and keep live matrix input distinct from fixtures. Use [Valhalla](https://valhalla.github.io/valhalla/) as the initial live-provider target. Leave public geocoders disabled unless specifically configured and usage policy is checked. The public [Nominatim policy](https://operations.osmfoundation.org/policies/nominatim/) prohibits autocomplete and limits aggregate traffic.

[Supabase Auth](https://supabase.com/docs/guides/auth/quickstarts/nextjs) manages Google and email authentication. Its [default mailer](https://supabase.com/docs/guides/auth/auth-smtp) restricts recipients. The initial local architecture uses first-party opaque sessions and SMTP OTP so Mailpit can be exercised without an external account. Google federation should use maintained token verification and the [Google OIDC contract](https://developers.google.com/identity/openid-connect/openid-connect).

[Render Free](https://render.com/docs/free) supports WebSockets, sleeps after 15 minutes of inbound inactivity and has an ephemeral filesystem. [Supabase Free](https://supabase.com/pricing) lists 500 MB databases, two active projects, and pausing after one inactive week. [Vercel Hobby](https://vercel.com/docs/plans/hobby) is an option for an eligible separate frontend. A single origin simplifies cookies and WebSocket authorization. Target Compose for local parity and evaluate same-origin container hosting with persistent PostgreSQL before public rollout.
