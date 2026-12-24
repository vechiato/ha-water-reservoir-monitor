"""Imports past weeks into long-term statistics, so charts are full from the first day."""

from datetime import datetime, time, timedelta
import logging

from homeassistant.components.recorder.models import StatisticData, StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from . import england
from .const import CONF_RESERVOIRS, DOMAIN
from .coordinator import async_read_reservoirs
from .sensor import reservoir_key, unique_id

_LOGGER = logging.getLogger(__name__)
# Stored value: (unit, recorder unit_class)
UNITS = {
    "england_percent": ("%", "unitless"),
    "vs_average_points": ("pp", None),
    "under_50": ("reservoirs", None),
    "exceptionally_low": ("reservoirs", None),
}


def _wanted(entry: ConfigEntry) -> list[str]:
    return [*UNITS, *entry.options.get(CONF_RESERVOIRS, [])]


def pending(entry: ConfigEntry) -> bool:
    """New installs, and reservoirs added later under Configure."""
    return set(_wanted(entry)) != set(entry.data.get("imported", []))


async def async_import_history(hass: HomeAssistant, entry: ConfigEntry) -> None:
    try:
        await _import(hass, entry)
    except Exception:  # history is a nice-to-have; retried on next setup
        _LOGGER.exception("Could not import reservoir history")


async def _import(hass: HomeAssistant, entry: ConfigEntry) -> None:
    done = entry.data.get("imported", [])
    if todo := [key for key in _wanted(entry) if key not in done]:
        await _import_keys(hass, todo)
    # Reservoirs no longer chosen are dropped, so choosing one again fills the gap.
    hass.config_entries.async_update_entry(entry, data={**entry.data, "imported": _wanted(entry)})


async def _import_keys(hass: HomeAssistant, keys: list[str]) -> None:
    history = await hass.async_add_executor_job(england.load_history)
    session = async_get_clientsession(hass)
    # Weeks published after this version was released.
    for report in await england.fetch_after(session, history[-1][0]["week_ending"]):
        history.append((report, await async_read_reservoirs(hass, session, report) if report["map_url"] else None))
    states = england.replay(history)

    uk = await dt_util.async_get_time_zone("Europe/London")
    now_hour = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    ends = [week for week, _ in states[1:]] + [dt_util.now(uk).date() + timedelta(days=1)]
    reg = er.async_get(hass)
    for key in keys:
        national = key in UNITS
        unit, unit_class = UNITS.get(key, ("%", "unitless"))
        entity_id = reg.async_get_entity_id("sensor", DOMAIN, unique_id(key if national else reservoir_key(key)))
        if not entity_id:
            continue
        # One row a day, repeated until the next week, so daily charts have no gaps.
        stats: list[StatisticData] = []
        for (week, state), end in zip(states, ends, strict=True):
            if not (reading := state["values" if national else "reservoirs"].get(key)):
                continue
            v = reading["value"]
            for n in range((end - week).days):
                if (start := datetime.combine(week + timedelta(days=n), time(12), uk)) < now_hour:
                    stats.append({"start": start, "mean": v, "min": v, "max": v})
        async_import_statistics(
            hass,
            {
                "source": "recorder",
                "statistic_id": entity_id,
                "name": None,
                "unit_of_measurement": unit,
                "unit_class": unit_class,
                "mean_type": StatisticMeanType.ARITHMETIC,
                "has_sum": False,
            },
            stats,
        )
    _LOGGER.info("Imported history up to %s for %s", states[-1][0], ", ".join(keys))
