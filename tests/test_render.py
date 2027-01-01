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


def test_layout_two_halves_and_no_jobs(monkeypatch):  # BR-SCR-01
    drawn = _spy(monkeypatch)
    img = render.render_day(_day([_job("Mop", overdue=True), _job("Bins", routine=True)],
                                 todos=[{"title": "Renew rego", "overdue": True}]), now=NOW, week=[_day()])
    assert "Monday" in drawn and "4 March" in drawn
    assert drawn.index("Monday") < drawn.index("4 March")  # the date under the weekday
    assert "Mop" not in drawn and "Bins" not in drawn and "Renew rego" not in drawn  # no jobs or to-dos
    assert render._font(20).getname() == ("DejaVu Sans", "Book")  # the shipped font loads
    assert render._font(20, "bold").getname() == ("DejaVu Sans", "Bold")
    assert render._font(20).size == round(20 * render.FONT_SCALE)
    # No line under the week and none down the middle.
    assert 0 not in img.crop((render.MARGIN, render.TILE_BOTTOM + 1, render.RIGHT_END, 88)).tobytes()
    assert 0 not in img.crop((render.LEFT_END + 2, 90, render.RIGHT - 8, 470)).tobytes()


def test_line_under_the_days_events():  # BR-SCR-01 BR-SCR-14
    week = [_day(), _later_day("2030-03-05", [_timed("Lessons", "2030-03-05")])]
    img = render.render_day(_day(), now=NOW, week=week)
    rows = [y for y in range(render.FIRST_EVENT_BASE, 470)
            if img.crop((render.LEFT, y, render.LEFT_END, y + 1)).tobytes().count(0) > 360]
    assert len(rows) == 1  # one 1 px line across the left half
    alone = render.render_day(_day(), now=NOW, week=[_day()])
    assert 0 not in alone.crop((render.LEFT, rows[0], render.LEFT_END, rows[0] + 1)).tobytes()  # none without coming days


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
        {"name": "Gutters", "who": "Alex", "next_due": "2030-03-04", "days": 0}])
    assert set(img.tobytes()) <= {0, 255}


def _rainy(day, hours, mm=1.0, condition="rainy"):
    day["hourly"] = [dict(h, rain_mm=mm if int(h["time"][11:13]) in hours else 0,
                          condition=condition if int(h["time"][11:13]) in hours else "sunny") for h in day["hourly"]]
    return day


def test_graph_thin_past_thick_ahead_and_marks_now(monkeypatch):  # BR-SCR-03
    graph = (render.RIGHT, render.BAR_TOP, render.RIGHT_END, render.GRAPH_BOTTOM + 30)
    drawn = _spy(monkeypatch)
    img = render.render_day(_day(), now=NOW, now_info={"outside": 26.4})
    assert "Now 26°" in drawn and "12am" in drawn and "6pm" in drawn
    assert 0 in img.crop(graph).tobytes()
    drawn.clear()
    render.render_day(_day(), now=NOW)
    assert any(t.startswith("Now ") for t in drawn)  # the line's own value without a reading
    drawn.clear()
    render.render_day(_day(today=False, date="2030-03-05"), now=NOW, now_info={"outside": 26.4})
    assert not any(t.startswith("Now") for t in drawn)  # another day: no dot
    blank = render.render_day(_day(hourly=[]), now=NOW)
    assert 0 not in blank.crop((render.RIGHT, render.BAR_TOP, render.RIGHT_END, render.GRAPH_BOTTOM)).tobytes()


def test_past_hours_are_a_thin_line():  # BR-SCR-03
    flat = _day(hourly=[{"time": f"2030-03-04T{h:02d}:00:00+10:00", "temp": 20, "past": h < 15} for h in range(24)])
    img = render.render_day(flat, now=NOW, week=[flat])
    top, bottom = render.BAR_TOP, render.GRAPH_BOTTOM

    def ink(x):
        return img.crop((x, top, x + 1, bottom)).tobytes().count(0)

    past = [ink(x) for x in range(render.RIGHT + 10, render.RIGHT + 120, 7)]  # midnight to about 8am
    ahead = [ink(x) for x in range(render.RIGHT_END - 60, render.RIGHT_END - 20, 7)]  # about 8pm to 10pm
    assert all(1 <= n <= 2 for n in past)  # unbroken and 1 px
    assert all(n >= 4 for n in ahead)
    other = render.render_day(dict(flat, today=False, date="2030-03-05"), now=NOW)
    assert other.crop((render.RIGHT + 50, top, render.RIGHT + 51, bottom)).tobytes().count(0) >= 4  # thick all day


def test_graph_shades_the_rain():  # BR-SCR-03
    dry = render.render_day(_day(today=False, date="2030-03-05"), now=NOW)
    wet = render.render_day(_rainy(_day(today=False, date="2030-03-05"), {2, 3}, mm=0.2), now=NOW)
    night = (render.RIGHT + 25, render.BAR_TOP, render.RIGHT + 55, render.GRAPH_BOTTOM)
    assert dry.crop(night).tobytes().count(0) < wet.crop(night).tobytes().count(0)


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
        top = render.BAR_TOP
        box = render.now_label_box(day, NOW, 26, top)
        points = render._hours(day)
        lo, hi = min(p[1] for p in points), max(p[1] for p in points)
        span = max(hi - lo, 1.0)
        x0, x1, y0, y1 = render.RIGHT, render.RIGHT_END, top, render.GRAPH_BOTTOM
        path = [(x0 + (x1 - x0) * h / 24, y1 - 6 - (t - lo) / span * (y1 - y0 - 12)) for h, t, _ in points]
        assert not render._hits(box, path), name


def test_events_of_the_day(monkeypatch):  # BR-SCR-05
    drawn = _spy(monkeypatch)
    events = [_timed("Swimming", "2030-03-04", "09:00", "10:00"),
              {"title": "School holidays", "all_day": True, "start": None, "end": None},
              _timed("Dinner with friends at the place by the lake that has a long name", "2030-03-04", "18:30", "21:00")]
    render.render_day(_day(events=events), now=NOW)
    assert drawn.index("School holidays") < drawn.index("Swimming")  # all day first
    assert "all day" in drawn and "9am" in drawn and "6:30pm" in drawn  # the time column
    assert any(t.startswith("Dinner with") and t.endswith("…") for t in drawn)
    drawn.clear()
    four = [_timed(f"Event {i}", "2030-03-04", f"{16 + i:02d}:00", f"{16 + i:02d}:30") for i in range(4)]
    render.render_day(_day(events=four), now=NOW)
    assert "Event 3" in drawn and not any(t.endswith(" more") for t in drawn)  # four rows fit
    drawn.clear()
    many = [_timed(f"Event {i}", "2030-03-04", f"{8 + i:02d}:00", f"{8 + i:02d}:30") for i in range(12)]
    render.render_day(_day(events=many), now=NOW, reminders=[{"name": "Gutters", "who": "Alex", "days": 1}])
    assert "Event 2" in drawn and "Event 3" not in drawn and "+9 more" in drawn  # three, then the rest counted
    assert "Gutters" in drawn  # reminders stay
    drawn.clear()
    render.render_day(_day(events=[]), now=NOW)
    assert "Nothing on today" in drawn
    drawn.clear()
    render.render_day(_day(events=[], today=False, date="2030-03-05"), now=NOW)
    assert "Nothing on" in drawn and "Tuesday" in drawn


def test_times_sit_in_the_middle_of_their_row():  # BR-SCR-05 BR-SCR-11
    row, time = render._font(render.EVENT_SIZE), render._font(render.TIME_SIZE, "bold")
    img = Image.new("L", (200, 100), 255)
    draw = render.ImageDraw.Draw(img)
    draw.fontmode = "1"
    render._text(draw, 0, 60, "HHH", row)
    render._beside(draw, 100, 60, row, "HHH", time)
    big = [y for y in range(100) if 0 in img.crop((0, y, 99, y + 1)).tobytes()]
    small = [y for y in range(100) if 0 in img.crop((100, y, 200, y + 1)).tobytes()]
    assert abs((big[0] + big[-1]) / 2 - (small[0] + small[-1]) / 2) <= 1


def test_ended_event_is_struck_through():  # BR-SCR-05
    ended = render.render_day(_day(events=[_timed("Swim", "2030-03-04", "09:00", "10:00")]), now=NOW)
    ahead = render.render_day(_day(events=[_timed("Swim", "2030-03-04", "17:00", "18:00")]), now=NOW)
    base = render.FIRST_EVENT_BASE
    row = (render.LEFT + render.TIME_COL, base - 24, render.LEFT + render.TIME_COL + 80, base + 4)
    assert ended.crop(row).tobytes() != ahead.crop(row).tobytes()


def test_esphome_config_pages_days_and_follows_the_screen_sensor():  # BR-SCR-10 BR-SCR-18 BR-SCR-21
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
    assert "keep_neighbours" in text and text.count("platform: online_image") == 8  # 7 days + electricity
    assert 'low_battery: "10"' in text and 'battery_ok: "20"' in text and '"Charge me"' in text
    assert "action: test_charge_screen" in text
    # short and held presses: held white buttons jump to the ends of the week, green short shows
    # the electricity screen and held switches the colours
    assert 'long_press: "700"' in text and "on_release:" in text and "hold_check" in text
    assert "int step = long_press ? 6 : 1;" in text
    assert '"?view=power"' in text and "id: power_img" in text and "leave_power" in text
    assert "millis() >= ${long_press}" in text  # a held press that wakes it
    assert "if (id(power_on_panel)) return id(ms_to_half_hour)();" in text  # back by the next half hour


def test_next_two_reminders_with_a_bell(monkeypatch):  # BR-SCR-11
    drawn = _spy(monkeypatch)
    reminders = [
        {"name": "Book smoke alarm check", "who": "Alex", "next_due": "2030-03-01", "days": -3},
        {"name": "Book gutter clean", "who": "Sam", "next_due": "2030-03-04", "days": 0},
        {"name": "Renew rego", "who": "Alex", "next_due": "2030-03-05", "days": 1},
    ]
    img = render.render_day(_day(), now=NOW, reminders=reminders)
    assert "Book smoke alarm check" in drawn and "Book gutter clean" in drawn and "Renew rego" not in drawn
    assert "Sam" in drawn and not any(t in ("1 Mar", "Tomorrow") or "due" in t for t in drawn)  # no dates
    bell = (render.RIGHT - 2, 400, render.RIGHT + 30, 470)
    assert 0 in img.crop(bell).tobytes()
    line_y = render.LAST_REMINDER_BASE - render.REMINDER_ROW - 36
    assert img.crop((render.RIGHT, line_y, render.RIGHT_END, line_y + 1)).tobytes().count(0) > 330  # a line above
    plain = render.render_day(_day(), now=NOW, reminders=[])
    assert 0 not in plain.crop((render.RIGHT, 466, render.RIGHT_END, 480)).tobytes()  # hidden when none


def test_reminders_name_who_they_are_for():  # BR-SCR-11
    from datetime import date as d

    from custom_components.clayr import model

    jobs = [{"id": "1", "name": "Book dentist", "person": "person.sam", "lead_days": 14, "next_due": d(2030, 3, 10),
             "status": "done", "overdue": False, "kind": "recurring", "every_days": 90},
            {"id": "2", "name": "Book plumber", "person": None, "lead_days": 14, "next_due": d(2030, 3, 9),
             "status": "soon", "overdue": False, "kind": "recurring", "every_days": 90}]
    got = model.reminders(jobs, d(2030, 3, 4), {"person.sam": "Sam"})
    assert [(r["name"], r["who"]) for r in got] == [("Book plumber", None), ("Book dentist", "Sam")]


def test_week_along_the_top(monkeypatch):  # BR-SCR-12
    drawn = _spy(monkeypatch)
    week = [_day(),
            _later_day("2030-03-05", [_timed("Swim", "2030-03-05")], {"condition": "rainy", "high": 27.4}),
            _later_day("2030-03-06", [])]
    plain = render.render_day(_day(), now=NOW, week=week)
    assert "Mon 4" in drawn and "Tue 5" in drawn and "Wed 6" in drawn and "Today" not in drawn
    assert "27°" in drawn and "–" in drawn  # no forecast for Wednesday
    assert not any("job" in t for t in drawn)  # no counts
    paged = render.render_day(dict(week[1], hourly=[]), now=NOW, week=week)
    assert plain.getpixel((30, 20)) == 0 and paged.getpixel((30, 20)) == 255  # only the day shown is filled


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


def test_coming_rows_stop_above_the_bottom(monkeypatch):  # BR-SCR-14
    base_y = []
    real = render._text

    def spy(draw, x, base, text, font, anchor="ls", fill=0):
        base_y.append((base, text))
        return real(draw, x, base, text, font, anchor, fill)

    monkeypatch.setattr(render, "_text", spy)
    for n in range(1, 12):
        base_y.clear()
        week = [_day(events=[])] + [_later_day("2030-03-05", [_timed(f"Thing {i}", "2030-03-05", f"{8 + i:02d}:00")
                                                              for i in range(n)])]
        render.render_day(_day(events=[]), now=NOW, week=week)
        rows = [b for b, t in base_y if t.startswith("Thing") or t.endswith(" more")]
        assert max(rows) <= render.LIST_BOTTOM, n


def test_coming_days_in_one_list(monkeypatch):  # BR-SCR-14
    drawn = _spy(monkeypatch)
    week = [_day(),
            _later_day("2030-03-05", [_timed("Lessons", "2030-03-05"),
                                      {"title": "Camp", "all_day": True, "continues": False}]),
            _later_day("2030-03-06", [{"title": "Camp", "all_day": True, "continues": True}])]
    render.render_day(_day(), now=NOW, week=week)
    assert drawn.count("Tue") == 1  # the day's name once
    assert drawn.index("Camp") < drawn.index("Lessons") and "9am" in drawn
    assert drawn.count("Camp") == 1  # a continuing event isn't listed again
    drawn.clear()
    busy = [_day()] + [_later_day(f"2030-03-{d:02d}", [_timed(f"Thing {d}a", f"2030-03-{d:02d}"),
                                                        _timed(f"Thing {d}b", f"2030-03-{d:02d}", "18:00")])
                       for d in range(5, 11)]
    render.render_day(_day(), now=NOW, week=busy, reminders=[
        {"name": "Book dentist", "who": "Sam", "days": 0}, {"name": "Renew rego", "who": "Alex", "days": 1}])
    assert "Thing 5a" in drawn and "Thing 5b" in drawn and "Thing 10b" not in drawn  # furthest dropped
    shown = sum(t.startswith("Thing ") for t in drawn)
    assert f"+{12 - shown} more" in drawn  # the rest counted at the bottom
    assert "Book dentist" in drawn and "Renew rego" in drawn
    drawn.clear()
    render.render_day(_day(), now=NOW, week=week)
    assert not any(t.endswith(" more") for t in drawn)  # all fit: no count


def test_weather_side(monkeypatch):  # BR-SCR-19
    drawn = _spy(monkeypatch)
    day = _day()
    day["weather"] = {"condition": "partlycloudy", "high": 24.4, "low": 12.1, "rain_mm": 0}
    render.render_day(day, now=NOW, week=[day])
    # The hours reach 23.5°, under the forecast's 24.4°: both the tile and the headline say 24°.
    assert drawn.count("24°") == 2
    assert "top" in drawn and "low 12°" in drawn
    assert render.temperature_range({"weather": {"high": 26, "low": 17},
                                     "hourly": [{"temp": 27.0}, {"temp": 16.2}]}) == (27.0, 16.2)
    drawn.clear()
    render.render_day(dict(day, today=False, date="2030-03-05", weather={"condition": "snowy", "high": -2.4,
                                                                         "low": -6}, hourly=[]), now=NOW)
    assert "−2°" in drawn and "top" in drawn and "low −6°" in drawn
    drawn.clear()
    render.render_day(_later_day("2030-03-06", []), now=NOW)
    assert "No forecast" in drawn and not any(t.startswith("Now") for t in drawn)


def test_black_bar_says_what_changes():  # BR-SCR-20
    other = dict(today=False, date="2030-03-05")
    bar = render.weather_bar
    assert bar(_day(**other), None) == ""
    assert bar(_rainy(_day(**other), {16, 17, 18}), None) == "Rain from 4pm"
    assert bar(_rainy(_day(**other), set(range(0, 14))), None) == "Rain until 2pm"
    assert bar(_rainy(_day(**other), set(range(24))), None) == ""  # rain all day: the icon says it
    assert bar(_rainy(_day(**other), {16}, mm=0.2), None) == ""  # drizzle only shades the graph
    stormy = _rainy(_day(**other), {17}, mm=3, condition="lightning-rainy")
    assert bar(_rainy(stormy, {17, 12}, mm=3, condition="lightning-rainy"), None) == "Storms from 12pm"
    cool = _day(**other)
    cool["hourly"] = [dict(h, temp=30 if int(h["time"][11:13]) < 15 else 20) for h in cool["hourly"]]
    assert bar(cool, None) == "Drops to 20° at 3pm"
    both = _rainy(cool, {18})
    assert bar(both, None) == "Rain from 6pm"  # rain before a cool change
    # On today it looks from now on: rain this morning is past.
    today = _rainy(_day(), {9, 10})
    assert bar(today, NOW) == ""
    assert bar(_rainy(_day(), {18}), NOW) == "Rain from 6pm"


def test_black_bar_drawn_and_graph_moves(monkeypatch):  # BR-SCR-20
    drawn = _spy(monkeypatch)
    img = render.render_day(_rainy(_day(today=False, date="2030-03-05"), {16, 17}), now=NOW)
    assert "Rain from 4pm" in drawn
    assert img.getpixel((render.RIGHT + 5, render.BAR_TOP + render.BAR_H // 2)) == 0
    plain = render.render_day(_day(today=False, date="2030-03-05"), now=NOW)
    assert plain.getpixel((render.RIGHT + 5, render.BAR_TOP + render.BAR_H // 2)) == 255
    with_bar = render.now_label_box(_day(), NOW, 26, render.BAR_TOP + render.BAR_H + 14)
    assert with_bar is None or with_bar[1] >= render.BAR_TOP + render.BAR_H  # the graph starts under the bar


def test_electricity_screen(monkeypatch):  # BR-SCR-21
    drawn = _spy(monkeypatch)
    img = render.render_power({"use_kw": 1.234, "solar_kw": 4.0, "battery_pct": 86.4, "car_plugged": True,
                               "car_charging": True, "car_kw": 7.2}, now=NOW)
    assert img.size == (800, 480) and set(img.tobytes()) <= {0, 255}
    assert "House electricity" in drawn and "At 3:30pm" in drawn
    assert "1.2 kW" in drawn and "4.0 kW" in drawn and "86%" in drawn and "Charging, 7.2 kW" in drawn
    drawn.clear()
    render.render_power({"car_plugged": False, "car_charging": False}, now=NOW)
    assert "Not plugged in" in drawn and drawn.count("–") == 3  # nothing chosen: a dash each
    drawn.clear()
    render.render_power({}, now=NOW)
    assert drawn.count("–") == 4
