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

from .const import CONF_CALENDARS, CONF_PEOPLE, CONF_TODO_LISTS, CONF_WEATHER, DOMAIN, TITLE


def _schema(current: dict[str, Any]) -> vol.Schema:
    """BR-SET-01: the calendars, to-do lists, forecast and people."""
    weather = current.get(CONF_WEATHER)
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
    })


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    return {
        CONF_CALENDARS: list(user_input.get(CONF_CALENDARS) or []),
        CONF_TODO_LISTS: list(user_input.get(CONF_TODO_LISTS) or []),
        CONF_WEATHER: user_input.get(CONF_WEATHER) or None,
        CONF_PEOPLE: list(user_input.get(CONF_PEOPLE) or []),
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
    """BR-SET-02: Configure shows the same page, filled in with what's set."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=_clean(user_input))
        return self.async_show_form(step_id="init", data_schema=_schema(dict(self.config_entry.options)))
