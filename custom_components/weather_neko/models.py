"""Data models for WeatherNeko."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .coordinator import WeatherNekoCoordinator
    from .spider import WeatherNekoClient


@dataclass(frozen=True, slots=True)
class CityResult:
    """A city returned by the weather.com.cn search endpoint."""

    code: str
    name: str
    province: str


@dataclass(frozen=True, slots=True)
class CurrentWeather:
    """Current observation parsed from sk_2d and weather_index."""

    city_name: str | None
    temperature: float | None
    humidity: int | None
    pressure: float | None
    visibility: float | None
    wind_speed: float | None
    wind_bearing: int | None
    wind_force: str | None
    wind_direction: str | None
    condition_code: str | None
    condition_text: str | None
    aqi: int | None
    pm25: int | None
    rain_24h: float | None
    limit_number: str | None
    observed_at: datetime | None


@dataclass(frozen=True, slots=True)
class DailyForecast:
    """One day of the daily forecast."""

    date: date
    condition_code: str | None
    temperature_high: float | None
    temperature_low: float | None
    wind_direction: str | None
    wind_force: str | None
    condition_code_night: str | None = None


@dataclass(frozen=True, slots=True)
class HourlyForecast:
    """One hourly forecast entry."""

    datetime: datetime
    condition_code: str | None
    condition_text: str | None
    temperature: float | None
    wind_direction: str | None
    wind_force: str | None
    wind_speed: float | None = None
    wind_bearing: int | None = None


@dataclass(frozen=True, slots=True)
class LifeIndex:
    """One life index entry."""

    key: str
    name: str
    hint: str | None
    description: str | None


@dataclass(frozen=True, slots=True)
class MinutelyForecast:
    """Two-hour minutely precipitation forecast."""

    summary: str | None
    precipitation_type: str | None
    times: tuple[datetime, ...]
    values: tuple[float, ...]
    updated_at: datetime | None

    @property
    def max_rate(self) -> float | None:
        """Return the strongest precipitation rate in the window."""
        return max(self.values) if self.values else None

    @property
    def has_precipitation(self) -> bool:
        """Return whether any minute has measurable precipitation."""
        return any(value > 0 for value in self.values)


@dataclass(frozen=True, slots=True)
class Alarm:
    """One weather alarm."""

    identifier: str
    admin_code: str | None
    region_name: str
    title: str
    type_code: str | None
    type_name: str | None
    level_code: str | None
    level_name: str | None
    issued_at: datetime | None
    expires_at: datetime | None
    content: str | None
    url: str
    longitude: float | None
    latitude: float | None
    references: str | None
    msg_type: str | None
    source: str


@dataclass(frozen=True, slots=True)
class WeatherSnapshot:
    """Weather data excluding alarms."""

    current: CurrentWeather
    daily: tuple[DailyForecast, ...]
    hourly: tuple[HourlyForecast, ...]
    life_indices: tuple[LifeIndex, ...]
    fetched_at: datetime
    temperature_change_3h: float | None = None
    temperature_max_24h: float | None = None
    temperature_min_24h: float | None = None
    minutely: MinutelyForecast | None = None


@dataclass(frozen=True, slots=True)
class WeatherNekoData(WeatherSnapshot):
    """Full coordinator payload."""

    alarms: tuple[Alarm, ...] = ()


@dataclass
class WeatherNekoRuntimeData:
    """Objects stored on the config entry."""

    coordinator: WeatherNekoCoordinator
    client: WeatherNekoClient
