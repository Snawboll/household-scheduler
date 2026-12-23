"""Finding the planner from anywhere."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


def get_planner(hass: HomeAssistant):
    """The planner, or None (Clayr is set up once: single_config_entry).

    A planner that's still starting counts: it tells listeners when its first read is done.
    """
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state in (ConfigEntryState.LOADED, ConfigEntryState.SETUP_IN_PROGRESS):
            return getattr(entry, "runtime_data", None)
    return None


# Listeners live with Home Assistant, not with one planner, so a card that's
# subscribed keeps getting days after Configure reloads the planner.
_LISTENERS = f"{DOMAIN}_listeners"


def add_listener(hass: HomeAssistant, cb):
    listeners = hass.data.setdefault(_LISTENERS, [])
    listeners.append(cb)

    def _remove() -> None:
        if cb in listeners:
            listeners.remove(cb)

    return _remove


def notify(hass: HomeAssistant) -> None:
    for cb in list(hass.data.get(_LISTENERS, [])):
        try:
            cb()
        except Exception:  # a closed websocket must not stop the others
            _LOGGER.exception("Clayr listener failed")
