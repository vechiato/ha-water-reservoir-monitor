"""Lab smoke test: newest live report and map, read by the lab's own Python, Pillow and numpy.

podman exec -i -w /config hass-lab python3 - < lab/smoke.py
"""

import asyncio
import sys

import aiohttp

sys.path.insert(0, "/config")
from custom_components.uk_water_reservoir_monitor import england, map_reader

API = "https://www.gov.uk/api/content"


async def main():
    async with aiohttp.ClientSession(raise_for_status=True) as s:

        async def get(path):
            async with s.get(API + path) as r:
                return await r.json()

        series = england.newest_series(await get(england.COLLECTION))
        url, end = england.newest_report(await get(series))
        report = england.parse_report((await get(url))["details"]["body"], end)
        print(url, report, sep="\n")
        async with s.get(report["map_url"]) as r:
            svg = await r.text()
    reservoirs = map_reader.read_map(svg, map_reader.load_samples())
    for name, (percent, band) in reservoirs.items():
        print(f"  {name:26}{percent}%  {band}")
    print("unread:", sum(p is None for p, _ in reservoirs.values()))
    print("counts agree:", england.counts_agree(reservoirs, report))


asyncio.run(main())
