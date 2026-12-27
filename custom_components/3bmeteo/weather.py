"""Weather platform for 3BMeteo integration."""
from __future__ import annotations

from datetime import datetime, tzinfo
import logging
from typing import Any

from homeassistant.components.weather import (
    ATTR_FORECAST_CONDITION,
    ATTR_FORECAST_NATIVE_PRECIPITATION,
    ATTR_FORECAST_NATIVE_TEMP,
    ATTR_FORECAST_NATIVE_TEMP_LOW,
    ATTR_FORECAST_NATIVE_WIND_SPEED,
    ATTR_FORECAST_PRECIPITATION_PROBABILITY,
    ATTR_FORECAST_TIME,
    ATTR_FORECAST_WIND_BEARING,
    Forecast,
    WeatherEntity,
    WeatherEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    UnitOfPrecipitationDepth,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import (
    CONDITION_MAP,
    CONF_LOCATION_ID,
    CONF_LOCATION_NAME,
    CONF_TIMEZONE,
    DOMAIN,
    GUESSED_SYMBOLS,
    WIND_DIRECTION_MAP,
)
from .coordinator import TrBMeteoDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

# Symbol IDs already reported (unmapped or guessed), so each is logged only once.
_REPORTED_SYMBOLS: set[int] = set()


def _parse_hour(value: Any) -> int | None:
    """Return a forecast hour as an int (0-23), or None if it is unusable."""
    try:
        hour = int(value)
    except (ValueError, TypeError):
        return None
    return hour if 0 <= hour <= 23 else None


def _parse_symbol(data: dict[str, Any]) -> int | None:
    """Return the symbol ID of a forecast entry, or None if it has no usable one."""
    symbol_id = data.get("id_simbolo")
    if not symbol_id:
        return None
    try:
        return int(symbol_id)
    except (ValueError, TypeError):
        _LOGGER.debug("Unusable 3BMeteo weather symbol: %r", symbol_id)
        return None


def _parse_wind_speed(data: dict[str, Any]) -> float | None:
    """Return the wind speed of a forecast entry. Zero is a valid speed."""
    try:
        return float((data.get("vento") or {}).get("intensita"))
    except (ValueError, TypeError):
        return None


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up 3BMeteo weather platform."""
    coordinator: TrBMeteoDataUpdateCoordinator = hass.data[DOMAIN][config_entry.entry_id]

    # 3BMeteo reports forecast times in the location's own local time. Resolve
    # that zone once here. Entries created before the zone was stored fall back
    # to the Home Assistant zone; the options flow lets the user set the right one.
    location_timezone: tzinfo | None = None
    tz_name = config_entry.options.get(
        CONF_TIMEZONE, config_entry.data.get(CONF_TIMEZONE)
    )
    if tz_name:
        location_timezone = await dt_util.async_get_time_zone(tz_name)
        if location_timezone is None:
            _LOGGER.warning(
                "Unknown timezone %s for %s, falling back to the Home Assistant timezone",
                tz_name,
                config_entry.data.get(CONF_LOCATION_NAME),
            )

    if location_timezone is None:
        _LOGGER.info(
            "No time zone configured for %s: using the Home Assistant time zone. "
            "Set one in the integration options if the location is elsewhere",
            config_entry.data.get(CONF_LOCATION_NAME),
        )

    async_add_entities(
        [
            TrBMeteoWeatherEntity(
                coordinator,
                config_entry,
                location_timezone or dt_util.get_default_time_zone(),
            )
        ]
    )


class TrBMeteoWeatherEntity(CoordinatorEntity[TrBMeteoDataUpdateCoordinator], WeatherEntity):
    """Implementation of a 3BMeteo weather entity."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_native_pressure_unit = UnitOfPressure.HPA
    _attr_native_precipitation_unit = UnitOfPrecipitationDepth.MILLIMETERS
    # The API sends wind and gusts in knots, although the 3BMeteo app shows km/h.
    _attr_native_wind_speed_unit = UnitOfSpeed.KNOTS
    _attr_supported_features = (
        WeatherEntityFeature.FORECAST_DAILY | WeatherEntityFeature.FORECAST_HOURLY
    )

    def __init__(
        self,
        coordinator: TrBMeteoDataUpdateCoordinator,
        config_entry: ConfigEntry,
        location_timezone: tzinfo,
    ) -> None:
        """Initialize the weather entity."""
        super().__init__(coordinator)

        self._config_entry = config_entry
        self._location_id = config_entry.data[CONF_LOCATION_ID]
        self._location_name = config_entry.data[CONF_LOCATION_NAME]
        self._location_timezone = location_timezone

        self._attr_unique_id = f"{DOMAIN}_{self._location_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(self._location_id))},
            name=self._location_name,
            manufacturer="3BMeteo",
            model="Weather Forecast",
            entry_type=DeviceEntryType.SERVICE,
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Write the new state and push the new forecasts to open dashboards."""
        super()._handle_coordinator_update()
        self._config_entry.async_create_task(
            self.hass, self.async_update_listeners(None)
        )

    @property
    def _location_data(self) -> dict[str, Any] | None:
        """Return location data from coordinator."""
        if self.coordinator.data:
            return self.coordinator.data.get("localita")
        return None

    @property
    def _today(self) -> str:
        """Return today's date at the location, in the API format."""
        return dt_util.now(self._location_timezone).strftime("%Y-%m-%d")

    @property
    def _current_forecast(self) -> dict[str, Any]:
        """Return the average conditions of the current day (empty if missing)."""
        forecasts = (self._location_data or {}).get("previsione_giorno")
        if not forecasts:
            return {}
        today = self._today
        # Past midnight the first day is yesterday, until the next update.
        day = next((f for f in forecasts if f.get("data") == today), forecasts[0])
        return day.get("tempo_medio") or {}

    @property
    def _current_hourly(self) -> dict[str, Any] | None:
        """Return the hourly entry closest to the current time."""
        if not self.coordinator.data:
            return None

        # Pick the nearest hour instead of assuming the exact one is present: the
        # API may drop hours that have already elapsed.
        now = dt_util.now(self._location_timezone)
        for day_data in self.coordinator.data.get("hourly_forecast") or []:
            if day_data.get("data") != self._today:
                continue

            by_hour = {
                hour: hourly
                for hourly in day_data.get("previsione_oraria") or []
                if (hour := _parse_hour(hourly.get("ora"))) is not None
            }
            if by_hour:
                return by_hour[
                    min(by_hour, key=lambda hour: abs(hour * 60 - now.hour * 60 - now.minute))
                ]

        # Fallback to the hourly data embedded in the daily forecast
        for day_data in (self._location_data or {}).get("previsione_giorno") or []:
            if day_data.get("data") == self._today and (
                hourly := day_data.get("previsione_oraria")
            ):
                return hourly[0]
        return None

    def _get_condition(
        self, data: dict[str, Any], when: str, is_night: bool = False
    ) -> str | None:
        """Map the symbol of a forecast entry to a Home Assistant condition.

        Args:
            data: The forecast entry, as returned by the API
            when: Date (and hour) of the entry, used in the logs
            is_night: Whether it's nighttime (default: False)

        Returns:
            Home Assistant weather condition string
        """
        symbol_id = _parse_symbol(data)
        if symbol_id is None:
            return None
        condition = CONDITION_MAP.get(symbol_id)
        if (
            condition is None or symbol_id in GUESSED_SYMBOLS
        ) and symbol_id not in _REPORTED_SYMBOLS:
            _REPORTED_SYMBOLS.add(symbol_id)
            if condition is None:
                _LOGGER.warning(
                    "Unmapped 3BMeteo weather symbol %s in the forecast for %s, "
                    "please report it upstream with this data: %s",
                    symbol_id,
                    when,
                    data,
                )
            else:
                _LOGGER.warning(
                    "3BMeteo weather symbol %s in the forecast for %s is shown as "
                    "'%s', which is only a guess. Please compare it with 3BMeteo "
                    "and report it upstream with this data: %s",
                    symbol_id,
                    when,
                    condition,
                    data,
                )
        # An unmapped symbol stays unset, so the UI shows unknown: reporting it
        # as "cloudy" would invent a forecast.
        if condition == "sunny" and is_night:
            return "clear-night"
        return condition

    def _is_night(self, notte_value: int | str | None) -> bool:
        """Check if notte field indicates nighttime.

        Args:
            notte_value: The notte field value from API (1 = night, 0 = day)

        Returns:
            True if it's nighttime, False otherwise
        """
        if notte_value is None:
            return False
        try:
            return int(notte_value) == 1
        except (ValueError, TypeError):
            return False

    def _get_wind_bearing(self, direction: str | None) -> float | None:
        """Convert wind direction string to bearing."""
        if direction is None:
            return None
        return WIND_DIRECTION_MAP.get(direction.upper())

    def _forecast_datetime(self, date_str: str, hour: int = 0) -> datetime | None:
        """Build a timezone-aware datetime for a forecast entry.

        Args:
            date_str: Date as reported by the API (YYYY-MM-DD)
            hour: Hour of the day in the location's local time

        Returns:
            Timezone-aware datetime, or None if the date is unusable
        """
        date = dt_util.parse_date(date_str)
        if date is None:
            _LOGGER.warning("Unparsable forecast date from API: %r", date_str)
            return None
        return datetime(
            date.year, date.month, date.day, hour, tzinfo=self._location_timezone
        )

    @property
    def condition(self) -> str | None:
        """Return the current condition."""
        hourly = self._current_hourly
        if hourly and _parse_symbol(hourly) is not None:
            hour = _parse_hour(hourly.get("ora"))
            return self._get_condition(
                hourly,
                self._today if hour is None else f"{self._today} {hour:02d}:00",
                self._is_night(hourly.get("notte")),
            )

        # Fallback to daily forecast (do not use nighttime flag for daily forecast)
        return self._get_condition(self._current_forecast, self._today)

    @property
    def native_temperature(self) -> float | None:
        """Return the current temperature."""
        hourly = self._current_hourly
        if hourly:
            temp_data = hourly.get("temperatura", {})
            if isinstance(temp_data, dict):
                return temp_data.get("gradi")
            return temp_data

        # Fallback to average of min/max
        t_min = self._current_forecast.get("t_min")
        t_max = self._current_forecast.get("t_max")
        if t_min is not None and t_max is not None:
            return (t_min + t_max) / 2
        return None

    @property
    def native_apparent_temperature(self) -> float | None:
        """Return the apparent/feels-like temperature."""
        hourly = self._current_hourly
        if hourly:
            apparent = hourly.get("tpercepita")
            if apparent is None:
                apparent = hourly.get("windchill")
            return apparent
        return None

    @property
    def humidity(self) -> int | None:
        """Return the humidity."""
        hourly = self._current_hourly
        if hourly:
            hr = hourly.get("hr")
            if hr is not None:
                try:
                    return int(hr)
                except (ValueError, TypeError):
                    pass

        # Fallback to daily
        return self._current_forecast.get("hr")

    @property
    def native_pressure(self) -> float | None:
        """Return the pressure."""
        hourly = self._current_hourly
        if hourly:
            return hourly.get("pr")

        return self._current_forecast.get("pr")

    @property
    def native_wind_speed(self) -> float | None:
        """Return the wind speed."""
        hourly = self._current_hourly
        if hourly and (speed := _parse_wind_speed(hourly)) is not None:
            return speed
        return _parse_wind_speed(self._current_forecast)

    @property
    def wind_bearing(self) -> float | None:
        """Return the wind bearing."""
        vento = (self._current_hourly or {}).get("vento") or self._current_forecast.get(
            "vento"
        )
        return self._get_wind_bearing(vento.get("direzione")) if vento else None

    @property
    def native_wind_gust_speed(self) -> float | None:
        """Return the wind gust speed."""
        hourly = self._current_hourly
        if hourly:
            return hourly.get("raffica")

        return self._current_forecast.get("raffica")

    @property
    def attribution(self) -> str:
        """Return the attribution."""
        return "Data provided by 3BMeteo"

    async def async_forecast_daily(self) -> list[Forecast] | None:
        """Return the daily forecast."""
        forecasts = (self._location_data or {}).get("previsione_giorno")
        if not forecasts:
            return None

        today = dt_util.now(self._location_timezone).date()

        result: list[Forecast] = []
        for day_forecast in forecasts:
            tempo = day_forecast.get("tempo_medio")
            data = day_forecast.get("data")

            if not data or not tempo:
                continue

            # Past midnight the first day is yesterday, until the next update.
            forecast_time = self._forecast_datetime(data)
            if forecast_time is None or forecast_time.date() < today:
                continue

            vento = tempo.get("vento")

            forecast: Forecast = {
                ATTR_FORECAST_TIME: forecast_time.isoformat(),
                ATTR_FORECAST_CONDITION: self._get_condition(tempo, data),
                ATTR_FORECAST_NATIVE_TEMP: tempo.get("t_max"),
                ATTR_FORECAST_NATIVE_TEMP_LOW: tempo.get("t_min"),
                ATTR_FORECAST_PRECIPITATION_PROBABILITY: tempo.get("probabilita_prec"),
                ATTR_FORECAST_NATIVE_PRECIPITATION: tempo.get("precipitazioni"),
            }

            if vento:
                forecast[ATTR_FORECAST_NATIVE_WIND_SPEED] = _parse_wind_speed(tempo)
                forecast[ATTR_FORECAST_WIND_BEARING] = self._get_wind_bearing(
                    vento.get("direzione")
                )

            result.append(forecast)

        return result

    async def async_forecast_hourly(self) -> list[Forecast] | None:
        """Return the hourly forecast."""
        if not self.coordinator.data:
            return None

        # Get hourly forecasts from the dedicated hourly endpoint
        hourly_days = self.coordinator.data.get("hourly_forecast") or []

        result: list[Forecast] = []

        # The API returns whole days, including hours that have already passed.
        # Home Assistant expects a forward-looking forecast, so drop those.
        current_hour = dt_util.now(self._location_timezone).replace(
            minute=0, second=0, microsecond=0
        )

        for day_data in hourly_days:
            date_str = day_data.get("data", "")
            hourly_list = day_data.get("previsione_oraria") or []

            for hourly in hourly_list:
                ora = _parse_hour(hourly.get("ora"))
                if ora is None:
                    continue

                forecast_time = self._forecast_datetime(date_str, ora)
                if forecast_time is None or forecast_time < current_hour:
                    continue

                temp_data = hourly.get("temperatura", {})
                if isinstance(temp_data, dict):
                    temperature = temp_data.get("gradi")
                else:
                    temperature = temp_data

                vento = hourly.get("vento")
                condition = self._get_condition(
                    hourly,
                    f"{date_str} {ora:02d}:00",
                    self._is_night(hourly.get("notte")),
                )

                forecast: Forecast = {
                    ATTR_FORECAST_TIME: forecast_time.isoformat(),
                    ATTR_FORECAST_CONDITION: condition,
                    ATTR_FORECAST_NATIVE_TEMP: temperature,
                    ATTR_FORECAST_PRECIPITATION_PROBABILITY: hourly.get("probabilita_prec"),
                    ATTR_FORECAST_NATIVE_PRECIPITATION: hourly.get("precipitazioni"),
                }

                if vento:
                    forecast[ATTR_FORECAST_NATIVE_WIND_SPEED] = _parse_wind_speed(
                        hourly
                    )
                    forecast[ATTR_FORECAST_WIND_BEARING] = self._get_wind_bearing(
                        vento.get("direzione")
                    )

                result.append(forecast)

        return result if result else None
