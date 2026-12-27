"""Tests for weather symbol 81."""
from .conftest import ENTITY


async def test_symbol_81(hass, fake_api, setup_entry) -> None:
    fake_api.set_hours(id_simbolo="81")
    await setup_entry()
    assert hass.states.get(ENTITY).state == "rainy"
