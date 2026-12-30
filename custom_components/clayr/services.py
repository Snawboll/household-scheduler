"""Actions: `clayr.get_day` only reads (BR-OUT-01); `clayr.screen_done` marks the job the
screen has highlighted done, through Household Management's own actions (BR-SCR-17)."""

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


SERVICE_SCREEN_DONE = "screen_done"

SCREEN_DONE_SCHEMA = vol.Schema({
    vol.Required("select"): vol.All(vol.Coerce(int), vol.Range(min=0)),
    vol.Optional("shown"): cv.string,
})


async def _screen_done(call: ServiceCall) -> None:
    """BR-SCR-17: Done on the job the screen highlights, only if its picture is still current."""
    from .screen import fingerprint, screen_data_now, screen_jobs

    planner = get_planner(call.hass)
    if planner is None:
        raise ServiceValidationError("Clayr isn't set up")
    current = fingerprint(screen_data_now(planner))
    shown = call.data.get("shown")
    if shown and shown != current:
        raise ServiceValidationError("The screen's picture is out of date; it fetches a new one")
    data = {**screen_data_now(planner), "now": planner.now()}
    jobs = screen_jobs(planner, data)
    index = call.data["select"]
    if index >= len(jobs):
        raise ServiceValidationError(f"The picture shows {len(jobs)} jobs")
    job = jobs[index]
    staged = bool(job.get("stage_count"))
    await call.hass.services.async_call(
        "household_management", "complete_stage" if staged else "complete_job", {"job": job["id"]}, blocking=True
    )


def async_setup_services(hass: HomeAssistant) -> None:
    hass.services.async_register(DOMAIN, SERVICE_SCREEN_DONE, _screen_done, schema=SCREEN_DONE_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_GET_DAY, _get_day, schema=GET_DAY_SCHEMA, supports_response=SupportsResponse.ONLY
    )
