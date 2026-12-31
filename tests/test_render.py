"""The e-paper screen's picture (BR-SCR), drawn from made-up days."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io

from PIL import Image

from custom_components.clayr import render

TZ = timezone(timedelta(hours=10))
NOW = datetime(2030, 3, 4, 15, 30, tzinfo=TZ)


def _job(name, *, overdue=False, routine=False, status="due", **over):
    return {"name": name, "overdue": overdue, "routine": routine, "status": status, "about": False, **over}


def _day(jobs=None, *, today=True, hourly=None, events=None, todos=None, date="2030-03-04"):
    jobs = jobs if jobs is not None else [_job("Mop", overdue=True), _job("Bins", routine=True)]
    return {
        "date": date,
        "today": today,
        "weather": {"condition": "partlycloudy", "high": 24.4, "low": 12.1, "rain_mm": 0},
        "hourly": hourly if hourly is not None else [
            {"time": f"{date}T{h:02d}:00:00+10:00", "temp": 12 + h / 2, "past": today and h < 15} for h in range(24)
        ],
        "events": events if events is not None else [
            {"title": "Swimming", "all_day": False, "start": f"{date}T09:00:00+10:00", "end": f"{date}T10:00:00+10:00"},
        ],
        "todos": todos or [],
        "jobs": {"groups": [{"name": "Alex", "person": "person.alex", "count": len(jobs),
                             "rooms": [{"room": "Kitchen", "jobs": jobs}]}] if jobs else [],
                 "sessions": [], "count": len(jobs)},
        "summary": {"events": 1, "jobs": len(jobs), "overdue": sum(j["overdue"] for j in jobs), "todos": 0},
    }


def test_picture_is_800_by_480_png():  # BR-SCR-01
    data = render.png(render.render_day(_day(), now=NOW))
    img = Image.open(io.BytesIO(data))
    assert img.format == "PNG"
    assert img.size == (800, 480)


def test_every_pixel_is_black_or_white():  # BR-SCR-02
    img = render.render_day(_day(), now=NOW)
    assert set(img.tobytes()) <= {0, 255}


def test_graph_draws_the_whole_day_with_past_hours_dotted():  # BR-SCR-03
    img = render.render_day(_day(), now=NOW)
    graph = img.crop((480, 8, 786, 90))
    # Something is drawn across the morning (recorded) and the evening (forecast).
    morning = graph.crop((0, 0, 60, 82))
    evening = graph.crop((240, 0, 306, 82))
    assert 0 in morning.tobytes() and 0 in evening.tobytes()
    empty = render.render_day(_day(hourly=[]), now=NOW)
    assert 0 in empty.crop((480, 8, 786, 90)).tobytes()  # the "No hourly forecast" note


def _two_people_day():
    day = _day([])
    day["jobs"]["groups"] = [
        {"name": "Alex", "person": "person.alex", "count": 3, "rooms": [{"room": "Kitchen", "jobs": [
            _job("Mop"), _job("Dust", overdue=True), _job("Bins", routine=True)]}]},
        {"name": "Sam", "person": "person.sam", "count": 2, "rooms": [{"room": None, "jobs": [
            _job("Water plants"),
            _job("Shopping", status="in_progress", stage_name="Put away", stage_number=3, stage_count=3)]}]},
        {"name": "Anyone", "person": None, "count": 1, "rooms": [{"room": None, "jobs": [
            _job("Towels", routine=True, overdue=True)]}]},
    ]
    return day


def test_sections_put_routines_first_then_overdue_and_leave_out_anyone():  # BR-SCR-04
    people = render.screen_sections(_two_people_day())
    assert [s["name"] for s in people] == ["Alex", "Sam"]  # no Anyone
    assert [j["name"] for j in people[0]["jobs"]] == ["Bins", "Dust", "Mop"]


def test_jobs_show_by_person_and_overflow_says_how_many_more(monkeypatch):  # BR-SCR-04
    drawn = []
    real = render.ImageDraw.ImageDraw.text

    def spy(self, xy, text, *args, **kwargs):
        drawn.append((xy, text))
        return real(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(render.ImageDraw.ImageDraw, "text", spy)
    render.render_day(_two_people_day(), now=NOW)
    texts = [t for _, t in drawn]
    assert "Alex (3)" in texts and "Sam (2)" in texts
    assert "Shopping: Put away (3/3)" in texts
    assert not any(t.startswith("Anyone") for t in texts) and "Towels" not in texts
    x_of = {t: xy[0] for xy, t in drawn}
    assert x_of["Sam (2)"] > x_of["Alex (3)"]  # a column each
    assert not any(t.endswith("more") for t in texts)
    drawn.clear()
    render.render_day(_day([_job(f"Job {i}") for i in range(60)]), now=NOW)
    texts = [t for _, t in drawn]
    assert "Job 0" in texts
    assert any(t.startswith("+") and t.endswith("more") for t in texts)


def test_highlight_and_the_jobs_it_moves_through():  # BR-SCR-09
    day = _two_people_day()
    order = [j["name"] for j in render.shown_jobs(day, now=NOW)]
    assert order == ["Bins", "Dust", "Mop", "Water plants", "Shopping"]
    plain = render.render_day(day, now=NOW)
    lit = render.render_day(day, now=NOW, select=1)
    assert plain.tobytes() != lit.tobytes()
    assert render.render_day(day, now=NOW, select=99).tobytes() == plain.tobytes()


def test_events_todos_and_titles(monkeypatch):  # BR-SCR-05
    drawn = []
    real = render.ImageDraw.ImageDraw.text

    def spy(self, xy, text, *args, **kwargs):
        drawn.append(text)
        return real(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(render.ImageDraw.ImageDraw, "text", spy)
    render.render_day(_day(todos=[{"title": "Renew rego", "overdue": True}]), now=NOW, battery=80)
    assert "Today, Monday 4 March" in drawn
    assert "Swimming" in drawn and "9am" in drawn
    assert "Renew rego" in drawn and "late" in drawn
    assert "battery 80%" in drawn
    assert "Partly cloudy · 24° / 12° · no rain" in drawn
    drawn.clear()
    render.render_day(_day([], today=False, events=[], date="2030-03-05"), now=NOW)
    assert "Tomorrow, Tuesday 5 March" in drawn
    assert "Nothing on" in drawn and "No jobs" in drawn


def test_esphome_config_pages_days_and_follows_the_screen_sensor():  # BR-SCR-10
    from pathlib import Path

    text = (Path(__file__).parent.parent / "esphome" / "clayr-screen.yaml").read_text()
    assert "entity_id: sensor.clayr_screen" in text
    assert '"?day="' in text
    for pin in ("GPIO3", "GPIO4", "GPIO5"):  # the three buttons
        assert f"number: {pin}" in text
    assert "model: seeed-reterminal-e1001" in text and "type: BINARY" in text
    assert "full_update_every:" in text and "epaper_spi.full_update_next" in text
    assert "!secret clayr_screen_url" in text  # the key stays in the owner's secrets
    assert "clayr.screen_done" not in text and "select=" not in text  # days only, no job picking
    assert "id(dark) = !id(dark)" in text and "restore_value: true" in text  # green: colours
    assert "device_class: battery" in text


def _spy(monkeypatch):
    drawn = []
    real = render.ImageDraw.ImageDraw.text

    def spy(self, xy, text, *args, **kwargs):
        drawn.append(text)
        return real(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(render.ImageDraw.ImageDraw, "text", spy)
    return drawn


def test_reminders_list_jobs_with_when_they_are_due(monkeypatch):  # BR-SCR-11
    drawn = _spy(monkeypatch)
    reminders = [
        {"name": "Smoke alarms", "next_due": "2030-03-01", "days": -3, "overdue": True},
        {"name": "Gutters", "next_due": "2030-03-04", "days": 0, "overdue": False},
        {"name": "Rego", "next_due": "2030-03-05", "days": 1, "overdue": False},
        {"name": "Filter", "next_due": "2030-03-08", "days": 4, "overdue": False},
    ]
    render.render_day(_day(), now=NOW, reminders=reminders)
    assert "Reminders" in drawn
    assert "was due Fri 1 Mar" in drawn and "due today" in drawn and "due tomorrow" in drawn
    assert "due Fri 8 Mar (in 4 days)" in drawn
    drawn.clear()
    render.render_day(_day(), now=NOW, reminders=reminders + [dict(reminders[3], name="Oven")])
    assert "+2 more" in drawn and "Filter" not in drawn
    drawn.clear()
    render.render_day(_day(), now=NOW, reminders=[])
    assert "No reminders coming up" in drawn


def test_week_tiles_along_the_top(monkeypatch):  # BR-SCR-12
    drawn = _spy(monkeypatch)
    week = [_day()] + [
        {"date": "2030-03-05", "weather": {"condition": "rainy", "high": 27.4},
         "events": [{"title": "Swimming"}, {"title": "Dinner"}],
         "jobs": {"groups": [{"name": "Alex", "person": "person.alex", "rooms": [{"jobs": [_job("Mop")]}]},
                             {"name": "Anyone", "person": None, "rooms": [{"jobs": [_job("Towels")]}]}]}},
        {"date": "2030-03-06", "weather": None, "events": [], "jobs": {"groups": []}},
    ]
    plain = render.render_day(_day(), now=NOW, week=week)
    assert "Today" in drawn and "Tue" in drawn and "Wed" in drawn
    assert "27°" in drawn
    assert "2 events · 1 job" in drawn  # Anyone's jobs aren't counted
    assert "Nothing" in drawn
    # The day shown is the dark tile: paging to tomorrow moves it.
    later = dict(week[1], today=False, hourly=[], todos=[], summary={})
    paged = render.render_day(later, now=NOW, week=week)
    assert plain.crop((0, 0, 800, 70)).tobytes() != paged.crop((0, 0, 800, 70)).tobytes()
    assert plain.getpixel((20, 10)) == 0  # today's tile is filled
    assert paged.getpixel((20, 10)) == 255
    assert "Tomorrow, Tuesday 5 March" in drawn


def test_weather_icons_draw_something_for_each_condition():  # BR-SCR-12
    from PIL import ImageDraw

    for condition in ("sunny", "clear-night", "partlycloudy", "cloudy", "rainy", "snowy", "lightning", "fog"):
        img = Image.new("L", (24, 22), 255)
        render._weather_icon(ImageDraw.Draw(img), 0, 0, condition)
        assert 0 in img.tobytes(), condition


def test_temperature_now(monkeypatch):  # BR-SCR-13
    drawn = _spy(monkeypatch)
    render.render_day(_day(), now=NOW, now_info={"outside": 30.2, "inside": 26.6})
    assert any(t.startswith("Now 30° outside, 27° inside · ") for t in drawn)
    drawn.clear()
    render.render_day(dict(_day(), today=False, date="2030-03-05"), now=NOW, now_info={"outside": 30.2})
    assert not any(t.startswith("Now ") for t in drawn)  # "now" only on today


def test_air_con_block(monkeypatch):  # BR-SCR-16
    ac = {"mode": "Cooling", "running": False, "calling": False, "pause": True, "smart_off": True, "guard": True,
          "zones": [
              {"name": "Hall", "open": True, "temperature": 26.66, "offline": False, "target": 23.0, "thermostat": False},
              {"name": "Den", "open": False, "temperature": None, "offline": True, "target": 22.5, "thermostat": False},
          ]}
    status, zones, flags = render.air_con_lines(ac)
    assert status == "Cooling · idle, no zone calling"
    assert [(n, t) for _, n, t in zones] == [("Hall", "26.7° · set 23°"), ("Den", "set 22.5°")]
    assert flags == ["Thermostat off: all zones", "Sensor offline: Den", "Price spike pause", "Smart control off",
                     "Supply guard on"]
    assert render.air_con_lines(dict(ac, running=True))[0] == "Cooling · running"
    assert render.air_con_lines(dict(ac, calling=True))[0] == "Cooling · idle"
    assert render.air_con_lines(dict(ac, mode="Off"))[0] == "Off"
    quiet = dict(ac, pause=False, smart_off=False, guard=False,
                 zones=[dict(z, thermostat=True, offline=False) for z in ac["zones"]])
    assert render.air_con_lines(quiet)[2] == []
    drawn = _spy(monkeypatch)
    render.render_day(_day(), now=NOW, now_info={"air_con": ac})
    assert "Air con" in drawn and "Hall" in drawn and "26.7° · set 23°" in drawn
    drawn.clear()
    render.render_day(_day(), now=NOW)
    assert "Air con" not in drawn


def test_later_this_week_lists_the_coming_days_events(monkeypatch):  # BR-SCR-14
    drawn = _spy(monkeypatch)
    week = [_day(),
            {"date": "2030-03-05", "weather": None, "jobs": {"groups": []}, "events": [
                {"title": "Swimming", "all_day": False, "start": "2030-03-05T09:00:00+10:00"},
                {"title": "Camp", "all_day": True, "continues": False}]},
            {"date": "2030-03-06", "weather": None, "jobs": {"groups": []}, "events": [
                {"title": "Camp", "all_day": True, "continues": True}]}]
    render.render_day(_day(), now=NOW, week=week)
    assert "Later this week" in drawn
    assert "Tue 5 9am" in drawn and "Swimming" in drawn and "Tue 5" in drawn
    assert drawn.count("Camp") == 1  # a continuing event isn't listed again
    drawn.clear()
    render.render_day(_day(), now=NOW, week=[_day()])
    assert "Later this week" not in drawn


def test_energy_line(monkeypatch):  # BR-SCR-15
    assert render.energy_line({"use_kw": 0.209, "solar_kw": 3.619, "battery_pct": 22.49,
                               "car_plugged": False, "car_charging": False}) == \
        "Using 0.2 kW · Solar 3.6 kW · Battery 22% · Car not plugged in"
    assert render.energy_line({"car_plugged": True, "car_charging": True, "car_kw": 7.2}) == "Car charging 7.2 kW"
    assert render.energy_line({"car_plugged": True, "car_charging": False}) == "Car plugged in, not charging"
    assert render.energy_line({"solar_kw": -0.01}) == "Solar 0.0 kW"
    assert render.energy_line({}) == ""
    drawn = _spy(monkeypatch)
    render.render_day(_day(), now=NOW, reminders=[], now_info={"energy": {"use_kw": 1.5, "battery_pct": 50}})
    assert "Energy" in drawn and "Using 1.5 kW" in drawn and "Battery 50%" in drawn
    assert drawn.index("Energy") < drawn.index("Reminders")  # drawn first, at the very bottom
    drawn.clear()
    render.render_day(dict(_day(), today=False, date="2030-03-05"), now=NOW, now_info={"energy": {"use_kw": 1.5}})
    assert "Using 1.5 kW" not in drawn  # only on today
