"""Tests for the options."""
from .conftest import TZ


async def test_options_without_stored_timezone(hass, setup_entry) -> None:
    """The form proposes the Home Assistant time zone."""
    entry = await setup_entry(timezone=None)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    field = next(iter(result["data_schema"].schema))
    assert field.default() == TZ
