"""Data update coordinator for WeatherNeko."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import (
    TimestampDataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .admin import AdminIndex
from .alarm_filters import (
    alarm_matches_filter,
    normalize_alarm_levels,
    normalize_alarm_types,
)
from .const import (
    CONF_ADMIN_CODE,
    CONF_ALARM_LEVELS,
    CONF_ALARM_TYPES,
    CONF_CITY_CODE,
    CONF_CITY_NAME,
    CONF_FETCH_DETAILS,
    CONF_FORECAST_DAYS,
    CONF_INCLUDE_SUBREGIONS,
    CONF_MAX_ALERTS,
    CONF_PROVINCE,
    CONF_SCAN_INTERVAL,
    DEFAULT_FETCH_DETAILS,
    DEFAULT_FORECAST_DAYS,
    DEFAULT_INCLUDE_SUBREGIONS,
    DEFAULT_MAX_ALERTS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    NAME,
)
from .exceptions import WeatherNekoError
from .models import WeatherNekoData
from .spider import WeatherNekoClient

_LOGGER = logging.getLogger(__name__)


class WeatherNekoCoordinator(TimestampDataUpdateCoordinator[WeatherNekoData]):
    """Fetch weather and alarms on a fixed interval."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: WeatherNekoClient,
        admin_index: AdminIndex | None,
    ) -> None:
        self.client = client
        self.admin_index = admin_index
        self.city_code = str(entry.data[CONF_CITY_CODE])
        self.city_name = str(entry.data.get(CONF_CITY_NAME) or self.city_code)
        self.province = str(entry.data.get(CONF_PROVINCE) or "")
        self.admin_code = entry.data.get(CONF_ADMIN_CODE)
        self.include_subregions = bool(
            entry.options.get(CONF_INCLUDE_SUBREGIONS, DEFAULT_INCLUDE_SUBREGIONS)
        )
        self.fetch_details = bool(
            entry.options.get(CONF_FETCH_DETAILS, DEFAULT_FETCH_DETAILS)
        )
        self.max_alerts = int(entry.options.get(CONF_MAX_ALERTS, DEFAULT_MAX_ALERTS))
        self.forecast_days = int(
            entry.options.get(CONF_FORECAST_DAYS, DEFAULT_FORECAST_DAYS)
        )
        self.alarm_levels = normalize_alarm_levels(entry.options.get(CONF_ALARM_LEVELS))
        self.alarm_types = normalize_alarm_types(entry.options.get(CONF_ALARM_TYPES))
        self._last_alarms = ()
        interval = int(entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{NAME} {self.city_name}",
            update_interval=timedelta(minutes=interval),
            always_update=False,
        )

    async def _async_update_data(self) -> WeatherNekoData:
        now = dt_util.now()
        try:
            snapshot = await self.client.async_fetch_weather(
                self.city_code,
                now,
                self.forecast_days,
            )
        except WeatherNekoError as err:
            raise UpdateFailed(f"weather update failed: {err}") from err

        try:
            alarms = await self.client.async_fetch_alarms(
                str(self.admin_code) if self.admin_code else None,
                self.city_name,
                self.include_subregions,
                self.fetch_details,
                self.max_alerts,
                self.admin_index,
                now,
                self.alarm_levels,
                self.alarm_types,
            )
        except WeatherNekoError as err:
            _LOGGER.warning("Alarm update failed for %s: %s", self.city_name, err)
            alarms = self._last_alarms
        else:
            self._last_alarms = alarms

        alarms = tuple(
            alarm
            for alarm in alarms
            if alarm_matches_filter(alarm, self.alarm_levels, self.alarm_types)
        )

        return WeatherNekoData(
            current=snapshot.current,
            daily=snapshot.daily,
            hourly=snapshot.hourly,
            life_indices=snapshot.life_indices,
            fetched_at=snapshot.fetched_at,
            temperature_change_3h=snapshot.temperature_change_3h,
            temperature_max_24h=snapshot.temperature_max_24h,
            temperature_min_24h=snapshot.temperature_min_24h,
            minutely=snapshot.minutely,
            alarms=alarms,
        )

    @property
    def device_identifier(self) -> tuple[str, str]:
        """Return the device registry identifier."""
        return (DOMAIN, self.city_code)
