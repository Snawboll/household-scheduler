"""Readers: Home Assistant states and actions in, plain dicts out (BR-READ-01).

Each reader uses only entities, their attributes and read-only actions
(`calendar.get_events`, `todo.get_items`, `weather.get_forecasts`). No code is
imported from any other integration, so they can change version freely as
long as their entities stay the same.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, tzinfo
from functools import partial
import logging
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import model

_LOGGER = logging.getLogger(__name__)

# BR-JOB-01/BR-SES-01: Household Management's entities are found as its integration API v1
# says (its docs/INTEGRATION_API.md): in the entity registry by platform and domain, with the
# unique id saying what each is; never by entity id, which people rename.
JOBS_PLATFORM = "household_management"
JOB, SESSIONS, SESSION = "job", "sessions", "session"
_KINDS = (
    (JOB, re.compile(r"_job_[^_]+_status$")),
    (SESSIONS, re.compile(r"_sessions$")),
    (SESSION, re.compile(r"_session_[^_]+$")),
)


def entity_kind(unique_id: str) -> str | None:
    """What a Household Management sensor is, from its unique id: "job", "sessions", "session"."""
    for kind, pattern in _KINDS:
        if pattern.search(unique_id or ""):
            return kind
    return None


def jobs_entities(hass: HomeAssistant) -> dict[str, str]:
    """Household Management's sensors, entity id -> kind ("job", "sessions" or "session")."""
    out: dict[str, str] = {}
    for entry in er.async_get(hass).entities.values():
        if entry.platform == JOBS_PLATFORM and entry.domain == "sensor" and not entry.disabled_by:
            kind = entity_kind(entry.unique_id)
            if kind:
                out[entry.entity_id] = kind
    return out


def is_jobs_entity(hass: HomeAssistant, entity_id: str) -> bool:
    entry = er.async_get(hass).async_get(entity_id)
    return entry is not None and entry.platform == JOBS_PLATFORM


def _of_kind(hass: HomeAssistant, kind: str, entities: dict[str, str] | None = None):
    for entity_id, k in (entities if entities is not None else jobs_entities(hass)).items():
        if k == kind and (state := hass.states.get(entity_id)) is not None:
            yield state


def read_jobs(hass: HomeAssistant, entities: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """BR-JOB-01: every job sensor of Household Management."""
    jobs = []
    for state in _of_kind(hass, JOB, entities):
        if state.state in ("unavailable", "unknown"):
            continue
        job = model.job_from_state(state.entity_id, state.state, dict(state.attributes))
        if job is not None:
            jobs.append(job)
    return jobs


def read_sessions(hass: HomeAssistant, entities: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Open sessions (BR-SES-01): the list on Household Management's sessions sensor, with each
    session's own sensor (matched by its `session_id` attribute) for its ticks."""
    entities = entities if entities is not None else jobs_entities(hass)
    listing = next(_of_kind(hass, SESSIONS, entities), None)
    if listing is None:
        return []
    details: dict[str, dict[str, Any]] = {}
    for state in _of_kind(hass, SESSION, entities):
        sid = state.attributes.get("session_id")
        if sid:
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


async def read_past_hours(hass: HomeAssistant, weather: str | None, tz: tzinfo) -> list[dict[str, Any]]:
    """BR-WX-03: today's temperatures so far, hour by hour, from the recorder's history of the
    weather entity's `temperature` attribute. Empty without the recorder or a weather entity."""
    if not weather or "recorder" not in hass.config.components:
        return []
    from homeassistant.components.recorder import get_instance, history

    now = datetime.now(tz)
    start = datetime.combine(now.date(), time.min, tz)
    try:
        # Every recorded row, not only state changes: the temperature is an attribute, and the
        # state ("sunny") can stay the same all day while the temperature moves.
        found = await get_instance(hass).async_add_executor_job(
            partial(history.get_significant_states, hass, start, now, [weather],
                    include_start_time_state=True, significant_changes_only=False)
        )
    except Exception as err:  # history is a nice-to-have; never fatal (BR-READ-03)
        _LOGGER.warning("Clayr couldn't read today's weather history for %s: %s", weather, err)
        return []
    readings = [(st.last_updated.astimezone(tz), st.attributes.get("temperature"))
                for st in found.get(weather, []) if hasattr(st, "attributes")]
    return model.past_hours(readings, start, now)


def read_now(hass: HomeAssistant, weather: str | None, indoor: str | None, layout: dict[str, Any] | None,
             energy: dict[str, str | None] | None = None) -> dict[str, Any]:
    """BR-SCR-13, BR-SCR-15, BR-SCR-16: the temperature outside (the weather entity's) and
    inside (the chosen sensor), the air con and energy, from their states now."""

    def number(entity_id: str | None, attr: str | None = None) -> float | None:
        state = hass.states.get(entity_id) if entity_id else None
        if state is None:
            return None
        return model.to_float(state.attributes.get(attr) if attr else state.state)

    def get(entity_id: str) -> str | None:
        st = hass.states.get(entity_id)
        return st.state if st else None

    return {"outside": number(weather, "temperature"), "inside": number(indoor),
            "air_con": model.air_con(layout, get), "energy": read_energy(hass, energy or {})}


def read_energy(hass: HomeAssistant, chosen: dict[str, str | None]) -> dict[str, Any]:
    """BR-SCR-15: power used and made, the home battery and the car charger, from the
    entities chosen in setup. Anything not chosen or not available is None."""

    def state(key: str):
        entity_id = chosen.get(key)
        st = hass.states.get(entity_id) if entity_id else None
        return None if st is None or st.state in ("unavailable", "unknown") else st

    def kw(key: str) -> float | None:
        st = state(key)
        return model.kilowatts(st.state, st.attributes.get("unit_of_measurement")) if st else None

    def on(key: str) -> bool | None:
        st = state(key)
        return None if st is None else st.state == "on"

    battery = state("home_battery")
    return {
        "use_kw": kw("power_use"),
        "solar_kw": kw("solar_power"),
        "battery_pct": model.to_float(battery.state) if battery else None,
        "car_plugged": on("car_plugged_in"),
        "car_charging": on("car_charging"),
        "car_kw": kw("car_power"),
    }
