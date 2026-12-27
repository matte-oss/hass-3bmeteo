"""Tests for the API key in the errors."""
import traceback

import aiohttp
from multidict import CIMultiDict, CIMultiDictProxy
import pytest
from yarl import URL

from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .conftest import api


async def test_api_key_is_not_in_errors(hass, aioclient_mock) -> None:
    """An HTML page instead of JSON raises an error that holds the full URL."""
    url = URL(f"{api.API_BASE_URL}/test").with_query({"X-API-KEY": api.API_KEY})
    request = aiohttp.RequestInfo(url, "GET", CIMultiDictProxy(CIMultiDict()), url)
    error = aiohttp.ContentTypeError(request, (), status=200, message="HTML page")
    assert api.API_KEY in str(error)

    aioclient_mock.get(f"{api.API_BASE_URL}/test", exc=error)
    with pytest.raises(api.TrBMeteoApiError, match="HTML page") as caught:
        await api.TrBMeteoApiClient(async_get_clientsession(hass))._request("test")
    text = "".join(traceback.format_exception(caught.value))
    assert "HTML page" in text
    assert api.API_KEY not in text
