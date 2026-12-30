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
        {"name": "Sam", "person": "person.sam", "count": 1, "rooms": [{"room": None, "jobs": [_job("Water plants")]}]},
        {"name": "Anyone", "person": None, "count": 2, "rooms": [{"room": None, "jobs": [
            _job("Towels", routine=True, overdue=True),
            _job("Shopping", status="in_progress", stage_name="Put away", stage_number=3, stage_count=3)]}]},
    ]
    return day


def test_sections_put_routines_first_then_overdue():  # BR-SCR-04
    people, anyone = render.screen_sections(_two_people_day())
    assert [s["name"] for s in people] == ["Alex", "Sam"]
    assert [j["name"] for j in people[0]["jobs"]] == ["Bins", "Dust", "Mop"]
    assert anyone["name"] == "Anyone" and [j["name"] for j in anyone["jobs"]] == ["Towels", "Shopping"]


def test_jobs_show_by_person_and_overflow_says_how_many_more(monkeypatch):  # BR-SCR-04
    drawn = []
    real = render.ImageDraw.ImageDraw.text

    def spy(self, xy, text, *args, **kwargs):
        drawn.append((xy, text))
        return real(self, xy, text, *args, **kwargs)

    monkeypatch.setattr(render.ImageDraw.ImageDraw, "text", spy)
    render.render_day(_two_people_day(), now=NOW)
    texts = [t for _, t in drawn]
    assert "Alex (3)" in texts and "Sam (1)" in texts and "Anyone (2)" in texts
    assert "Shopping: Put away (3/3)" in texts
    x_of = {t: xy[0] for xy, t in drawn}
    assert x_of["Sam (1)"] > x_of["Alex (3)"]  # a column each
    assert not any(t.endswith("more") for t in texts)
    drawn.clear()
    render.render_day(_day([_job(f"Job {i}") for i in range(60)]), now=NOW)
    texts = [t for _, t in drawn]
    assert "Job 0" in texts
    assert any(t.startswith("+") and t.endswith("more") for t in texts)


def test_highlight_and_the_jobs_it_moves_through():  # BR-SCR-09
    day = _two_people_day()
    order = [j["name"] for j in render.shown_jobs(day, now=NOW)]
    assert order == ["Bins", "Dust", "Mop", "Water plants", "Towels", "Shopping"]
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
    assert "Nothing on" in drawn and "No jobs today" in drawn


def test_esphome_config_pages_days_and_follows_the_screen_sensor():  # BR-SCR-10
    from pathlib import Path

    text = (Path(__file__).parent.parent / "esphome" / "clayr-screen.yaml").read_text()
    assert "entity_id: sensor.clayr_screen" in text
    assert '"?day="' in text
    for pin in ("GPIO3", "GPIO4", "GPIO5"):  # the three buttons
        assert f"number: {pin}" in text
    assert "model: 7.50inv2" in text and "type: BINARY" in text
    assert "!secret clayr_screen_url" in text  # the key stays in the owner's secrets
