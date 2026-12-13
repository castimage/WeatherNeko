from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.weather_neko.const import DOMAIN
from custom_components.weather_neko.models import (
    Alarm,
    CityResult,
    CurrentWeather,
    DailyForecast,
    HourlyForecast,
    LifeIndex,
    WeatherNekoData,
    WeatherSnapshot,
)
from custom_components.weather_neko.spider import WeatherNekoClient

TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 11, 18, 0, tzinfo=TZ)


def _snapshot() -> WeatherSnapshot:
    return WeatherSnapshot(
        current=CurrentWeather(
            city_name="北京",
            temperature=-3.3,
            humidity=61,
            pressure=1032,
            visibility=8,
            wind_speed=2,
            wind_bearing=45,
            wind_force="1级",
            wind_direction="东北风",
            condition_code="d01",
            condition_text="多云",
            aqi=86,
            pm25=86,
            rain_24h=0,
            limit_number="4和9",
            observed_at=NOW,
        ),
        daily=(
            DailyForecast(
                date=date(2026, 12, 11),
                condition_code="01",
                temperature_high=-2,
                temperature_low=-9,
                wind_direction="东北风",
                wind_force="<3级",
            ),
        ),
        hourly=(
            HourlyForecast(
                datetime=NOW,
                condition_code="n02",
                condition_text="阴",
                temperature=-7,
                wind_direction="北风",
                wind_force="<3级",
            ),
        ),
        life_indices=(
            LifeIndex(key="uv", name="紫外线强度指数", hint="最弱", description="弱"),
        ),
        fetched_at=NOW,
        temperature_change_3h=1.2,
        temperature_max_24h=-1.5,
        temperature_min_24h=-7.4,
    )


def _alarm() -> Alarm:
    return Alarm(
        identifier="11010841600000_20261211180300",
        admin_code="110108",
        region_name="北京市海淀区",
        title="北京市海淀区发布道路结冰黄色预警信号",
        type_code="14",
        type_name="道路结冰",
        level_code="02",
        level_name="黄色",
        issued_at=NOW,
        expires_at=NOW + timedelta(days=1),
        content="道路结冰",
        url="https://example.invalid/alarm.html",
        longitude=116.3,
        latitude=39.9,
        references=None,
        msg_type="Alert",
        source="detail",
    )


async def test_setup_creates_weather_and_alarm_sensor(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="北京",
        data={
            "city_code": "101010100",
            "city_name": "北京",
            "province": "北京",
            "admin_code": "11",
        },
        options={},
        unique_id="101010100",
    )
    entry.add_to_hass(hass)

    with (
        patch(
            "custom_components.weather_neko.spider.WeatherNekoClient.async_fetch_weather",
            new=AsyncMock(return_value=_snapshot()),
        ),
        patch(
            "custom_components.weather_neko.spider.WeatherNekoClient.async_fetch_alarms",
            new=AsyncMock(return_value=(_alarm(),)),
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    weather = hass.states.async_all("weather")
    assert len(weather) == 1
    assert weather[0].attributes["alarm_count"] == 1
    assert weather[0].attributes["life_indices"]["紫外线强度指数"] == "最弱"

    registry = er.async_get(hass)
    registered = registry.async_get(weather[0].entity_id)
    assert registered is not None
    assert registered.unique_id == "weather_neko_101010100_weather"

    alarms = [
        state
        for state in hass.states.async_all("sensor")
        if state.attributes.get("alert_id") == _alarm().identifier
    ]
    assert len(alarms) == 1
    assert alarms[0].state == "黄色"
    assert alarms[0].attributes["type"] == "道路结冰"

    binary = hass.states.async_all("binary_sensor")
    assert len(binary) == 1
    assert binary[0].state == "on"
    assert binary[0].attributes["alarm_count"] == 1
    assert binary[0].attributes["highest_level"] == "黄色"
    assert binary[0].attributes["alarm_types"] == ["道路结冰"]
    assert binary[0].attributes["level_counts"]["黄色"] == 1

    counts = [
        state
        for state in hass.states.async_all("sensor")
        if state.entity_id.endswith("预警数量")
    ]
    assert len(counts) == 1
    assert counts[0].state == "1"

    highest = [
        state
        for state in hass.states.async_all("sensor")
        if state.entity_id.endswith("最高预警级别")
    ]
    assert len(highest) == 1
    assert highest[0].state == "黄色"

    data = entry.runtime_data.coordinator.data
    entry.runtime_data.coordinator.async_set_updated_data(
        WeatherNekoData(
            current=data.current,
            daily=data.daily,
            hourly=data.hourly,
            life_indices=data.life_indices,
            fetched_at=data.fetched_at,
            temperature_change_3h=data.temperature_change_3h,
            temperature_max_24h=data.temperature_max_24h,
            temperature_min_24h=data.temperature_min_24h,
            alarms=(),
        )
    )
    await hass.async_block_till_done()
    assert not [
        state
        for state in hass.states.async_all("sensor")
        if state.attributes.get("alert_id") == _alarm().identifier
    ]
    binary = hass.states.async_all("binary_sensor")
    assert binary[0].state == "off"
    assert binary[0].attributes["alarm_count"] == 0
    highest = [
        state
        for state in hass.states.async_all("sensor")
        if state.entity_id.endswith("最高预警级别")
    ]
    assert highest[0].state == "无"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_city_search_retries_district_without_suffix(monkeypatch):
    client = WeatherNekoClient()
    calls: list[str] = []

    async def fake_get(url, params=None):
        calls.append(params["cityname"])
        if params["cityname"] == "海淀区":
            return "null"
        return (
            '([{"ref":"101010200~beijing~海淀~Haidian~海淀~Haidian~'
            '10~100080~HD~北京"}])'
        )

    monkeypatch.setattr(client, "_get", fake_get)
    try:
        results = await client.async_search_city("海淀区")
    finally:
        await client.close()

    assert calls == ["海淀区", "海淀"]
    assert results[0].code == "101010200"


async def test_alarm_filters_remove_sensor_on_reload(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="北京",
        data={
            "city_code": "101010100",
            "city_name": "北京",
            "province": "北京",
            "admin_code": "11",
        },
        options={"alarm_levels": ["02"], "alarm_types": "道路"},
        unique_id="101010100",
    )
    entry.add_to_hass(hass)

    with (
        patch(
            "custom_components.weather_neko.spider.WeatherNekoClient.async_fetch_weather",
            new=AsyncMock(return_value=_snapshot()),
        ),
        patch(
            "custom_components.weather_neko.spider.WeatherNekoClient.async_fetch_alarms",
            new=AsyncMock(return_value=(_alarm(),)),
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert [
            state
            for state in hass.states.async_all("sensor")
            if state.attributes.get("alert_id") == _alarm().identifier
        ]

        hass.config_entries.async_update_entry(
            entry,
            options={
                **entry.options,
                "alarm_levels": ["04"],
            },
        )
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    assert not [
        state
        for state in hass.states.async_all("sensor")
        if state.attributes.get("alert_id") == _alarm().identifier
    ]
    weather = hass.states.async_all("weather")
    assert weather[0].attributes["alarm_count"] == 0
    binary = hass.states.async_all("binary_sensor")
    assert binary[0].state == "off"
    assert binary[0].attributes["alarm_count"] == 0
    highest = [
        state
        for state in hass.states.async_all("sensor")
        if state.entity_id.endswith("最高预警级别")
    ]
    assert highest[0].state == "无"


async def test_config_flow_creates_entry(hass):
    with patch(
        "custom_components.weather_neko.spider.WeatherNekoClient.async_search_city",
        new=AsyncMock(
            return_value=(CityResult(code="101010100", name="北京", province="北京"),)
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": "user"},
        )
        assert result["type"] == "form"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"city": "北京"},
        )
        assert result["type"] == "form"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"city_code": "101010100"},
        )
        assert result["type"] == "create_entry"
        assert result["title"] == "北京"

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].data["admin_code"] == "11"


async def test_config_flow_creates_district_entry(hass):
    with patch(
        "custom_components.weather_neko.spider.WeatherNekoClient.async_search_city",
        new=AsyncMock(
            return_value=(CityResult(code="101010200", name="海淀", province="北京"),)
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": "user"},
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"city": "海淀区"},
        )
        assert result["type"] == "form"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {"city_code": "101010200"},
        )
        assert result["type"] == "create_entry"
        assert result["title"] == "海淀"

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].data["city_code"] == "101010200"
    assert entries[0].data["admin_code"] == "110108"


async def test_options_flow_reloads(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="北京",
        data={
            "city_code": "101010100",
            "city_name": "北京",
            "province": "北京",
            "admin_code": "11",
        },
        options={},
        unique_id="101010100",
    )
    entry.add_to_hass(hass)

    with (
        patch(
            "custom_components.weather_neko.spider.WeatherNekoClient.async_fetch_weather",
            new=AsyncMock(return_value=_snapshot()),
        ),
        patch(
            "custom_components.weather_neko.spider.WeatherNekoClient.async_fetch_alarms",
            new=AsyncMock(return_value=(_alarm(),)),
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] == "form"
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "scan_interval": 15,
                "include_subregions": False,
                "fetch_details": False,
                "max_alerts": 5,
                "alarm_levels": ["02", "03"],
                "alarm_types": "道路, 暴雨",
                "forecast_days": 3,
            },
        )
        assert result["type"] == "create_entry"
        await hass.async_block_till_done()

    assert entry.options["scan_interval"] == 15
    assert entry.options["include_subregions"] is False
    assert entry.options["alarm_levels"] == ["02", "03"]
    assert entry.options["alarm_types"] == "道路, 暴雨"
    assert entry.state is ConfigEntryState.LOADED
