"""Websocket API for the card: the days, live (BR-OUT-02)."""

from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
import voluptuous as vol

from . import model
from .const import DOMAIN
from .helpers import add_listener, get_planner


def _payload(hass: HomeAssistant) -> dict[str, Any]:
    planner = get_planner(hass)
    if planner is None:  # mid-reload: the card keeps what it has
        return {"days": None, "people": [], "ready": False}
    return {"days": planner.days(None, model.DAYS), "people": planner.people(), "ready": True}


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@websocket_api.async_response
async def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Send the days now, then again whenever they change."""
    planner = get_planner(hass)
    if planner is None:
        connection.send_error(msg["id"], "not_set_up", "Clayr isn't set up")
        return
    await planner.async_days()  # makes sure today's sources are loaded

    @callback
    def _send() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], _payload(hass)))

    connection.subscriptions[msg["id"]] = add_listener(hass, _send)
    connection.send_result(msg["id"])
    _send()


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_subscribe)
