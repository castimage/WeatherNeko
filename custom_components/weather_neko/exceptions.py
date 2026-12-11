"""WeatherNeko errors."""


class WeatherNekoError(Exception):
    """Base error."""


class WeatherNekoConnectionError(WeatherNekoError):
    """Network or HTTP error."""


class WeatherNekoParseError(WeatherNekoError):
    """Response could not be parsed."""
