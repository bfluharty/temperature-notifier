"""Application constants shared by the forecast and notification workflow."""

from typing import Final

# SSM Parameter Store names.
SLACK_WEBHOOK_PARAMETER: Final[str] = "/temperature-notifier/slack-webhook-url"
LATITUDE_PARAMETER: Final[str] = "/temperature-notifier/lat"
LONGITUDE_PARAMETER: Final[str] = "/temperature-notifier/lon"
BATTERIES_INSIDE_PARAMETER: Final[str] = "/temperature-notifier/is-inside"
COLD_WEATHER_ACTION_PARAMETER: Final[str] = (
    "/temperature-notifier/cold-weather-action-required"
)
DRUM_DRAINED_PARAMETER: Final[str] = "/temperature-notifier/drum-drained"

# Open-Meteo request settings.
FORECAST_URL: Final[str] = "https://api.open-meteo.com/v1/forecast"
REQUEST_TIMEOUT_SECONDS: Final[int] = 10
TEMPERATURE_UNIT: Final[str] = "fahrenheit"
FORECAST_TIMEZONE: Final[str] = "auto"

# Persisted boolean state values.
STATE_INSIDE: Final[str] = "true"
STATE_OUTSIDE: Final[str] = "false"
STATE_ACTION_REQUIRED: Final[str] = "true"
STATE_ACTION_NOT_REQUIRED: Final[str] = "false"

# Water-drum forecast windows, in hours.
DRUM_DRAIN_FORECAST_HOURS: Final[int] = 24
DRUM_REATTACH_FORECAST_HOURS: Final[int] = 48

# Slack handle
SLACK_HANDLE: Final[str] = "<@U0CBULW92VC>"
