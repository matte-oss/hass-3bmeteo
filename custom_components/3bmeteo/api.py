"""API client for 3BMeteo."""
from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import API_BASE_URL, API_KEY

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)
REQUEST_HEADERS = {
    "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 13)",
    "Accept-Encoding": "gzip,deflate",
}


# HTTP statuses meaning that the requested location does not exist
INVALID_REQUEST_STATUSES = frozenset({400, 404, 422})


class TrBMeteoApiError(Exception):
    """Exception for API errors."""

    def __init__(self, message: str, status: int | None = None) -> None:
        """Initialize the error, with the HTTP status when there is one."""
        super().__init__(message)
        self.status = status


def _describe(err: Exception) -> str:
    """Describe an error without the API key, which is part of the URL."""
    return f"{type(err).__name__}: {err}".replace(API_KEY, "***")


class TrBMeteoApiClient:
    """API client for 3BMeteo weather service."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        """Initialize the API client."""
        self._session = session

    async def _request(self, path: str) -> Any:
        """Perform a GET request and return the decoded JSON body.

        Args:
            path: Path below the API base URL

        Returns:
            The decoded JSON body

        Raises:
            TrBMeteoApiError: If the API request fails
        """
        url = f"{API_BASE_URL}/{path}"
        params = {
            "format": "json2",
            "X-API-KEY": API_KEY,
        }

        try:
            async with self._session.get(
                url,
                params=params,
                headers=REQUEST_HEADERS,
                timeout=REQUEST_TIMEOUT,
            ) as response:
                if response.status != 200:
                    raise TrBMeteoApiError(
                        f"API request failed with status {response.status}",
                        response.status,
                    )
                return await response.json()
        # "from None" keeps the original error, whose text may hold the full URL
        # and so the API key, out of any logged traceback.
        except TimeoutError:
            raise TrBMeteoApiError("Timeout connecting to API") from None
        except aiohttp.ClientError as err:
            raise TrBMeteoApiError(
                f"Error connecting to API: {_describe(err)}"
            ) from None
        except ValueError as err:
            raise TrBMeteoApiError(
                f"Malformed JSON from API: {_describe(err)}"
            ) from None

    async def get_weather(
        self, location_id: int, sector_id: int, language: str = "it"
    ) -> dict[str, Any]:
        """Get weather data for a location.

        Args:
            location_id: The 3bmeteo location ID
            sector_id: The sector ID for the location
            language: Language code (default: it)

        Returns:
            Weather data dictionary

        Raises:
            TrBMeteoApiError: If the API request fails
        """
        return await self._request(
            f"mobilev3/api_previsioni/home/{location_id}/{sector_id}/{language}/1/1"
        )

    async def get_hourly_forecast(
        self, location_id: int, sector_id: int, language: str = "it", days: int = 2
    ) -> dict[str, Any]:
        """Get hourly forecast data for a location.

        Args:
            location_id: The 3bmeteo location ID
            sector_id: The sector ID for the location
            language: Language code (default: it)
            days: Number of days to fetch (default: 2)

        Returns:
            Hourly forecast data dictionary

        Raises:
            TrBMeteoApiError: If the API request fails
        """
        return await self._request(
            f"mobilev3/api_previsioni/orario/{location_id}/{sector_id}/0/{days}/{language}/"
        )

    async def search_location(
        self, query: str, language: str = "it"
    ) -> list[dict[str, Any]]:
        """Search for a location by name.

        Args:
            query: Location name to search for
            language: Language code (default: it)

        Returns:
            List of matching locations

        Raises:
            TrBMeteoApiError: If the API request fails
        """
        # Endpoint: /mobilev3/api_localita/ricerca_elastic_search/{query}/{lang}/{country}/offset/limit
        data = await self._request(
            f"mobilev3/api_localita/ricerca_elastic_search/"
            f"{quote(query, safe='')}/{language}/it/0/20"
        )

        # Response format: {"localita": [...]}
        if isinstance(data, dict) and "localita" in data:
            localita = data["localita"]
            return localita if isinstance(localita, list) else [localita]
        if isinstance(data, list):
            return data
        return []

    async def validate_location(self, location_id: int, sector_id: int) -> bool:
        """Validate that a location exists and returns data.

        Args:
            location_id: The 3bmeteo location ID
            sector_id: The sector ID

        Returns:
            True if location is valid

        Raises:
            TrBMeteoApiError: If the API cannot be reached or fails
        """
        try:
            data = await self.get_weather(location_id, sector_id)
        except TrBMeteoApiError as err:
            if err.status in INVALID_REQUEST_STATUSES:
                return False
            raise
        return isinstance(data, dict) and bool(data.get("localita"))
