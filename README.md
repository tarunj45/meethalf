# MeetHalf

**Different places. One perfect meeting.**

[Open MeetHalf](https://meethalf-woad.vercel.app/) to create a meeting or paste an invitation. Guests can return to multiple meetings from the same browser, share availability, and download their finalized calendar event. The **Demo** button opens a separate scenario with sample data.

MeetHalf lets a group share private starting points, compare meeting venues, vote together, and export a finalized calendar event. The FairMeet engine scores the longest journey, total travel time, and the gap between trips. The live room has a MapLibre street map with zoom, compass, and pin placement. The separate Algorithm Lab uses a reproducible three-city routing fixture.

![MeetHalf landing page](docs/screenshots/landing-1440.png)

## Run locally

Python 3.13 is the verified runtime. Run these commands from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci
npm run build:map
.\.venv\Scripts\python.exe -m uvicorn meethalf.app:app --host 127.0.0.1 --port 8000 --no-access-log
```

On macOS or Linux, replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`. Open [localhost:8000](http://127.0.0.1:8000). Initial migrations run at startup and the default SQLite database persists in the working directory. To try real collaboration, open the invitation in a second browser profile or private window. Each invitation grants access to that room. The same guest browser session can keep multiple meetings.

For PostgreSQL/PostGIS and local email, run `docker compose up --build`. Use [localhost:8000](http://localhost:8000) and [Mailpit on port 8025](http://localhost:8025). Stop with `docker compose down`. For a disposable test database, set `DATABASE_URL` to a new SQLite filename or start Compose with a separate project name. Compose intentionally binds the service to the local computer.

## Routes

- [Create a meeting](http://localhost:8000/meetings/new) and invite a second participant.
- [Demo](http://localhost:8000/demo) runs the graph fixture without sign-in or third-party APIs.
- [Algorithm Lab](http://localhost:8000/lab) exposes strategies, routes, time matrix, exclusions, filters and custom weights.
- [Benchmarks](http://localhost:8000/benchmarks) displays measured fixture results.
- [OpenAPI](http://localhost:8000/api/docs) describes the JSON endpoints.

## Architecture

FastAPI serves the web client, API, and WebSockets on one origin, including the single-project Vercel setup. SQLite and PostgreSQL share the room transaction contract. Each member refetches their own projection when the room version changes. See [Vercel deployment](DEPLOYMENT.md), [architecture](ARCHITECTURE.md), [schema](DATABASE_SCHEMA.md), [algorithms](ALGORITHMS.md), and [API contracts](API_CONTRACTS.md).

Guest collaboration works without a key. Vercel rooms search for named cafés and restaurants through OpenStreetMap Overpass by default. Use the category and accessibility filters or pin a venue yourself. Ranking weighs travel time for the whole group. Set up Google Maps for the interactive map and personal directions, or use the OpenStreetMap view with HeiGIT openrouteservice for route lines, time rings, and address search. Valhalla can also supply road times for group ranking. Rooms label straight-line estimates where applicable. See [credential setup](CREDENTIALS_SETUP.md) and [deployment](DEPLOYMENT.md). OpenStreetMap-backed providers use [OpenStreetMap data and attribution](https://www.openstreetmap.org/copyright).

## Verify

```text
python -m unittest discover -s tests -v
python -m scripts.benchmark
npm ci
npx playwright install chromium
npm test
```

See [testing](TESTING.md), [benchmark methodology](BENCHMARKS.md), [security](SECURITY.md), [privacy](PRIVACY.md), [research](RESEARCH.md), and [project state](PROJECT_STATE.md). See [backlog](BACKLOG.md) for outstanding product areas. The repository is prepared for publication review. The [MIT license](LICENSE) covers first-party source code.
