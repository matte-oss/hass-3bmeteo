"""Tests for the unit of the wind speed."""
import pytest

from .conftest import ENTITY, forecast


@pytest.mark.parametrize(
    ("speed", "gust", "shown_speed", "shown_gust"),
    [("1.1", 2.4, 2, 4), ("0.7", 1.9, 1, 4), ("1.8", 3.7, 3, 7), ("2.1", 3.9, 4, 7)],
)
async def test_wind_is_in_knots(
    hass, fake_api, setup_entry, speed, gust, shown_speed, shown_gust
) -> None:
    """Real API values, with the km/h shown by the 3BMeteo app for the same hour."""
    wind = {"direzione": "SSE", "intensita": speed}
    fake_api.set_hours(vento=wind, raffica=gust)
    fake_api.days[0]["tempo_medio"]["vento"] = wind
    await setup_entry()

    attributes = hass.states.get(ENTITY).attributes
    assert attributes["wind_speed_unit"] == "km/h"
    assert round(attributes["wind_speed"]) == shown_speed
    assert round(attributes["wind_gust_speed"]) == shown_gust
    for kind in ("daily", "hourly"):
        assert round((await forecast(hass, kind))[0]["wind_speed"]) == shown_speed
