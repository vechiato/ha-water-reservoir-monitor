"""Config flow, setup, last good values and the repair notice against a test Home Assistant."""

from collections.abc import Callable
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.uk_water_reservoir_monitor import map_reader
from custom_components.uk_water_reservoir_monitor.const import DOMAIN
from custom_components.uk_water_reservoir_monitor.coordinator import STALE_ISSUE
from custom_components.uk_water_reservoir_monitor.england import API, COLLECTION
from custom_components.uk_water_reservoir_monitor.history import UNITS

from .conftest import FIX

LONDON = ["Lower Thames Group", "Lower Lee Group"]
E = "sensor.england_reservoirs_"
STORE = f"{DOMAIN}.england"


@pytest.fixture(autouse=True)
def setup(recorder_mock: None, enable_custom_integrations: None, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-12-24T12:00:00+00:00")


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    reservoirs = [*LONDON, "Vyrnwy", "Farmoor"]
    # History already imported, so these tests only see the regular update.
    entry = MockConfigEntry(domain=DOMAIN, data={"imported": [*UNITS, *reservoirs]}, options={"reservoirs": reservoirs})
    entry.add_to_hass(hass)
    return entry


def _stored(week: str = "2026-12-15") -> dict:
    def value(v: float | str) -> dict:
        return {"value": v, "week_ending": week}

    return {
        "map_url": "https://example.org/old_reservoir.svg",
        "values": {
            "week_ending": value(week),
            "england_percent": value(68.9),
            "vs_average_points": value(-15.6),
            "under_50": value(8),
            "exceptionally_low": value(9),
        },
        "reservoirs": {"Farmoor": value(94) | {"band": "normal", "change": 7}},
    }


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("home", "reservoirs", "text"),
    [
        ((51.5074, -0.1278), LONDON, "suggested for your area"),
        ((52.2053, 0.1218), [], "mostly uses groundwater"),
        ((52.3731, 4.8903), [], "not confirmed"),
    ],
    ids=["London", "Cambridge", "Amsterdam"],
)
async def test_user_flow(
    hass: HomeAssistant, gov_uk: Callable, home: tuple[float, float], reservoirs: list[str], text: str
) -> None:
    gov_uk()
    hass.config.latitude, hass.config.longitude = home
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    assert text in result["description_placeholders"]["area"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == {"reservoirs": reservoirs}


async def test_sensors(hass: HomeAssistant, entry: MockConfigEntry, gov_uk: Callable, hass_storage: dict) -> None:
    gov_uk()
    await _setup(hass, entry)
    states = {s.entity_id.removeprefix(E): s.state for s in hass.states.async_all("sensor")}
    assert states == {
        "percent_full": "72.7",
        "vs_average": "-13.2",
        "under_50": "8",
        "exceptionally_low": "6",
        "week_ending": "2026-12-22",
        "lower_thames_group": "80",
        "lower_lee_group": "83",
        "vyrnwy_wales": "93",
        "farmoor": "98",
    }
    farmoor = hass.states.get(f"{E}farmoor").attributes
    assert (farmoor["band"], farmoor["change"], farmoor["week_ending"]) == ("notably high", 6, "2026-12-22")
    assert hass_storage[STORE]["data"]["reservoirs"]["Farmoor"]["value"] == 98

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert await hass.config_entries.async_remove(entry.entry_id)
    assert STORE not in hass_storage


async def test_change_since_last_week(
    hass: HomeAssistant, entry: MockConfigEntry, gov_uk: Callable, hass_storage: dict
) -> None:
    gov_uk()
    hass_storage[STORE] = {"version": 1, "data": _stored()}
    await _setup(hass, entry)
    assert hass.states.get(f"{E}farmoor").attributes["change"] == 4


async def test_same_map_is_not_downloaded_again(
    hass: HomeAssistant, entry: MockConfigEntry, gov_uk: Callable, aioclient_mock: AiohttpClientMocker
) -> None:
    gov_uk()
    await _setup(hass, entry)
    assert aioclient_mock.call_count == 4
    await entry.runtime_data.async_refresh()
    assert aioclient_mock.call_count == 7
    assert hass.states.get(f"{E}farmoor").state == "98"


async def test_restart_while_gov_uk_is_down(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker, hass_storage: dict
) -> None:
    aioclient_mock.get(API + COLLECTION, status=503)
    hass_storage[STORE] = {"version": 1, "data": _stored()}
    await _setup(hass, entry)
    assert hass.states.get(f"{E}percent_full").state == "68.9"
    assert hass.states.get(f"{E}farmoor").attributes["week_ending"] == "2026-12-15"


async def test_first_setup_while_gov_uk_is_down(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(API + COLLECTION, status=503)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


@pytest.mark.parametrize("bad", ["layout", "counts", "not a picture"])
async def test_bad_map_keeps_last_week(
    hass: HomeAssistant, entry: MockConfigEntry, gov_uk: Callable, hass_storage: dict, bad: str
) -> None:
    if bad == "layout":
        gov_uk(svg=(FIX / "maps" / "Weekly_Reservoir_21072026.svg").read_text())
    elif bad == "counts":
        body = (FIX / "reports" / "2026-12-22.html").read_text()
        gov_uk(body=body.replace("Six reservoirs or", "Nine reservoirs or"))
    else:
        gov_uk(svg='<image href="data:image/png;base64,AAAA"/>')
    hass_storage[STORE] = {"version": 1, "data": _stored()}
    await _setup(hass, entry)
    assert hass.states.get(f"{E}week_ending").state == "2026-12-15"
    assert hass.states.get(f"{E}farmoor").state == "94"
    # The report text is separate from the map.
    assert hass.states.get(f"{E}percent_full").state == "72.7"
    assert hass.states.get(f"{E}percent_full").attributes["week_ending"] == "2026-12-22"


async def test_unread_reservoir_keeps_its_own_last_value(
    hass: HomeAssistant, entry: MockConfigEntry, gov_uk: Callable, hass_storage: dict
) -> None:
    gov_uk()
    hass_storage[STORE] = {"version": 1, "data": _stored()}
    real = map_reader.read_map

    def unread(svg: str, samples: list) -> dict:
        return real(svg, samples) | {"Farmoor": (None, "notably high")}

    with patch.object(map_reader, "read_map", unread):
        await _setup(hass, entry)
    farmoor = hass.states.get(f"{E}farmoor")
    assert (farmoor.state, farmoor.attributes["band"], farmoor.attributes["week_ending"]) == (
        "94",
        "normal",
        "2026-12-15",
    )
    assert hass.states.get(f"{E}lower_lee_group").state == "83"
    assert hass.states.get(f"{E}exceptionally_low").state == "9"  # counts need every reservoir


async def test_repair_notice(
    hass: HomeAssistant, entry: MockConfigEntry, gov_uk: Callable, freezer: FrozenDateTimeFactory
) -> None:
    gov_uk()
    issues = ir.async_get(hass)
    await _setup(hass, entry)
    freezer.move_to("2027-02-02T12:00:00+00:00")  # 42 days
    await entry.runtime_data.async_refresh()
    assert issues.async_get_issue(DOMAIN, STALE_ISSUE) is None
    freezer.move_to("2027-02-03T12:00:00+00:00")
    await entry.runtime_data.async_refresh()
    assert issues.async_get_issue(DOMAIN, STALE_ISSUE) is not None
    freezer.move_to("2026-12-29T12:00:00+00:00")  # stands in for a newer week arriving
    await entry.runtime_data.async_refresh()
    assert issues.async_get_issue(DOMAIN, STALE_ISSUE) is None


async def test_repair_notice_while_gov_uk_is_down(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker, hass_storage: dict
) -> None:
    aioclient_mock.get(API + COLLECTION, status=404)
    hass_storage[STORE] = {"version": 1, "data": _stored("2026-11-10")}
    await _setup(hass, entry)
    assert ir.async_get(hass).async_get_issue(DOMAIN, STALE_ISSUE) is not None


async def test_configure_changes_reservoirs(hass: HomeAssistant, entry: MockConfigEntry, gov_uk: Callable) -> None:
    gov_uk()
    await _setup(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"reservoirs": ["Rutland"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get(f"{E}rutland").state == "65"
    assert er.async_get(hass).async_get(f"{E}farmoor") is None


@pytest.mark.parametrize(
    "body", ["<p>Storage for England was 99%.</p>", "<p>In the week ending 22 December it rained.</p>"]
)
async def test_unclear_report_keeps_last_values(
    hass: HomeAssistant, entry: MockConfigEntry, gov_uk: Callable, hass_storage: dict, body: str
) -> None:
    """No week, or no map."""
    gov_uk(body=body)
    hass_storage[STORE] = {"version": 1, "data": _stored()}
    await _setup(hass, entry)
    assert hass.states.get(f"{E}percent_full").state == "68.9"
    assert hass.states.get(f"{E}farmoor").state == "94"


async def test_no_series_listed_keeps_last_values(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker, hass_storage: dict
) -> None:
    aioclient_mock.get(API + COLLECTION, json={"links": {}})
    hass_storage[STORE] = {"version": 1, "data": _stored()}
    await _setup(hass, entry)
    assert hass.states.get(f"{E}percent_full").state == "68.9"
