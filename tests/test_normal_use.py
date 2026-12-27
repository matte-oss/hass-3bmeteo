"""Tests for the normal use of the integration."""
from .conftest import ENTITY, forecast


async def test_normal_use(hass, setup_entry) -> None:
    entry = await setup_entry()
    state = hass.states.get(ENTITY)
    assert state.state == "partlycloudy"
    assert state.attributes["temperature"] == 22  # 12:00
    assert [d["temperature"] for d in await forecast(hass, "daily")] == [9, 9]
    assert len(await forecast(hass, "hourly")) == 12 + 24
    assert await hass.config_entries.async_unload(entry.entry_id)
