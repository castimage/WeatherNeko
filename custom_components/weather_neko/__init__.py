"""WeatherNeko integration setup."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from .admin import async_get_admin_index
from .models import WeatherNekoRuntimeData

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one city entry."""
    from homeassistant.const import Platform

    from .coordinator import WeatherNekoCoordinator
    from .spider import WeatherNekoClient

    client = WeatherNekoClient()
    try:
        try:
            admin_index = await async_get_admin_index(hass)
        except (OSError, ValueError) as err:
            _LOGGER.warning("Administrative index unavailable: %s", err)
            admin_index = None

        coordinator = WeatherNekoCoordinator(hass, entry, client, admin_index)
        await coordinator.async_config_entry_first_refresh()
        entry.runtime_data = WeatherNekoRuntimeData(
            coordinator=coordinator,
            client=client,
        )
        await hass.config_entries.async_forward_entry_setups(
            entry,
            [Platform.WEATHER, Platform.SENSOR, Platform.BINARY_SENSOR],
        )
    except Exception:
        await client.close()
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload one city entry."""
    from homeassistant.const import Platform

    unloaded = await hass.config_entries.async_unload_platforms(
        entry,
        [Platform.WEATHER, Platform.SENSOR, Platform.BINARY_SENSOR],
    )
    runtime = getattr(entry, "runtime_data", None)
    if unloaded and runtime is not None:
        await runtime.client.close()
    return unloaded
