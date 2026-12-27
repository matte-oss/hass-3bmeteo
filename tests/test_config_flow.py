"""Tests for the manual configuration."""
import pytest

from .conftest import TZ, api


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (api.TrBMeteoApiError("down"), "cannot_connect"),
        (api.TrBMeteoApiError("server error", 500), "cannot_connect"),
        (api.TrBMeteoApiError("key refused", 403), "cannot_connect"),
        (api.TrBMeteoApiError("not found", 404), "invalid_location"),
    ],
)
async def test_manual_entry(hass, fake_api, error, message) -> None:
    """An unreachable API is not reported as a wrong location ID."""
    fake_api.home_error = error
    flows = hass.config_entries.flow
    flow_id = (await flows.async_init("3bmeteo", context={"source": "user"}))["flow_id"]
    await flows.async_configure(flow_id, {"next_step_id": "manual"})
    data = {"location_id": 1, "location_name": "Test", "timezone": TZ}
    result = await flows.async_configure(flow_id, data)
    assert result["errors"] == {"base": message}

    # The form can be sent again once the API is back
    fake_api.home_error = None
    result = await flows.async_configure(flow_id, data)
    assert result["type"] == "create_entry"
