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


def _spy(monkeypatch):
    drawn = []
    real = render.ImageDraw.ImageDraw.text

    def spy(self, xy, text, *args, **kwargs):
        drawn.append(text)
        return real(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(render.ImageDraw.ImageDraw, "text", spy)
    return drawn


def _later_day(date, events, weather=None):
    return {"date": date, "today": False, "weather": weather, "hourly": [], "events": events,
            "jobs": {"groups": []}}


def _timed(title, date, hm="09:00", end="10:00"):
    return {"title": title, "all_day": False, "start": f"{date}T{hm}:00+10:00", "end": f"{date}T{end}:00+10:00"}


def test_picture_is_800_by_480_png():  # BR-SCR-01
    data = render.png(render.render_day(_day(), now=NOW))
    img = Image.open(io.BytesIO(data))
    assert img.format == "PNG"
    assert img.size == (800, 480)


def test_layout_weekday_date_and_no_jobs(monkeypatch):  # BR-SCR-01
    drawn = _spy(monkeypatch)
    render.render_day(_day([_job("Mop", overdue=True), _job("Bins", routine=True)],
                           todos=[{"title": "Renew rego", "overdue": True}]), now=NOW)
    assert "Monday" in drawn and "4 March" in drawn
    assert "Mop" not in drawn and "Bins" not in drawn and "Renew rego" not in drawn  # no jobs or to-dos
    assert render._font(20).getname()[0] == "Inter"  # the shipped font loads


def test_falls_back_to_pillows_font_without_inter(monkeypatch):  # BR-SCR-01
    monkeypatch.setattr(render, "_FONT_DIR", render.Path("/nowhere"))
    render._font.cache_clear()
    try:
        img = render.render_day(_day(), now=NOW)
        assert img.size == (800, 480)
    finally:
        render._font.cache_clear()


def test_every_pixel_is_black_or_white():  # BR-SCR-02
    img = render.render_day(_day(), now=NOW, week=[_day()], reminders=[
        {"name": "Gutters", "next_due": "2030-03-04", "days": 0}])
    assert set(img.tobytes()) <= {0, 255}


def test_graph_dots_the_past_and_marks_now(monkeypatch):  # BR-SCR-03
    graph = (render.RIGHT, render.GRAPH_TOP - 24, render.RIGHT_END, render.GRAPH_BOTTOM + 30)
    drawn = _spy(monkeypatch)
    img = render.render_day(_day(), now=NOW, now_info={"outside": 26.4})
    assert "Now 26°" in drawn and "12am" in drawn and "6pm" in drawn
    assert 0 in img.crop(graph).tobytes()
    drawn.clear()
    render.render_day(_day(), now=NOW)
    assert any(t.startswith("Now ") for t in drawn)  # the line's own value without a reading
    drawn.clear()
    render.render_day(dict(_day(today=False, date="2030-03-05")), now=NOW, now_info={"outside": 26.4})
    assert not any(t.startswith("Now") for t in drawn)  # another day: no dot
    blank = render.render_day(_day(hourly=[]), now=NOW)
    assert 0 not in blank.crop((render.RIGHT, render.GRAPH_TOP, render.RIGHT_END, render.GRAPH_BOTTOM)).tobytes()


def test_now_label_stays_clear_of_the_line():  # BR-SCR-03
    shapes = {
        "rising": [12 + h for h in range(24)],
        "falling": [36 - h for h in range(24)],
        "peak at now": [12 + (15 - abs(15 - h)) for h in range(24)],
        "flat": [20] * 24,
        "spike": [20 if h != 16 else 35 for h in range(24)],
    }
    for name, temps in shapes.items():
        day = _day(hourly=[{"time": f"2030-03-04T{h:02d}:00:00+10:00", "temp": t, "past": h < 15}
                           for h, t in enumerate(temps)])
        box = render.now_label_box(day, NOW, 26)
        points = render._hours(day)
        lo, hi = min(p[1] for p in points), max(p[1] for p in points)
        span = max(hi - lo, 1.0)

        x0, x1, y0, y1 = render.RIGHT, render.RIGHT_END, render.GRAPH_TOP, render.GRAPH_BOTTOM
        path = [(x0 + (x1 - x0) * h / 24, y1 - 6 - (t - lo) / span * (y1 - y0 - 10)) for h, t, _ in points]
        assert not render._hits(box, path), name


def test_events_of_the_day(monkeypatch):  # BR-SCR-05
    drawn = _spy(monkeypatch)
    events = [_timed("Swimming", "2030-03-04", "09:00", "10:00"),
              {"title": "School holidays", "all_day": True, "start": None, "end": None},
              _timed("Dinner with friends at the place by the lake that has a long name", "2030-03-04", "18:30", "21:00")]
    render.render_day(_day(events=events), now=NOW)
    assert drawn.index("School holidays") < drawn.index("Swimming")  # all day first
    assert "9am" in drawn and "6:30pm" in drawn
    assert any(t.startswith("Dinner with friends") and t.endswith("…") for t in drawn)
    drawn.clear()
    many = [_timed(f"Event {i}", "2030-03-04", f"{8 + i:02d}:00", f"{8 + i:02d}:30") for i in range(9)]
    render.render_day(_day(events=many), now=NOW)
    assert "Event 0" in drawn and "Event 8" not in drawn and any(t.endswith(" more") for t in drawn)
    drawn.clear()
    render.render_day(_day(events=[]), now=NOW)
    assert "Nothing on today" in drawn
    drawn.clear()
    render.render_day(_day(events=[], today=False, date="2030-03-05"), now=NOW)
    assert "Nothing on" in drawn and "Tuesday" in drawn


def test_ended_event_is_struck_through():  # BR-SCR-05
    ended = render.render_day(_day(events=[_timed("Swim", "2030-03-04", "09:00", "10:00")]), now=NOW)
    ahead = render.render_day(_day(events=[_timed("Swim", "2030-03-04", "17:00", "18:00")]), now=NOW)
    row = (render.MARGIN, 208, 200, 240)
    assert ended.crop(row).tobytes() != ahead.crop(row).tobytes()


def test_esphome_config_pages_days_and_follows_the_screen_sensor():  # BR-SCR-10 BR-SCR-18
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
    # battery mode: sleeps, wakes on the clock or any button, and can be held awake
    assert "deep_sleep.enter" in text and "esp32_ext1_wakeup" in text and "mode: ANY_LOW" in text
    assert "input_boolean.dark_mirror_stay_awake" in text and "output.turn_off: battery_enable" in text
    assert 'update_minutes: "30"' in text and 'day_start: "6"' in text and 'day_end: "22"' in text
    # a beep on presses, the days either side kept ready, and the charge-me screen when low
    assert "rtttl.play" in text and 'beeps: "true"' in text
    assert "keep_neighbours" in text and text.count("platform: online_image") == 7
    assert 'low_battery: "10"' in text and 'battery_ok: "20"' in text and '"Charge me"' in text
    assert "action: test_charge_screen" in text


def test_reminders_under_the_events(monkeypatch):  # BR-SCR-11
    drawn = _spy(monkeypatch)
    reminders = [
        {"name": "Smoke alarms", "next_due": "2030-03-01", "days": -3, "overdue": True},
        {"name": "Gutters", "next_due": "2030-03-04", "days": 0, "overdue": False},
        {"name": "Rego", "next_due": "2030-03-05", "days": 1, "overdue": False},
    ]
    render.render_day(_day(), now=NOW, reminders=reminders)
    assert "Smoke alarms" in drawn and "1 Mar" in drawn and "Today" in drawn and "Tomorrow" in drawn
    drawn.clear()
    render.render_day(_day(), now=NOW, reminders=reminders + [
        {"name": "Filter", "next_due": "2030-03-08", "days": 4, "overdue": False}])
    assert "+2 more" in drawn and "Rego" not in drawn
    assert render.due_text({"next_due": "2030-03-08", "days": 4}) == "8 Mar"
    plain = render.render_day(_day(), now=NOW, reminders=[])
    assert 0 not in plain.crop((render.MARGIN, 400, render.LEFT_END, 470)).tobytes()  # hidden when empty


def test_week_along_the_top(monkeypatch):  # BR-SCR-12
    drawn = _spy(monkeypatch)
    week = [_day(),
            _later_day("2030-03-05", [_timed("Swim", "2030-03-05")], {"condition": "rainy", "high": 27.4}),
            _later_day("2030-03-06", [])]
    plain = render.render_day(_day(), now=NOW, week=week)
    assert "Today" in drawn and "Tue 5" in drawn and "Wed 6" in drawn
    assert "27°" in drawn and "–" in drawn  # no forecast for Wednesday
    assert not any("job" in t for t in drawn)  # no counts
    paged = render.render_day(dict(week[1], hourly=[]), now=NOW, week=week)
    assert plain.getpixel((30, 20)) == 0 and paged.getpixel((30, 20)) == 255  # only the day shown is filled
    assert plain.getpixel((400, render.RULE_Y)) == 0  # one rule under the days


def test_weather_drawings_for_each_condition():  # BR-SCR-12 BR-SCR-19
    conditions = ("sunny", "clear-night", "partlycloudy", "cloudy", "rainy", "pouring", "lightning",
                  "lightning-rainy", "snowy", "snowy-rainy", "hail", "fog", "windy", "windy-variant", "exceptional")
    seen = set()
    for condition in conditions:
        icon = render._icon(condition, 28)
        assert set(icon.tobytes()) == {0, 255}, condition
        seen.add(render._icon(condition, 120).tobytes())
    assert len(seen) >= 13  # nearly all look different
    assert render._icon(None, 28) is None


def test_temperature_now():  # BR-SCR-13
    assert render.degrees(26.4) == "26°" and render.degrees(-2.4) == "−2°"


def test_coming_days_in_columns(monkeypatch):  # BR-SCR-14
    drawn = _spy(monkeypatch)
    week = [_day(),
            _later_day("2030-03-05", [_timed("Lessons", "2030-03-05"),
                                      {"title": "Camp", "all_day": True, "continues": False}]),
            _later_day("2030-03-06", [{"title": "Camp", "all_day": True, "continues": True}])]
    render.render_day(_day(), now=NOW, week=week)
    assert drawn.count("Tue 5") == 2  # the tile and the date, once per day
    assert drawn.index("Camp") < drawn.index("Lessons") and "9am" in drawn
    assert drawn.count("Camp") == 1  # a continuing event isn't listed again
    drawn.clear()
    busy = [_day()] + [_later_day(f"2030-03-{d:02d}", [_timed(f"Thing {d}a", f"2030-03-{d:02d}"),
                                                        _timed(f"Thing {d}b", f"2030-03-{d:02d}", "18:00")])
                       for d in range(5, 11)]
    render.render_day(_day(), now=NOW, week=busy, reminders=[
        {"name": "Gutters", "next_due": "2030-03-04", "days": 0}, {"name": "Rego", "next_due": "2030-03-05", "days": 1}])
    assert "Thing 5a" in drawn and any(t.startswith("+") and t.endswith("more") for t in drawn)


def test_weather_side(monkeypatch):  # BR-SCR-19
    drawn = _spy(monkeypatch)
    day = _day()
    day["weather"] = {"condition": "partlycloudy", "high": 24.4, "low": 12.1, "rain_mm": 0.4}
    day["hourly"] = [dict(h, rain_mm=0.4 if h["time"].endswith("T22:00:00+10:00") else 0) for h in day["hourly"]]
    render.render_day(day, now=NOW, week=[day])
    # The hours reach 23.5°, under the forecast's 24.4°: both the tile and the headline say 24°.
    assert drawn.count("24°") == 2
    assert "Partly cloudy, low 12°" in drawn and "Light rain about 10pm" in drawn
    assert render.temperature_range({"weather": {"high": 26, "low": 17},
                                     "hourly": [{"temp": 27.0}, {"temp": 16.2}]}) == (27.0, 16.2)
    assert render.rain_line({"weather": {"rain_mm": 0.1}}) == ""  # not worth mentioning
    assert render.rain_line({"weather": {"rain_mm": 4}}) == "Rain"
    assert render.rain_line({"weather": {"rain_mm": 12}}) == "Heavy rain"
    assert render.rain_line({"weather": {"rain_chance": 40}}) == "40% chance of rain"
    assert render.rain_line({"weather": {"rain_chance": 20}}) == ""
    drawn.clear()
    render.render_day(dict(day, weather={"condition": "snowy", "high": -2.4, "low": -6}, hourly=[]), now=NOW)
    assert "−2°" in drawn and "Snow, low −6°" in drawn
    drawn.clear()
    render.render_day(_later_day("2030-03-06", []), now=NOW)
    assert "No forecast" in drawn and not any(t.startswith("Now") for t in drawn)
