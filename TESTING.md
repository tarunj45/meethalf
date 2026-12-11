# Testing

Run `python -m unittest discover -s tests -v` for the Python suite and `npm test` for browser tests. Install requirements first, then run `npm ci` and `npx playwright install chromium`. Set `MEETHALF_BROWSER_CHANNEL=msedge` to use installed Edge. Browser tests start a separate loopback app and database. Clear only disposable test data between long test runs if the per-IP room-creation limit is reached.

Set `MEETHALF_TEST_BASE_URL` to run the browser tests against an existing instance you control. `MEETHALF_TEST_MAP_NETWORK=1` includes OpenFreeMap tile loading and pin selection. `MEETHALF_CAPTURE_SCREENSHOTS=1` refreshes the screenshots in `docs/screenshots/`. The split-host rehearsal served the generated Vercel assets and rewrote API requests at one loopback origin while the browser used a second origin and one-use WebSocket ticket.

The core suite covers spherical geometry, geometric median, directed Dijkstra and A*, reachability, Pareto filtering, interval matching, API authorization, OTP attempt limits and replay, guest conversion, state persistence, private coordinates, invite rotation, room expiry, voting and ICS. The browser suite covers six representative landing widths, the demo and Algorithm Lab, a WCAG axe scan of the Lab, and independent host and guest contexts in a real WebSocket room.

For a real local mail protocol check install `aiosmtpd==1.4.6` as a test tool and run `python -m scripts.smtp_smoke`. It opens a loopback SMTP sink and verifies both plain-text and HTML parts of the delivered OTP email. No external email is sent.

Compose/PostGIS and Gmail/Google OAuth have separate environment-dependent acceptance criteria. See [project state](PROJECT_STATE.md) for the verification record.
