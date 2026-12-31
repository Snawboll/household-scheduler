"""The day-building rules in model.py, with made-up jobs, events and to-dos."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.clayr import model

TZ = ZoneInfo("Australia/Sydney")
TODAY = date(2026, 1, 10)


def job(name="Job", **over):
    attrs = {
        "job_id": name.lower().replace(" ", "_"),
        "friendly_name": name,
        "kind": "recurring",
        "every_days": 7,
        "next_due": (TODAY + timedelta(days=2)).isoformat(),
        "overdue": False,
        "estimate_minutes": None,
        "owner": None,
        "assignee": None,
        "room": None,
        "routine": False,
        "session": None,
    }
    state = over.pop("state", "soon")
    attrs.update(over)
    return model.job_from_state(f"sensor.{attrs['job_id']}", state, attrs)


def build(jobs=(), events=(), todos=(), weather=None, sessions=(), people=(), start=None, count=7, names=None,
          hourly=None, past=None):
    return model.build_days(
        today=TODAY, jobs=list(jobs), events=list(events), todos=list(todos), weather=weather or {}, hourly=hourly, past=past,
        sessions=list(sessions), settings=model.Settings(people=list(people)),
        names=names or {"person.alex": "Alex", "person.sam": "Sam"}, start=start, count=count,
    )


def names_on(days, i):
    return [j["name"] for g in days[i]["jobs"]["groups"] for r in g["rooms"] for j in r["jobs"]]


# ------------------------------------------------------------ BR-JOB


def test_only_job_sensors_are_jobs():  # BR-JOB-01
    assert model.job_from_state("sensor.temp", "21", {"friendly_name": "Temp"}) is None
    j = job("Mop floors", owner="person.alex", room="Kitchen", estimate_minutes=20, action="Mop", object="Floors")
    assert j["name"] == "Mop floors" and j["room"] == "Kitchen" and j["estimate"] == 20
    assert (j["action"], j["object"]) == ("Mop", "Floors")


def test_only_routine_scheduled_or_needed_now_jobs_go_on_a_day():  # BR-JOB-02
    needed = job("Sort boxes", kind="adhoc", every_days=None, next_due=None, state="needed")
    once = job("Fix gate", kind="once", every_days=None, next_due=None, state="needed")
    started = job("Big shop", kind="adhoc", every_days=None, next_due=None, state="in_progress")
    idle = job("Shampoo rug", kind="adhoc", every_days=None, next_due=None, state="idle")
    routine_idle = job("Laundry", kind="adhoc", every_days=None, next_due=None, state="idle", routine=True)
    adhoc_with_date = job("Clear gutters", kind="adhoc", every_days=None,
                          next_due=(TODAY + timedelta(days=3)).isoformat(), state="idle")
    days = build([needed, once, started, idle, routine_idle, adhoc_with_date])
    assert sorted(names_on(days, 0)) == ["Big shop", "Fix gate", "Sort boxes"]
    assert names_on(days, 3) == ["Clear gutters"]
    assert all(n not in names_on(days, i) for i in range(7) for n in ("Shampoo rug", "Laundry"))


def test_person_is_next_time_person_then_owner_then_anyone():  # BR-JOB-03
    assert job(owner="person.alex", assignee="person.sam")["person"] == "person.sam"
    assert job(owner="person.alex")["person"] == "person.alex"
    assert job()["person"] is None


def test_overdue_due_and_in_progress_go_on_today():  # BR-JOB-04
    overdue = job("Bins", state="due", overdue=True, next_due=(TODAY - timedelta(days=3)).isoformat())
    due = job("Sheets", state="due", next_due=TODAY.isoformat())
    started = job("Dishwasher", state="in_progress", next_due=TODAY.isoformat(), stage_count=3)
    soon = job("Oven", state="soon", next_due=(TODAY + timedelta(days=2)).isoformat())
    days = build([overdue, due, started, soon])
    assert sorted(names_on(days, 0)) == ["Bins", "Dishwasher", "Sheets"]
    assert names_on(days, 2) == ["Oven"]
    bins = days[0]["jobs"]["groups"][0]["rooms"][0]["jobs"][0]
    assert bins["name"] == "Bins" and bins["overdue"] is True


def test_needed_job_with_a_later_due_date_goes_on_that_date():  # BR-JOB-04
    j = job("Shed", kind="adhoc", every_days=None, state="needed", next_due=(TODAY + timedelta(days=4)).isoformat())
    days = build([j])
    assert names_on(days, 0) == [] and names_on(days, 4) == ["Shed"]


def test_done_once_off_jobs_are_not_shown():  # BR-JOB-04
    j = job("Fix gate", kind="once", every_days=None, state="done", next_due=TODAY.isoformat())
    assert all(names_on(build([j]), i) == [] for i in range(7))


def test_later_repeats_are_worked_out_and_marked_about():  # BR-JOB-05
    j = job("Wipe benches", every_days=2, next_due=(TODAY + timedelta(days=1)).isoformat())
    days = build([j])
    on = [i for i in range(7) if names_on(days, i)]
    assert on == [1, 3, 5]
    first = days[1]["jobs"]["groups"][0]["rooms"][0]["jobs"][0]
    later = days[3]["jobs"]["groups"][0]["rooms"][0]["jobs"][0]
    assert first["about"] is False and later["about"] is True


def test_repeats_of_an_overdue_job_count_from_today():  # BR-JOB-05
    j = job("Vacuum", every_days=3, state="due", overdue=True, next_due=(TODAY - timedelta(days=5)).isoformat())
    days = build([j])
    assert [i for i in range(7) if names_on(days, i)] == [0, 3, 6]
    assert days[3]["jobs"]["groups"][0]["rooms"][0]["jobs"][0]["overdue"] is False


def test_groups_by_person_then_room():  # BR-JOB-06
    jobs = [
        job("A", state="due", next_due=TODAY.isoformat(), owner="person.sam", room="Lounge"),
        job("B", state="due", next_due=TODAY.isoformat(), owner="person.alex", room="Laundry"),
        job("C", state="due", next_due=TODAY.isoformat(), room="Kitchen"),
        job("D", state="due", next_due=TODAY.isoformat(), owner="person.alex", room=None),
        job("E", state="due", next_due=TODAY.isoformat(), owner="person.alex", room="Bathroom"),
        job("F", state="due", next_due=TODAY.isoformat(), owner="person.zed"),
    ]
    groups = build(jobs, people=["person.sam", "person.alex"], names={"person.alex": "Alex", "person.sam": "Sam",
                                                                       "person.zed": "Zed"})[0]["jobs"]["groups"]
    assert [g["name"] for g in groups] == ["Sam", "Alex", "Zed", "Anyone"]
    alex = groups[1]
    assert [r["room"] for r in alex["rooms"]] == ["Bathroom", "Laundry", None]
    assert alex["count"] == 3


def test_order_within_a_room():  # BR-JOB-06
    jobs = [
        job("Zeta", state="due", next_due=TODAY.isoformat(), room="Kitchen"),
        job("Alpha", state="due", overdue=True, next_due=(TODAY - timedelta(days=1)).isoformat(), room="Kitchen"),
        job("Mid", state="in_progress", next_due=TODAY.isoformat(), room="Kitchen", stage_count=2),
    ]
    room = build(jobs)[0]["jobs"]["groups"][0]["rooms"][0]
    assert [j["name"] for j in room["jobs"]] == ["Alpha", "Zeta", "Mid"]


# ------------------------------------------------------------ BR-SES


def test_jobs_in_an_open_session_show_in_its_block_on_today():  # BR-SES-01
    jobs = [
        job("Mop", state="due", next_due=TODAY.isoformat(), session="s1"),
        job("Dust", state="due", next_due=TODAY.isoformat()),
    ]
    sessions = [{"id": "s1", "name": "Saturday tidy", "started": None, "done": 1, "total": 3}]
    day = build(jobs, sessions=sessions)[0]
    assert names_on([day], 0) == ["Dust"]
    assert [j["name"] for j in day["jobs"]["sessions"][0]["jobs"]] == ["Mop"]
    assert day["summary"]["jobs"] == 2
    assert build(jobs, sessions=sessions)[1]["jobs"]["sessions"] == []
    # The jobs integration names the session on the job; the name matches too.
    by_name = [job("Mop", state="due", next_due=TODAY.isoformat(), session="Saturday tidy")]
    assert [j["name"] for j in build(by_name, sessions=sessions)[0]["jobs"]["sessions"][0]["jobs"]] == ["Mop"]


# ------------------------------------------------------------ BR-CAL


def test_events_are_read_with_their_times():  # BR-CAL-01
    e = model.event_from_response("calendar.family", {
        "summary": "Swimming", "location": "Pool", "start": "2026-01-10T09:00:00+11:00", "end": "2026-01-10T10:00:00+11:00",
    }, TZ)
    assert e["title"] == "Swimming" and e["location"] == "Pool" and not e["all_day"]
    assert e["first"] == e["last"] == TODAY
    assert model.event_from_response("calendar.family", {"summary": "No start"}, TZ) is None


def test_events_cover_every_day_they_touch():  # BR-CAL-02
    trip = model.event_from_response("c", {"summary": "Trip", "start": "2026-01-11", "end": "2026-01-14"}, TZ)
    assert (trip["first"], trip["last"]) == (date(2026, 1, 11), date(2026, 1, 13))
    late = model.event_from_response("c", {"summary": "Late", "start": "2026-01-10T22:00:00+11:00",
                                           "end": "2026-01-11T00:00:00+11:00"}, TZ)
    assert late["last"] == TODAY  # ending at midnight doesn't touch the next day
    overnight = model.event_from_response("c", {"summary": "Overnight", "start": "2026-01-10T22:00:00+11:00",
                                                "end": "2026-01-11T02:00:00+11:00"}, TZ)
    days = build(events=[trip, overnight])
    assert [e["title"] for e in days[1]["events"]] == ["Trip", "Overnight"]
    assert [e["title"] for e in days[3]["events"]] == ["Trip"]
    assert days[4]["events"] == []


def test_all_day_events_first_then_by_start_and_continuing_marked():  # BR-CAL-03
    mk = lambda title, s, e: model.event_from_response("c", {"summary": title, "start": s, "end": e}, TZ)  # noqa: E731
    events = [
        mk("Dinner", "2026-01-10T18:00:00+11:00", "2026-01-10T20:00:00+11:00"),
        mk("Birthday", "2026-01-10", "2026-01-11"),
        mk("Breakfast", "2026-01-10T08:00:00+11:00", "2026-01-10T09:00:00+11:00"),
        mk("Night out", "2026-01-09T22:00:00+11:00", "2026-01-10T01:00:00+11:00"),
    ]
    day = build(events=events)[0]
    assert [e["title"] for e in day["events"]] == ["Birthday", "Night out", "Breakfast", "Dinner"]
    assert [e["continues"] for e in day["events"]] == [False, True, False, False]


# ------------------------------------------------------------ BR-TODO


def test_todos_with_due_dates_and_overdue_on_today():  # BR-TODO-01
    items = [
        model.todo_from_response("todo.admin", {"summary": "Renew rego", "due": "2026-01-12", "status": "needs_action"}, TZ),
        model.todo_from_response("todo.admin", {"summary": "Post form", "due": "2026-01-08", "status": "needs_action"}, TZ),
        model.todo_from_response("todo.admin", {"summary": "Call", "due": "2026-01-10T15:00:00+11:00"}, TZ),
    ]
    assert model.todo_from_response("todo.admin", {"summary": "No date", "status": "needs_action"}, TZ) is None
    assert model.todo_from_response("todo.admin", {"summary": "Done", "due": "2026-01-12", "status": "completed"}, TZ) is None
    days = build(todos=items)
    assert [(t["title"], t["overdue"]) for t in days[0]["todos"]] == [("Post form", True), ("Call", False)]
    assert [t["title"] for t in days[2]["todos"]] == ["Renew rego"]
    assert days[0]["summary"]["overdue"] == 1


# ------------------------------------------------------------ BR-WX


def test_hourly_forecast_by_local_date():  # BR-WX-02
    raw = [
        {"datetime": "2026-01-10T03:00:00+00:00", "temperature": 25, "precipitation": 0.4, "condition": "rainy"},
        {"datetime": "2026-01-09T23:00:00+00:00", "temperature": 21, "precipitation": 0},
        {"datetime": "2026-01-10T14:00:00+00:00", "temperature": 18, "precipitation": 0},
    ]
    h = model.hourly_from_response(raw, TZ)
    assert [x["temp"] for x in h[TODAY]] == [21, 25]
    assert h[date(2026, 1, 11)][0]["temp"] == 18
    days = build(hourly=h)
    assert len(days[0]["hourly"]) == 2 and days[1]["hourly"][0]["temp"] == 18 and days[2]["hourly"] == []


def test_past_hours_from_the_record():  # BR-WX-03
    start = datetime(2026, 1, 10, 0, 0, tzinfo=TZ)
    readings = [(start - timedelta(hours=2), 15), (start + timedelta(hours=1, minutes=20), 17),
                (start + timedelta(hours=1, minutes=50), 18), (start + timedelta(hours=3, minutes=5), "unknown")]
    hours = model.past_hours(readings, start, start + timedelta(hours=4))
    assert [(h["time"][11:16], h["temp"]) for h in hours] == [("00:00", 15), ("01:00", 18), ("02:00", 18), ("03:00", 18)]
    assert all(h["past"] for h in hours)
    assert model.past_hours([], start, start + timedelta(hours=3)) == []
    # The forecast wins where it has the hour; past hours only go on today.
    forecast = {TODAY: [{"time": (start + timedelta(hours=3)).isoformat(), "temp": 20, "rain_mm": 0}]}
    days = build(hourly=forecast, past=hours)
    assert [h["temp"] for h in days[0]["hourly"]] == [15, 18, 18, 20]
    assert days[1]["hourly"] == []


def test_forecast_by_local_date():  # BR-WX-01
    raw = [
        {"datetime": "2026-01-09T13:00:00+00:00", "condition": "rainy", "temperature": 22.8, "templow": 17.1,
         "precipitation": 7.3},
        {"datetime": "2026-01-10T13:00:00+00:00", "condition": "sunny", "temperature": 30, "templow": 15},
    ]
    w = model.weather_from_response(raw, TZ)
    assert w[TODAY] == {"condition": "rainy", "high": 22.8, "low": 17.1, "rain_mm": 7.3, "rain_chance": None}
    assert w[date(2026, 1, 11)]["condition"] == "sunny"
    assert build(weather=w)[0]["weather"]["condition"] == "rainy"


# ------------------------------------------------------------ BR-DAY / BR-OUT


def test_today_and_the_next_six_days_and_never_before_today():  # BR-DAY-01
    days = build()
    assert [d["date"] for d in days] == [(TODAY + timedelta(days=i)).isoformat() for i in range(7)]
    assert days[0]["today"] and not days[1]["today"]
    assert [d["date"] for d in build(start=TODAY - timedelta(days=3), count=2)] == ["2026-01-10", "2026-01-11"]
    assert len(build(count=30)) == 7
    assert [d["date"] for d in build(start=TODAY + timedelta(days=2), count=1)] == ["2026-01-12"]


def test_day_summary():  # BR-DAY-03
    e = model.event_from_response("c", {"summary": "Swim", "start": "2026-01-10T09:00:00+11:00",
                                        "end": "2026-01-10T10:00:00+11:00"}, TZ)
    jobs = [job("Bins", state="due", overdue=True, next_due="2026-01-09"), job("Dust", state="due", next_due="2026-01-10")]
    s = build(jobs, events=[e])[0]["summary"]
    assert s == {"events": 1, "jobs": 2, "overdue": 1, "todos": 0}


@pytest.mark.parametrize(("summary", "line"), [
    ({"events": 0, "jobs": 0, "todos": 0}, "Nothing planned"),
    ({"events": 1, "jobs": 3, "todos": 0}, "1 event, 3 jobs"),
    ({"events": 2, "jobs": 1, "todos": 2}, "2 events, 1 job, 2 to-dos"),
])
def test_today_line(summary, line):  # BR-OUT-03
    assert model.today_line({"summary": summary}) == line


def test_parsing_helpers():  # BR-CAL-01
    assert model.parse_date("2026-01-10") == TODAY
    assert model.parse_date("2026-01-10T08:00:00+11:00") == TODAY
    assert model.parse_date("nonsense") is None
    when, whole = model.parse_moment(datetime(2026, 1, 10, 8, 0), TZ)
    assert whole is None and when.tzinfo is not None


def test_reminders_start_their_lead_time_ahead_and_stop_when_done():  # BR-SCR-11
    from datetime import date as _date

    from custom_components.clayr import model as m

    today = _date(2030, 3, 4)

    # Statuses as Household Management gives them: a repeating job reads "done" from Done until
    # its soon window (7 days at most), then "soon", "due", and overdue after its due date.
    def job(name, lead, due, status="done", overdue=False, kind="recurring", every=365):
        return m.job_from_state(f"sensor.{name.lower()}", status, {
            "job_id": name, "friendly_name": name, "kind": kind, "lead_days": lead,
            "next_due": due, "overdue": overdue, "every_days": every})

    jobs = [
        job("Insurance", 30, "2030-03-30"),                     # done, 26 days away, 30 ahead: reminded
        job("Rego", 30, "2030-04-10"),                          # done, 37 days away: not yet
        job("Smoke alarms", 14, "2030-03-08", status="soon"),   # in its soon window: reminded
        job("Gutters", 7, "2030-03-01", status="due", overdue=True, every=90),  # late: still reminded
        job("Mop", None, "2030-03-05", status="soon"),          # no remind-ahead time
        job("Oven", 0, "2030-03-04", status="due"),             # zero means none
        job("Quote", 10, "2030-03-06", status="done", kind="once", every=None),  # once-off, done: never
        job("Builder", 10, "2030-03-06", status="needed", kind="once", every=None),  # once-off, not done
    ]
    got = m.reminders(jobs, today)
    assert [(r["name"], r["days"], r["overdue"]) for r in got] == [
        ("Gutters", -3, True), ("Builder", 2, False), ("Smoke alarms", 4, False), ("Insurance", 26, False)]


def test_done_inside_the_window_ends_the_reminder():  # BR-SCR-11
    from datetime import date as _date

    from custom_components.clayr import model as m

    today = _date(2030, 3, 4)

    def job(due, status, lead, every):
        return m.job_from_state("sensor.service", status, {
            "job_id": "service", "friendly_name": "Book service", "kind": "recurring", "lead_days": lead,
            "next_due": due, "every_days": every})

    assert m.reminders([job("2030-03-20", "done", 30, 365)], today)  # 16 days to go: reminded
    # Done early, today: the due date moves a year on and the reminder goes.
    assert not m.reminders([job("2031-03-20", "done", 30, 365)], today)
    # A lead as long as the interval doesn't bring it straight back after Done: the window
    # is at most half the interval.
    assert not m.reminders([job("2030-03-11", "done", 7, 7)], today)   # done today, due in 7
    assert not m.reminders([job("2030-03-08", "soon", 7, 7)], today)   # 4 days to go, window 3
    assert m.reminders([job("2030-03-07", "soon", 7, 7)], today)       # 3 days to go: reminded


def test_air_con_reads_the_layout():  # BR-SCR-16
    from custom_components.clayr import model as m

    states = {
        "input_select.mode": "Cooling", "climate.unit": "off", "input_boolean.smart": "on",
        "input_boolean.guard": "off", "binary_sensor.pause": "off",
        "climate.hall": "fan_only", "sensor.hall": "26.66", "input_number.hall": "23",
        "input_boolean.hall_thermostat": "on", "input_boolean.hall_wants": "on",
        "climate.den": "off", "sensor.den": "unavailable", "input_number.den": "22.5",
        "input_boolean.den_thermostat": "off",
    }
    layout = {"mode": "input_select.mode", "unit": "climate.unit", "smart": "input_boolean.smart",
              "guard": "input_boolean.guard", "pause": "binary_sensor.pause", "zones": [
                  {"name": "Hall", "damper": "climate.hall", "temperature": "sensor.hall", "target": "input_number.hall",
                   "thermostat": "input_boolean.hall_thermostat", "wants": "input_boolean.hall_wants"},
                  {"name": "Den", "damper": "climate.den", "temperature": "sensor.den", "target": "input_number.den",
                   "thermostat": "input_boolean.den_thermostat", "wants": "input_boolean.missing"},
                  "not a zone"]}
    ac = m.air_con(layout, states.get)
    assert ac["mode"] == "Cooling" and ac["running"] is False and ac["calling"] is True
    assert not ac["pause"] and not ac["smart_off"] and not ac["guard"]
    hall, den = ac["zones"]
    assert hall == {"name": "Hall", "open": True, "temperature": 26.66, "offline": False, "target": 23.0,
                    "thermostat": True, "wants": True}
    assert den["open"] is False and den["offline"] is True and den["thermostat"] is False and den["wants"] is None
    assert m.air_con(None, states.get) is None
    assert "sensor.hall" not in m.air_con_entities(layout, temperatures=False)
    assert "sensor.hall" in m.air_con_entities(layout, temperatures=True)
    assert "climate.unit" in m.air_con_entities(layout, temperatures=False)


def test_kilowatts():  # BR-SCR-15
    from custom_components.clayr import model as m

    assert m.kilowatts("3619", "W") == 3.619
    assert m.kilowatts("7.2", "kW") == 7.2
    assert m.kilowatts("x", "W") is None
