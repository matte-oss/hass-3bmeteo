"""Tests for the weather symbols and their log messages."""
import pytest

from .conftest import ENTITY, api, forecast, make_day, make_hour


@pytest.mark.parametrize(
    ("symbol", "night", "condition", "log"),
    [
        ("1", 0, "sunny", None),
        ("1", 1, "clear-night", None),
        ("46", 0, "pouring", "only a guess"),
        ("99", 0, "unknown", "Unmapped 3BMeteo weather symbol 99"),
    ],
)
async def test_symbols(
    hass, fake_api, setup_entry, caplog, symbol, night, condition, log
) -> None:
    """Unmapped and guessed symbols are logged once, with date, hour and data."""
    fake_api.set_hours(id_simbolo=symbol, notte=night)
    await setup_entry()
    await forecast(hass, "hourly")
    assert hass.states.get(ENTITY).state == condition

    logged = [r.getMessage() for r in caplog.records if "weather symbol" in r.message]
    if log is None:
        assert not logged
    else:
        assert len(logged) == 1
        assert log in logged[0]
        assert "2026-12-26 12:00" in logged[0]
        assert "'temperatura': {'gradi': 22}" in logged[0]


@pytest.mark.parametrize(
    ("hour", "when"),
    [
        ("9", "2026-12-26 09:00"),
        ("9\nforged line", "2026-12-26"),
        ("25", "2026-12-26"),
        (None, "2026-12-26"),
    ],
)
async def test_unusable_hour_is_not_logged(
    hass, fake_api, setup_entry, caplog, hour, when
) -> None:
    """The hour embedded in the daily forecast is checked before it is logged."""
    fake_api.hourly_error = api.TrBMeteoApiError("down")
    entry = {**make_hour(9), "ora": hour, "id_simbolo": "99"}
    fake_api.days[0]["previsione_oraria"] = [entry]
    await setup_entry()

    logged = [r.getMessage() for r in caplog.records if "weather symbol" in r.message]
    assert len(logged) == 1
    assert f"in the forecast for {when}, please" in logged[0]
    assert "\n" not in logged[0]


async def test_unusable_date_is_escaped(hass, fake_api, setup_entry, caplog) -> None:
    fake_api.days.append(make_day("2026\nforged line"))
    await setup_entry()
    await forecast(hass, "daily")
    logged = [r.getMessage() for r in caplog.records if "Unparsable" in r.message]
    assert logged
    assert "\n" not in logged[0]
