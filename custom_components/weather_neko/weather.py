"""Weather entity for WeatherNeko."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.components.weather import (
    Forecast,
    SingleCoordinatorWeatherEntity,
    WeatherEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    UnitOfLength,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.sun import is_up
from homeassistant.util import dt as dt_util

from .const import DOMAIN, WEATHER_SOURCE
from .coordinator import WeatherNekoCoordinator
from .parsers import (
    condition_from_code,
    condition_from_text,
    wind_bearing_from_direction,
    wind_speed_from_beaufort,
)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the city weather entity."""
    coordinator: WeatherNekoCoordinator = entry.runtime_data.coordinator
    async_add_entities([WeatherNekoWeather(coordinator)])


class WeatherNekoWeather(SingleCoordinatorWeatherEntity[WeatherNekoCoordinator]):
    """Weather entity backed by one city."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_native_pressure_unit = UnitOfPressure.HPA
    _attr_native_wind_speed_unit = UnitOfSpeed.KILOMETERS_PER_HOUR
    _attr_native_visibility_unit = UnitOfLength.KILOMETERS
    _attr_supported_features = (
        WeatherEntityFeature.FORECAST_DAILY
        | WeatherEntityFeature.FORECAST_HOURLY
        | WeatherEntityFeature.FORECAST_TWICE_DAILY
    )

    def __init__(self, coordinator: WeatherNekoCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.city_code}_weather"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.city_code)},
            name=coordinator.city_name,
            manufacturer=WEATHER_SOURCE,
            model="weather.com.cn",
            configuration_url=(
                f"https://www.weather.com.cn/weather/{coordinator.city_code}.shtml"
            ),
        )

    @property
    def _is_day(self) -> bool:
        try:
            return is_up(self.hass)
        except (AttributeError, TypeError):
            return True

    @property
    def condition(self) -> str | None:
        data = self.coordinator.data
        if data is None:
            return None
        current = data.current
        return condition_from_code(
            current.condition_code, self._is_day
        ) or condition_from_text(current.condition_text)

    @property
    def native_temperature(self) -> float | None:
        data = self.coordinator.data
        return data.current.temperature if data is not None else None

    @property
    def humidity(self) -> int | None:
        data = self.coordinator.data
        return data.current.humidity if data is not None else None

    @property
    def native_pressure(self) -> float | None:
        data = self.coordinator.data
        return data.current.pressure if data is not None else None

    @property
    def native_visibility(self) -> float | None:
        data = self.coordinator.data
        return data.current.visibility if data is not None else None

    @property
    def native_wind_speed(self) -> float | None:
        data = self.coordinator.data
        return data.current.wind_speed if data is not None else None

    @property
    def wind_bearing(self) -> int | None:
        data = self.coordinator.data
        return data.current.wind_bearing if data is not None else None

    @property
    def attribution(self) -> str:
        """Return the data provider shown by weather cards."""
        return WEATHER_SOURCE

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        data = self.coordinator.data
        if data is None:
            return {}
        current = data.current
        attributes: dict[str, object] = {
            "data_source": WEATHER_SOURCE,
            "city_code": self.coordinator.city_code,
            "city_name": self.coordinator.city_name,
            "fetched_at": data.fetched_at.isoformat(),
            "alarm_count": len(data.alarms),
            "alarm_titles": [alarm.title for alarm in data.alarms],
        }
        optional = {
            "aqi": current.aqi,
            "pm25": current.pm25,
            "rain_24h": current.rain_24h,
            "limit_number": current.limit_number,
            "wind_force": current.wind_force,
            "observed_at": (
                current.observed_at.isoformat() if current.observed_at else None
            ),
            "temperature_change_3h": data.temperature_change_3h,
            "temperature_max_24h": data.temperature_max_24h,
            "temperature_min_24h": data.temperature_min_24h,
        }
        attributes.update(
            {key: value for key, value in optional.items() if value is not None}
        )
        if data.life_indices:
            attributes["life_indices"] = {
                item.name: item.hint
                for item in data.life_indices
                if item.hint is not None
            }
        return attributes

    async def async_forecast_daily(self) -> list[Forecast]:
        """Return the configured daily forecast."""
        data = self.coordinator.data
        if data is None:
            return []
        result: list[Forecast] = []
        for item in data.daily[: self.coordinator.forecast_days]:
            condition = condition_from_code(item.condition_code, True) or "cloudy"
            local_midnight = dt_util.start_of_local_day(item.date)
            result.append(
                Forecast(
                    datetime=dt_util.as_utc(local_midnight).isoformat(),
                    condition=condition,
                    native_temperature=item.temperature_high,
                    native_templow=item.temperature_low,
                    native_wind_speed=wind_speed_from_beaufort(item.wind_force),
                    wind_bearing=wind_bearing_from_direction(item.wind_direction),
                )
            )
        return result

    async def async_forecast_twice_daily(self) -> list[Forecast]:
        """Return day/night forecast entries for twice-daily cards."""
        data = self.coordinator.data
        if data is None:
            return []
        result: list[Forecast] = []
        for item in data.daily[: self.coordinator.forecast_days]:
            midnight = dt_util.start_of_local_day(item.date)
            day_condition = condition_from_code(item.condition_code, True) or "cloudy"
            night_condition = (
                condition_from_code(
                    item.condition_code_night or item.condition_code,
                    False,
                )
                or "cloudy"
            )
            result.extend(
                [
                    Forecast(
                        datetime=dt_util.as_utc(
                            midnight + timedelta(hours=6)
                        ).isoformat(),
                        condition=day_condition,
                        native_temperature=item.temperature_high,
                        native_templow=item.temperature_low,
                        native_wind_speed=wind_speed_from_beaufort(item.wind_force),
                        wind_bearing=wind_bearing_from_direction(item.wind_direction),
                        is_daytime=True,
                    ),
                    Forecast(
                        datetime=dt_util.as_utc(
                            midnight + timedelta(hours=18)
                        ).isoformat(),
                        condition=night_condition,
                        native_temperature=item.temperature_low,
                        native_templow=item.temperature_low,
                        is_daytime=False,
                    ),
                ]
            )
        return result

    async def async_forecast_hourly(self) -> list[Forecast]:
        """Return the hourly forecast."""
        data = self.coordinator.data
        if data is None:
            return []
        result: list[Forecast] = []
        for item in data.hourly:
            condition = condition_from_code(
                item.condition_code,
                6 <= item.datetime.hour < 18,
            ) or condition_from_text(item.condition_text)
            if condition is None:
                condition = "cloudy"
            result.append(
                Forecast(
                    datetime=dt_util.as_utc(item.datetime).isoformat(),
                    condition=condition,
                    native_temperature=item.temperature,
                    native_wind_speed=(
                        item.wind_speed
                        if item.wind_speed is not None
                        else wind_speed_from_beaufort(item.wind_force)
                    ),
                    wind_bearing=(
                        item.wind_bearing
                        if item.wind_bearing is not None
                        else wind_bearing_from_direction(item.wind_direction)
                    ),
                    is_daytime=6 <= item.datetime.hour < 18,
                )
            )
        return result
