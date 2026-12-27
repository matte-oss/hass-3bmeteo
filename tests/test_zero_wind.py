"""Tests for a zero wind speed."""
import pytest

from .conftest import ENTITY


@pytest.mark.parametrize("speed", [0, "0"])
async def test_no_wind(hass, fake_api, setup_entry, speed) -> None:
    """Zero wind is not replaced by the daily average."""
    fake_api.set_hours(vento={"intensita": speed, "direzione": "N"})
    await setup_entry()
    assert hass.states.get(ENTITY).attributes["wind_speed"] == 0
