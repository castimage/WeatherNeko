"""Diagnostics for WeatherNeko."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant


def _jsonable(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for one entry."""
    data = entry.runtime_data.coordinator.data
    return {
        "entry": {
            "data": _jsonable(dict(entry.data)),
            "options": _jsonable(dict(entry.options)),
            "title": entry.title,
        },
        "data": _jsonable(asdict(data)) if data is not None else None,
    }
