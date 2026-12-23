"""Actions. Clayr only has one, and it only reads (BR-OUT-01)."""

from __future__ import annotations

from datetime import date, timedelta

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util
import voluptuous as vol

from . import model
from .const import DOMAIN
from .helpers import get_planner

SERVICE_GET_DAY = "get_day"

GET_DAY_SCHEMA = vol.Schema({
    vol.Optional("date"): cv.date,
    vol.Optional("days", default=1): vol.All(vol.Coerce(int), vol.Range(min=1, max=model.DAYS)),
})


async def _get_day(call: ServiceCall) -> ServiceResponse:
    planner = get_planner(call.hass)
    if planner is None:
        raise ServiceValidationError("Clayr isn't set up")
    today = dt_util.now().date()
    start: date = call.data.get("date") or today
    last_day = today + timedelta(days=model.DAYS - 1)
    if not today <= start <= last_day:
        raise ServiceValidationError(
            f"date must be from today to {last_day.isoformat()} (the planner shows {model.DAYS} days)"
        )
    count = min(call.data["days"], (last_day - start).days + 1)
    return {"days": await planner.async_days(start, count)}


def async_setup_services(hass: HomeAssistant) -> None:
    hass.services.async_register(
        DOMAIN, SERVICE_GET_DAY, _get_day, schema=GET_DAY_SCHEMA, supports_response=SupportsResponse.ONLY
    )
