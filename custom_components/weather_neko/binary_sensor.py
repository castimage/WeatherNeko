"""Stable alarm binary sensor for WeatherNeko automations."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .alarm_summary import alarm_summary_attributes
from .const import ALARM_LEVEL_ICONS, ALARM_LEVEL_RANK, DOMAIN
from .coordinator import WeatherNekoCoordinator
from .entity import WeatherNekoEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the stable alarm binary sensor."""
    coordinator: WeatherNekoCoordinator = entry.runtime_data.coordinator
    async_add_entities([WeatherNekoAlarmBinarySensor(coordinator)])


class WeatherNekoAlarmBinarySensor(WeatherNekoEntity, BinarySensorEntity):
    """One stable entity that is on while any filtered alarm is active."""

    _attr_should_poll = False
    _attr_entity_registry_enabled_default = True
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_name = "气象预警"

    def __init__(self, coordinator: WeatherNekoCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.city_code}_alarm"

    @property
    def is_on(self) -> bool:
        """Return True while at least one filtered alarm is active."""
        data = self.coordinator.data
        return bool(data and data.alarms)

    @property
    def icon(self) -> str:
        """Return an icon matching the highest active alarm level."""
        data = self.coordinator.data
        if not data or not data.alarms:
            return "mdi:shield-check-outline"
        highest = max(
            data.alarms,
            key=lambda item: ALARM_LEVEL_RANK.get(item.level_code or "", -1),
        )
        return ALARM_LEVEL_ICONS.get(highest.level_code or "", "mdi:alert")

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Return the summary used by automation templates."""
        data = self.coordinator.data
        return alarm_summary_attributes(data.alarms if data else ())
