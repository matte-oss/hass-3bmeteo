"""Shared fixtures: a fake 3BMeteo API and a helper to set up the integration."""
import copy
from datetime import timedelta
import importlib
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.util import dt as dt_util

# The package name starts with a digit, so a plain import statement cannot be used.
api = importlib.import_module("custom_components.3bmeteo.api")
weather = importlib.import_module("custom_components.3bmeteo.weather")

TZ = "Europe/Rome"


def date(days: int = 0) -> str:
    """Return a date at the location, relative to today."""
    now = dt_util.now(dt_util.get_time_zone(TZ))
    return (now + timedelta(days=days)).strftime("%Y-%m-%d")


def make_hour(ora, **changes):
    """Return a synthetic hourly entry."""
    return {
        "ora": ora,
        "id_simbolo": "3",
        "notte": 0,
        "temperatura": {"gradi": 10 + ora},
        "vento": {"intensita": 12, "direzione": "N"},
        **changes,
    }


def make_day(data, **changes):
    """Return a synthetic daily entry."""
    return {
        "data": data,
        "tempo_medio": {
            "id_simbolo": "3",
            "t_min": 1,
            "t_max": 9,
            "vento": {"intensita": 33, "direzione": "S"},
            **changes,
        },
    }


class FakeApi:
    """Synthetic answers of the API. Tests change them before or after setup."""

    def __init__(self) -> None:
        self.days = [make_day(date()), make_day(date(1))]
        self.home = {"localita": {"previsione_giorno": self.days}}
        self.home_error = None
        self.hourly_error = None
        self.set_hours()

    def set_hours(self, **changes) -> None:
        """Rebuild all the hourly entries with the given changes."""
        self.hourly = {
            "localita": {
                "previsione_giorno": [
                    {
                        "data": date(day),
                        "previsione_oraria": [
                            make_hour(ora, **changes) for ora in range(24)
                        ],
                    }
                    for day in range(2)
                ]
            }
        }

    def answer(self, path):
        """Answer a request."""
        hourly = "/orario/" in path
        if error := self.hourly_error if hourly else self.home_error:
            raise error
        return copy.deepcopy(self.hourly if hourly else self.home)


@pytest.fixture(autouse=True)
def _integration(enable_custom_integrations):
    """Load the integration, forgetting the symbols already reported."""
    weather._REPORTED_SYMBOLS.clear()


@pytest.fixture
def fake_api(freezer):
    """Replace the API. The clock is stopped at noon."""
    freezer.move_to("2026-12-26 11:00:00+00:00")
    fake = FakeApi()

    async def request(self, path):
        return fake.answer(path)

    with patch.object(api.TrBMeteoApiClient, "_request", request):
        yield fake


@pytest.fixture
def setup_entry(hass, fake_api):
    """Return a function that sets up the integration."""

    async def setup(timezone=TZ):
        await hass.config.async_set_time_zone(TZ)
        entry = MockConfigEntry(
            domain="3bmeteo",
            unique_id="1_2",
            data={
                "location_id": 1,
                "sector_id": 2,
                "location_name": "Test",
                "timezone": timezone,
            },
        )
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    return setup


ENTITY = "weather.test"


async def forecast(hass, kind):
    """Return a forecast through the Home Assistant action."""
    answer = await hass.services.async_call(
        "weather",
        "get_forecasts",
        {"entity_id": ENTITY, "type": kind},
        blocking=True,
        return_response=True,
    )
    return answer[ENTITY]["forecast"]
