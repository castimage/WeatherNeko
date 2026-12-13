from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from custom_components.weather_neko.admin import (
    AdminIndex,
    alarm_matches,
    search_name_variants,
)
from custom_components.weather_neko.alarm_filters import (
    alarm_matches_filter,
    normalize_alarm_levels,
    normalize_alarm_types,
)
from custom_components.weather_neko.alarm_summary import alarm_summary_attributes
from custom_components.weather_neko.parsers import (
    condition_from_code,
    condition_from_text,
    extract_js_variable,
    parse_alarm_detail,
    parse_alarm_list,
    parse_city_search,
    parse_hour3data,
    parse_hourly_180h,
    parse_minutely,
    parse_observe24h,
    parse_sk_2d,
    parse_weather_index,
    parse_weixinfc,
    temperature_stats,
    wind_bearing_from_direction,
    wind_speed_from_beaufort,
)

TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 11, 18, 0, tzinfo=TZ)


def test_extract_js_variable_nested() -> None:
    text = 'var a = {"x": [{"y": "};"}]};var b=1;'
    assert extract_js_variable(text, "a") == '{"x": [{"y": "};"}]}'


def test_parse_sk_2d() -> None:
    text = (
        'var dataSK={"cityname":"北京","temp":"-4","SD":"64%","qy":"1032",'
        '"njd":"8km","wse":"3km/h","wde":"NE","WS":"1级","weather":"多云",'
        '"weathercode":"d01","aqi":"86","aqi_pm25":"86","rain24h":"0",'
        '"limitnumber":"4和9","date":"12月11日(星期五)","time":"17:50"}'
    )
    current = parse_sk_2d(text, NOW)
    assert current.city_name == "北京"
    assert current.temperature == -4
    assert current.humidity == 64
    assert current.pressure == 1032
    assert current.visibility == 8
    assert current.wind_speed == 3
    assert current.wind_bearing == 45
    assert current.condition_code == "d01"
    assert current.aqi == 86
    assert current.observed_at == datetime(2026, 12, 11, 17, 50, tzinfo=TZ)


def test_parse_weather_index() -> None:
    text = (
        'var cityDZ ={"weatherinfo":{"city":"北京","temp":"999","weather":"多云",'
        '"wd":"东北风","ws":"<3级","weathercode":"d1"}};'
        'var dataSK ={"cityname":"北京","temp":"-4","SD":"64%","qy":"1032",'
        '"njd":"8km","wse":"2km/h","wde":"NE","WS":"1级","weather":"多云",'
        '"weathercode":"d01","aqi":"86","aqi_pm25":"86","rain24h":"0",'
        '"limitnumber":"4和9","date":"12月11日(星期五)","time":"17:50"};'
        'var dataZS ={"zs":{"lk_name":"路况指数","lk_hint":"干燥",'
        '"lk_des_s":"路况较好"}};'
        'var fc ={"f":[{"fa":"01","fb":"02","fc":"-2","fd":"-9",'
        '"fe":"东北风","fg":"<3级","fi":"12/11"},{"fa":"00","fb":"00",'
        '"fc":"0","fd":"-10","fe":"北风","fg":"3-4级","fi":"12/12"}]}'
    )
    current, daily, life = parse_weather_index(text, NOW)
    assert current.temperature == -4
    assert len(daily) == 2
    assert daily[0].temperature_high == -2
    assert daily[0].condition_code_night == "02"
    assert daily[1].wind_force == "3-4级"
    assert life[0].name == "路况指数"
    assert life[0].hint == "干燥"


def test_parse_hour3data_and_rollover() -> None:
    text = (
        'var hour3data={"1d":["25日23时,n02,阴,-7℃,北风,<3级,0"],'
        '"23d":[["26日02时,d01,晴,-6℃,北风,<3级,0"]],'
        '"7d":[["01日02时,d01,晴,-6℃,北风,<3级,0"]]}'
    )
    late_now = datetime(2026, 12, 25, 18, 0, tzinfo=TZ)
    hourly = parse_hour3data(text, late_now)
    assert len(hourly) == 3
    assert hourly[0].datetime == datetime(2026, 12, 25, 23, tzinfo=TZ)
    assert hourly[1].condition_code == "d01"
    assert hourly[2].datetime == datetime(2027, 1, 1, 2, tzinfo=TZ)


def test_parse_weixinfc_drops_yesterday() -> None:
    text = (
        'var fc={"f":['
        '{"fa":"01","fb":"00","fc":"1","fd":"-8","fe":"北风","fg":"<3级","fi":"12/10"},'
        '{"fa":"00","fb":"00","fc":"2","fd":"-7","fe":"南风","fg":"<3级","fi":"12/11"},'
        '{"fa":"01","fb":"02","fc":"0","fd":"-6","fe":"西风","fg":"3-4级","fi":"12/12"}]}'
    )
    daily = parse_weixinfc(text, NOW)
    assert [item.date.isoformat() for item in daily] == ["2026-12-11", "2026-12-12"]
    assert daily[1].wind_force == "3-4级"


def test_parse_hourly_180h() -> None:
    text = (
        'var fc180={"jh":['
        '{"ja":"00","jb":"-5","jg":"0","jh":"10","ji":"35",'
        '"jf":"202612111600","jj":"1032"},'
        '{"ja":"01","jb":"-4","jg":"0","jh":"8","ji":"90",'
        '"jf":"202612111700","jj":"1031"}]}'
    )
    hourly = parse_hourly_180h(text, NOW)
    assert len(hourly) == 2
    assert hourly[0].datetime == datetime(2026, 12, 11, 16, tzinfo=TZ)
    assert hourly[0].condition_code == "00"
    assert hourly[0].temperature == -5
    assert hourly[0].wind_speed == 10
    assert hourly[0].wind_bearing == 35
    assert hourly[0].wind_direction == "东北"
    assert hourly[1].wind_direction == "东"


def test_parse_minutely() -> None:
    text = (
        '{"msg":"未来2小时有小雪","ph":"snow","status":"true",'
        '"time":"2026-12-11 17:30:41",'
        '"times":["2026-12-11 17:30:00","2026-12-11 17:36:00"],'
        '"values":[0.0,0.6]}'
    )
    minutely = parse_minutely(text, NOW)
    assert minutely is not None
    assert minutely.summary == "未来2小时有小雪"
    assert minutely.precipitation_type == "snow"
    assert minutely.times[1] == datetime(2026, 12, 11, 17, 36, tzinfo=TZ)
    assert minutely.max_rate == 0.6
    assert minutely.has_precipitation is True


def test_parse_observe24h_and_stats() -> None:
    text = (
        'var observe24h_data = {"od":{"od0":"202612111700","od2":['
        '{"od21":"17","od22":"-3"},{"od21":"14","od22":"-5"},'
        '{"od21":"11","od22":"-6"}]}}'
    )
    observations = parse_observe24h(text, NOW)
    assert len(observations) == 3
    change, high, low = temperature_stats(observations)
    assert change == 2
    assert high == -3
    assert low == -6


def test_parse_alarm_list_and_detail() -> None:
    text = (
        'var alarminfo={"count":"1","data":[["山西省忻州市宁武县",'
        '"101101007-20261211180300-1402.html","112.31","39",'
        '"14092541600000_20261211180300","14092541600000_20261206152100",'
        '"山西省忻州市宁武县发布道路结冰黄色预警信号"]]}'
    )
    alarms = parse_alarm_list(text, TZ)
    assert len(alarms) == 1
    alarm = alarms[0]
    assert alarm.admin_code == "140925"
    assert alarm.type_name == "道路结冰"
    assert alarm.level_name == "黄色"
    assert alarm.issued_at == datetime(2026, 12, 11, 18, 3, tzinfo=TZ)

    detail_text = (
        'var alarminfo={"head":"山西省忻州市宁武县发布道路结冰黄色预警信号",'
        '"ALERTID":"x","PROVINCE":"山西省","CITY":"忻州市","STATIONNAME":"宁武县",'
        '"SIGNALTYPE":"道路结冰","SIGNALLEVEL":"黄色","TYPECODE":"14",'
        '"LEVELCODE":"02","ISSUETIME":"2026-12-11 18:03:00",'
        '"RELIEVETIME":"2026-12-12 18:03:00","ISSUECONTENT":"内容",'
        '"identifier":"14092541600000_20261211180300","msgType":"Update"}'
    )
    detail = parse_alarm_detail(detail_text, alarm, TZ)
    assert detail.content == "内容"
    assert detail.msg_type == "Update"
    assert detail.expires_at == datetime(2026, 12, 12, 18, 3, tzinfo=TZ)


def test_parse_city_search_filters_non_city() -> None:
    text = (
        '([{"ref":"101010100~beijing~北京~Beijing~北京~Beijing~10~100000~BJ~北京"},'
        '{"ref":"10101010001A~beijing~景点~Park~景点~Park~null~100000~null~北京市景点"}])'
    )
    cities = parse_city_search(text)
    assert len(cities) == 1
    assert cities[0].code == "101010100"
    assert cities[0].province == "北京"


def test_search_name_variants_for_county_and_district() -> None:
    assert search_name_variants("海淀区") == ("海淀区", "海淀")
    assert search_name_variants("宁武县") == ("宁武县", "宁武")
    assert search_name_variants("北京市海淀区")[-1] == "海淀"
    assert search_name_variants("101010200") == ("101010200",)


def test_admin_lookup_municipality() -> None:
    index = AdminIndex.from_path(
        Path("custom_components/weather_neko/data/AdministrativeCoding.json")
    )
    assert index.lookup("北京", "北京").code == "11"
    assert index.lookup("海淀", "北京").code == "110108"
    assert index.lookup("昆明", "云南").code == "5301"
    assert index.resolve_region("山西省忻州市宁武县").code == "140925"


def test_alarm_matches() -> None:
    assert alarm_matches("110000", "110108", False)
    assert alarm_matches("110100", "110108", False)
    assert not alarm_matches("110105", "110108", False)
    assert alarm_matches("110105", "1101", True)
    assert not alarm_matches("110105", "1101", False)
    assert alarm_matches("610300", "610326", False)


def test_alarm_filters_by_level_and_type() -> None:
    text = (
        'var alarminfo={"count":"1","data":[["山西省忻州市宁武县",'
        '"101101007-20261211180300-1402.html","112.31","39",'
        '"14092541600000_20261211180300","14092541600000_20261206152100",'
        '"山西省忻州市宁武县发布道路结冰黄色预警信号"]]}'
    )
    alarm = parse_alarm_list(text, TZ)[0]

    assert normalize_alarm_levels(None) == ("01", "02", "03", "04", "05")
    assert normalize_alarm_levels(["04", "02"]) == ("02", "04")
    assert normalize_alarm_levels([]) == ()
    assert normalize_alarm_types("道路结冰, 暴雨，大风; 道路结冰") == (
        "道路结冰",
        "暴雨",
        "大风",
    )

    assert alarm_matches_filter(alarm, ("02",), ())
    assert alarm_matches_filter(alarm, ("02",), ("道路",))
    assert not alarm_matches_filter(alarm, ("04",), ())
    assert not alarm_matches_filter(alarm, (), ())
    assert not alarm_matches_filter(alarm, ("02",), ("暴雨",))


def test_alarm_summary_uses_highest_level() -> None:
    text = (
        'var alarminfo={"count":"1","data":[["山西省忻州市宁武县",'
        '"101101007-20261211180300-1402.html","112.31","39",'
        '"14092541600000_20261211180300","14092541600000_20261206152100",'
        '"山西省忻州市宁武县发布道路结冰黄色预警信号"]]}'
    )
    yellow = parse_alarm_list(text, TZ)[0]
    red = replace(
        yellow,
        identifier="red",
        level_code="04",
        level_name="红色",
        title="山西省忻州市宁武县发布道路结冰红色预警信号",
    )
    summary = alarm_summary_attributes((yellow, red))
    assert summary["alarm_count"] == 2
    assert summary["highest_level"] == "红色"
    assert summary["highest_level_code"] == "04"
    assert summary["level_counts"]["黄色"] == 1
    assert summary["level_counts"]["红色"] == 1
    assert summary["alarm_types"] == ["道路结冰"]
    assert summary["alarms"][1]["id"] == "red"


def test_condition_and_wind_helpers() -> None:
    assert condition_from_code("d01", True) == "partlycloudy"
    assert condition_from_code("n00", False) == "clear-night"
    assert condition_from_code("301") == "rainy"
    assert condition_from_text("霾") == "fog"
    assert wind_bearing_from_direction("东北风") == 45
    assert wind_bearing_from_direction("SW") == 225
    assert wind_speed_from_beaufort("<3级") == 5
    assert wind_speed_from_beaufort("3-4级") == 16
