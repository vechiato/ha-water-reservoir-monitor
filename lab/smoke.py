"""Lab smoke test. Run inside the container: podman exec -i -e PW=... hass-lab python3 - < lab/smoke.py"""

import asyncio
import os

import aiohttp

BASE, CLIENT, PW = "http://localhost:8123", "http://localhost:8123/", os.environ["PW"]
DOMAIN = "uk_water_reservoir_monitor"


async def token(s):
    r = await s.post(
        f"{BASE}/api/onboarding/users",
        json={"client_id": CLIENT, "name": "Lab", "username": "lab", "password": PW, "language": "en"},
    )
    if r.status == 200:
        code = (await r.json())["auth_code"]
    else:  # already onboarded: normal login flow
        flow = {"client_id": CLIENT, "handler": ["homeassistant", None], "redirect_uri": CLIENT}
        f = await (await s.post(f"{BASE}/auth/login_flow", json=flow)).json()
        login = {"username": "lab", "password": PW, "client_id": CLIENT}
        code = (await (await s.post(f"{BASE}/auth/login_flow/{f['flow_id']}", json=login)).json())["result"]
    grant = {"grant_type": "authorization_code", "code": code, "client_id": CLIENT}
    return (await (await s.post(f"{BASE}/auth/token", data=grant)).json())["access_token"]


async def main():
    async with aiohttp.ClientSession() as s:
        h = {"Authorization": f"Bearer {await token(s)}"}
        for step, body in [
            ("core_config", {}),
            ("analytics", {}),
            ("integration", {"client_id": CLIENT, "redirect_uri": CLIENT}),
        ]:
            await s.post(f"{BASE}/api/onboarding/{step}", json=body, headers=h)

        entries = await (await s.get(f"{BASE}/api/config/config_entries/entry", headers=h)).json()
        entry = next((e for e in entries if e["domain"] == DOMAIN), None)
        if not entry:
            flows = f"{BASE}/api/config/config_entries/flow"
            f = await (await s.post(flows, json={"handler": DOMAIN}, headers=h)).json()
            print("flow step:", f.get("type"), f.get("step_id"), f.get("errors"))
            f = await (await s.post(f"{flows}/{f['flow_id']}", json={}, headers=h)).json()
            print("flow result:", f.get("type"), f.get("title"))
            entry = f["result"]
            await asyncio.sleep(5)
        print("entry state:", entry.get("state"))

        states = await (await s.get(f"{BASE}/api/states", headers=h)).json()
        for st in sorted(states, key=lambda x: x["entity_id"]):
            if st["entity_id"].startswith("sensor.england_reservoirs"):
                a = st["attributes"]
                extra = {k: a.get(k) for k in ("band", "change", "week_ending")}
                print(f"  {st['entity_id']:50} {st['state']:>12} {a.get('unit_of_measurement', ''):10} {extra}")

        async with s.ws_connect(f"{BASE}/api/websocket") as ws:

            async def call(n, **msg):
                await ws.send_json({"id": n, **msg})
                return (await ws.receive_json()).get("result")

            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": h["Authorization"].split()[1]})
            await ws.receive_json()
            config = await call(1, type="lovelace/config", url_path="uk-water-reservoirs")
            print("dashboard sections:", config and len(config["views"][0]["sections"]))
            ids = [x["entity_id"] for x in states if x["entity_id"].startswith("sensor.england_reservoirs")]
            start = "2026-06-01T00:00:00Z"
            stats = await call(
                2, type="recorder/statistics_during_period", start_time=start, statistic_ids=ids, period="day"
            )
            for i, rows in stats.items():
                print(f"  {i:50} {len(rows)} days of history, first {rows[0]['mean']}, last {rows[-1]['mean']}")


asyncio.run(main())
