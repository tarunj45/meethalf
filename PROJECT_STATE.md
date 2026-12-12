# Project state · 12 December 2026

## Daily-use release

The production homepage starts and joins real meetings. A small Demo link opens the isolated sample-data experience. Returning guests can access multiple meetings in the same browser. Room members can share availability and use the common time when finalizing. Finalized rooms remain accessible until at least a day after the scheduled meeting.

Vercel hosts the frontend and API at [meethalf-woad.vercel.app](https://meethalf-woad.vercel.app/), with Supabase PostgreSQL. The production room workflow passed browser tests. The Vercel function region is set to Singapore to match the database. Production still requires credentials for door-to-door road estimates, address search, and account sign-in.

## Permanent deployment preparation

GitHub has the pushed `main` branch in the private `tarunj45/meethalf` repository. The current release uses one Vercel FastAPI project for the web client, API, and WebSockets, with Supabase as the production database. The Vercel account can see the GitHub repository. The Supabase MeetHalf Free organization is created. The project form requires a database password.

FastAPI startup on Vercel skips migrations and background maintenance. Apply the migrations before deployment. A protected daily cron invokes cleanup. The HeiGIT openrouteservice adapter supports driving, walking, and cycling when an API key is configured. Both account-backed deployment and a live route call require the associated credentials.

## Prior preview

The live guest-room milestone is complete. A temporary, approved public HTTPS preview runs from the development machine. Durable hosting and the full advanced roadmap remain open.

## Shipped

- Original responsive landing page, demo and Algorithm Lab, persistent private rooms, invite links and QR, explicit location permission and origin consent, live voting, finalization, calendar download and member itinerary.
- FastAPI, SQLite, PostgreSQL/PostGIS migrations, opaque guest and account sessions, Google OIDC configuration, email OTP, production Secure cookies, account deletion, room expiration and origin clearing.
- Interactive MapLibre/OpenFreeMap street map with zoom, compass, visibility toggle, participant-owned marker, venue markers, and click-to-place origin or venue. The app retains the Canvas fixture for reproducible route demonstrations and the manual input for keyboard and network fallback.
- Split Vercel build, Render Docker blueprint, Supabase configuration path, Vercel-style API rewrites, direct WebSocket with short-lived one-use tickets, and deterministic browser verification.
- Docker/Compose definitions, CI workflow, Postman collection, original app screenshots, measured benchmark data, and portfolio documentation.

## Verification

- 10 Python tests passed. Python line coverage measured 66% overall and 93% for the independent algorithm module.
- Local Edge tested six representative desktop/mobile viewport sizes, the demo controls, the Algorithm Lab, and two WebSocket sessions through finalization. The Lab axe scan passed for the selected WCAG A/AA rules.
- A public Edge smoke test on the actual HTTPS URL passed with two independent contexts, a Secure HttpOnly cookie, OpenFreeMap street-map load and pin placement, invitation and itinerary QRs, WebSocket vote propagation, calendar export and logout authorization.
- Mailpit received an actual multipart OTP email, its code verified, and the isolated test account was deleted. Google and Gmail production credentials are pending.
- Valhalla returned real driving and walking travel times for public landmark test points. The public preview uses labeled straight-line estimates and manual venue entries. Its interactive street tiles come from OpenFreeMap.
- Vercel build output generated locally. A two-origin browser rehearsal passed the guest workflow through a frontend rewrite and a direct WebSocket authenticated with a one-use ticket. The GitHub/hosted Vercel and Render projects and the production Supabase database require account access. Local persistence is SQLite.
- Four-participant fixture benchmark measured 1.57 ms median and 2.95 ms p95 on the bundled graph. See [benchmark report](BENCHMARKS.md).
- The npm dependency audit reported zero known vulnerabilities for the locked dependencies on the verified run.

## Important files and dependencies

App modules live under `meethalf/`, static frontend under `web/`, database setup under `migrations/`, tests under `tests/`, deployment scripts under `scripts/`, and release references at the repository root. Core dependencies are FastAPI, Uvicorn, psycopg, google-auth, qrcode, MapLibre, Playwright and axe-core. Mailpit and Cloudflare were downloaded as verified portable tools into an ignored project directory.

## Remaining

A durable public deployment needs GitHub, Vercel, Render and Supabase account authorization. Configure a real route and venue provider, then verify OAuth and Gmail OTP against actual credentials on a compatible host. Docker Compose/PostGIS has a release configuration and CI migration check; those services were unavailable for an on-host integration run. The workflow was prepared for GitHub and has not been run remotely. Additional roadmap items, including transportation costs, transit, weather, Time Rings, multi-window scheduling, cross-device PWA installation, mobile drawers and richer map route geometry, remain in [BACKLOG.md](BACKLOG.md).

## Next deployment steps

Use the [Vercel deployment instructions](DEPLOYMENT.md) to link the GitHub repository, create the PostGIS store and deploy the FastAPI backend. Set the Vercel backend origin, configure the HTTPS frontend origin on FastAPI, and repeat the public host–guest acceptance check. Rotate all production secrets in the target host’s environment manager.
