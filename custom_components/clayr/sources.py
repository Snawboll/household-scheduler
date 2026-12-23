"""Readers: Home Assistant states and actions in, plain dicts out (BR-READ-01).

Each reader uses only entities, their attributes and read-only actions
(`calendar.get_events`, `todo.get_items`, `weather.get_forecasts`). No code is
imported from any other integration, so they can change version freely as
long as their entities stay the same.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, tzinfo
import logging
from typing import Any

from homeassistant.core import HomeAssistant

from . import model

_LOGGER = logging.getLogger(__name__)

SESSIONS_SENSOR = "sensor.household_sessions"


def read_jobs(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Every jobs-integration sensor: any sensor with a `job_id` attribute (BR-JOB-01)."""
    jobs = []
    for state in hass.states.async_all("sensor"):
        if state.state in ("unavailable", "unknown"):
            continue
        job = model.job_from_state(state.entity_id, state.state, dict(state.attributes))
        if job is not None:
            jobs.append(job)
    return jobs


def is_job_state(attributes: Any) -> bool:
    return bool(attributes and attributes.get("job_id"))


def read_sessions(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Open sessions (BR-SES-01): the list on the sessions sensor, with each session's
    own sensor (found by its `session_id` attribute) for time available and ticks."""
    listing = hass.states.get(SESSIONS_SENSOR)
    if listing is None:
        return []
    details: dict[str, dict[str, Any]] = {}
    for state in hass.states.async_all("sensor"):
        sid = state.attributes.get("session_id")
        if sid and "planned_minutes" in state.attributes:
            details[str(sid)] = dict(state.attributes)
    out = []
    for s in listing.attributes.get("sessions") or []:
        sid = str(s.get("id"))
        d = details.get(sid, {})
        out.append({
            "id": sid,
            "name": s.get("name") or "Session",
            "started": s.get("started"),
            "available_minutes": d.get("available_minutes"),
            "remaining_minutes": d.get("remaining_minutes"),
            "done": d.get("done"),
            "total": d.get("total"),
        })
    return out


def person_names(hass: HomeAssistant) -> dict[str, str]:
    """person.x -> its name in Home Assistant."""
    return {s.entity_id: s.attributes.get("friendly_name") or s.entity_id for s in hass.states.async_all("person")}


def _window(start: date, days: int, tz: tzinfo) -> tuple[datetime, datetime]:
    first = datetime.combine(start, time.min, tz)
    return first, first + timedelta(days=days)


async def _call(hass: HomeAssistant, domain: str, service: str, data: dict[str, Any]) -> dict[str, Any]:
    """A read-only action with response data. A failure is logged, never raised (BR-READ-03)."""
    if not hass.services.has_service(domain, service):
        return {}
    try:
        return await hass.services.async_call(domain, service, data, blocking=True, return_response=True) or {}
    except Exception as err:  # one bad source must not blank the whole planner
        _LOGGER.warning("Clayr couldn't read %s.%s for %s: %s", domain, service, data.get("entity_id"), err)
        return {}


async def read_events(
    hass: HomeAssistant, calendars: list[str], start: date, days: int, tz: tzinfo
) -> list[dict[str, Any]]:
    """BR-CAL-01: events from the chosen calendars over the window, one call per calendar."""
    first, end = _window(start, days, tz)
    events = []
    for calendar in calendars:
        resp = await _call(hass, "calendar", "get_events", {
            "entity_id": calendar, "start_date_time": first.isoformat(), "end_date_time": end.isoformat(),
        })
        for raw in (resp.get(calendar) or {}).get("events", []):
            event = model.event_from_response(calendar, raw, tz)
            if event is not None:
                events.append(event)
    return events


async def read_todos(hass: HomeAssistant, todo_lists: list[str], tz: tzinfo) -> list[dict[str, Any]]:
    """BR-TODO-01: open items with a due date from the chosen lists."""
    todos = []
    for todo_list in todo_lists:
        resp = await _call(hass, "todo", "get_items", {"entity_id": todo_list, "status": ["needs_action"]})
        for raw in (resp.get(todo_list) or {}).get("items", []):
            item = model.todo_from_response(todo_list, raw, tz)
            if item is not None:
                todos.append(item)
    return todos


async def read_weather(hass: HomeAssistant, weather: str | None, tz: tzinfo) -> dict[date, dict[str, Any]]:
    """BR-WX-01: the daily forecast, by local date."""
    if not weather:
        return {}
    resp = await _call(hass, "weather", "get_forecasts", {"entity_id": weather, "type": "daily"})
    return model.weather_from_response((resp.get(weather) or {}).get("forecast", []), tz)


async def read_hourly(hass: HomeAssistant, weather: str | None, tz: tzinfo) -> dict[date, list[dict[str, Any]]]:
    """BR-WX-02: the hourly forecast, by local date; empty where the entity has none."""
    if not weather:
        return {}
    resp = await _call(hass, "weather", "get_forecasts", {"entity_id": weather, "type": "hourly"})
    return model.hourly_from_response((resp.get(weather) or {}).get("forecast", []), tz)
