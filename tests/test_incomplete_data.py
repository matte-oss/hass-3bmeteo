"""Tests for incomplete or unusual forecast data."""
from .conftest import ENTITY, api, date, forecast, make_day


async def test_day_without_data(hass, fake_api, setup_entry) -> None:
    """A day without data is skipped, the others are kept."""
    fake_api.days.insert(1, {"data": date(1), "tempo_medio": None})
    await setup_entry()
    assert len(await forecast(hass, "daily")) == 2


async def test_yesterday_is_dropped(hass, fake_api, setup_entry) -> None:
    fake_api.hourly_error = api.TrBMeteoApiError("down")
    fake_api.days.insert(0, make_day(date(-1), t_min=-20, t_max=-20))
    await setup_entry()
    assert len(await forecast(hass, "daily")) == 2
    assert hass.states.get(ENTITY).attributes["temperature"] == 5


async def test_hours_as_text(hass, fake_api, setup_entry) -> None:
    """Hours sent as text are read, unusable ones are skipped."""
    for day in fake_api.hourly["localita"]["previsione_giorno"]:
        for hour in day["previsione_oraria"]:
            hour["ora"] = str(hour["ora"])
    today = fake_api.hourly["localita"]["previsione_giorno"][0]["previsione_oraria"]
    today[23]["ora"] = "24"
    today[22]["ora"] = None
    await setup_entry()
    assert hass.states.get(ENTITY).attributes["temperature"] == 22
    assert len(await forecast(hass, "hourly")) == 10 + 24
