"""Constants for WeatherNeko."""

DOMAIN = "weather_neko"
NAME = "WeatherNeko"
VERSION = "0.1.0"

CONF_CITY_CODE = "city_code"
CONF_CITY_NAME = "city_name"
CONF_PROVINCE = "province"
CONF_ADMIN_CODE = "admin_code"

CONF_SCAN_INTERVAL = "scan_interval"
CONF_INCLUDE_SUBREGIONS = "include_subregions"
CONF_FETCH_DETAILS = "fetch_details"
CONF_MAX_ALERTS = "max_alerts"
CONF_FORECAST_DAYS = "forecast_days"
CONF_ALARM_LEVELS = "alarm_levels"
CONF_ALARM_TYPES = "alarm_types"

DEFAULT_SCAN_INTERVAL = 10
DEFAULT_INCLUDE_SUBREGIONS = True
DEFAULT_FETCH_DETAILS = True
DEFAULT_MAX_ALERTS = 20
DEFAULT_FORECAST_DAYS = 7
DEFAULT_ALARM_TYPES = ""

MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 120
MAX_FORECAST_DAYS = 15
MAX_ALERTS_LIMIT = 50

BASE_URL = "https://www.weather.com.cn"
SK_URL = "https://d1.weather.com.cn/sk_2d/{code}.html"
INDEX_URL = "https://d1.weather.com.cn/weather_index/{code}.html"
FORECAST_URL = "https://www.weather.com.cn/weather/{code}.shtml"
CITY_REFERER_URL = "https://www.weather.com.cn/weather1d/{code}.shtml"
DAILY_FORECAST_URL = "https://d1.weather.com.cn/weixinfc/{code}.html"
HOURLY_FORECAST_URL = "https://d1.weather.com.cn/wap_180h/{code}.html"
STATION_URL = "https://d7.weather.com.cn/geong/v1/api"
# The mpf HTTPS certificate is frequently invalid; this public endpoint only
# carries the two-hour precipitation timeline.
MINUTELY_URL = "http://mpf.weather.com.cn/mpf_v3/webgis/minute"
ALARM_LIST_URL = "https://product.weather.com.cn/alarm/grepalarm_cn.php"
ALARM_DETAIL_URL = "https://product.weather.com.cn/alarm/webdata/{name}"
SEARCH_URL = "https://toy1.weather.com.cn/search"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
REFERER = "https://www.weather.com.cn/"
REQUEST_TIMEOUT = 10.0
REQUEST_RETRIES = 3

ALARM_LEVEL_NAMES = {
    "01": "蓝色",
    "02": "黄色",
    "03": "橙色",
    "04": "红色",
    "05": "白色",
}
DEFAULT_ALARM_LEVELS = tuple(ALARM_LEVEL_NAMES)

ALARM_LEVEL_RANK = {
    "01": 1,
    "02": 2,
    "03": 3,
    "04": 4,
    "05": 0,
}

ALARM_LEVEL_ICONS = {
    "01": "mdi:alert-circle-outline",
    "02": "mdi:alert-circle",
    "03": "mdi:alert",
    "04": "mdi:alert-octagon",
    "05": "mdi:alert-outline",
}

WEATHER_SOURCE = "weather.com.cn"
