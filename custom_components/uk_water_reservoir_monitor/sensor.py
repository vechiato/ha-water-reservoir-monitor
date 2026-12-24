from datetime import date

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .const import CONF_RESERVOIRS, DOMAIN
from .england import IN_WALES

M = SensorStateClass.MEASUREMENT
SENSORS = [
    SensorEntityDescription(
        key="england_percent",
        name="Percent full",
        native_unit_of_measurement=PERCENTAGE,
        state_class=M,
        suggested_display_precision=1,
        icon="mdi:gauge",
    ),
    # Percentage points, so not "%": 60% full against an average of 80% is -20 points, not -25%.
    SensorEntityDescription(
        key="vs_average_points",
        name="Vs average",
        native_unit_of_measurement="pp",
        state_class=M,
        suggested_display_precision=1,
        icon="mdi:delta",
    ),
    SensorEntityDescription(
        key="under_50",
        name="Under 50%",
        native_unit_of_measurement="reservoirs",
        state_class=M,
        icon="mdi:water-percent",
    ),
    SensorEntityDescription(
        key="exceptionally_low",
        name="Exceptionally low",
        native_unit_of_measurement="reservoirs",
        state_class=M,
        icon="mdi:water-alert",
    ),
    SensorEntityDescription(key="week_ending", name="Week ending", device_class=SensorDeviceClass.DATE),
]


def reservoir_key(reservoir: str) -> str:
    return f"reservoir_{slugify(reservoir)}"


def unique_id(key: str) -> str:
    return f"{DOMAIN}_england_{key}"


def label(reservoir: str) -> str:
    return f"{reservoir} (Wales)" if reservoir in IN_WALES else reservoir


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    entities = [
        *(EnglandSensor(coordinator, d) for d in SENSORS),
        *(ReservoirSensor(coordinator, name) for name in entry.options.get(CONF_RESERVOIRS, [])),
    ]
    # Reservoirs no longer chosen under Configure.
    reg, wanted = er.async_get(hass), {e.unique_id for e in entities}
    for old in er.async_entries_for_config_entry(reg, entry.entry_id):
        if old.unique_id not in wanted:
            reg.async_remove(old.entity_id)
    async_add_entities(entities)


class EnglandSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    _attr_attribution = "Contains Environment Agency data, Open Government Licence v3.0"

    def __init__(self, coordinator, description):
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = unique_id(description.key)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, "england")},
            name="England reservoirs",
            manufacturer="Environment Agency",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def available(self):
        return True  # the last good value stays, with its date, while GOV.UK is unreachable

    @property
    def _reading(self):
        return self.coordinator.data["values"].get(self.entity_description.key, {})

    @property
    def native_value(self):
        value = self._reading.get("value")
        return date.fromisoformat(value) if value and self.device_class == SensorDeviceClass.DATE else value

    @property
    def extra_state_attributes(self):
        return {k: v for k, v in self._reading.items() if k != "value"}


class ReservoirSensor(EnglandSensor):
    def __init__(self, coordinator, reservoir):
        super().__init__(
            coordinator,
            SensorEntityDescription(
                key=reservoir_key(reservoir),
                name=label(reservoir),
                native_unit_of_measurement=PERCENTAGE,
                state_class=M,
                icon="mdi:waves",
            ),
        )
        self._reservoir = reservoir

    @property
    def _reading(self):
        return self.coordinator.data["reservoirs"].get(self._reservoir, {})
