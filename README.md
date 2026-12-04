# NetPulse

A layered FastAPI application for registering network devices and recording an alert when a device changes from online to offline. It does not contact real devices.

## Setup and run

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --no-access-log
```

Open http://127.0.0.1:8000/docs for the interactive API documentation, or http://127.0.0.1:8000/openapi.json for its schema. FastAPI generates the schema from the route declarations and Pydantic models.

With the backend running, start the React dashboard in another terminal:

```bash
cd frontend
npm install
npm run build
npm run dev
```

Open the Vite URL printed in the terminal. The development server proxies `/api` requests to the FastAPI server on port 8000.

```bash
python -m pytest -q
```

Devices and alerts are stored in the local `netpulse.db` SQLite file and persist across application restarts. The file is ignored by Git; tests and the CRUD demonstration use separate temporary databases. Schema creation at startup is for this lab, not a migration system.

The isolated authentication tests also check that adding the users table preserves existing device and alert records, enforces unique usernames and valid roles, and excludes password hashes from public profiles.

## Security status

The API uses Argon2 password verification and 30-minute HS256 bearer tokens. `POST /auth/login` accepts a JSON username and password; `GET /auth/me` returns the authenticated user's public profile. Health, login, and API docs are public. Device, alert, analytics, and probe reads require an active user; registering a device and changing status require an admin. Missing or invalid tokens receive 401 with `WWW-Authenticate: Bearer`; a viewer attempting a write receives 403. Malformed JSON can receive 422 before authentication because FastAPI parses the request body first.

The dashboard now provides a login screen and keeps the access token and profile in memory only. Reloading requires signing in again. It shows the signed-in username and role, hides device-write controls from viewers, returns to login after a 401, and keeps the session while showing a permission error after a 403. The backend remains the authorization boundary. No users are created automatically; set local demo passwords and provision accounts in the account-seeding step before signing in. Do not expose this development application to untrusted networks. See [SECURITY_ASSESSMENT.md](SECURITY_ASSESSMENT.md) for controls and limitations.

Create an individual local user without putting the password in shell history or chat by running `python -m scripts.create_user cult_12 --role admin`. Enter a fresh password of at least 12 characters at the hidden terminal prompt. The command hashes it with Argon2 and refuses to overwrite an existing username.

Sign in as the active `cult_12` admin to create accounts from the dashboard. Choose **User** for read-only access or **Admin** for device-management access. Only `cult_12` can create accounts through `POST /auth/users`; other admins cannot. Passwords must be at least 12 characters. The local provisioning script requires direct access to the application host and database.

Set a strong random `JWT_SECRET_KEY` of at least 32 bytes in the environment or ignored `.env`. If absent, a random local key is generated in the ignored `.jwt_secret` file on first token use. Preserve that file across local restarts or existing tokens will become invalid; use managed secrets in deployment. `.env.example` contains placeholders only. `NETPULSE_CORS_ORIGINS` accepts a comma-separated allowlist and defaults to `http://localhost:5173` and `http://127.0.0.1:5173`.

Password hashing verifies a password against a slow Argon2 hash; JWT signing uses a secret to verify claims and does not encrypt the token. Local HTTP, production rate limiting, MFA, token refresh/revocation, password reset, and deployment secret management remain out of scope.

Back up the SQLite database using SQLite's online backup API before starting a version that adds tables. Startup creates missing tables without intentionally deleting device or alert records; it also runs the existing legacy device-ID migration. Keep backups outside the repository and protect them as sensitive data.

Run `python scripts/seed_devices.py` from the project root to add the 15 demo devices. Repeated runs skip matching names or IP addresses and never overwrite existing records. `GET /devices` supports `status`, `device_type`, case-insensitive `search` (ID, name, or IP), `limit` (1-100), and `offset` (0 or greater). Results are sorted by ID; with an offset but no limit, the page size is 20. Without either pagination parameter, all matches are returned.

`GET /devices/summary` reports device counts and sorted unique types. `GET /devices/{device_id}/probe` simulates a network wait without contacting a device, changing its status, or recording an alert. Compare sequential and concurrent waits with:

```bash
python -m examples.async_probe_demo
python -m examples.sqlite_crud_demo
```

## Architecture

This is a modular monolith: the routes, service, repository, and event hook run together as one application. Routes handle HTTP, the service enforces business rules, the repository owns storage, and the event hook records offline alerts. The SQLAlchemy repository implements the same contract as the in-memory repository. Each request commits its database transaction before its response, or rolls it back on failure, so an offline status and its alert are saved together.

## Python runtime

Uvicorn is the ASGI server and FastAPI is the ASGI application. ASGI supports asynchronous endpoints such as the simulated probe, while the older WSGI interface is synchronous. The probe checks the database using a synchronous dependency in a worker thread before awaiting the simulation, so its database lookup does not block the event loop.

## Logs and request tracing

NetPulse writes application events as one JSON object per line. Uvicorn's startup logs remain separate plain text; the run command disables its access logs, which otherwise may include query strings. An event includes `event`, `level`, `timestamp`, and, for HTTP requests, `request_id`; relevant events also include a safe `device_id`. A request ID identifies one HTTP request, while a device ID identifies a monitored device across many requests. Clients can supply `X-Request-ID` using 1-64 ASCII letters, numbers, underscores, or hyphens; otherwise NetPulse generates one and returns it in the response header.

Device IDs use `RT_001`, `SW_001`, or `SRV_001` format: `RT` for routers, `SW` for switches, and `SRV` for servers. The prefix must match the selected device type.

After obtaining an admin token securely and setting `NETPULSE_ACCESS_TOKEN` locally, an authenticated request can be traced with:

```bash
curl -i -X PATCH http://127.0.0.1:8000/devices/RT_401/status \
	-H 'Content-Type: application/json' -H 'X-Request-ID: lab-trace-401' \
	-H "Authorization: Bearer $NETPULSE_ACCESS_TOKEN" \
	-d '{"status":"offline"}'
```

Search the console for `lab-trace-401` to connect `device_status_changed`, `offline_alert_created`, and `request_completed`. INFO records normal workflow and HTTP duration; WARNING records handled domain errors; ERROR records unexpected failures with sanitized stack frames. Business events describe work staged during the request: the `request_completed` status reflects whether its transaction committed.

Do not log request bodies, credentials, personal data, connection URLs, or raw exception messages. Case-insensitive masking of top-level `password`, `token`, `api_key`, `authorization`, and `secret` fields is only a last-resort safety net; nested values and arbitrary text are not redacted. Keep sensitive data out of URL paths and query strings as well. Unexpected errors are re-raised for ASGI handling, and Uvicorn or other external infrastructure may independently log exception details; secure and configure those logs separately.
# Netpulse_Application