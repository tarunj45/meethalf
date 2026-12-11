# Credentials and provider setup

Use local environment variables or the deployment secret manager. Dotenv loading is opt-in with `--env-file .env` when running `uvicorn[standard]`. Copy `.env.example` before adding credentials. Never place credentials in source control.

## Google

Create a Google Cloud project, configure the OAuth consent screen, and create a Web application OAuth client. For local Compose authorize redirect URI `http://localhost:8000/api/v1/auth/google/callback`. For the non-Docker loopback example use `http://127.0.0.1:8000/api/v1/auth/google/callback`. For production, set `PUBLIC_ORIGIN` to the HTTPS origin and authorize the exact same callback path. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. The flow requests OpenID, email and profile only. The initial implementation permits Google-authoritative addresses and established provider links. Use email OTP for other addresses.

## Email

Use a dedicated Gmail sender with 2-Step Verification and an App Password where that account supports it. Set `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_TLS=1`, `SMTP_USER`, `SMTP_APP_PASSWORD` and `SMTP_FROM_EMAIL`. Set `SESSION_SECRET` to a stable random value of at least 32 characters. Render Free blocks port 587. Gmail SMTP needs a host where authenticated outbound SMTP is supported. Local Compose sends to Mailpit with `SMTP_TLS=0` on port 1025.

## Data and routing

Set `DATABASE_URL` to a PostgreSQL DSN with TLS if required by the database host. Enable PostGIS and test the startup migration with temporary credentials before switching production traffic. SQLite is adequate for local work. Redis is an optional Compose service reserved for future caching.

Set `VALHALLA_URL` to your Valhalla deployment. Set `OVERPASS_URL` to a licensed instance’s interpreter endpoint and `GEOCODER_URL` to a supported Nominatim-compatible lookup service. Use a provider-specific identifying contact and respect its request policy. The app sends precise origins only to the configured route provider; the venue provider receives the search region. Use self-hosted routing when participant locations must stay within your infrastructure.
