"""Tests for the HTTP status of the API errors."""
import pytest

from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .conftest import api


async def test_http_status(hass, aioclient_mock) -> None:
    aioclient_mock.get(f"{api.API_BASE_URL}/test", status=503)
    with pytest.raises(api.TrBMeteoApiError) as caught:
        await api.TrBMeteoApiClient(async_get_clientsession(hass))._request("test")
    assert caught.value.status == 503
