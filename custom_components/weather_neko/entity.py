"""Shared entity base for WeatherNeko."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, WEATHER_SOURCE
from .coordinator import WeatherNekoCoordinator


class WeatherNekoEntity(CoordinatorEntity[WeatherNekoCoordinator]):
    """Base entity bound to one city device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: WeatherNekoCoordinator) -> None:
        super().__init__(coordinator)
        city_code = coordinator.city_code
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, city_code)},
            name=coordinator.city_name,
            manufacturer=WEATHER_SOURCE,
            model="weather.com.cn",
            configuration_url=f"https://www.weather.com.cn/weather/{city_code}.shtml",
        )

    @property
    def available(self) -> bool:
        """Return whether the coordinator has a successful update."""
        return super().available and self.coordinator.data is not None
