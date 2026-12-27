"""Tests for failed and incomplete API answers."""
import pytest

from .conftest import ENTITY, api


async def test_hourly_failure_is_logged_once(
    hass, fake_api, setup_entry, caplog
) -> None:
    fake_api.hourly_error = api.TrBMeteoApiError("down")
    entry = await setup_entry()
    coordinator = hass.data["3bmeteo"][entry.entry_id]
    await coordinator.async_refresh()
    await coordinator.async_refresh()
    assert caplog.text.count("Failed to fetch hourly forecast") == 1
    assert hass.states.get(ENTITY).state == "partlycloudy"

    fake_api.hourly_error = None
    await coordinator.async_refresh()
    assert caplog.text.count("Hourly forecast is available again") == 1
    assert hass.states.get(ENTITY).attributes["temperature"] == 22


@pytest.mark.parametrize("answer", [{"localita": None}, {}, [], None])
async def test_answer_without_location(hass, fake_api, setup_entry, answer) -> None:
    entry = await setup_entry()
    fake_api.home = answer
    coordinator = hass.data["3bmeteo"][entry.entry_id]
    await coordinator.async_refresh()
    assert coordinator.last_update_success is False
    assert "missing localita" in str(coordinator.last_exception)
