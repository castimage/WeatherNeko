"""Dynamic alarm sensors for WeatherNeko."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .alarm_summary import alarm_summary_attributes, highest_alarm
from .const import ALARM_LEVEL_ICONS, DOMAIN
from .coordinator import WeatherNekoCoordinator
from .entity import WeatherNekoEntity
from .models import Alarm

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the stable alarm count and dynamic alarm sensors."""
    coordinator: WeatherNekoCoordinator = entry.runtime_data.coordinator
    async_add_entities(
        [
            AlarmCountSensor(coordinator),
            HighestAlarmLevelSensor(coordinator),
            MinutelyPrecipitationSensor(coordinator),
        ]
    )
    manager = AlarmEntityManager(hass, coordinator, async_add_entities)
    entry.async_on_unload(manager.async_stop)
    manager.async_start()


class AlarmCountSensor(WeatherNekoEntity, SensorEntity):
    """Stable count of alarms after the configured filters."""

    _attr_should_poll = False
    _attr_entity_registry_enabled_default = True
    _attr_name = "预警数量"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: WeatherNekoCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.city_code}_alarm_count"

    @property
    def native_value(self) -> int:
        """Return the number of active filtered alarms."""
        data = self.coordinator.data
        return len(data.alarms) if data else 0

    @property
    def icon(self) -> str:
        """Return a level-specific icon while alarms are active."""
        data = self.coordinator.data
        if not data or not data.alarms:
            return "mdi:shield-check-outline"
        return "mdi:alert-circle-outline"

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Return the same automation summary as the binary sensor."""
        data = self.coordinator.data
        return alarm_summary_attributes(data.alarms if data else ())


class HighestAlarmLevelSensor(WeatherNekoEntity, SensorEntity):
    """Stable highest active alarm level."""

    _attr_should_poll = False
    _attr_entity_registry_enabled_default = True
    _attr_name = "最高预警级别"

    def __init__(self, coordinator: WeatherNekoCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.city_code}_highest_alarm_level"

    @property
    def native_value(self) -> str:
        """Return the highest active level, or a stable '无' value."""
        data = self.coordinator.data
        highest = highest_alarm(data.alarms if data else ())
        if highest is None:
            return "无"
        return highest.level_name or highest.level_code or "未知"

    @property
    def icon(self) -> str:
        """Return an icon matching the highest active level."""
        data = self.coordinator.data
        highest = highest_alarm(data.alarms if data else ())
        if highest is None:
            return "mdi:shield-check-outline"
        return ALARM_LEVEL_ICONS.get(highest.level_code or "", "mdi:alert")

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Return counts and types for the current summary."""
        data = self.coordinator.data
        return alarm_summary_attributes(data.alarms if data else ())


class MinutelyPrecipitationSensor(WeatherNekoEntity, SensorEntity):
    """Two-hour minutely precipitation summary."""

    _attr_should_poll = False
    _attr_entity_registry_enabled_default = True
    _attr_name = "分钟降水"
    _attr_icon = "mdi:weather-pouring"

    def __init__(self, coordinator: WeatherNekoCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}_{coordinator.city_code}_minutely"

    @property
    def native_value(self) -> str | None:
        """Return the provider's plain-language two-hour summary."""
        data = self.coordinator.data
        return data.minutely.summary if data and data.minutely else None

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Return the minutely timeline for templates and charts."""
        data = self.coordinator.data
        minutely = data.minutely if data else None
        if minutely is None:
            return {}
        attributes: dict[str, object] = {
            "precipitation_type": minutely.precipitation_type,
            "max_rate": minutely.max_rate,
            "has_precipitation": minutely.has_precipitation,
            "updated_at": (
                minutely.updated_at.isoformat() if minutely.updated_at else None
            ),
            "times": [item.isoformat() for item in minutely.times],
            "values": list(minutely.values),
        }
        return {key: value for key, value in attributes.items() if value is not None}


class AlarmEntityManager:
    """Keep one sensor per current alarm."""

    def __init__(
        self,
        hass: HomeAssistant,
        coordinator: WeatherNekoCoordinator,
        async_add_entities: AddEntitiesCallback,
    ) -> None:
        self.hass = hass
        self.coordinator = coordinator
        self._async_add_entities = async_add_entities
        self._entities: dict[str, AlarmSensor] = {}
        self._unsub: Callable[[], None] | None = None
        self._removal_tasks: set[asyncio.Task[None]] = set()

    @callback
    def async_start(self) -> None:
        """Create current alarms and subscribe to updates."""
        self._sync()
        self._unsub = self.coordinator.async_add_listener(self._sync)

    @callback
    def async_stop(self) -> None:
        """Stop listening and cancel pending removals."""
        if self._unsub is not None:
            self._unsub()
            self._unsub = None
        for task in list(self._removal_tasks):
            task.cancel()
        self._removal_tasks.clear()

    @callback
    def _sync(self) -> None:
        data = self.coordinator.data
        if data is None:
            return
        current = {alarm.identifier: alarm for alarm in data.alarms}

        for identifier, entity in list(self._entities.items()):
            if identifier not in current:
                self._entities.pop(identifier, None)
                self._schedule_remove(entity)

        new_entities: list[AlarmSensor] = []
        for identifier, alarm in current.items():
            entity = self._entities.get(identifier)
            if entity is None:
                entity = AlarmSensor(self.coordinator, alarm)
                self._entities[identifier] = entity
                new_entities.append(entity)
            else:
                entity.async_write_ha_state()

        if new_entities:
            try:
                self._async_add_entities(new_entities)
            except (RuntimeError, ValueError) as err:
                _LOGGER.debug("Could not add alarm entities: %s", err)

    def _schedule_remove(self, entity: AlarmSensor) -> None:
        async def remove() -> None:
            try:
                await entity.async_remove()
            except (RuntimeError, ValueError) as err:
                _LOGGER.debug("Could not remove alarm entity: %s", err)

        task = self.hass.async_create_task(remove())
        self._removal_tasks.add(task)
        task.add_done_callback(self._removal_tasks.discard)


class AlarmSensor(WeatherNekoEntity, SensorEntity):
    """One sensor for one weather alarm."""

    _attr_should_poll = False
    _attr_entity_registry_enabled_default = True

    def __init__(
        self,
        coordinator: WeatherNekoCoordinator,
        alarm: Alarm,
    ) -> None:
        super().__init__(coordinator)
        self._identifier = alarm.identifier
        self._attr_unique_id = f"{DOMAIN}_{coordinator.city_code}_{alarm.identifier}"
        self._attr_name = _alarm_name(alarm)
        self._attr_suggested_object_id = (
            f"{DOMAIN}_{coordinator.city_code}_"
            f"{alarm.type_code or 'alarm'}_{alarm.level_code or 'level'}"
        )

    @property
    def _alarm(self) -> Alarm | None:
        data = self.coordinator.data
        if data is None:
            return None
        for alarm in data.alarms:
            if alarm.identifier == self._identifier:
                return alarm
        return None

    @property
    def available(self) -> bool:
        """Return whether this alarm still exists."""
        return super().available and self._alarm is not None

    @property
    def native_value(self) -> str | None:
        """Return the alarm level."""
        alarm = self._alarm
        if alarm is None:
            return None
        return alarm.level_name or alarm.level_code

    @property
    def icon(self) -> str:
        """Return a level-specific icon."""
        alarm = self._alarm
        if alarm is None:
            return "mdi:alert"
        return ALARM_LEVEL_ICONS.get(alarm.level_code or "", "mdi:alert")

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        alarm = self._alarm
        if alarm is None:
            return {}
        attributes: dict[str, object] = {
            "alert_id": alarm.identifier,
            "region": alarm.region_name,
            "title": alarm.title,
            "type": alarm.type_name,
            "type_code": alarm.type_code,
            "level": alarm.level_name,
            "level_code": alarm.level_code,
            "issued_at": alarm.issued_at.isoformat() if alarm.issued_at else None,
            "expires_at": alarm.expires_at.isoformat() if alarm.expires_at else None,
            "content": alarm.content,
            "url": alarm.url,
            "latitude": alarm.latitude,
            "longitude": alarm.longitude,
            "references": alarm.references,
            "msg_type": alarm.msg_type,
            "source": alarm.source,
        }
        return {key: value for key, value in attributes.items() if value is not None}


def _alarm_name(alarm: Alarm) -> str:
    type_name = (alarm.type_name or "").replace("预警", "")
    level_name = (alarm.level_name or "").replace("预警", "")
    if type_name and level_name:
        return f"{type_name}{level_name}预警"
    if type_name:
        return f"{type_name}预警"
    if level_name:
        return f"{level_name}预警"
    return "气象预警"
