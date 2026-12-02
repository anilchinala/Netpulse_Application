# NetPulse

A layered FastAPI application for registering network devices and recording an alert when a device changes from online to offline. It does not contact devices or use a database.

## Setup and run

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for the interactive API documentation, or http://127.0.0.1:8000/openapi.json for its schema. FastAPI generates the schema from the route declarations and Pydantic models.

```bash
python -m pytest -q
```

Device and alert data are stored only in memory and reset when the application process restarts.

`GET /devices/summary` reports device counts and sorted unique types. `GET /devices/{device_id}/probe` simulates a network wait without contacting a device, changing its status, or recording an alert. Compare sequential and concurrent waits with:

```bash
python -m examples.async_probe_demo
```

## Architecture

This is a modular monolith: the routes, service, repository, and event hook run together as one application. Routes handle HTTP, the service enforces business rules, the repository owns storage, and the event hook records offline alerts. A later database repository can implement the same operations without changing the service's business rules.