"""Every rule for building a day, in plain Python with no Home Assistant imports.

The integration's readers (sources.py) turn Home Assistant states and action
responses into plain dicts; `build_days` turns those into days. Nothing here
changes anything anywhere: Clayr only reads (BR-READ-01).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, tzinfo
from typing import Any

DAYS = 7  # today and the next 6 (BR-DAY-01)
MAX_PROJECTED = 31  # never project more than this many repeats of one job

# Job states as the jobs integration reports them.
DUE, SOON, DONE, NEEDED, IDLE, IN_PROGRESS = "due", "soon", "done", "needed", "idle", "in_progress"
TODAY_STATES = (DUE, IN_PROGRESS, NEEDED)

# Order within a room (BR-JOB-06): overdue, due, in progress, needed, then the rest.
_RANK = {"overdue": 0, DUE: 1, IN_PROGRESS: 2, NEEDED: 3, SOON: 4, DONE: 5, IDLE: 6, "about": 7}


@dataclass
class Settings:
    """What setup chose. People are person entity ids, in the order their jobs show."""

    people: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- parsing


def parse_date(value: Any) -> date | None:
    """A date from a date, a datetime or an ISO string; None if it isn't one."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        text = str(value)
        if len(text) == 10:
            return date.fromisoformat(text)
        return datetime.fromisoformat(text).date()
    except ValueError:
        return None


def parse_moment(value: Any, tz: tzinfo) -> tuple[datetime | None, date | None]:
    """(datetime, None) for a time, (None, date) for a whole day, (None, None) otherwise."""
    if value is None or value == "":
        return None, None
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=tz)).astimezone(tz), None
    if isinstance(value, date):
        return None, value
    text = str(value)
    if len(text) == 10:
        d = parse_date(text)
        return None, d
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None, None
    return (dt if dt.tzinfo else dt.replace(tzinfo=tz)).astimezone(tz), None


def _int(value: Any) -> int | None:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def job_from_state(entity_id: str, state: str, attrs: dict[str, Any]) -> dict[str, Any] | None:
    """A jobs-integration sensor as a plain job, or None if it isn't one (BR-JOB-01).

    Reads only the attributes Household Management's integration API v1 lists.
    """
    if not attrs.get("job_id"):
        return None
    return {
        "entity_id": entity_id,
        "id": str(attrs["job_id"]),
        "name": attrs.get("friendly_name") or entity_id,
        "kind": attrs.get("kind") or "recurring",
        "status": state,
        "next_due": parse_date(attrs.get("next_due")),
        "overdue": bool(attrs.get("overdue")),
        "every_days": _int(attrs.get("every_days")),
        "estimate": _int(attrs.get("estimate_minutes")),
        # BR-JOB-03: next-time person, then owner, then Anyone.
        "person": attrs.get("assignee") or attrs.get("owner") or None,
        "room": attrs.get("room") or None,
        # BR-UI-06: the tile's name: the action small above the object, when the job has them.
        "action": attrs.get("action") or None,
        "object": attrs.get("object") or None,
        "routine": bool(attrs.get("routine")),
        # BR-SCR-11: how many days ahead of due to be reminded while it isn't done.
        "lead_days": _int(attrs.get("lead_days")),
        "session": attrs.get("session") or None,
        "raised": attrs.get("raised"),
        "stage_name": attrs.get("stage_name"),
        "stage_number": attrs.get("stage_number"),
        "stage_count": attrs.get("stage_count"),
        "timer_started": attrs.get("timer_started"),
    }


def event_from_response(calendar: str, raw: dict[str, Any], tz: tzinfo) -> dict[str, Any] | None:
    """A `calendar.get_events` event as a plain event, or None without a start (BR-CAL-01)."""
    start_dt, start_d = parse_moment(raw.get("start"), tz)
    end_dt, end_d = parse_moment(raw.get("end"), tz)
    if start_dt is None and start_d is None:
        return None
    all_day = start_dt is None
    if all_day:
        # The end of an all-day event is the day after its last day.
        last = (end_d - timedelta(days=1)) if end_d and end_d > start_d else start_d
        first = start_d
    else:
        end_dt = end_dt or start_dt
        first = start_dt.date()
        # An event ending exactly at midnight doesn't touch the next day.
        last = (end_dt - timedelta(microseconds=1)).date() if end_dt > start_dt else first
    return {
        "calendar": calendar,
        "title": raw.get("summary") or "",
        "location": raw.get("location") or None,
        "all_day": all_day,
        "start": start_dt,
        "end": end_dt if not all_day else None,
        "first": first,
        "last": max(first, last),
    }


def todo_from_response(todo_list: str, raw: dict[str, Any], tz: tzinfo) -> dict[str, Any] | None:
    """A `todo.get_items` item with a due date as a plain to-do, or None (BR-TODO-01)."""
    if raw.get("status", "needs_action") != "needs_action":
        return None
    due_dt, due_d = parse_moment(raw.get("due"), tz)
    if due_dt is None and due_d is None:
        return None
    return {
        "list": todo_list,
        "uid": raw.get("uid"),
        "title": raw.get("summary") or "",
        "due_date": due_d or due_dt.date(),
        "due_time": due_dt,
    }


def weather_from_response(raw: Iterable[dict[str, Any]], tz: tzinfo) -> dict[date, dict[str, Any]]:
    """Daily forecast entries by local date (BR-WX-01). The first entry for a date wins."""
    out: dict[date, dict[str, Any]] = {}
    for entry in raw or []:
        when, whole = parse_moment(entry.get("datetime"), tz)
        day = whole or (when.date() if when else None)
        if day is None or day in out:
            continue
        out[day] = {
            "condition": entry.get("condition"),
            "high": entry.get("temperature"),
            "low": entry.get("templow"),
            "rain_mm": entry.get("precipitation"),
            "rain_chance": entry.get("precipitation_probability"),
        }
    return out


def hourly_from_response(raw: Iterable[dict[str, Any]], tz: tzinfo) -> dict[date, list[dict[str, Any]]]:
    """BR-WX-02: the hourly forecast, grouped by local date, in time order."""
    out: dict[date, list[dict[str, Any]]] = {}
    for entry in raw or []:
        when, _whole = parse_moment(entry.get("datetime"), tz)
        if when is None:
            continue
        out.setdefault(when.date(), []).append({
            "time": when.isoformat(),
            "temp": entry.get("temperature"),
            "rain_mm": entry.get("precipitation"),
            "rain_chance": entry.get("precipitation_probability"),
            "condition": entry.get("condition"),
        })
    for hours in out.values():
        hours.sort(key=lambda h: h["time"])
    return out


def past_hours(
    readings: Iterable[tuple[datetime, Any]], day_start: datetime, until: datetime
) -> list[dict[str, Any]]:
    """BR-WX-03: today's hours before the forecast starts, from recorded temperatures.

    `readings` are (when, temperature) in time order, the first at or before `day_start`
    when there is one. Each hour from `day_start` up to `until` gets the last reading at or
    before the end of that hour; an hour with no reading yet is left out.
    """
    points = [(when, float(t)) for when, t in readings if isinstance(t, (int, float))]
    out = []
    hour = day_start
    i, last = 0, None
    while hour < until:
        end = hour + timedelta(hours=1)
        while i < len(points) and points[i][0] < end:
            last = points[i][1]
            i += 1
        if last is not None:
            out.append({"time": hour.isoformat(), "temp": last, "rain_mm": None, "rain_chance": None,
                        "condition": None, "past": True})
        hour = end
    return out


# ---------------------------------------------------------------- jobs on days


def job_days(job: dict[str, Any], today: date, last: date) -> list[tuple[date, bool]]:
    """The days in [today, last] a job shows on, each with whether it's worked out ("about").

    BR-JOB-02: a job goes on a day only if it's routine, scheduled (it has a due
    date, or repeats) or needed now (needed or in progress). Others aren't on any day.
    BR-JOB-04: overdue, due, in-progress and needed jobs show on today (a needed job
    with a later due date shows on that date); other jobs show on their due date.
    BR-JOB-05: a recurring job's later repeats come every `every_days` after it,
    counted from its due date, or from today if that's past, and are "about".
    """
    status, due, every = job["status"], job["next_due"], job["every_days"]
    days: list[tuple[date, bool]] = []
    scheduled = due is not None or (job["kind"] == "recurring" and bool(every))
    if not (job["routine"] or scheduled or status in (NEEDED, IN_PROGRESS)):
        return days
    first: date | None
    if status in TODAY_STATES:
        first = due if status == NEEDED and due and due > today else today
    elif status == DONE and job["kind"] != "recurring":
        first = None  # a done once-off job is finished
    elif due:
        first = max(due, today)
    else:
        first = None  # an idle ad hoc job with no due date isn't on any day
    if first is not None and first <= last:
        days.append((first, False))
    if job["kind"] == "recurring" and every and first is not None:
        nxt = first + timedelta(days=every)
        count = 0
        while nxt <= last and count < MAX_PROJECTED:
            days.append((nxt, True))
            nxt += timedelta(days=every)
            count += 1
    return days


def _job_rank(job: dict[str, Any]) -> int:
    if job.get("about"):
        return _RANK["about"]
    if job["overdue"]:
        return _RANK["overdue"]
    return _RANK.get(job["status"], 9)


def group_jobs(
    jobs: list[dict[str, Any]], settings: Settings, names: dict[str, str]
) -> list[dict[str, Any]]:
    """BR-JOB-06: one group per person (setup's order, then others by name, Anyone last),
    then by room (by name, No room last)."""
    by_person: dict[str | None, list[dict[str, Any]]] = {}
    for job in jobs:
        by_person.setdefault(job["person"], []).append(job)

    def person_key(p: str | None) -> tuple:
        if p is None:
            return (2, "")
        if p in settings.people:
            return (0, settings.people.index(p))
        return (1, names.get(p, p).casefold())

    groups = []
    for person in sorted(by_person, key=person_key):
        person_jobs = by_person[person]
        rooms: dict[str | None, list[dict[str, Any]]] = {}
        for job in person_jobs:
            rooms.setdefault(job["room"], []).append(job)
        room_list = [
            {"room": room, "jobs": sorted(rooms[room], key=lambda j: (_job_rank(j), j["name"].casefold()))}
            for room in sorted(rooms, key=lambda r: (r is None, (r or "").casefold()))
        ]
        groups.append({
            "person": person,
            "name": names.get(person, person) if person else "Anyone",
            "count": len(person_jobs),
            "rooms": room_list,
        })
    return groups


# ---------------------------------------------------------------- days


def _public_job(job: dict[str, Any], about: bool) -> dict[str, Any]:
    out = {k: v for k, v in job.items() if k != "next_due"}
    out["next_due"] = job["next_due"].isoformat() if job["next_due"] else None
    out["about"] = about
    if about:
        out["overdue"] = False
    return out


def _iso(value: datetime | date | None) -> str | None:
    return value.isoformat() if value else None


def _event_out(event: dict[str, Any], day: date) -> dict[str, Any]:
    return {
        "calendar": event["calendar"],
        "title": event["title"],
        "location": event["location"],
        "all_day": event["all_day"],
        "start": _iso(event["start"]),
        "end": _iso(event["end"]),
        "first": event["first"].isoformat(),
        "last": event["last"].isoformat(),
        # BR-CAL-03: a timed event that started on an earlier day shows as continuing.
        "continues": event["first"] < day,
    }


def build_days(
    *,
    today: date,
    jobs: list[dict[str, Any]],
    events: list[dict[str, Any]],
    todos: list[dict[str, Any]],
    weather: dict[date, dict[str, Any]],
    sessions: list[dict[str, Any]],
    hourly: dict[date, list[dict[str, Any]]] | None = None,
    past: list[dict[str, Any]] | None = None,
    settings: Settings,
    names: dict[str, str],
    start: date | None = None,
    count: int = DAYS,
) -> list[dict[str, Any]]:
    """The days from `start` (default today) for `count` days (BR-DAY-01).

    Days before today aren't built: phase 1 looks forward only.
    """
    start = max(start or today, today)
    count = max(1, min(count, DAYS))
    last = start + timedelta(days=count - 1)
    window_last = max(last, today)

    placed: dict[date, list[dict[str, Any]]] = {}
    for job in jobs:
        for day, about in job_days(job, today, window_last):
            if start <= day <= last:
                placed.setdefault(day, []).append(_public_job(job, about))

    # BR-SES-01: a job's `session` attribute names the open session it's in (by name; an id
    # is matched too).
    def session_of(job: dict[str, Any]) -> str | None:
        for s in sessions:
            if job["session"] and job["session"] in (s["id"], s["name"]):
                return s["id"]
        return None

    days = []
    for offset in range(count):
        day = start + timedelta(days=offset)
        is_today = day == today
        day_jobs = placed.get(day, [])
        # BR-SES-01: on today, jobs in an open session show in its block instead.
        in_session = [j for j in day_jobs if is_today and not j["about"] and session_of(j)]
        loose = [j for j in day_jobs if j not in in_session]
        session_blocks = []
        if is_today:
            for s in sessions:
                session_jobs = sorted(
                    (j for j in in_session if session_of(j) == s["id"]),
                    key=lambda j: (_job_rank(j), j["name"].casefold()),
                )
                session_blocks.append({**s, "jobs": session_jobs})

        day_events = sorted(
            (_event_out(e, day) for e in events if e["first"] <= day <= e["last"]),
            key=lambda e: (not e["all_day"], e["start"] or "", e["title"].casefold()),
        )
        day_todos = sorted(
            (
                {**t, "due_date": t["due_date"].isoformat(), "due_time": _iso(t["due_time"]),
                 "overdue": t["due_date"] < today}
                for t in todos
                if t["due_date"] == day or (is_today and t["due_date"] < today)
            ),
            key=lambda t: (not t["overdue"], t["due_time"] or "", t["title"].casefold()),
        )
        groups = group_jobs(loose, settings, names)
        overdue = sum(1 for j in loose if j["overdue"]) + sum(1 for t in day_todos if t["overdue"])
        days.append({
            "date": day.isoformat(),
            "today": is_today,
            "weather": weather.get(day),
            # BR-WX-03: today's graph covers the whole day: recorded hours, then the forecast.
            "hourly": ([h for h in (past or []) if not _covered(h, (hourly or {}).get(day, []))] if is_today else [])
            + (hourly or {}).get(day, []),
            "events": day_events,
            "todos": day_todos,
            "jobs": {
                "groups": groups,
                "sessions": session_blocks,
                "count": len(loose),
                "all_about": bool(loose) and all(j["about"] for j in loose),
            },
            # BR-DAY-03: the week strip's marks.
            "summary": {
                "events": len(day_events),
                "jobs": len(loose) + len(in_session),
                "overdue": overdue,
                "todos": len(day_todos),
            },
        })
    return days


def reminders(jobs: list[dict[str, Any]], today: date, names: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """BR-SCR-11: jobs whose remind-ahead time has come, soonest due first.

    A job is in its reminder window from `lead_days` before its due date. A repeating job is
    judged on its due date alone, whatever its status: Household Management reads "done" from
    the moment it's completed until its short "soon" window, and Done moves its due date on,
    which is what ends the window. So that Done doesn't bring it straight back, the window is
    at most half the job's interval. A once-off job that's done never shows. `who` is the
    name of its next-time person or owner, from `names`."""
    names = names or {}
    out = []
    for job in jobs:
        lead, due = job.get("lead_days"), job["next_due"]
        if lead is None or lead <= 0 or not due:
            continue
        recurring = job.get("kind", "recurring") == "recurring"
        if not recurring and job["status"] == DONE:
            continue
        every = job.get("every_days")
        if recurring and every:
            lead = min(lead, every // 2)
        days = (due - today).days
        if days > lead:
            continue
        out.append({
            "id": job["id"],
            "name": job["name"],
            "person": job["person"],
            "who": names.get(job["person"]) if job["person"] else None,
            "next_due": due.isoformat(),
            "days": days,
            "overdue": job["overdue"] or days < 0,
        })
    return sorted(out, key=lambda r: (r["next_due"], r["name"].casefold()))


def to_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def air_con(layout: dict[str, Any] | None, get) -> dict[str, Any] | None:
    """BR-SCR-16: a ducted air conditioner with zones, as setup's layout describes it.

    `layout` names the entities (all optional): `mode` (the master AC mode, such as an
    input_select of Heating/Cooling/Off), `unit` (the unit's climate entity: on means
    running), `smart`, `guard` and `pause` (booleans for smart control, the supply air
    guard and a price pause), and `zones`, each with a `name`, a `damper` (its climate
    entity: anything but off is open), a room `temperature`, a `target`, a `thermostat`
    (on when the zone's thermostat is on) and `wants` (on when the zone wants air con).
    `get(entity_id)` returns the entity's state string, or None when it's missing.
    """
    if not layout:
        return None

    def state(key_or_id: str | None) -> str | None:
        value = get(key_or_id) if key_or_id else None
        return None if value in (None, "unavailable", "unknown") else value

    def on(entity_id: str | None) -> bool | None:
        value = state(entity_id)
        return None if value is None else value == "on"

    zones = []
    for zone in layout.get("zones") or []:
        if not isinstance(zone, dict):
            continue
        damper = state(zone.get("damper"))
        temp = to_float(state(zone.get("temperature")))
        zones.append({
            "name": str(zone.get("name") or zone.get("damper") or "Zone"),
            "open": None if damper is None else damper != "off",
            "temperature": temp,
            "offline": bool(zone.get("temperature")) and temp is None,
            "target": to_float(state(zone.get("target"))),
            "thermostat": on(zone.get("thermostat")),
            "wants": on(zone.get("wants")),
        })
    unit = state(layout.get("unit"))
    return {
        "mode": state(layout.get("mode")),
        "running": None if unit is None else unit != "off",
        "calling": any(z["wants"] for z in zones),
        "pause": on(layout.get("pause")) is True,
        "smart_off": on(layout.get("smart")) is False,
        "guard": on(layout.get("guard")) is True,
        "zones": zones,
    }


def air_con_entities(layout: dict[str, Any] | None, *, temperatures: bool) -> set[str]:
    """Every entity the layout names (room temperatures only when asked)."""
    if not layout:
        return set()
    ids = {layout.get(k) for k in ("mode", "unit", "smart", "guard", "pause")}
    for zone in layout.get("zones") or []:
        if isinstance(zone, dict):
            keys = ("damper", "target", "thermostat", "wants") + (("temperature",) if temperatures else ())
            ids |= {zone.get(k) for k in keys}
    return {i for i in ids if isinstance(i, str) and i}


def kilowatts(state: str, unit: str | None) -> float | None:
    """BR-SCR-15: a power sensor's state in kW (W, kW or MW)."""
    value = to_float(state)
    if value is None:
        return None
    return value * {"W": 0.001, "kW": 1.0, "MW": 1000.0}.get(unit or "W", 0.001)


def _covered(hour: dict[str, Any], forecast: list[dict[str, Any]]) -> bool:
    """A recorded hour the forecast also has (the forecast wins)."""
    return bool(forecast) and hour["time"] >= forecast[0]["time"]


def today_line(day: dict[str, Any]) -> str:
    """BR-OUT-03: "3 events, 5 jobs, 2 to-dos" or "Nothing planned"."""
    s = day["summary"]
    parts = []
    if s["events"]:
        parts.append(f"{s['events']} event{'s' if s['events'] != 1 else ''}")
    if s["jobs"]:
        parts.append(f"{s['jobs']} job{'s' if s['jobs'] != 1 else ''}")
    if s["todos"]:
        parts.append(f"{s['todos']} to-do{'s' if s['todos'] != 1 else ''}")
    line = ", ".join(parts) or "Nothing planned"
    return line[:255]

