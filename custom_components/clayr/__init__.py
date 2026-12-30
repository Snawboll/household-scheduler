"""Clayr: a day planner that reads the household's other integrations and shows each day."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .frontend import async_remove_card_resource, async_setup_frontend
from .planner import Planner
from .screen import SCREEN_KEY, async_setup_screen, new_key
from .services import async_setup_services
from .websocket import async_setup_websocket

PLATFORMS = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type ClayrConfigEntry = ConfigEntry[Planner]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_setup_services(hass)
    async_setup_websocket(hass)
    await async_setup_frontend(hass)
    async_setup_screen(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ClayrConfigEntry) -> bool:
    # BR-SCR-06: the screen picture's key is made once, at the first setup.
    if not entry.data.get(SCREEN_KEY):
        hass.config_entries.async_update_entry(entry, data={**entry.data, SCREEN_KEY: new_key()})
    planner = Planner(hass, entry)
    entry.runtime_data = planner
    await planner.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # BR-SET-02: changing the setup in Configure reloads the planner.
    entry.async_on_unload(entry.add_update_listener(_options_changed))
    return True


async def _options_changed(hass: HomeAssistant, entry: ClayrConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ClayrConfigEntry) -> bool:
    entry.runtime_data.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await async_remove_card_resource(hass)
