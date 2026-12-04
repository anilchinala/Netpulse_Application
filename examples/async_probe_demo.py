"""Demonstrate sequential and concurrent simulated probe execution."""

import asyncio
from time import perf_counter

from app.services.probe import simulate_device_probe


async def main() -> None:
    """Compare elapsed time for sequential and concurrent probe calls."""
    device_ids = ["RTR-101", "SW-102", "SRV-103"]

    started = perf_counter()
    sequential = [await simulate_device_probe(device_id) for device_id in device_ids]
    print(f"Sequential: {sequential} ({perf_counter() - started:.3f} seconds)")

    started = perf_counter()
    concurrent = await asyncio.gather(
        *(simulate_device_probe(device_id) for device_id in device_ids)
    )
    print(f"Concurrent: {concurrent} ({perf_counter() - started:.3f} seconds)")


if __name__ == "__main__":
    asyncio.run(main())
