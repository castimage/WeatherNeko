"""Async client for weather.com.cn endpoints."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any, Self

import httpx

from .admin import AdminIndex, alarm_matches, search_name_variants
from .alarm_filters import alarm_matches_filter
from .const import (
    ALARM_LIST_URL,
    DAILY_FORECAST_URL,
    DINGZHI_URL,
    FORECAST_URL,
    HOURLY_FORECAST_URL,
    INDEX_URL,
    MAX_FORECAST_DAYS,
    MINUTELY_URL,
    REFERER,
    REQUEST_RETRIES,
    REQUEST_TIMEOUT,
    SEARCH_URL,
    SK_URL,
    STATION_URL,
    USER_AGENT,
)
from .exceptions import WeatherNekoConnectionError, WeatherNekoParseError
from .models import (
    Alarm,
    CityResult,
    CurrentWeather,
    MinutelyForecast,
    WeatherSnapshot,
)
from .parsers import (
    alarm_level_rank,
    parse_alarm_detail,
    parse_alarm_list,
    parse_city_search,
    parse_dingzhi_alarms,
    parse_hour3data,
    parse_hourly_180h,
    parse_minutely,
    parse_observe24h,
    parse_sk_2d,
    parse_weather_index,
    parse_weixinfc,
    temperature_stats,
)

_LOGGER = logging.getLogger(__name__)


class WeatherNekoClient:
    """HTTP client and response parser facade."""

    def __init__(self, session: httpx.AsyncClient | None = None) -> None:
        self._session = session or httpx.AsyncClient(
            headers={
                "User-Agent": USER_AGENT,
                "Referer": REFERER,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Sec-Fetch-Dest": "script",
                "Sec-Fetch-Mode": "no-cors",
                "Sec-Fetch-Site": "same-site",
            },
            timeout=httpx.Timeout(REQUEST_TIMEOUT),
            follow_redirects=True,
        )
        self._owns_session = session is None
        self._alarm_cache: dict[str, Alarm] = {}
        self._coordinates: dict[str, tuple[float, float]] = {}

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.close()

    async def close(self) -> None:
        """Close the owned HTTP session."""
        if self._owns_session:
            await self._session.aclose()

    async def _get(self, url: str, params: dict[str, Any] | None = None) -> str:
        if "d1.weather.com.cn" in url and params:
            params = {k: v for k, v in params.items() if k != "_"}
        last_error: Exception | None = None
        for attempt in range(REQUEST_RETRIES):
            try:
                response = await self._session.get(url, params=params)
                response.raise_for_status()
                content_type = response.headers.get("content-type", "")
                if "charset" in content_type.lower():
                    return response.text
                try:
                    return response.content.decode("utf-8")
                except UnicodeDecodeError:
                    return response.content.decode("gb18030", errors="replace")
            except httpx.HTTPStatusError as err:
                last_error = err
                status = err.response.status_code
                if status not in (429, 500, 502, 503, 504):
                    raise WeatherNekoConnectionError(
                        f"{url} returned HTTP {status}"
                    ) from err
            except httpx.RequestError as err:
                last_error = err
            if attempt < REQUEST_RETRIES - 1:
                await asyncio.sleep(1.5**attempt)
        raise WeatherNekoConnectionError(
            f"{url} request failed: {last_error}"
        ) from last_error

    async def async_search_city(self, query: str) -> tuple[CityResult, ...]:
        """Search cities by name or code, including county and district names."""
        for candidate in search_name_variants(query):
            text = await self._get(SEARCH_URL, params={"cityname": candidate})
            results = parse_city_search(text)
            if results:
                return results
        return ()

    async def async_fetch_current(
        self,
        code: str,
        now: datetime | None = None,
    ) -> CurrentWeather:
        """Fetch current conditions for config flow validation."""
        moment = now or datetime.now().astimezone()
        text = await self._get(SK_URL.format(code=code), params={"_": _stamp(moment)})
        current = parse_sk_2d(text, moment)
        if not current.city_name and current.temperature is None:
            raise WeatherNekoParseError("empty current weather")
        return current

    async def async_fetch_minutely(
        self,
        code: str,
        now: datetime,
    ) -> MinutelyForecast | None:
        """Fetch the two-hour minutely precipitation, returning None on failure."""
        coordinates = self._coordinates.get(code)
        if coordinates is None:
            try:
                station_text = await self._get(
                    STATION_URL,
                    params={
                        "params": json.dumps(
                            {"method": "stationinfo", "areaid": code},
                            separators=(",", ":"),
                        )
                    },
                )
                station = json.loads(station_text)
                location = station.get("location") or {}
                latitude = float(location["lat"])
                longitude = float(location["lng"])
            except (WeatherNekoConnectionError, ValueError, KeyError, TypeError) as err:
                _LOGGER.debug("Station coordinates unavailable for %s: %s", code, err)
                return None
            coordinates = (latitude, longitude)
            self._coordinates[code] = coordinates

        latitude, longitude = coordinates
        try:
            text = await self._get(
                MINUTELY_URL,
                params={
                    "lat": latitude,
                    "lon": longitude,
                    "_": _stamp(now),
                },
            )
        except WeatherNekoConnectionError as err:
            _LOGGER.debug("Minutely forecast unavailable for %s: %s", code, err)
            return None
        return parse_minutely(text, now)

    async def async_fetch_weather(
        self,
        code: str,
        now: datetime,
        forecast_days: int,
    ) -> WeatherSnapshot:
        """Fetch current conditions, daily and hourly forecasts."""
        results = await asyncio.gather(
            self._get(SK_URL.format(code=code), params={"_": _stamp(now)}),
            self._get(INDEX_URL.format(code=code), params={"_": _stamp(now)}),
            self._get(FORECAST_URL.format(code=code)),
            self._get(DAILY_FORECAST_URL.format(code=code), params={"_": _stamp(now)}),
            self._get(HOURLY_FORECAST_URL.format(code=code), params={"_": _stamp(now)}),
            return_exceptions=True,
        )
        sk_result, index_result, page_result, daily_result, hourly_result = results

        if isinstance(sk_result, Exception) and isinstance(index_result, Exception):
            raise WeatherNekoConnectionError(
                f"weather endpoints failed: {sk_result}; {index_result}"
            ) from index_result

        current = CurrentWeather(
            city_name=None,
            temperature=None,
            humidity=None,
            pressure=None,
            visibility=None,
            wind_speed=None,
            wind_bearing=None,
            wind_force=None,
            wind_direction=None,
            condition_code=None,
            condition_text=None,
            aqi=None,
            pm25=None,
            rain_24h=None,
            limit_number=None,
            observed_at=None,
        )
        daily = ()
        life = ()
        if isinstance(index_result, str):
            index_current, daily, life = parse_weather_index(index_result, now)
            current = _merge_current(current, index_current)
        if isinstance(sk_result, str):
            current = _merge_current(parse_sk_2d(sk_result, now), current)

        if isinstance(daily_result, str):
            extended_daily = parse_weixinfc(daily_result, now)
            if extended_daily:
                daily = extended_daily
        else:
            _LOGGER.debug("15-day forecast unavailable: %s", daily_result)

        hourly = ()
        observations = ()
        if isinstance(hourly_result, str):
            hourly = parse_hourly_180h(hourly_result, now)
        else:
            _LOGGER.debug("Hourly forecast unavailable: %s", hourly_result)
        if isinstance(page_result, str):
            if not hourly:
                hourly = parse_hour3data(page_result, now)
            observations = parse_observe24h(page_result, now)
        else:
            _LOGGER.debug("Forecast page unavailable: %s", page_result)

        if (
            current.city_name is None
            and current.temperature is None
            and current.condition_code is None
            and not daily
            and not hourly
        ):
            raise WeatherNekoParseError("weather response contained no usable data")

        horizon = now + timedelta(hours=180)
        cutoff = now - timedelta(hours=3)
        hourly = tuple(item for item in hourly if cutoff <= item.datetime <= horizon)
        daily = daily[: min(forecast_days, MAX_FORECAST_DAYS)]
        minutely = await self.async_fetch_minutely(code, now)
        change, high, low = temperature_stats(observations)
        return WeatherSnapshot(
            current=current,
            daily=daily,
            hourly=hourly,
            life_indices=life,
            fetched_at=now,
            temperature_change_3h=change,
            temperature_max_24h=high,
            temperature_min_24h=low,
            minutely=minutely,
        )

    async def async_fetch_alarms(
        self,
        user_code: str | None,
        user_name: str,
        include_subregions: bool,
        fetch_details: bool,
        max_alerts: int,
        admin_index: AdminIndex | None,
        now: datetime,
        alarm_levels: tuple[str, ...] | None = None,
        alarm_types: tuple[str, ...] = (),
    ) -> tuple[Alarm, ...]:
        """Fetch and filter national alarms for one city."""
        text = await self._get(ALARM_LIST_URL, params={"_": _stamp(now)})
        alarms = parse_alarm_list(text, now.tzinfo)
        selected: list[Alarm] = []
        for alarm in alarms:
            if not alarm.admin_code and admin_index and alarm.region_name:
                area = admin_index.resolve_region(alarm.region_name)
                if area:
                    alarm = replace(alarm, admin_code=area.code)
            if user_code:
                if not alarm_matches(alarm.admin_code, user_code, include_subregions):
                    continue
            elif user_name and user_name not in alarm.region_name:
                continue
            if alarm_levels is not None and not alarm_matches_filter(
                alarm, alarm_levels, alarm_types
            ):
                continue
            selected.append(alarm)

        selected.sort(
            key=lambda item: (
                alarm_level_rank(item.level_code),
                item.issued_at.timestamp() if item.issued_at else 0,
            ),
            reverse=True,
        )
        selected = selected[:max_alerts]

        if user_code:
            try:
                text_dz = await self._get(
                    DINGZHI_URL.format(code=user_code),
                    params={"_": _stamp(now)},
                )
                contents = parse_dingzhi_alarms(text_dz)
                if contents:
                    selected = [
                        replace(
                            alarm,
                            content=contents.get(alarm.identifier) or alarm.content,
                        )
                        for alarm in selected
                    ]
            except WeatherNekoConnectionError as err:
                _LOGGER.debug("Dingzhi alarm content unavailable: %s", err)
                
        if fetch_details:
            selected = await self._fetch_details(selected, now)
        return tuple(
            alarm for alarm in selected if (alarm.msg_type or "").lower() != "cancel"
        )

    async def _fetch_details(
        self,
        alarms: list[Alarm],
        now: datetime,
    ) -> list[Alarm]:
        semaphore = asyncio.Semaphore(5)

        async def fetch(alarm: Alarm) -> Alarm:
            cached = self._alarm_cache.get(alarm.identifier)
            if cached is not None:
                return cached
            async with semaphore:
                try:
                    text = await self._get(alarm.url, params={"_": _stamp(now)})
                except WeatherNekoConnectionError as err:
                    _LOGGER.debug(
                        "Alarm detail failed for %s: %s", alarm.identifier, err
                    )
                    return alarm
                detail = parse_alarm_detail(text, alarm, now.tzinfo)
                self._alarm_cache[alarm.identifier] = detail
                return detail

        result = await asyncio.gather(*(fetch(alarm) for alarm in alarms))
        if len(self._alarm_cache) > 200:
            keep = {alarm.identifier for alarm in result}
            self._alarm_cache = {
                key: value for key, value in self._alarm_cache.items() if key in keep
            }
        return list(result)


def _stamp(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def _merge_current(primary: CurrentWeather, fallback: CurrentWeather) -> CurrentWeather:
    def pick(name: str) -> Any:
        value = getattr(primary, name)
        return value if value is not None else getattr(fallback, name)

    return CurrentWeather(
        city_name=pick("city_name"),
        temperature=pick("temperature"),
        humidity=pick("humidity"),
        pressure=pick("pressure"),
        visibility=pick("visibility"),
        wind_speed=pick("wind_speed"),
        wind_bearing=pick("wind_bearing"),
        wind_force=pick("wind_force"),
        wind_direction=pick("wind_direction"),
        condition_code=pick("condition_code"),
        condition_text=pick("condition_text"),
        aqi=pick("aqi"),
        pm25=pick("pm25"),
        rain_24h=pick("rain_24h"),
        limit_number=pick("limit_number"),
        observed_at=pick("observed_at"),
    )
