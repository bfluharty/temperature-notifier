"""Temperature forecast evaluation and notification workflow."""

import logging
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import requests

from . import config_loader
from .constants import (
    BATTERIES_INSIDE_PARAMETER,
    COLD_WEATHER_ACTION_PARAMETER,
    DRUM_DRAIN_FORECAST_HOURS,
    DRUM_DRAINED_PARAMETER,
    DRUM_REATTACH_FORECAST_HOURS,
    FORECAST_TIMEZONE,
    FORECAST_URL,
    LATITUDE_PARAMETER,
    LONGITUDE_PARAMETER,
    REQUEST_TIMEOUT_SECONDS,
    SLACK_HANDLE,
    SLACK_WEBHOOK_PARAMETER,
    STATE_ACTION_NOT_REQUIRED,
    STATE_ACTION_REQUIRED,
    STATE_INSIDE,
    STATE_OUTSIDE,
    TEMPERATURE_UNIT,
)
from .ssm_utils import get_value, set_value

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def get_forecast() -> dict[str, Any]:
    """Fetch the hourly forecast for the configured coordinates."""
    response = requests.get(
        FORECAST_URL,
        params={
            "latitude": get_value(LATITUDE_PARAMETER),
            "longitude": get_value(LONGITUDE_PARAMETER),
            "hourly": "temperature_2m",
            "temperature_unit": TEMPERATURE_UNIT,
            "timezone": FORECAST_TIMEZONE,
        },
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()


def notify_slack(message: str) -> None:
    """Send one notification to the configured Slack webhook."""
    response = requests.post(
        get_value(SLACK_WEBHOOK_PARAMETER),
        json={"text": message},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()


def _current_forecast_hour(utc_offset_seconds: int, now: datetime | None = None) -> str:
    """Return the provider's local forecast-hour key for the current moment."""
    current_utc = now or datetime.now(UTC)
    local_time = current_utc + timedelta(seconds=utc_offset_seconds)
    return local_time.strftime("%Y-%m-%dT%H:00")


def _forecast_temperatures(
    forecast: Mapping[str, Any], forecast_length: int, now: datetime | None = None
) -> list[float]:
    """Select the configured number of temperatures beginning at the local hour."""
    try:
        hourly = forecast["hourly"]
        times = hourly["time"]
        temperatures = hourly["temperature_2m"]
        utc_offset_seconds = int(forecast["utc_offset_seconds"])
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError(
            "Forecast response is missing required hourly data"
        ) from error

    try:
        starting_index = times.index(
            _current_forecast_hour(utc_offset_seconds, now=now)
        )
    except (AttributeError, ValueError) as error:
        raise RuntimeError("Current forecast hour was not returned") from error

    selected = temperatures[starting_index : starting_index + forecast_length]
    if not selected:
        raise RuntimeError("Forecast contains no temperatures for the requested window")
    if len(selected) != forecast_length:
        raise RuntimeError(
            f"Forecast contains only {len(selected)} temperatures for the requested "
            f"{forecast_length}-hour window"
        )
    return selected


def _action_for_drum_conditions(
    drained_state: str, forecast: list[float]
) -> tuple[str | None, str | None]:
    """Return a drum notification and state transition for the 24/48-hour forecast."""
    if len(forecast) != DRUM_REATTACH_FORECAST_HOURS:
        raise RuntimeError(
            f"Drum forecast must contain exactly {DRUM_REATTACH_FORECAST_HOURS} hours"
        )
    if drained_state not in (STATE_ACTION_REQUIRED, STATE_ACTION_NOT_REQUIRED):
        raise RuntimeError(f"Invalid drum-drained state: {drained_state!r}")

    drain_conditions = ((32, 12), (29, 6), (27, 3), (24, 1))
    if drained_state == STATE_ACTION_NOT_REQUIRED:
        for threshold, required_hours in drain_conditions:
            consecutive_hours = 0
            for temperature in forecast[:DRUM_DRAIN_FORECAST_HOURS]:
                if temperature <= threshold:
                    consecutive_hours += 1
                    if consecutive_hours >= required_hours:
                        return "Drain water drum", STATE_ACTION_REQUIRED
                else:
                    consecutive_hours = 0
    elif all(temperature > 35 for temperature in forecast):
        return "Reattach water drum", STATE_ACTION_NOT_REQUIRED

    return None, None


def _action_for_conditions(
    inside_state: str, minimum: float, maximum: float, config: config_loader.Config
) -> tuple[str, str | None]:
    """Return the notification and optional state transition for current conditions."""
    lower_bound = config.temperature.min
    upper_bound = config.temperature.max

    if inside_state == STATE_OUTSIDE and (
        minimum < lower_bound or maximum > upper_bound
    ):
        return "Bring in batteries", STATE_INSIDE

    if inside_state == STATE_INSIDE and (
        minimum >= lower_bound and maximum <= upper_bound
    ):
        return "Take out batteries", STATE_OUTSIDE

    return "No action needed", None


def decide_action(
    today_min_temp: float,
    today_max_temp: float,
    config: config_loader.Config,
) -> None:
    """Notify Slack and persist state when the temperature requires a transition."""
    _decide_action(today_min_temp, today_max_temp, config, drum_forecast=None)


def _decide_action(
    today_min_temp: float,
    today_max_temp: float,
    config: config_loader.Config,
    drum_forecast: list[float] | None,
) -> None:
    """Notify Slack and persist state for the daily and water-drum actions."""
    inside_state = get_value(BATTERIES_INSIDE_PARAMETER, with_decryption=False)
    cold_action_state = get_value(COLD_WEATHER_ACTION_PARAMETER, with_decryption=False)
    battery_action, next_battery_state = _action_for_conditions(
        inside_state, today_min_temp, today_max_temp, config
    )
    actions = [] if battery_action == "No action needed" else [battery_action]

    next_cold_action_state = None
    if cold_action_state == STATE_ACTION_NOT_REQUIRED and today_min_temp <= 35:
        actions.append("Bring in fluids and paint")
        next_cold_action_state = STATE_ACTION_REQUIRED
    elif cold_action_state == STATE_ACTION_REQUIRED and today_min_temp > 35:
        actions.append("Take out fluids and paint")
        next_cold_action_state = STATE_ACTION_NOT_REQUIRED

    next_drum_state = None
    if drum_forecast is not None:
        drum_state = get_value(DRUM_DRAINED_PARAMETER, with_decryption=False)
        drum_action, next_drum_state = _action_for_drum_conditions(
            drum_state, drum_forecast
        )
        if drum_action is not None:
            actions.append(drum_action)

    message = (
        f" {SLACK_HANDLE} " + "; ".join(actions)
        if actions
        else "No action needed"
    )

    # Persist state only after Slack accepts the notification. This prevents a
    # failed notification from suppressing a later retry.
    notify_slack(message)
    if next_battery_state is not None:
        set_value(BATTERIES_INSIDE_PARAMETER, next_battery_state)
        logger.info("Battery state changed to %s", next_battery_state)
    else:
        logger.info("No battery state change required")
    if next_cold_action_state is not None:
        set_value(COLD_WEATHER_ACTION_PARAMETER, next_cold_action_state)
        logger.info("Cold-weather action state changed to %s", next_cold_action_state)
    else:
        logger.info("No cold-weather action state change required")
    if next_drum_state is not None:
        set_value(DRUM_DRAINED_PARAMETER, next_drum_state)
        logger.info("Drum-drained state changed to %s", next_drum_state)
    else:
        logger.info("No drum-drained state change required")


def main() -> None:
    """Run one forecast evaluation and notification cycle."""
    config = config_loader.load_config()
    forecast = get_forecast()
    all_temperatures = _forecast_temperatures(
        forecast, max(config.forecast_length, DRUM_REATTACH_FORECAST_HOURS)
    )
    temperatures = all_temperatures[: config.forecast_length]
    logger.info(
        "Forecast window (%d hours): minimum %.1f F, maximum %.1f F",
        len(temperatures),
        min(temperatures),
        max(temperatures),
    )
    _decide_action(
        min(temperatures),
        max(temperatures),
        config,
        all_temperatures[:DRUM_REATTACH_FORECAST_HOURS],
    )


def lambda_handler(event: Mapping[str, Any], context: Any) -> dict[str, Any]:
    """AWS Lambda entry point for the EventBridge schedule."""
    del event, context  # The scheduled invocation does not need either value.
    logger.info("Starting temperature notification check")
    main()
    logger.info("Temperature notification check completed")
    return {"statusCode": 200, "body": "Temperature notification check completed."}


if __name__ == "__main__":
    main()
