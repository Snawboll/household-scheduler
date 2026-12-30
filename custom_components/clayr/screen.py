"""The e-paper screen's picture, served at an address with its own key (BR-SCR-06, BR-SCR-07).

The screen can't sign in to Home Assistant, so the picture has its own long random key in
its address instead of a Home Assistant token: someone who learns the address can see the
picture and nothing else. It's served only to the local network, never through Home
Assistant Cloud.
"""

from __future__ import annotations

import hashlib
import hmac
from ipaddress import ip_address
import json
import secrets
from typing import Any

from aiohttp import web
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import NoURLAvailableError, get_url, is_cloud_connection
from homeassistant.util import dt as dt_util
from homeassistant.util.network import is_local

from . import render
from .helpers import get_planner

SCREEN_KEY = "screen_key"
SCREEN_PATH = "/api/clayr/screen/{key}.png"
MAX_DAY = 6


def new_key() -> str:
    return secrets.token_urlsafe(24)


def screen_key(entry: ConfigEntry) -> str | None:
    return entry.data.get(SCREEN_KEY)


def screen_url(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """The picture's full local address, for Configure to show (BR-SCR-06)."""
    path = SCREEN_PATH.format(key=screen_key(entry) or "…")
    try:
        return get_url(hass, allow_external=False, allow_cloud=False) + path
    except NoURLAvailableError:
        return path


def fingerprint(data: dict[str, Any]) -> str:
    """BR-SCR-08: changes whenever what today's picture shows changes."""
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()[:12]


class ScreenView(HomeAssistantView):
    """GET /api/clayr/screen/<key>.png?day=0..6&battery=0..100&select=N"""

    url = "/api/clayr/screen/{key}.png"
    name = "api:clayr:screen"
    requires_auth = False

    async def get(self, request: web.Request, key: str) -> web.Response:
        hass: HomeAssistant = request.app[KEY_HASS]
        planner = get_planner(hass)
        expected = screen_key(planner.entry) if planner else None
        if not expected or not hmac.compare_digest(key.encode(), expected.encode()):
            return web.Response(status=404)
        # BR-SCR-06: local network only.
        try:
            local = is_local(ip_address(request.remote or ""))
        except ValueError:
            local = False
        if is_cloud_connection(hass) or not local:
            return web.Response(status=403)
        try:
            offset = int(request.query.get("day", "0"))
            battery = request.query.get("battery")
            battery_pct = None if battery in (None, "") else max(0, min(100, round(float(battery))))
            sel = request.query.get("select")
            select = None if sel in (None, "") else int(sel)
        except ValueError:
            return web.Response(status=400, text="day must be 0 to 6, battery 0 to 100, select a number")
        if not 0 <= offset <= MAX_DAY:
            return web.Response(status=400, text="day must be 0 to 6")
        now = dt_util.now()
        data = await screen_data(planner, offset)
        image = await hass.async_add_executor_job(_png, data, now, battery_pct, select)
        return web.Response(body=image, content_type="image/png", headers={"Cache-Control": "no-store"})


async def screen_data(planner, offset: int = 0) -> dict[str, Any]:
    """The day the picture shows, the week for the tiles along the top (BR-SCR-12) and the
    reminders (BR-SCR-11)."""
    week = await planner.async_days(None, MAX_DAY + 1)
    return {"day": week[offset], "week": week, "reminders": planner.reminders(), "now": planner.now()}


def screen_data_now(planner) -> dict[str, Any]:
    """The same for today, from what's in memory (for sensor.clayr_screen)."""
    week = planner.days(None, MAX_DAY + 1)
    now = planner.now()
    # Temperatures to the whole degree, so a small change doesn't redraw the screen.
    rounded = {
        "outside": None if now["outside"] is None else round(now["outside"]),
        "inside": None if now["inside"] is None else round(now["inside"]),
        "air_con": None if now["air_con"] is None else {
            **now["air_con"],
            "zones": [{**z, "temperature": None} for z in now["air_con"]["zones"]],
        },
        # BR-SCR-15: power changes every few seconds, so only the car and the battery (to 10%)
        # count; the power figures show whenever the picture is drawn.
        "car": (now["energy"]["car_plugged"], now["energy"]["car_charging"]),
        "battery": None if now["energy"]["battery_pct"] is None else round(now["energy"]["battery_pct"], -1),
    }
    return {"day": week[0], "week": week, "reminders": planner.reminders(), "now": rounded}


def _png(data: dict[str, Any], now, battery: int | None, select: int | None) -> bytes:
    return render.png(render.render_day(data["day"], now=now, week=data["week"],
                                        reminders=data["reminders"], now_info=data.get("now"), battery=battery, select=select))


def async_setup_screen(hass: HomeAssistant) -> None:
    hass.http.register_view(ScreenView())


def screen_jobs(planner, data: dict[str, Any]) -> list[dict[str, Any]]:
    """BR-SCR-09: today's picture's jobs, in highlight order."""
    return render.shown_jobs(data["day"], now=dt_util.now(), week=data["week"], reminders=data["reminders"],
                             now_info=data["now"])
