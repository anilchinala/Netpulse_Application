"""Async simulation of a network device reachability probe."""

import asyncio


async def simulate_device_probe(device_id: str) -> dict[str, str | bool]:
    """Wait briefly and return a deterministic simulated-probe result."""
    await asyncio.sleep(0.2)
    return {"device_id": device_id, "reachable": True, "simulated": True}
