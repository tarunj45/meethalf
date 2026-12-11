# Deployment

## Vercel frontend, Render backend, Supabase PostGIS

1. Push the local `main` branch to a GitHub repository you control. Import it as a Vercel project with the Other preset and Node 22 or newer.
2. In Supabase, create a PostgreSQL project, enable the PostGIS database extension and obtain the session-pooler DSN if the backend requires IPv4. Keep it in the Render secret store. Do not commit the DSN.
3. Create a Render Docker web service from the same repository using the provided free instance blueprint. Set `DATABASE_URL` to the Supabase DSN, `APP_ENV=production`, a stable random `SESSION_SECRET`, and `PUBLIC_ORIGIN` to the final Vercel HTTPS URL. Use the same canonical frontend URL to open rooms and for the Google callback.
4. In Vercel, set `MEETHALF_BACKEND_ORIGIN` to your Render HTTPS origin and deploy. Vercel runs `npm run build:vercel` and serves the version 3 build output with same-origin API rewrites. To upload a checked output manually after linking a Vercel project, run `npm ci`, `npm run build:vercel`, and `vercel deploy --prebuilt --prod`.
5. Visit the frontend `/ready` endpoint and confirm it reports PostgreSQL. In two independent browsers, create a room, use a street-map pin, join, compare, vote and finalize. Configure a route provider and verify the journey labels before using estimates to make real travel decisions.

Vercel serves the frontend and proxies session cookies via same-origin HTTP. The browser requests a short-lived, one-use room ticket through that API and connects to the Render WebSocket directly. The ticket stays in the WebSocket subprotocol header and is bound to the current session and room. Configure the exact production Vercel origin. Preview deployments using a different origin need a backend configured for that preview or use a local smoke test. [Vercel external rewrites](https://vercel.com/docs/routing/rewrites) · [Vercel WebSocket guidance](https://vercel.com/kb/guide/do-vercel-serverless-functions-support-websocket-connections).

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

The approved public preview uses a separate SQLite database and a Cloudflare Quick Tunnel on the development machine. The hostname is temporary and serves while the machine, app and connector are online. The preview runs guest sessions. A durable Vercel/Render/Supabase deployment requires the respective project accounts. [Cloudflare Quick Tunnel limits](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/).
