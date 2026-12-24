"""The UK Reservoirs dashboard: built-in cards, for the reservoirs chosen at setup."""

from homeassistant.components import frontend
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.components.lovelace.dashboard import LovelaceConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.json import json_bytes, json_fragment

from .const import CONF_RESERVOIRS, DOMAIN
from .sensor import label, reservoir_key, unique_id

URL = "uk-water-reservoirs"
HISTORY_DAYS = 180


class _Dashboard(LovelaceConfig):
    """Read-only. Built each time it is opened: choosing an area after setup renames the entities."""

    mode = "yaml"

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, URL, {"mode": "yaml"})
        self._entry = entry

    async def async_get_info(self) -> dict:
        return {"mode": self.mode, "views": len(build(self.hass, self._entry)["views"])}

    async def async_load(self, force: bool) -> dict:
        return build(self.hass, self._entry)

    async def async_json(self, force: bool) -> json_fragment:
        return json_fragment(json_bytes(await self.async_load(force)))


def _chart(title: str, entities: list[dict]) -> dict:
    return {
        "type": "statistics-graph",
        "title": title,
        "entities": entities,
        "days_to_show": HISTORY_DAYS,
        "period": "day",
        "stat_types": ["mean"],
        "chart_type": "line",
        "min_y_axis": 0,
        "max_y_axis": 100,
        "grid_options": {"columns": "full"},
    }


def build(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    reg = er.async_get(hass)

    def entity(key: str) -> str | None:
        return reg.async_get_entity_id("sensor", DOMAIN, unique_id(key))

    percent = entity("england_percent")
    sections = [
        {
            "type": "grid",
            "cards": [
                {"type": "heading", "heading": "England", "icon": "mdi:waves"},
                {"type": "gauge", "entity": percent, "name": "Percent full", "min": 0, "max": 100},
                *(
                    {"type": "tile", "entity": entity(key), "name": name}
                    for key, name in [
                        ("vs_average_points", "Vs average"),
                        ("week_ending", "Week ending"),
                        ("under_50", "Under 50%"),
                        ("exceptionally_low", "Exceptionally low"),
                    ]
                ),
                _chart("England percent full", [{"entity": percent, "name": "England"}]),
            ],
        }
    ]
    chosen = [(name, entity(reservoir_key(name))) for name in entry.options.get(CONF_RESERVOIRS, [])]
    if chosen:
        sections.append(
            {
                "type": "grid",
                "cards": [
                    {"type": "heading", "heading": "Your reservoirs", "icon": "mdi:water"},
                    *(
                        {"type": "tile", "entity": e, "name": label(name), "state_content": ["state", "band"]}
                        for name, e in chosen
                    ),
                    _chart(
                        "Percent full",
                        [{"entity": e, "name": label(name)} for name, e in chosen],
                    ),
                ],
            }
        )
    return {"views": [{"title": "UK Reservoirs", "type": "sections", "max_columns": 2, "sections": sections}]}


def register(hass: HomeAssistant, entry: ConfigEntry) -> None:
    # Mirrors how lovelace registers its own dashboards. LOVELACE_DATA and LovelaceConfig
    # are internal API, so if a HA update breaks this, only the dashboard is lost.
    hass.data[LOVELACE_DATA].dashboards[URL] = _Dashboard(hass, entry)
    frontend.async_register_built_in_panel(
        hass,
        "lovelace",
        frontend_url_path=URL,
        sidebar_title="UK Reservoirs",
        sidebar_icon="mdi:waves",
        require_admin=False,
        config={"mode": "yaml"},
    )


def remove(hass: HomeAssistant) -> None:
    frontend.async_remove_panel(hass, URL, warn_if_unknown=False)
    if data := hass.data.get(LOVELACE_DATA):
        data.dashboards.pop(URL, None)
