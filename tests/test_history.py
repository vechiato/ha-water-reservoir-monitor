"""History import and dashboard."""

from collections.abc import Callable
import datetime as dt
import json

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.json import json_bytes
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.uk_water_reservoir_monitor.const import DOMAIN
from custom_components.uk_water_reservoir_monitor.dashboard import URL
from custom_components.uk_water_reservoir_monitor.england import API, COLLECTION
from custom_components.uk_water_reservoir_monitor.history import UNITS

from .conftest import FIX

E = "sensor.england_reservoirs_"
SERIES = "/government/publications/dry-weather-and-drought-in-england-2026-summary-reports"


@pytest.fixture(autouse=True)
def setup(recorder_mock: None, enable_custom_integrations: None, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-12-24T18:00:00+00:00")


async def _setup(hass: HomeAssistant, reservoirs: list[str]) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, options={"reservoirs": reservoirs})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    await async_wait_recording_done(hass)
    return entry


async def _stats(hass: HomeAssistant, name: str) -> dict[dt.date, float]:
    start = dt.datetime(2026, 6, 1, tzinfo=dt.UTC)
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, start, None, {E + name}, "hour", None, {"mean"}
    )
    return {dt.datetime.fromtimestamp(r["start"], dt.UTC).date(): r["mean"] for r in rows.get(E + name, [])}


async def test_history_has_a_value_every_day(hass: HomeAssistant, gov_uk: Callable) -> None:
    gov_uk()
    entry = await _setup(hass, ["Farmoor"])
    assert entry.data["imported"] == [*UNITS, "Farmoor"]

    england = await _stats(hass, "percent_full")
    assert list(england) == [dt.date(2026, 6, 23) + dt.timedelta(n) for n in range(185)]  # to 24 December
    assert england[dt.date(2026, 7, 27)] == 75.3
    assert england[dt.date(2026, 7, 28)] == 72
    assert england[dt.date(2026, 12, 3)] == 60.2  # not stated that week, so the week before stays

    farmoor = await _stats(hass, "farmoor")
    assert min(farmoor) == dt.date(2026, 7, 21)  # the first map
    assert farmoor[dt.date(2026, 12, 24)] == 98
    assert min(await _stats(hass, "exceptionally_low")) == dt.date(2026, 7, 28)  # 21 July has no bands


async def test_reservoir_added_later_gets_its_history(hass: HomeAssistant, gov_uk: Callable) -> None:
    gov_uk()
    entry = await _setup(hass, [])
    assert not await _stats(hass, "rutland")
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(result["flow_id"], {"reservoirs": ["Rutland"]})
    await hass.async_block_till_done(wait_background_tasks=True)
    await async_wait_recording_done(hass)
    assert len(await _stats(hass, "rutland")) == 157


async def test_weeks_after_the_release_come_from_gov_uk(
    hass: HomeAssistant, gov_uk: Callable, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to("2027-01-02T18:00:00+00:00")
    gov_uk()
    body = (FIX / "reports" / "2026-12-22.html").read_text()
    index = json.loads((FIX / "report_index.json").read_text())
    index["details"]["attachments"].insert(
        0, {"attachment_type": "html", "title": "Reports: 25 to 31 December 2026", "url": "/new"}
    )
    aioclient_mock.clear_requests()
    aioclient_mock.get(API + COLLECTION, json=json.loads((FIX / "collection.json").read_text()))
    aioclient_mock.get(API + SERIES, json=index)
    aioclient_mock.get(
        API + SERIES + "/dry-weather-and-drought-in-england-18-to-24-december-2026", json={"details": {"body": body}}
    )
    new = body.replace("22 December", "29 December").replace("72.7%", "75.1%")
    aioclient_mock.get(API + "/new", json={"details": {"body": new}})
    svg = (FIX / "maps" / "Weekly_Reservoir_22Dec_V3.svg").read_text()
    aioclient_mock.get(body.split('src="')[-1].split('"')[0], text=svg)
    await _setup(hass, ["Farmoor"])
    england = await _stats(hass, "percent_full")
    assert england[dt.date(2026, 12, 28)] == 72.7
    assert england[dt.date(2026, 12, 29)] == 75.1
    assert england[dt.date(2027, 1, 2)] == 75.1
    assert hass.states.get(f"{E}farmoor").attributes["change"] == 0


async def test_history_failure_is_retried(
    hass: HomeAssistant, gov_uk: Callable, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    gov_uk()

    async def down(*_: object) -> list:
        raise TimeoutError

    monkeypatch.setattr("custom_components.uk_water_reservoir_monitor.england.fetch_after", down)
    entry = await _setup(hass, ["Farmoor"])
    assert "imported" not in entry.data
    assert hass.states.get(f"{E}farmoor").state == "98"
    assert "Could not import reservoir history" in caplog.text


@pytest.mark.parametrize("reservoirs", [[], ["Vyrnwy", "Farmoor"]])
async def test_dashboard(hass: HomeAssistant, gov_uk: Callable, reservoirs: list[str]) -> None:
    gov_uk()
    entry = await _setup(hass, reservoirs)
    config = await hass.data[LOVELACE_DATA].dashboards[URL].async_load(False)
    sections = config["views"][0]["sections"]
    assert len(sections) == (2 if reservoirs else 1)
    text = json.dumps(config)
    assert "null" not in text  # every card has its entity
    assert (f"{E}vyrnwy_wales" in text) is bool(reservoirs)
    assert URL in hass.data["frontend_panels"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert URL not in hass.data["frontend_panels"]


async def test_dashboard_follows_renamed_entities(hass: HomeAssistant, gov_uk: Callable) -> None:
    """Choosing an area at the end of setup makes Home Assistant rename the entities."""
    gov_uk()
    await _setup(hass, [])
    dashboard = hass.data[LOVELACE_DATA].dashboards[URL]
    er.async_get(hass).async_update_entity(f"{E}percent_full", new_entity_id="sensor.garden_percent_full")
    await hass.async_block_till_done()
    gauge = (await dashboard.async_load(False))["views"][0]["sections"][0]["cards"][1]
    assert gauge["entity"] == "sensor.garden_percent_full"
    assert b"sensor.garden_percent_full" in json_bytes(await dashboard.async_json(False))  # what the browser gets
