"""Tests for the weather.com.cn HTTP client request headers."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from custom_components.weather_neko.spider import DEFAULT_HEADERS, WeatherNekoClient

TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 11, 18, 0, tzinfo=TZ)
CITY_REFERER = "https://www.weather.com.cn/weather1d/101290116.shtml"
SK_TEXT = (
    'var dataSK={"cityname":"昆明","temp":"20","SD":"50%","qy":"1010",'
    '"njd":"10km","wse":"5km/h","WS":"1级","weather":"晴",'
    '"weathercode":"d00","date":"12月11日","time":"17:50"}'
)


def test_default_headers_include_fetch_metadata() -> None:
    assert DEFAULT_HEADERS["Sec-Fetch-Dest"] == "script"
    assert DEFAULT_HEADERS["Sec-Fetch-Mode"] == "no-cors"
    assert DEFAULT_HEADERS["Sec-Fetch-Site"] == "same-site"


def test_current_request_uses_city_referer() -> None:
    calls: list[tuple[str, dict[str, str] | None]] = []

    async def fake_get(url: str, params=None, headers=None) -> str:
        calls.append((url, headers))
        return SK_TEXT

    async def run() -> None:
        client = WeatherNekoClient()
        try:
            client._get = fake_get  # type: ignore[method-assign]
            await client.async_fetch_current("101290116", NOW)
        finally:
            await client.close()

    asyncio.run(run())
    assert calls == [
        (
            "https://d1.weather.com.cn/sk_2d/101290116.html",
            {"Referer": CITY_REFERER},
        )
    ]


def test_weather_requests_use_city_referer() -> None:
    calls: list[tuple[str, dict[str, str] | None]] = []

    async def fake_get(url: str, params=None, headers=None) -> str:
        calls.append((url, headers))
        return SK_TEXT if "sk_2d" in url else ""

    async def fake_minutely(*args, **kwargs):
        return None

    async def run() -> None:
        client = WeatherNekoClient()
        try:
            client._get = fake_get  # type: ignore[method-assign]
            client.async_fetch_minutely = fake_minutely  # type: ignore[method-assign]
            await client.async_fetch_weather("101290116", NOW, 7)
        finally:
            await client.close()

    asyncio.run(run())
    assert len(calls) == 5
    assert all(headers == {"Referer": CITY_REFERER} for _, headers in calls)
    assert any("sk_2d/101290116" in url for url, _ in calls)
