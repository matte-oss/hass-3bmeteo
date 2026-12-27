"""Tests for the forecast updates sent to dashboards."""
from homeassistant.components.weather import DATA_COMPONENT

from .conftest import ENTITY


async def test_forecast_pushed_to_open_dashboards(hass, fake_api, setup_entry) -> None:
    entry = await setup_entry()
    entity = hass.data[DATA_COMPONENT].get_entity(ENTITY)
    received = []
    unsubscribe = entity.async_subscribe_forecast("daily", received.append)

    fake_api.days[0]["tempo_medio"]["t_max"] = 25
    await hass.data["3bmeteo"][entry.entry_id].async_refresh()
    await hass.async_block_till_done()
    unsubscribe()
    assert [f[0]["temperature"] for f in received] == [25]
