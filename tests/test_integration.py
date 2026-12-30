"""Clayr inside Home Assistant: setup, the readers, the action, the sensor and the websocket.

Other integrations are faked: job sensors are plain states, and the read-only
calendar, to-do and weather actions are registered here with made-up data.
"""

from __future__ import annotations

from datetime import timedelta

from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.clayr.const import DOMAIN

CAL = "calendar.family"
TODO = "todo.admin"
WEATHER = "weather.home"
OPTIONS = {"calendars": [CAL], "todo_lists": [TODO], "weather": WEATHER, "people": ["person.alex", "person.sam"]}


def _today():
    return dt_util.now().date()


def _job_attrs(name, **over):
    attrs = {
        "job_id": name.lower().replace(" ", ""), "friendly_name": name, "kind": "recurring", "every_days": 7,
        "next_due": _today().isoformat(), "overdue": False, "estimate_minutes": 10, "owner": None, "assignee": None,
        "room": "Kitchen", "routine": False, "session": None,
    }
    attrs.update(over)
    return attrs


def _jobs_sensor(hass, object_id, kind, state, attrs):
    """A sensor of Household Management's in the entity registry, as the real one makes it."""
    from homeassistant.helpers import entity_registry as er

    # Unique ids as Household Management's integration API v1 documents them.
    key = object_id.replace("_", "")
    unique_id = {"job": f"entry1_job_{key}_status", "sessions": "entry1_sessions", "session": f"entry1_session_{key}"}[kind]
    entry = er.async_get(hass).async_get_or_create(
        "sensor", "household_management", unique_id, suggested_object_id=object_id,
    )
    hass.states.async_set(entry.entity_id, state, attrs)
    return entry.entity_id


def _ids(call):
    eid = call.data["entity_id"]
    return [eid] if isinstance(eid, str) else list(eid)


def _at(day_offset, hour):
    """A local time on today + day_offset, as Home Assistant's calendar returns it."""
    return (dt_util.start_of_local_day() + timedelta(days=day_offset, hours=hour)).isoformat()


class Fakes:
    """The read-only actions other integrations would provide, with a call log."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.events: list[dict] = []
        self.items: list[dict] = []
        self.forecast: list[dict] = []
        self.fail_calendar = False
        self.calls: list[str] = []
        hass.services.async_register("calendar", "get_events", self._events, supports_response=SupportsResponse.ONLY)
        hass.services.async_register("todo", "get_items", self._items, supports_response=SupportsResponse.ONLY)
        hass.services.async_register("weather", "get_forecasts", self._forecast,
                                     supports_response=SupportsResponse.ONLY)

    async def _events(self, call):
        self.calls.append("calendar.get_events")
        if self.fail_calendar:
            raise RuntimeError("calendar offline")
        return {eid: {"events": self.events} for eid in _ids(call)}

    async def _items(self, call):
        self.calls.append("todo.get_items")
        return {eid: {"items": self.items} for eid in _ids(call)}

    async def _forecast(self, call):
        self.calls.append("weather.get_forecasts")
        return {eid: {"forecast": self.forecast} for eid in _ids(call)}


@pytest.fixture
async def fakes(hass):
    hass.states.async_set("person.alex", "home", {"friendly_name": "Alex"})
    hass.states.async_set("person.sam", "not_home", {"friendly_name": "Sam"})
    hass.states.async_set(CAL, "off", {"friendly_name": "Family"})
    hass.states.async_set(TODO, "2", {"friendly_name": "Admin"})
    hass.states.async_set(WEATHER, "sunny", {"friendly_name": "Home"})
    f = Fakes(hass)
    today = _today()
    f.events = [
        {"summary": "Swimming", "start": _at(0, 9), "end": _at(0, 10)},
        {"summary": "Birthday", "start": (today + timedelta(days=2)).isoformat(),
         "end": (today + timedelta(days=3)).isoformat()},
    ]
    f.items = [{"summary": "Renew rego", "uid": "1", "status": "needs_action", "due": (today + timedelta(days=1)).isoformat()}]
    f.forecast = [{"datetime": _at(0, 12), "condition": "sunny", "temperature": 28, "templow": 14}]
    _jobs_sensor(hass, "mop", "job", "due", _job_attrs("Mop", owner="person.alex"))
    _jobs_sensor(hass, "bins", "job", "due", _job_attrs(
        "Bins", overdue=True, routine=True, next_due=(today - timedelta(days=1)).isoformat()))
    _jobs_sensor(hass, "sort_boxes", "job", "idle", _job_attrs(
        "Sort boxes", kind="adhoc", every_days=None, next_due=None))
    hass.states.async_set("sensor.temperature", "21", {"friendly_name": "Temperature"})
    return f


async def _setup(hass, options=None):
    entry = MockConfigEntry(domain=DOMAIN, title="Day planner", data={}, options=options or OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _get_day(hass, **data):
    return await hass.services.async_call(DOMAIN, "get_day", data, blocking=True, return_response=True)


# ------------------------------------------------------------ BR-SET


async def test_setup_from_the_ui(hass, fakes):  # BR-SET-01
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], OPTIONS)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == {**OPTIONS, "air_con": None, "indoor_temperature": None, "power_use": None,
                                 "solar_power": None, "home_battery": None, "car_plugged_in": None,
                                 "car_charging": None, "car_power": None}
    await hass.async_block_till_done()
    # Only once.
    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert again["type"] is FlowResultType.ABORT


async def test_configure_changes_the_setup_and_reloads(hass, fakes):  # BR-SET-02
    entry = await _setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(result["flow_id"], {**OPTIONS, "calendars": []})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    resp = await _get_day(hass)
    assert resp["days"][0]["events"] == []


# ------------------------------------------------------------ BR-OUT, BR-DAY, BR-JOB in HA


async def test_get_day_returns_today(hass, fakes):  # BR-OUT-01 BR-DAY-01 BR-JOB-01
    await _setup(hass)
    resp = await _get_day(hass)
    assert len(resp["days"]) == 1
    day = resp["days"][0]
    assert day["date"] == _today().isoformat() and day["today"]
    assert [e["title"] for e in day["events"]] == ["Swimming"]
    assert day["weather"]["condition"] == "sunny"
    names = [j["name"] for g in day["jobs"]["groups"] for r in g["rooms"] for j in r["jobs"]]
    assert sorted(names) == ["Bins", "Mop"]  # Sort boxes is idle: not routine, scheduled or needed
    assert [g["name"] for g in day["jobs"]["groups"]] == ["Alex", "Anyone"]


async def test_get_day_for_a_later_date_and_range(hass, fakes):  # BR-OUT-01
    await _setup(hass)
    resp = await _get_day(hass, date=(_today() + timedelta(days=1)).isoformat(), days=7)
    assert len(resp["days"]) == 6  # stops at the sixth day ahead
    assert [t["title"] for t in resp["days"][0]["todos"]] == ["Renew rego"]
    with pytest.raises(ServiceValidationError):
        await _get_day(hass, date=(_today() + timedelta(days=7)).isoformat())
    with pytest.raises(ServiceValidationError):
        await _get_day(hass, date=(_today() - timedelta(days=1)).isoformat())


async def test_today_sensor(hass, fakes):  # BR-OUT-03
    await _setup(hass)
    state = hass.states.get("sensor.clayr_today")
    assert state is not None
    assert state.state == "1 event, 2 jobs"
    assert state.attributes["overdue"] == 1 and state.attributes["jobs"] == 2


async def test_a_job_change_updates_the_sensor(hass, fakes, freezer):  # BR-READ-02
    await _setup(hass)
    _jobs_sensor(hass, "dust", "job", "due", _job_attrs("Dust"))
    freezer.tick(timedelta(seconds=2))
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.clayr_today").state == "1 event, 3 jobs"


async def test_open_sessions_on_today(hass, fakes):  # BR-SES-01
    _jobs_sensor(hass, "household_sessions", "sessions", "1", {"sessions": [{"id": "s1", "name": "Tidy", "started": None}]})
    _jobs_sensor(hass, "household_session_tidy", "session", "active", {
        "session_id": "s1", "planned_minutes": 10, "available_minutes": 60, "remaining_minutes": 50, "done": 0, "total": 1,
    })
    _jobs_sensor(hass, "mop", "job", "due", _job_attrs("Mop", owner="person.alex", session="s1"))
    await _setup(hass)
    day = (await _get_day(hass))["days"][0]
    session = day["jobs"]["sessions"][0]
    assert session["name"] == "Tidy" and session["total"] == 1
    assert [j["name"] for j in session["jobs"]] == ["Mop"]


# ------------------------------------------------------------ BR-READ


async def test_only_read_only_actions_are_called(hass, fakes):  # BR-READ-01
    called: list[str] = []
    hass.bus.async_listen(EVENT_CALL_SERVICE, lambda e: called.append(f"{e.data['domain']}.{e.data['service']}"))
    await _setup(hass)
    await _get_day(hass, days=7)
    await hass.async_block_till_done()
    assert set(called) <= {"calendar.get_events", "todo.get_items", "weather.get_forecasts", "clayr.get_day"}


async def test_a_failing_source_leaves_the_rest(hass, fakes):  # BR-READ-03
    fakes.fail_calendar = True
    await _setup(hass)
    day = (await _get_day(hass))["days"][0]
    assert day["events"] == []
    assert day["weather"]["condition"] == "sunny" and day["jobs"]["count"] == 2


async def test_a_missing_source_is_left_out(hass):  # BR-READ-03
    await _setup(hass)  # no calendar, to-do or weather actions registered at all
    day = (await _get_day(hass))["days"][0]
    assert day["events"] == [] and day["todos"] == [] and day["weather"] is None


async def test_calendar_change_reads_sources_again(hass, fakes, freezer):  # BR-READ-02
    await _setup(hass)
    before = fakes.calls.count("calendar.get_events")
    hass.states.async_set(CAL, "on", {"friendly_name": "Family"})
    freezer.tick(timedelta(seconds=2))
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert fakes.calls.count("calendar.get_events") == before + 1
    freezer.tick(timedelta(minutes=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert fakes.calls.count("calendar.get_events") == before + 2


# ------------------------------------------------------------ BR-OUT-02


async def test_websocket_subscribe_sends_days_and_updates(hass, fakes, hass_ws_client, freezer):  # BR-OUT-02
    entry = await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "clayr/subscribe"})
    result = await client.receive_json()
    assert result["success"]
    first = await client.receive_json()
    assert first["type"] == "event" and len(first["event"]["days"]) == 7
    assert [p["name"] for p in first["event"]["people"]] == ["Alex", "Sam"]
    assert first["event"]["reminders"] == [] and "energy" in first["event"]["now"]  # BR-UI-16 BR-UI-17
    # A reload keeps the subscription working.
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    msg = await client.receive_json()
    while not msg["event"].get("ready"):
        msg = await client.receive_json()
    assert len(msg["event"]["days"]) == 7


async def test_card_is_served(hass, fakes, hass_client):  # BR-UI-01
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "http", {})
    await _setup(hass)
    client = await hass_client()
    resp = await client.get("/clayr/clayr-card.js")
    assert resp.status == 200
    assert "clayr-card" in await resp.text()


async def test_first_read_waits_for_home_assistant_to_start(hass, fakes):  # BR-READ-02
    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import CoreState

    hass.set_state(CoreState.starting)
    await _setup(hass)
    assert "calendar.get_events" not in fakes.calls
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert "calendar.get_events" in fakes.calls


async def test_reload_after_start_logs_no_error(hass, fakes, caplog):  # BR-READ-02
    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from homeassistant.core import CoreState

    hass.set_state(CoreState.starting)
    entry = await _setup(hass)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)  # as Configure does
    await hass.async_block_till_done()
    assert "Unable to remove unknown job listener" not in caplog.text


async def test_jobs_are_found_by_their_integration(hass, fakes):  # BR-JOB-01
    from homeassistant.helpers import entity_registry as er

    # Another integration's sensor with a job_id attribute isn't a job, and neither is a
    # Household Management sensor whose unique id says it's something else.
    hass.states.async_set("sensor.lookalike", "due", _job_attrs("Lookalike"))
    reg0 = er.async_get(hass)
    other = reg0.async_get_or_create("sensor", "household_management", "entry1_something_else", suggested_object_id="other")
    hass.states.async_set(other.entity_id, "due", _job_attrs("Other"))
    # A renamed job sensor still is one.
    reg = er.async_get(hass)
    reg.async_update_entity("sensor.mop", new_entity_id="sensor.kitchen_mop")
    hass.states.async_remove("sensor.mop")
    hass.states.async_set("sensor.kitchen_mop", "due", _job_attrs("Mop", owner="person.alex"))
    await _setup(hass)
    day = (await _get_day(hass))["days"][0]
    names = sorted(j["name"] for g in day["jobs"]["groups"] for r in g["rooms"] for j in r["jobs"])
    assert names == ["Bins", "Mop"]



# ------------------------------------------------------------ BR-SCR in HA


async def test_screen_picture_is_served_with_its_key(hass, fakes, hass_client_no_auth):  # BR-SCR-06 BR-SCR-07 BR-SCR-09
    from unittest.mock import patch

    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "http", {})
    entry = await _setup(hass)
    key = entry.data["screen_key"]
    assert len(key) >= 30
    client = await hass_client_no_auth()
    resp = await client.get(f"/api/clayr/screen/{key}.png")
    assert resp.status == 200
    assert resp.content_type == "image/png"
    assert (await resp.read())[:8] == b"\x89PNG\r\n\x1a\n"
    assert (await client.get(f"/api/clayr/screen/{key}.png?day=6&battery=55&select=0")).status == 200
    assert (await client.get(f"/api/clayr/screen/{key}.png?day=7")).status == 400
    assert (await client.get(f"/api/clayr/screen/{key}.png?day=x")).status == 400
    assert (await client.get("/api/clayr/screen/wrong.png")).status == 404
    with patch("custom_components.clayr.screen.is_local", return_value=False):
        assert (await client.get(f"/api/clayr/screen/{key}.png")).status == 403
    with patch("custom_components.clayr.screen.is_cloud_connection", return_value=True):
        assert (await client.get(f"/api/clayr/screen/{key}.png")).status == 403


async def test_configure_shows_the_screen_address_and_makes_a_new_key(hass, fakes):  # BR-SCR-06
    entry = await _setup(hass)
    old = entry.data["screen_key"]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert old in result["description_placeholders"]["screen_url"]
    result = await hass.config_entries.options.async_configure(result["flow_id"], OPTIONS)
    await hass.async_block_till_done()
    assert entry.data["screen_key"] == old  # kept unless asked
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(result["flow_id"], {**OPTIONS, "new_screen_key": True})
    await hass.async_block_till_done()
    assert entry.data["screen_key"] != old


async def test_screen_sensor_changes_with_the_day(hass, fakes, freezer):  # BR-SCR-08
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    await _setup(hass)
    state = hass.states.get("sensor.clayr_screen")
    assert state is not None and len(state.state) == 12
    before = state.state
    _jobs_sensor(hass, "dust", "job", "due", _job_attrs("Dust"))
    freezer.tick(timedelta(seconds=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.clayr_screen").state != before


async def test_reminders_come_from_each_jobs_remind_ahead_time(hass, fakes):  # BR-SCR-11
    entry = await _setup(hass)
    today = _today()
    _jobs_sensor(hass, "insurance", "job", "soon", _job_attrs(
        "Insurance", lead_days=30, every_days=365, next_due=(today + timedelta(days=20)).isoformat()))
    _jobs_sensor(hass, "rego", "job", "soon", _job_attrs(
        "Rego", lead_days=30, every_days=365, next_due=(today + timedelta(days=40)).isoformat()))
    got = entry.runtime_data.reminders()
    assert [(r["name"], r["days"]) for r in got] == [("Insurance", 20)]


async def test_screen_reads_temperatures_and_the_air_con(hass, fakes):  # BR-SCR-13 BR-SCR-16 BR-SET-01
    hass.states.async_set(WEATHER, "sunny", {"friendly_name": "Home", "temperature": 30.2})
    hass.states.async_set("sensor.hall_temperature", "26.6", {"device_class": "temperature"})
    hass.states.async_set("input_select.mode", "Cooling")
    hass.states.async_set("climate.unit", "off")
    hass.states.async_set("climate.hall", "off")
    hass.states.async_set("input_boolean.hall_thermostat", "on")
    layout = {"mode": "input_select.mode", "unit": "climate.unit", "zones": [
        {"name": "Hall", "damper": "climate.hall", "temperature": "sensor.hall_temperature",
         "thermostat": "input_boolean.hall_thermostat"}]}
    entry = await _setup(hass, {**OPTIONS, "air_con": layout, "indoor_temperature": "sensor.hall_temperature"})
    now = entry.runtime_data.now()
    assert now["outside"] == 30.2 and now["inside"] == 26.6
    assert now["air_con"]["mode"] == "Cooling" and now["air_con"]["zones"][0]["open"] is False
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    before = hass.states.get("sensor.clayr_screen").state
    hass.states.async_set("sensor.hall_temperature", "26.9")  # a room temperature alone: no new picture
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.clayr_screen").state == before
    hass.states.async_set("climate.hall", "fan_only")  # a zone opening: a new picture
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=4))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.clayr_screen").state != before


async def test_screen_reads_energy_and_the_car(hass, fakes):  # BR-SCR-15
    hass.states.async_set("sensor.use", "209", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.solar", "3.6", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.store", "unavailable", {})
    hass.states.async_set("binary_sensor.plugged", "on", {})
    hass.states.async_set("binary_sensor.charging", "off", {})
    entry = await _setup(hass, {**OPTIONS, "power_use": "sensor.use", "solar_power": "sensor.solar",
                                "home_battery": "sensor.store", "car_plugged_in": "binary_sensor.plugged",
                                "car_charging": "binary_sensor.charging"})
    energy = entry.runtime_data.now()["energy"]
    assert energy == {"use_kw": 0.209, "solar_kw": 3.6, "battery_pct": None, "car_plugged": True,
                      "car_charging": False, "car_kw": None}
    before = hass.states.get("sensor.clayr_screen").state
    hass.states.async_set("sensor.use", "1500", {"unit_of_measurement": "W"})  # power alone: no new picture
    hass.states.async_set("binary_sensor.charging", "on", {})
    await hass.async_block_till_done()
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.clayr_screen").state != before


async def test_screen_done_marks_the_highlighted_job_done(hass, fakes):  # BR-SCR-17 BR-SCR-09 BR-READ-01
    calls = []

    async def _record(call):
        calls.append((call.service, dict(call.data)))

    for service in ("complete_job", "complete_stage"):
        hass.services.async_register("household_management", service, _record)
    await _setup(hass)
    screen = hass.states.get("sensor.clayr_screen")
    assert screen.attributes["jobs"] == 1  # Alex's Mop; Anyone's jobs aren't on the screen
    code = screen.state
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "screen_done", {"select": 0, "shown": "stale"}, blocking=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "screen_done", {"select": 5, "shown": code}, blocking=True)
    assert calls == []
    await hass.services.async_call(DOMAIN, "screen_done", {"select": 0, "shown": code}, blocking=True)
    assert calls == [("complete_job", {"job": "mop"})]
    # A staged job ticks its current stage, as the card's tick does.
    _jobs_sensor(hass, "mop", "job", "in_progress", _job_attrs(
        "Mop", owner="person.alex", stage_name="Rinse", stage_number=1, stage_count=2))
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "screen_done", {"select": "0"}, blocking=True)
    assert calls[-1] == ("complete_stage", {"job": "mop"})
