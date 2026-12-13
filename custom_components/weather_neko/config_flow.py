"""Config and options flow for WeatherNeko."""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, OptionsFlowWithReload
from homeassistant.core import callback
from homeassistant.helpers import selector

from .admin import async_get_admin_index
from .const import (
    ALARM_LEVEL_NAMES,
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
    DEFAULT_ALARM_LEVELS,
    DEFAULT_ALARM_TYPES,
    DEFAULT_FETCH_DETAILS,
    DEFAULT_FORECAST_DAYS,
    DEFAULT_INCLUDE_SUBREGIONS,
    DEFAULT_MAX_ALERTS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_ALERTS_LIMIT,
    MAX_FORECAST_DAYS,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .exceptions import WeatherNekoError
from .models import CityResult
from .spider import WeatherNekoClient

_LOGGER = logging.getLogger(__name__)


class WeatherNekoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Configure one weather city."""

    VERSION = 1

    def __init__(self) -> None:
        self._results: tuple[CityResult, ...] = ()

    async def async_step_user(self, user_input=None):
        """Search for a city or accept a nine-digit code."""
        errors: dict[str, str] = {}
        if user_input is not None:
            query = str(user_input.get("city") or "").strip()
            if not query:
                errors["base"] = "invalid_city"
            else:
                async with WeatherNekoClient() as client:
                    try:
                        results = await client.async_search_city(query)
                    except WeatherNekoError:
                        errors["base"] = "cannot_connect"
                    else:
                        if results:
                            exact = next(
                                (item for item in results if item.code == query),
                                None,
                            )
                            if exact is not None:
                                return await self._async_create_entry(
                                    code=exact.code,
                                    name=exact.name,
                                    province=exact.province,
                                )
                            self._results = results
                            return await self.async_step_pick()
                        if _is_city_code(query):
                            try:
                                current = await client.async_fetch_current(query)
                            except WeatherNekoError:
                                errors["base"] = "cannot_connect"
                            else:
                                return await self._async_create_entry(
                                    code=query,
                                    name=current.city_name or query,
                                    province="",
                                )
                        else:
                            errors["base"] = "no_results"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("city"): selector.TextSelector(
                        selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_pick(self, user_input=None):
        """Pick one search result."""
        errors: dict[str, str] = {}
        if user_input is not None:
            code = str(user_input.get("city_code") or "")
            selected = next(
                (item for item in self._results if item.code == code),
                None,
            )
            if selected is None:
                errors["base"] = "invalid_code"
            else:
                return await self._async_create_entry(
                    code=selected.code,
                    name=selected.name,
                    province=selected.province,
                )

        if not self._results:
            return await self.async_step_user()

        options = {
            item.code: f"{item.name} · {item.province}" for item in self._results
        }
        return self.async_show_form(
            step_id="pick",
            data_schema=vol.Schema({vol.Required("city_code"): vol.In(options)}),
            errors=errors,
        )

    async def _async_create_entry(self, code: str, name: str, province: str):
        admin_code = None
        try:
            index = await async_get_admin_index(self.hass)
        except (OSError, ValueError) as err:
            _LOGGER.warning("Administrative index unavailable: %s", err)
        else:
            area = index.lookup(name, province)
            if area is not None:
                admin_code = area.code

        await self.async_set_unique_id(code)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=name,
            data={
                CONF_CITY_CODE: code,
                CONF_CITY_NAME: name,
                CONF_PROVINCE: province,
                CONF_ADMIN_CODE: admin_code,
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Return the options flow."""
        return WeatherNekoOptionsFlow()


class WeatherNekoOptionsFlow(OptionsFlowWithReload):
    """Edit polling and alarm options."""

    async def async_step_init(self, user_input=None):
        """Show options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                ),
                vol.Required(
                    CONF_INCLUDE_SUBREGIONS,
                    default=options.get(
                        CONF_INCLUDE_SUBREGIONS, DEFAULT_INCLUDE_SUBREGIONS
                    ),
                ): bool,
                vol.Required(
                    CONF_FETCH_DETAILS,
                    default=options.get(CONF_FETCH_DETAILS, DEFAULT_FETCH_DETAILS),
                ): bool,
                vol.Required(
                    CONF_MAX_ALERTS,
                    default=options.get(CONF_MAX_ALERTS, DEFAULT_MAX_ALERTS),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=1, max=MAX_ALERTS_LIMIT),
                ),
                vol.Required(
                    CONF_ALARM_LEVELS,
                    default=options.get(CONF_ALARM_LEVELS, DEFAULT_ALARM_LEVELS),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(value=code, label=name)
                            for code, name in ALARM_LEVEL_NAMES.items()
                        ],
                        multiple=True,
                        mode=selector.SelectSelectorMode.LIST,
                    )
                ),
                vol.Optional(
                    CONF_ALARM_TYPES,
                    default=options.get(CONF_ALARM_TYPES, DEFAULT_ALARM_TYPES),
                ): selector.TextSelector(
                    selector.TextSelectorConfig(
                        type=selector.TextSelectorType.TEXT,
                    )
                ),
                vol.Required(
                    CONF_FORECAST_DAYS,
                    default=options.get(CONF_FORECAST_DAYS, DEFAULT_FORECAST_DAYS),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(min=1, max=MAX_FORECAST_DAYS),
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)


def _is_city_code(value: str) -> bool:
    return len(value) == 9 and value.isdigit() and value.startswith("101")
