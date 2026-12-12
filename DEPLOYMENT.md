# Deployment

## One Vercel project with Supabase PostGIS

MeetHalf’s Vercel functions are placed in Singapore (`sin1`) to run in the same region as the current Supabase instance. Select a matching region if moving the database. The HeiGIT key also enables address search through Pelias. [Vercel function regions](https://vercel.com/docs/functions/configuring-functions/region) · [HeiGIT API documentation](https://playground.heigit.org/).

1. Push main to GitHub and import the repository on Vercel Hobby. Grant the Vercel GitHub App access to the MeetHalf repository. Select FastAPI as the framework. The root app.py exposes the frontend, HTTP API, and WebSocket routes on one origin.
2. Create a Supabase Free project. From Connect, copy the Transaction pooler connection string on port 6543. Add sslmode=require to its query string. Keep the password and URL private.
3. Apply the SQL files in migrations/ from Supabase SQL Editor in numeric order before deployment. Alternatively set the session-pooler or direct PostgreSQL DSN locally and run python -m meethalf.storage. The backend expects the schema to exist. Application tables use row-level security without client policies.
4. In Vercel production settings set DATABASE_URL to the transaction-pooler URL, APP_ENV=production, PUBLIC_ORIGIN to the final HTTPS URL, and separate random values of at least 32 characters for SESSION_SECRET and CRON_SECRET. Keep Fluid Compute enabled. The daily cron checks retention and cleans expired state.
5. Optionally set OPENROUTESERVICE_API_KEY from HeiGIT for driving, walking and cycling. VALHALLA_URL is available for a user-managed Valhalla service.
6. Verify that /ready reports PostgreSQL. In two separate browser sessions create and join a room, submit public test points, compare, vote and finalize. Verify the provider label after adding the route key.

Vercel FastAPI WebSockets are in public beta and reconnect when a function reaches its duration limit. Room state persists in Supabase across instances. SSE and HTTP refresh are available as fallbacks. Vercel and Supabase free plans are subject to usage limits and inactivity rules. [Vercel FastAPI](https://vercel.com/docs/frameworks/backend/fastapi) · [Vercel WebSockets](https://vercel.com/kb/guide/do-vercel-serverless-functions-support-websocket-connections) · [Supabase connections](https://supabase.com/docs/guides/database/connecting-to-postgres) · [HeiGIT API](https://api.heigit.org/).

## Same-origin container deployment

Use the Docker image as a same-origin FastAPI website. Keep persistent data in PostgreSQL with PostGIS enabled. Terminate HTTPS at the operator’s reverse proxy or cloud platform. Set a stable `SESSION_SECRET`, database DSN, `APP_ENV=production`, exact `PUBLIC_ORIGIN`, Google redirect credentials and SMTP settings in the secret store. Configure appropriate proxy trusted networks and keep request access logging disabled or redact query strings and invitation paths.

```mermaid
flowchart LR
  U[User browser] -->|HTTPS and WSS| T[TLS ingress]
  T --> M[MeetHalf container]
  M -->|TLS| P[PostgreSQL and PostGIS]
  M --> R[Configured route and venue providers]
  M -->|STARTTLS| S[SMTP provider]
```

Render Free can host the guest experience and supports WebSockets. It sleeps after 15 minutes of inactivity and blocks Gmail’s SMTP ports. The ephemeral disk requires a separate database. Supabase Free lists 500 MB and pausing after a week of inactivity. Review storage, region, billing and SMTP before launch. A host that permits authenticated SMTP on port 587 is required for Gmail OTP. [Render free resources](https://render.com/docs/free) · [Supabase pricing](https://supabase.com/pricing) · [Vercel Hobby limits](https://vercel.com/docs/plans/hobby).

Before changing live traffic, verify `/health`, `/ready`, account flows, two-browser collaboration and calendar export over HTTPS. Check a provider-backed travel matrix with public test points, then confirm origin filtering, expiration and deletion. To roll back, redeploy the previous immutable image. Back up data before a schema change and restore to a separate database if a rollback requires older schema. Monitor health and provider errors without logging exact participant coordinates, codes or invites.

The approved public preview uses a separate SQLite database and a Cloudflare Quick Tunnel on the development machine. The hostname is temporary and serves while the machine, app and connector are online. The preview runs guest sessions. The one-project Vercel alternative uses Supabase for persistent data. [Cloudflare Quick Tunnel limits](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).
