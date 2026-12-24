from typing import Any

from homeassistant.config_entries import ConfigFlow, OptionsFlowWithReload
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
import voluptuous as vol

from .const import CONF_RESERVOIRS, DOMAIN
from .map_reader import CENTRES
from .sensor import label
from .zones import suggest

SUGGESTED = (
    "The reservoirs already selected are suggested for your area. "
    "Supplies are often blended, so they may not be the ones that supply you."
)
NONE_MAPPED = (
    "There is no suggestion for your area: it mostly uses groundwater, rivers, "
    "or a reservoir that this report does not cover."
)
NOT_KNOWN = "There is no suggestion: it is not confirmed which reservoirs, if any, supply your area."


# Any, not vol.Schema: HA >= 2026.10 types data_schema as probatio.Schema, which older HA does not have.
def _schema(reservoirs: list[str]) -> Any:
    return vol.Schema(
        {
            vol.Optional(CONF_RESERVOIRS, default=reservoirs): SelectSelector(
                SelectSelectorConfig(
                    options=[SelectOptionDict(value=n, label=label(n)) for n in sorted(CENTRES)],
                    multiple=True,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            )
        }
    )


class ReservoirMonitorFlow(ConfigFlow, domain=DOMAIN):
    """GOV.UK needs no key. Single instance enforced by manifest."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="UK Water Reservoir Monitor", data={}, options=user_input)
        home = self.hass.config
        suggested = await self.hass.async_add_executor_job(suggest, home.latitude, home.longitude)
        return self.async_show_form(
            step_id="user",
            data_schema=_schema(suggested or []),
            description_placeholders={
                "area": SUGGESTED if suggested else NOT_KNOWN if suggested is None else NONE_MAPPED
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return OptionsFlow()


class OptionsFlow(OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init", data_schema=_schema(self.config_entry.options.get(CONF_RESERVOIRS, []))
        )
