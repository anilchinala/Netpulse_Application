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

```bash
python -m pytest -q
```

Devices and alerts are stored in the local `netpulse.db` SQLite file and persist across application restarts. The file is ignored by Git; tests and the CRUD demonstration use separate temporary databases. Schema creation at startup is for this lab, not a migration system.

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

```bash
curl -i -X PATCH http://127.0.0.1:8000/devices/RTR-401/status \
	-H 'Content-Type: application/json' -H 'X-Request-ID: lab-trace-401' \
	-d '{"status":"offline"}'
```

Search the console for `lab-trace-401` to connect `device_status_changed`, `offline_alert_created`, and `request_completed`. INFO records normal workflow and HTTP duration; WARNING records handled domain errors; ERROR records unexpected failures with sanitized stack frames. Business events describe work staged during the request: the `request_completed` status reflects whether its transaction committed.

Do not log request bodies, credentials, personal data, connection URLs, or raw exception messages. Case-insensitive masking of top-level `password`, `token`, `api_key`, `authorization`, and `secret` fields is only a last-resort safety net; nested values and arbitrary text are not redacted. Keep sensitive data out of URL paths and query strings as well. Unexpected errors are re-raised for ASGI handling, and Uvicorn or other external infrastructure may independently log exception details; secure and configure those logs separately.