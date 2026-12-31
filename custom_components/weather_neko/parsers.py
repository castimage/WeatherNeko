"""Pure parsers for weather.com.cn responses."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any

from .const import (
    ALARM_DETAIL_URL,
    ALARM_LEVEL_NAMES,
    ALARM_LEVEL_RANK,
)
from .models import (
    Alarm,
    CityResult,
    CurrentWeather,
    DailyForecast,
    HourlyForecast,
    LifeIndex,
    MinutelyForecast,
)


def extract_js_variable(text: str, name: str) -> str | None:
    """Extract a JavaScript variable initializer from an inline script."""
    match = re.search(rf"\bvar\s+{re.escape(name)}\s*=", text)
    if not match:
        return None
    index = match.end()
    while index < len(text) and text[index].isspace():
        index += 1
    if index >= len(text):
        return None
    if text[index] not in "[{":
        end = text.find(";", index)
        if end == -1:
            return None
        return text[index:end].strip().strip("'\"")

    opening = text[index]
    closing = "]" if opening == "[" else "}"
    depth = 0
    in_string = False
    quote = ""
    escaped = False
    start = index
    while index < len(text):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                in_string = False
        elif char in "\"'":
            in_string = True
            quote = char
        elif char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
        index += 1
    return None


def load_js_json(text: str, name: str) -> Any | None:
    """Load a JSON value assigned to a JavaScript variable."""
    raw = extract_js_variable(text, name)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"-?\d+(?:\.\d+)?", str(value))
    return float(match.group(0)) if match else None


def _as_int(value: Any) -> int | None:
    number = _as_float(value)
    return int(number) if number is not None else None


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _parse_timestamp(value: Any, tz: tzinfo | None = None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y%m%d%H%M%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=tz)
        except ValueError:
            continue
    return None


def _parse_compact_datetime(value: Any, now: datetime) -> datetime | None:
    """Parse the compact local timestamps used by fc180."""
    text = _clean_text(value)
    if not text:
        return None
    for fmt in ("%Y%m%d%H%M", "%Y%m%d%H"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=now.tzinfo)
        except ValueError:
            continue
    return None


def _parse_observed_at(
    date_text: str | None,
    time_text: str | None,
    now: datetime,
) -> datetime | None:
    time_match = re.search(r"(\d{1,2}):(\d{2})", time_text or "")
    if not time_match:
        return now
    day = now.date()
    date_match = re.search(r"(\d{1,2})月(\d{1,2})日", date_text or "")
    if date_match:
        try:
            day = date(now.year, int(date_match.group(1)), int(date_match.group(2)))
        except ValueError:
            day = now.date()
    observed = datetime.combine(
        day,
        time(int(time_match.group(1)), int(time_match.group(2))),
        tzinfo=now.tzinfo,
    )
    if observed > now + timedelta(hours=2):
        observed -= timedelta(days=1)
    return observed


def _current_from_sk(payload: dict[str, Any], now: datetime) -> CurrentWeather:
    temperature = _as_float(payload.get("temp"))
    if temperature is not None and temperature >= 999:
        temperature = None
    wind_force = _clean_text(payload.get("WS"))
    wind_speed = _as_float(payload.get("wse"))
    if wind_speed is None:
        wind_speed = wind_speed_from_beaufort(wind_force)
    return CurrentWeather(
        city_name=_clean_text(payload.get("cityname")),
        temperature=temperature,
        humidity=_as_int(payload.get("SD")),
        pressure=_as_float(payload.get("qy")),
        visibility=_as_float(payload.get("njd")),
        wind_speed=wind_speed,
        wind_bearing=wind_bearing_from_direction(
            _clean_text(payload.get("wde")) or _clean_text(payload.get("WD"))
        ),
        wind_force=wind_force,
        wind_direction=_clean_text(payload.get("WD")),
        condition_code=_clean_text(payload.get("weathercode")),
        condition_text=_clean_text(payload.get("weather")),
        aqi=_as_int(payload.get("aqi")),
        pm25=_as_int(payload.get("aqi_pm25")),
        rain_24h=_as_float(payload.get("rain24h")),
        limit_number=_clean_text(payload.get("limitnumber")),
        observed_at=_parse_observed_at(
            _clean_text(payload.get("date")),
            _clean_text(payload.get("time")),
            now,
        ),
    )


def parse_sk_2d(text: str, now: datetime) -> CurrentWeather:
    """Parse the sk_2d observation payload."""
    payload = load_js_json(text, "dataSK")
    if not isinstance(payload, dict):
        payload = {}
    return _current_from_sk(payload, now)


def _current_from_city(payload: dict[str, Any], now: datetime) -> CurrentWeather:
    info = payload.get("weatherinfo") if isinstance(payload, dict) else None
    if not isinstance(info, dict):
        info = {}
    temperature = _as_float(info.get("temp"))
    if temperature is not None and temperature >= 999:
        temperature = None
    wind_force = _clean_text(info.get("ws"))
    issued_at = _parse_timestamp(info.get("fctime"), now.tzinfo)
    return CurrentWeather(
        city_name=_clean_text(info.get("city")),
        temperature=temperature,
        humidity=None,
        pressure=None,
        visibility=None,
        wind_speed=wind_speed_from_beaufort(wind_force),
        wind_bearing=wind_bearing_from_direction(_clean_text(info.get("wd"))),
        wind_force=wind_force,
        wind_direction=_clean_text(info.get("wd")),
        condition_code=_clean_text(info.get("weathercode")),
        condition_text=_clean_text(info.get("weather")),
        aqi=None,
        pm25=None,
        rain_24h=None,
        limit_number=None,
        observed_at=issued_at or now,
    )


def parse_daily_forecast(
    items: list[Any],
    now: datetime,
) -> tuple[DailyForecast, ...]:
    """Parse a daily fc list, dropping past days and de-duplicating dates."""
    result: dict[date, DailyForecast] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        match = re.search(r"(\d{1,2})/(\d{1,2})", str(item.get("fi") or ""))
        if not match:
            continue
        try:
            day = date(now.year, int(match.group(1)), int(match.group(2)))
        except ValueError:
            continue
        if day < now.date() - timedelta(days=180):
            try:
                day = day.replace(year=now.year + 1)
            except ValueError:
                continue
        elif day > now.date() + timedelta(days=180):
            try:
                day = day.replace(year=now.year - 1)
            except ValueError:
                continue
        if day < now.date():
            continue
        if day in result:
            continue
        result[day] = DailyForecast(
            date=day,
            condition_code=_clean_text(item.get("fa")) or _clean_text(item.get("fb")),
            temperature_high=_as_float(item.get("fc")),
            temperature_low=_as_float(item.get("fd")),
            wind_direction=_clean_text(item.get("fe")),
            wind_force=_clean_text(item.get("fg")),
            condition_code_night=_clean_text(item.get("fb")),
        )
    return tuple(result[key] for key in sorted(result))


def parse_weixinfc(text: str, now: datetime) -> tuple[DailyForecast, ...]:
    """Parse the 15-day daily forecast (weixinfc) payload."""
    payload = load_js_json(text, "fc")
    if not isinstance(payload, dict):
        return ()
    return parse_daily_forecast(payload.get("f") or [], now)


def parse_life_indices(payload: dict[str, Any]) -> tuple[LifeIndex, ...]:
    """Parse dataZS.zs into ordered life indices."""
    result: list[LifeIndex] = []
    for key, value in payload.items():
        if not key.endswith("_name"):
            continue
        prefix = key[:-5]
        name = _clean_text(value)
        if not name:
            continue
        result.append(
            LifeIndex(
                key=prefix,
                name=name,
                hint=_clean_text(payload.get(f"{prefix}_hint")),
                description=_clean_text(payload.get(f"{prefix}_des_s")),
            )
        )
    return tuple(result)


def parse_weather_index(
    text: str,
    now: datetime,
) -> tuple[CurrentWeather, tuple[DailyForecast, ...], tuple[LifeIndex, ...]]:
    """Parse current conditions, the short daily forecast and life indices."""
    data_sk = load_js_json(text, "dataSK")
    city_dz = load_js_json(text, "cityDZ")
    data_zs = load_js_json(text, "dataZS")
    fc = load_js_json(text, "fc")

    if isinstance(data_sk, dict) and data_sk:
        current = _current_from_sk(data_sk, now)
    elif isinstance(city_dz, dict):
        current = _current_from_city(city_dz, now)
    else:
        current = _current_from_sk({}, now)

    daily = ()
    if isinstance(fc, dict):
        daily = parse_daily_forecast(fc.get("f") or [], now)

    life = ()
    if isinstance(data_zs, dict):
        zs = data_zs.get("zs")
        if isinstance(zs, dict):
            life = parse_life_indices(zs)
    return current, daily, life


def parse_hour3data(text: str, now: datetime) -> tuple[HourlyForecast, ...]:
    """Parse the 3-hour forecast embedded in the seven-day page."""
    payload = load_js_json(text, "hour3data")
    if not isinstance(payload, dict):
        return ()

    entries: list[str] = []
    for value in payload.values():
        if isinstance(value, list):
            for item in value:
                if isinstance(item, list):
                    entries.extend(str(part) for part in item)
                elif isinstance(item, str):
                    entries.append(item)
        elif isinstance(value, str):
            entries.append(value)

    result: dict[datetime, HourlyForecast] = {}
    for entry in entries:
        parts = entry.split(",")
        if len(parts) < 4:
            continue
        match = re.search(r"(\d{1,2})日(\d{1,2})时", parts[0])
        if not match:
            continue
        day = int(match.group(1))
        hour = int(match.group(2))
        year = now.year
        month = now.month
        try:
            moment = datetime(year, month, day, hour, tzinfo=now.tzinfo)
        except ValueError:
            continue
        if moment < now - timedelta(days=15):
            month += 1
            if month > 12:
                month = 1
                year += 1
        elif moment > now + timedelta(days=15):
            month -= 1
            if month < 1:
                month = 12
                year -= 1
        try:
            moment = datetime(year, month, day, hour, tzinfo=now.tzinfo)
        except ValueError:
            continue
        if moment in result:
            continue
        result[moment] = HourlyForecast(
            datetime=moment,
            condition_code=_clean_text(parts[1]),
            condition_text=_clean_text(parts[2]),
            temperature=_as_float(parts[3]),
            wind_direction=_clean_text(parts[4]) if len(parts) > 4 else None,
            wind_force=_clean_text(parts[5]) if len(parts) > 5 else None,
        )
    return tuple(result[key] for key in sorted(result))


def parse_hourly_180h(text: str, now: datetime) -> tuple[HourlyForecast, ...]:
    """Parse the 180-hour (fc180) hourly forecast payload."""
    payload = load_js_json(text, "fc180")
    if not isinstance(payload, dict):
        return ()
    entries = payload.get("jh")
    if not isinstance(entries, list):
        return ()

    result: dict[datetime, HourlyForecast] = {}
    for item in entries:
        if not isinstance(item, dict):
            continue
        moment = _parse_compact_datetime(item.get("jf"), now)
        if moment is None or moment in result:
            continue
        bearing = _as_int(item.get("ji"))
        if bearing is not None:
            bearing %= 360
        result[moment] = HourlyForecast(
            datetime=moment,
            condition_code=_clean_text(item.get("ja")),
            condition_text=None,
            temperature=_as_float(item.get("jb")),
            wind_direction=_direction_from_bearing(bearing),
            wind_force=None,
            wind_speed=_as_float(item.get("jh")),
            wind_bearing=bearing,
        )
    return tuple(result[key] for key in sorted(result))


def parse_minutely(text: str, now: datetime) -> MinutelyForecast | None:
    """Parse the two-hour minutely precipitation payload."""
    try:
        payload = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None

    raw_times = payload.get("times")
    raw_values = payload.get("values")
    times: list[datetime] = []
    values: list[float] = []
    if isinstance(raw_times, list) and isinstance(raw_values, list):
        for raw_time, raw_value in zip(raw_times, raw_values, strict=False):
            moment = _parse_timestamp(raw_time, now.tzinfo)
            value = _as_float(raw_value)
            if moment is None or value is None:
                continue
            times.append(moment)
            values.append(value)

    return MinutelyForecast(
        summary=_clean_text(payload.get("msg")),
        precipitation_type=_clean_text(payload.get("ph")),
        times=tuple(times),
        values=tuple(values),
        updated_at=_parse_timestamp(payload.get("time"), now.tzinfo),
    )


def parse_observe24h(
    text: str,
    now: datetime,
) -> tuple[tuple[datetime, float], ...]:
    """Parse the 24-hour observation list."""
    payload = load_js_json(text, "observe24h_data")
    if not isinstance(payload, dict):
        return ()
    od = payload.get("od")
    if not isinstance(od, dict):
        return ()
    base_match = re.search(r"(\d{4})(\d{2})(\d{2})(\d{2})", str(od.get("od0") or ""))
    if base_match:
        try:
            base_day = date(
                int(base_match.group(1)),
                int(base_match.group(2)),
                int(base_match.group(3)),
            )
            base_hour = int(base_match.group(4))
        except ValueError:
            base_day = now.date()
            base_hour = now.hour
    else:
        base_day = now.date()
        base_hour = now.hour

    result: dict[datetime, float] = {}
    rows = od.get("od2")
    if not isinstance(rows, list):
        return ()
    for row in rows:
        if not isinstance(row, dict):
            continue
        hour = _as_int(row.get("od21"))
        temperature = _as_float(row.get("od22"))
        if hour is None or temperature is None or not 0 <= hour <= 23:
            continue
        day = base_day
        if hour > base_hour:
            day -= timedelta(days=1)
        moment = datetime.combine(day, time(hour), tzinfo=now.tzinfo)
        result[moment] = temperature
    return tuple(sorted(result.items()))


def temperature_stats(
    observations: tuple[tuple[datetime, float], ...],
) -> tuple[float | None, float | None, float | None]:
    """Return three-hour change, 24-hour maximum and minimum."""
    if not observations:
        return None, None, None
    latest_moment, latest_temperature = observations[-1]
    target = latest_moment - timedelta(hours=3)
    past = min(observations, key=lambda item: abs((item[0] - target).total_seconds()))
    change = round(latest_temperature - past[1], 1)
    window = [
        value
        for moment, value in observations
        if moment >= latest_moment - timedelta(hours=24)
    ]
    if not window:
        return change, None, None
    return change, max(window), min(window)


def _alarm_title_parts(title: str | None) -> tuple[str | None, str | None]:
    if not title:
        return None, None
    match = re.search(r"发布(.+?)(蓝色|黄色|橙色|红色|白色)预警", title)
    if not match:
        return None, None
    return match.group(1), match.group(2)


def parse_alarm_list(
    text: str,
    tz: tzinfo | None = None,
) -> tuple[Alarm, ...]:
    """Parse the national alarm list."""
    payload = load_js_json(text, "alarminfo")
    if not isinstance(payload, dict):
        return ()
    rows = payload.get("data")
    if not isinstance(rows, list):
        return ()

    result: list[Alarm] = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 7:
            continue
        region_name = _clean_text(row[0]) or ""
        html_name = _clean_text(row[1]) or ""
        identifier = _clean_text(row[4]) or ""
        references = _clean_text(row[5])
        title = _clean_text(row[6]) or ""
        if not html_name or not identifier:
            continue
        stem = html_name.rsplit(".", 1)[0]
        parts = stem.split("-")
        code = parts[-1] if parts else ""
        type_code = code[:2] if len(code) >= 2 else None
        level_code = code[2:4] if len(code) >= 4 else None
        issued_at = _parse_timestamp(parts[-2], tz) if len(parts) >= 2 else None
        title_type, title_level = _alarm_title_parts(title)
        admin_code = re.match(r"\d{6}", identifier)
        result.append(
            Alarm(
                identifier=identifier,
                admin_code=admin_code.group(0) if admin_code else None,
                region_name=region_name,
                title=title,
                type_code=type_code,
                type_name=title_type,
                level_code=level_code,
                level_name=title_level or ALARM_LEVEL_NAMES.get(level_code or ""),
                issued_at=issued_at,
                expires_at=None,
                content=None,
                url=ALARM_DETAIL_URL.format(name=html_name),
                longitude=_as_float(row[2]),
                latitude=_as_float(row[3]),
                references=references,
                msg_type=None,
                source="list",
            )
        )
    return tuple(result)

def parse_dingzhi_alarms(text: str) -> dict[str, str]:
    """Parse alarmDZ from the dingzhi page and return {identifier: content}."""
    payload = load_js_json(text, "alarmDZ")
    if not isinstance(payload, dict):
        return {}
    rows = payload.get("w")
    if not isinstance(rows, list):
        return {}
    result: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        identifier = _clean_text(row.get("w16"))
        content = _clean_text(row.get("w9"))
        if identifier and content:
            result[identifier] = content
    return result


def parse_alarm_detail(
    text: str,
    base: Alarm,
    tz: tzinfo | None = None,
) -> Alarm:
    """Merge an alarm detail response into its list entry."""
    payload = load_js_json(text, "alarminfo")
    if not isinstance(payload, dict):
        return base

    identifier = _clean_text(payload.get("identifier")) or base.identifier
    admin_match = re.match(r"\d{6}", identifier)
    type_name = _clean_text(payload.get("SIGNALTYPE")) or base.type_name
    level_name = _clean_text(payload.get("SIGNALLEVEL")) or base.level_name
    region_parts = [
        _clean_text(payload.get("PROVINCE")),
        _clean_text(payload.get("CITY")),
        _clean_text(payload.get("STATIONNAME")),
    ]
    region_name = "".join(part for part in region_parts if part) or base.region_name
    issued_at = _parse_timestamp(payload.get("ISSUETIME"), tz) or base.issued_at
    expires_at = _parse_timestamp(payload.get("RELIEVETIME"), tz)
    return Alarm(
        identifier=identifier,
        admin_code=admin_match.group(0) if admin_match else base.admin_code,
        region_name=region_name,
        title=_clean_text(payload.get("head")) or base.title,
        type_code=_clean_text(payload.get("TYPECODE")) or base.type_code,
        type_name=type_name,
        level_code=_clean_text(payload.get("LEVELCODE")) or base.level_code,
        level_name=level_name,
        issued_at=issued_at,
        expires_at=expires_at,
        content=_clean_text(payload.get("ISSUECONTENT")) or base.content,
        url=base.url,
        longitude=base.longitude,
        latitude=base.latitude,
        references=_clean_text(payload.get("references")) or base.references,
        msg_type=_clean_text(payload.get("msgType")),
        source="detail",
    )


def parse_city_search(text: str) -> tuple[CityResult, ...]:
    """Parse the toy1 search response."""
    raw = (text or "").strip()
    if raw.startswith("(") and raw.endswith(")"):
        raw = raw[1:-1]
    if not raw or raw == "null":
        return ()
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return ()
    if not isinstance(payload, list):
        return ()

    result: dict[str, CityResult] = {}
    for item in payload:
        if not isinstance(item, dict):
            continue
        parts = str(item.get("ref") or "").split("~")
        if len(parts) < 10:
            continue
        code = parts[0].strip()
        name = parts[2].strip()
        province = parts[9].strip()
        if not (len(code) == 9 and code.isdigit() and code.startswith("101")):
            continue
        if not name or code in result:
            continue
        result[code] = CityResult(code=code, name=name, province=province)
    return tuple(result.values())


_CONDITION_BY_CODE = {
    0: "sunny",
    1: "partlycloudy",
    2: "cloudy",
    3: "rainy",
    7: "rainy",
    8: "rainy",
    9: "rainy",
    21: "rainy",
    22: "rainy",
    301: "rainy",
    10: "pouring",
    11: "pouring",
    12: "pouring",
    23: "pouring",
    24: "pouring",
    25: "pouring",
    4: "lightning-rainy",
    5: "lightning-rainy",
    6: "snowy-rainy",
    19: "snowy-rainy",
    13: "snowy",
    14: "snowy",
    15: "snowy",
    16: "snowy",
    17: "snowy",
    26: "snowy",
    27: "snowy",
    28: "snowy",
    302: "snowy",
    18: "fog",
    32: "fog",
    49: "fog",
    57: "fog",
    58: "fog",
    53: "fog",
    54: "fog",
    55: "exceptional",
    56: "exceptional",
    20: "exceptional",
    29: "exceptional",
    30: "exceptional",
    31: "exceptional",
    33: "exceptional",
}


def condition_from_code(code: str | None, is_day: bool = True) -> str | None:
    """Map a weather.com.cn condition code to a Home Assistant condition."""
    if not code:
        return None
    match = re.search(r"(\d{1,3})\s*$", str(code))
    if not match:
        return None
    number = int(match.group(1))
    if number == 0 and not is_day:
        return "clear-night"
    return _CONDITION_BY_CODE.get(number)


def condition_from_text(text: str | None) -> str | None:
    """Infer a condition from Chinese weather text."""
    if not text:
        return None
    if "雨夹雪" in text or "雨雪" in text:
        return "snowy-rainy"
    if "雷" in text:
        return "lightning-rainy"
    if "雪" in text:
        return "snowy"
    if "雨" in text:
        return "pouring" if any(word in text for word in ("暴雨", "大雨")) else "rainy"
    if "雾" in text or "霾" in text:
        return "fog"
    if any(word in text for word in ("沙", "尘", "龙卷")):
        return "exceptional"
    if "阴" in text:
        return "cloudy"
    if "多云" in text:
        return "partlycloudy"
    if "晴" in text:
        return "sunny"
    return None


_DIRECTION_TO_BEARING = {
    "北": 0,
    "东北": 45,
    "东": 90,
    "东南": 135,
    "南": 180,
    "西南": 225,
    "西": 270,
    "西北": 315,
    "N": 0,
    "NE": 45,
    "E": 90,
    "SE": 135,
    "S": 180,
    "SW": 225,
    "W": 270,
    "NW": 315,
}

_BEARING_TO_DIRECTION = ("北", "东北", "东", "东南", "南", "西南", "西", "西北")


def _direction_from_bearing(value: int | None) -> str | None:
    if value is None:
        return None
    return _BEARING_TO_DIRECTION[int((value + 22.5) // 45) % 8]


_BEAUFORT_KMH = {
    0: 0.5,
    1: 1.5,
    2: 5.0,
    3: 12.0,
    4: 20.0,
    5: 29.0,
    6: 39.0,
    7: 50.0,
    8: 62.0,
    9: 75.0,
    10: 89.0,
    11: 103.0,
    12: 118.0,
}


def wind_bearing_from_direction(direction: str | None) -> int | None:
    """Convert a Chinese or English wind direction to degrees."""
    if not direction:
        return None
    text = direction.strip().upper().replace("风", "")
    text = text.split("转")[0]
    if text in _DIRECTION_TO_BEARING:
        return _DIRECTION_TO_BEARING[text]
    for key, value in _DIRECTION_TO_BEARING.items():
        if key and key in text:
            return value
    return None


def wind_speed_from_beaufort(value: str | None) -> float | None:
    """Convert a Beaufort force string to an approximate km/h value."""
    if not value:
        return None
    numbers = [float(item) for item in re.findall(r"\d+(?:\.\d+)?", value)]
    if not numbers:
        return None
    if "<" in value or "小于" in value:
        force = max(0.0, numbers[0] - 1)
    else:
        force = sum(numbers[:2]) / len(numbers[:2])
    force = max(0.0, min(12.0, force))
    lower = int(force)
    upper = min(12, lower + 1)
    ratio = force - lower
    speed = _BEAUFORT_KMH[lower] + (_BEAUFORT_KMH[upper] - _BEAUFORT_KMH[lower]) * ratio
    return round(speed, 1)


def alarm_level_name(code: str | None) -> str | None:
    """Return the Chinese alarm level name."""
    if not code:
        return None
    return ALARM_LEVEL_NAMES.get(code)


def alarm_level_rank(code: str | None) -> int:
    """Return a sortable alarm severity rank."""
    if not code:
        return -1
    return ALARM_LEVEL_RANK.get(code, -1)
