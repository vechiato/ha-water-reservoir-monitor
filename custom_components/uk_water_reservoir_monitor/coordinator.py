"""One coordinator per country. Each keeps its last good values across failures and restarts."""

from datetime import date, timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from . import england, map_reader
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
# In winter 2025 to 2026 reports came up to five weeks apart.
STALE_AFTER = timedelta(days=42)
STALE_ISSUE = "england_no_new_week"


def england_store(hass: HomeAssistant) -> Store[dict]:
    return Store(hass, 1, f"{DOMAIN}.england")


def _read_map(svg: str) -> dict:
    return map_reader.read_map(svg, map_reader.load_samples())


async def async_read_reservoirs(hass: HomeAssistant, session, report: dict) -> dict | None:
    """The report's map, or None if it cannot be trusted."""
    svg = await england.fetch_map(session, report["map_url"])
    try:
        reservoirs = await hass.async_add_executor_job(_read_map, svg)
    except (ValueError, OSError) as err:  # not the known layout, or not a picture
        _LOGGER.warning("Not using the England map for %s: %s", report["week_ending"], err)
        return None
    if not england.counts_agree(reservoirs, report):
        _LOGGER.warning("Not using the England map for %s: it does not match the report", report["week_ending"])
        return None
    return reservoirs


class EnglandCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name="England reservoirs", update_interval=timedelta(hours=12)
        )
        self._store = england_store(hass)
        self._shipped = england.EMPTY

    async def async_start(self) -> None:
        """First refresh. With stored values, GOV.UK being down does not stop the setup."""
        if stored := await self._store.async_load():
            self.data = stored
            await self.async_refresh()
        else:
            # Gives the first live week something to compare with. Not shown until GOV.UK has answered once.
            history = await self.hass.async_add_executor_job(england.load_history)
            self._shipped = england.replay(history)[-1][1]
            await self.async_config_entry_first_refresh()

    async def _async_update_data(self) -> dict:
        old = self.data or self._shipped
        try:
            new = await self._fetch(old)
        except LookupError as err:
            self._check_stale(old)
            raise UpdateFailed(f"Unexpected answer from GOV.UK: {err!r}") from err
        except Exception:
            self._check_stale(old)
            raise
        self._check_stale(new)
        if new != old:
            await self._store.async_save(new)
        return new

    async def _fetch(self, old: dict) -> dict:
        session = async_get_clientsession(self.hass)
        report = await england.fetch_newest(session)
        if report["week_ending"] is None:
            _LOGGER.warning("The newest England report does not say clearly which week it covers, keeping the last one")
            return old
        reservoirs = None
        if report["map_url"] is None:
            _LOGGER.warning("The England report for %s has no reservoir map", report["week_ending"])
        elif report["map_url"] != old["map_url"]:
            reservoirs = await async_read_reservoirs(self.hass, session, report)
        return england.merge(old, report, reservoirs)

    def _check_stale(self, data: dict) -> None:
        if not (week := data["values"].get("week_ending")):
            return
        if dt_util.now().date() - date.fromisoformat(week["value"]) > STALE_AFTER:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                STALE_ISSUE,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=STALE_ISSUE,
                translation_placeholders={"week_ending": week["value"], "days": str(STALE_AFTER.days)},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, STALE_ISSUE)
