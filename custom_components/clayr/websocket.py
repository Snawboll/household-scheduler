"""Websocket API for the card: the days, live (BR-OUT-02)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
import voluptuous as vol

from . import model
from .const import DOMAIN
from .helpers import add_listener, get_planner

NOW_SECONDS = 60


def _payload(hass: HomeAssistant) -> dict[str, Any]:
    planner = get_planner(hass)
    if planner is None:  # mid-reload: the card keeps what it has
        return {"days": None, "people": [], "ready": False}
    return {
        "days": planner.days(None, model.DAYS),
        "people": planner.people(),
        "reminders": planner.reminders(),  # BR-UI-16
        "now": planner.now(),  # BR-UI-14, BR-UI-17, BR-UI-18
        "ready": True,
    }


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

    remove = add_listener(hass, _send)
    # BR-OUT-02: and every minute, so energy and room temperatures stay current.
    @callback
    def _tick(_now: Any) -> None:
        _send()

    stop_timer = async_track_time_interval(hass, _tick, timedelta(seconds=NOW_SECONDS))

    @callback
    def _unsubscribe() -> None:
        remove()
        stop_timer()

    connection.subscriptions[msg["id"]] = _unsubscribe
    connection.send_result(msg["id"])
    _send()


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_subscribe)
