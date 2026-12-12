# Credentials and provider setup

Use local environment variables or the deployment secret manager. Dotenv loading is opt-in with `--env-file .env` when running `uvicorn[standard]`. Copy `.env.example` before adding credentials. Never place credentials in source control.

## Google sign-in

Create a Google Cloud project, configure the OAuth consent screen, and create a Web application OAuth client. For local Compose authorize redirect URI `http://localhost:8000/api/v1/auth/google/callback`. For the non-Docker loopback example use `http://127.0.0.1:8000/api/v1/auth/google/callback`. For production, set `PUBLIC_ORIGIN` to the HTTPS origin and authorize the exact same callback path. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`. The flow requests OpenID, email and profile only. The initial implementation permits Google-authoritative addresses and established provider links. Use email OTP for other addresses.

## Google Maps and personal directions

1. Use a Google Cloud project with a billing account. Enable Maps JavaScript API and Routes API.
2. Create a browser API key. Restrict websites to the production app, such as `https://meethalf-woad.vercel.app/*`, and restrict the key to Maps JavaScript API and Routes API. Use a separate development key for localhost.
3. Save the browser key as `GOOGLE_MAPS_BROWSER_KEY` in Vercel Production and redeploy. The browser receives this key, so the website and API restrictions must be set in Google Cloud.

Google Maps displays the room’s own venue and origin pins. A participant requests personal directions explicitly. Google receives that participant’s starting point and the destination, and the route stays in that tab. Group ranking uses OpenStreetMap venue data and the app’s configured routing provider. [Maps JavaScript API usage and billing](https://developers.google.com/maps/documentation/javascript/usage-and-billing) · [Routes API quick reference](https://developers.google.com/maps/documentation/routes/quick-reference)

## Email

Use a dedicated Gmail sender with 2-Step Verification and an App Password where that account supports it. Set `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_TLS=1`, `SMTP_USER`, `SMTP_APP_PASSWORD` and `SMTP_FROM_EMAIL`. Set `SESSION_SECRET` to a stable random value of at least 32 characters. Render Free blocks port 587. Gmail SMTP needs a host where authenticated outbound SMTP is supported. Local Compose sends to Mailpit with `SMTP_TLS=0` on port 1025.

## Data and routing

Set `DATABASE_URL` to a PostgreSQL DSN with TLS if required by the database host. Enable PostGIS and test the startup migration with temporary credentials before switching production traffic. SQLite is adequate for local work. Redis is an optional Compose service reserved for future caching.

Set `OPENROUTESERVICE_API_KEY` for road travel times, route lines, time rings, and address lookups. Set `VALHALLA_URL` to your Valhalla deployment for group road-time ranking. Vercel uses public regional Overpass interpreters with Private.coffee as a fallback and a shared discovery quota. Set `OVERPASS_URL` to use your own interpreter, `regional` to enable those defaults locally, or an empty value to disable discovery. Set `GEOCODER_URL` to use a supported Nominatim-compatible lookup service. Use `PROVIDER_USER_AGENT` with an identifying contact and follow the provider’s usage policy. Overpass receives a search box based on a rounded center. [Public Overpass instances and usage policies](https://wiki.openstreetmap.org/wiki/Overpass_API#Public_Overpass_API_instances)

Set `OPEN_METEO_URL` to an Open-Meteo-compatible service origin for venue forecasts. Use `https://api.open-meteo.com` for eligible non-commercial deployments or a licensed service with `OPEN_METEO_API_KEY`. Forecast queries send the venue area and meeting hour. [Open-Meteo API documentation](https://open-meteo.com/en/docs)

## Metro and live traffic

Metro itinerary previews use published India Metro GTFS schedules for direct trips in Jaipur, Delhi NCR and Bengaluru. No account or key is needed. MeetHalf uses both locations locally to search the timetable and shows estimated walking time to and from the stations. [India Metro feed sources and licenses](https://github.com/reclaimchennai/India_GTFS)

Create a free TomTom developer account and add the Routing API key to Vercel Production as `TOMTOM_API_KEY`. Redeploy to enable personal live-traffic driving previews. MeetHalf caps these requests at 250 per day and keeps the key on the server. The free Google Maps traffic link is available without setup. Group rankings still use the configured road-time matrix provider. [TomTom plans and quotas](https://docs.tomtom.com/pricing) · [Google Maps URLs](https://developers.google.com/maps/documentation/urls/get-started)

## Calendar sync

Create a private subscription in **My meetings → Calendar sync**. Add the copied HTTPS link using Google Calendar's **From URL** option, Apple Calendar's **New Calendar Subscription**, or Outlook's **Subscribe from web** option. Updates go from MeetHalf to the calendar on its own refresh schedule. The feed contains meeting titles, dates and venue names. Replace or revoke the link to disable previous copies.
