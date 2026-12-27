"""Data coordinator for 3BMeteo."""
from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import TrBMeteoApiClient, TrBMeteoApiError
from .const import DOMAIN, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)


class TrBMeteoDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Class to manage fetching 3BMeteo data."""

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        client: TrBMeteoApiClient,
        location_id: int,
        sector_id: int,
        location_name: str,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN}_{location_name}",
            update_interval=timedelta(minutes=UPDATE_INTERVAL),
        )
        self._client = client
        self._location_id = location_id
        self._sector_id = sector_id
        self._location_name = location_name
        self._hourly_available = True

    @property
    def location_id(self) -> int:
        """Return the location ID."""
        return self._location_id

    @property
    def sector_id(self) -> int:
        """Return the sector ID."""
        return self._sector_id

    @property
    def location_name(self) -> str:
        """Return the location name."""
        return self._location_name

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch data from API."""
        try:
            daily_data = await self._client.get_weather(self._location_id, self._sector_id)
        except TrBMeteoApiError as err:
            raise UpdateFailed(f"Error communicating with API: {err}") from err

        if not isinstance(daily_data, dict) or not isinstance(
            daily_data.get("localita"), dict
        ):
            raise UpdateFailed("Invalid response from API: missing localita")

        daily_data["hourly_forecast"] = await self._async_fetch_hourly()
        return daily_data

    async def _async_fetch_hourly(self) -> list[dict[str, Any]]:
        """Fetch the hourly forecast (2 days), or an empty list if unavailable.

        The daily forecast is still useful without it, so a failure is not
        fatal. It is logged once, not at every update, until the data is back.
        """
        try:
            data = await self._client.get_hourly_forecast(
                self._location_id, self._sector_id, days=2
            )
            location = data.get("localita") if isinstance(data, dict) else None
            days = (
                location.get("previsione_giorno")
                if isinstance(location, dict)
                else None
            )
            if not isinstance(days, list):
                raise TrBMeteoApiError("missing previsione_giorno")
        except TrBMeteoApiError as err:
            if self._hourly_available:
                _LOGGER.warning("Failed to fetch hourly forecast: %s", err)
                self._hourly_available = False
            return []

        if not self._hourly_available:
            _LOGGER.info("Hourly forecast is available again")
            self._hourly_available = True
        return days
