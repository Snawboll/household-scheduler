"""Setup: what the planner reads, and the people (BR-SET).

Nothing about the household is in the code: it's all chosen here and kept in
the config entry's options.
"""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector
import voluptuous as vol

from .const import (
    CONF_BATTERY,
    CONF_CALENDARS,
    CONF_CAR_CHARGING,
    CONF_CAR_PLUGGED,
    CONF_CAR_POWER,
    CONF_CLIMATE,
    CONF_INDOOR,
    CONF_PEOPLE,
    CONF_POWER_USE,
    CONF_SOLAR,
    CONF_TODO_LISTS,
    CONF_WEATHER,
    DOMAIN,
    TITLE,
)
from .screen import SCREEN_KEY, new_key, screen_url

NEW_SCREEN_KEY = "new_screen_key"


def _schema(current: dict[str, Any]) -> vol.Schema:
    """BR-SET-01: the calendars, to-do lists, forecast and people."""
    weather = current.get(CONF_WEATHER)
    indoor = current.get(CONF_INDOOR)
    return vol.Schema({
        vol.Optional(CONF_CALENDARS, default=current.get(CONF_CALENDARS, [])): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="calendar", multiple=True)
        ),
        vol.Optional(CONF_TODO_LISTS, default=current.get(CONF_TODO_LISTS, [])): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="todo", multiple=True)
        ),
        (vol.Optional(CONF_WEATHER, default=weather) if weather else vol.Optional(CONF_WEATHER)): (
            selector.EntitySelector(selector.EntitySelectorConfig(domain="weather"))
        ),
        vol.Optional(CONF_PEOPLE, default=current.get(CONF_PEOPLE, [])): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="person", multiple=True)
        ),
        vol.Optional(CONF_CLIMATE, default=current.get(CONF_CLIMATE, [])): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="climate", multiple=True)
        ),
        (vol.Optional(CONF_INDOOR, default=indoor) if indoor else vol.Optional(CONF_INDOOR)): (
            selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="temperature"))
        ),
        **{_optional(current, key): selector.EntitySelector(selector.EntitySelectorConfig(**config))
           for key, config in _ENERGY_FIELDS},
    })


# BR-SCR-15: the screen's energy line, each entity optional.
_ENERGY_FIELDS = (
    (CONF_POWER_USE, {"domain": "sensor", "device_class": "power"}),
    (CONF_SOLAR, {"domain": "sensor", "device_class": "power"}),
    (CONF_BATTERY, {"domain": "sensor", "device_class": "battery"}),
    (CONF_CAR_PLUGGED, {"domain": "binary_sensor"}),
    (CONF_CAR_CHARGING, {"domain": "binary_sensor"}),
    (CONF_CAR_POWER, {"domain": "sensor", "device_class": "power"}),
)


def _optional(current: dict[str, Any], key: str) -> vol.Optional:
    return vol.Optional(key, default=current[key]) if current.get(key) else vol.Optional(key)


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    return {
        CONF_CALENDARS: list(user_input.get(CONF_CALENDARS) or []),
        CONF_TODO_LISTS: list(user_input.get(CONF_TODO_LISTS) or []),
        CONF_WEATHER: user_input.get(CONF_WEATHER) or None,
        CONF_PEOPLE: list(user_input.get(CONF_PEOPLE) or []),
        CONF_CLIMATE: list(user_input.get(CONF_CLIMATE) or []),
        CONF_INDOOR: user_input.get(CONF_INDOOR) or None,
        **{key: user_input.get(key) or None for key, _ in _ENERGY_FIELDS},
    }


class ClayrConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the day planner (once)."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title=TITLE, data={}, options=_clean(user_input))
        return self.async_show_form(step_id="user", data_schema=_schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ClayrOptionsFlow()


class ClayrOptionsFlow(OptionsFlow):
    """BR-SET-02: Configure shows the same page, filled in with what's set.

    BR-SCR-06: it also shows the screen picture's address, and can make a new key for it.
    """

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            if user_input.get(NEW_SCREEN_KEY):
                self.hass.config_entries.async_update_entry(
                    self.config_entry, data={**self.config_entry.data, SCREEN_KEY: new_key()}
                )
            return self.async_create_entry(data=_clean(user_input))
        schema = _schema(dict(self.config_entry.options)).extend(
            {vol.Optional(NEW_SCREEN_KEY, default=False): selector.BooleanSelector()}
        )
        return self.async_show_form(
            step_id="init",
            data_schema=schema,
            description_placeholders={"screen_url": screen_url(self.hass, self.config_entry)},
        )
