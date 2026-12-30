"""The e-paper screen's picture of one day (BR-SCR-*), in plain Python and Pillow.

`render_day` turns one day from `model.build_days` into an 800x480 picture for a 7.5"
black-and-white e-paper screen (ESPHome drives it in black and white only): every pixel
is black or white, text isn't anti-aliased, and what would be light grey is drawn as a
dotted pattern. Nothing here reads Home Assistant; the integration hands in the day and
the time.
"""

from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache
import io
from typing import Any

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 800, 480
# Drawing levels. DARK ends up black, LIGHT every other pixel and FAINT one pixel in four (BR-SCR-02).
BLACK, DARK, LIGHT, FAINT, WHITE = 0, 85, 170, 230, 255

_FOOTER_H = 26
_LEFT_W = 235
_PAD = 14


@lru_cache(maxsize=8)
def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Pillow's own font (no file to ship); a small bitmap font where FreeType is missing."""
    try:
        return ImageFont.load_default(size=size)
    except (TypeError, ImportError, OSError):
        return ImageFont.load_default()


def _fit(draw: ImageDraw.ImageDraw, text: str, font, width: int) -> str:
    """Cut `text` with an ellipsis so it fits `width` pixels."""
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def _clock(moment: datetime) -> str:
    """3:05pm, 9am."""
    hour = moment.hour % 12 or 12
    suffix = "am" if moment.hour < 12 else "pm"
    return f"{hour}{suffix}" if moment.minute == 0 else f"{hour}:{moment.minute:02d}{suffix}"


def _day_title(day: date, today: date) -> str:
    title = f"{day.strftime('%A')} {day.day} {day.strftime('%B')}"
    offset = (day - today).days
    if offset == 0:
        return f"Today, {title}"
    if offset == 1:
        return f"Tomorrow, {title}"
    return title


def _weather_line(weather: dict[str, Any] | None) -> str:
    if not weather:
        return "No forecast"
    parts = []
    if weather.get("condition"):
        parts.append(str(weather["condition"]).replace("-", " ").replace("partlycloudy", "partly cloudy").capitalize())
    hi, lo = weather.get("high"), weather.get("low")
    if hi is not None and lo is not None:
        parts.append(f"{round(hi)}° / {round(lo)}°")
    elif hi is not None:
        parts.append(f"high {round(hi)}°")
    rain = weather.get("rain_mm")
    chance = weather.get("rain_chance")
    if rain:
        parts.append(f"{rain:g} mm rain")
    elif chance:
        parts.append(f"{round(chance)}% chance of rain")
    else:
        parts.append("no rain")
    return " · ".join(parts)


def _graph(draw: ImageDraw.ImageDraw, hours: list[dict[str, Any]], box: tuple[int, int, int, int],
           now: datetime | None) -> None:
    """BR-SCR-03: the whole day's temperature, recorded hours dotted, the forecast solid."""
    x0, y0, x1, y1 = box
    small = _font(11)
    points = []
    for h in hours:
        if h.get("temp") is None:
            continue
        t = datetime.fromisoformat(h["time"])
        points.append((t.hour + t.minute / 60, float(h["temp"]), bool(h.get("past"))))
    plot_top, plot_bottom = y0 + 14, y1 - 14
    if not points:
        draw.text((x0, y0 + 20), "No hourly forecast", font=small, fill=DARK)
        return
    lo = min(p[1] for p in points)
    hi = max(p[1] for p in points)
    span = max(hi - lo, 1.0)

    def xy(hour: float, temp: float) -> tuple[float, float]:
        return (x0 + (x1 - x0) * hour / 24, plot_bottom - (plot_bottom - plot_top) * (temp - lo) / span)

    if now is not None:
        nx = x0 + (x1 - x0) * (now.hour + now.minute / 60) / 24
        draw.line((nx, plot_top - 2, nx, plot_bottom + 2), fill=BLACK, width=1)
    every = [xy(h, t) for h, t, _ in points]
    if len(every) > 1:
        draw.polygon([(every[0][0], plot_bottom), *every, (every[-1][0], plot_bottom)], fill=FAINT)
    draw.line((x0, plot_bottom, x1, plot_bottom), fill=BLACK)
    past = [xy(h, t) for h, t, p in points if p]
    future = [xy(h, t) for h, t, p in points if not p]
    if past and future:
        past.append(future[0])
    if len(past) > 1:
        draw.line(past, fill=LIGHT, width=3)
    if len(future) > 1:
        draw.line(future, fill=BLACK, width=3)
    for label_hour in (0, 6, 12, 18):
        lx = x0 + (x1 - x0) * label_hour / 24
        draw.text((lx, plot_bottom + 1), {0: "12am", 6: "6am", 12: "12pm", 18: "6pm"}[label_hour],
                  font=small, fill=DARK)
    # High and low beside where they fall.
    hi_pt = max(points, key=lambda p: p[1])
    lo_pt = min(points, key=lambda p: p[1])
    hx, hy = xy(hi_pt[0], hi_pt[1])
    draw.text((min(hx, x1 - 26), hy - 13), f"{round(hi_pt[1])}°", font=small, fill=BLACK)
    lx, ly = xy(lo_pt[0], lo_pt[1])
    draw.text((max(lx - 30, x0), ly - 12), f"{round(lo_pt[1])}°", font=small, fill=BLACK)


def _icon(draw: ImageDraw.ImageDraw, x: int, y: int, kind: str) -> None:
    """Small 14x14 line icons for the section headings."""
    if kind == "calendar":
        draw.rounded_rectangle((x, y + 2, x + 13, y + 14), radius=2, outline=BLACK, width=1)
        draw.rectangle((x, y + 2, x + 13, y + 5), fill=BLACK)
        draw.line((x + 3, y, x + 3, y + 3), fill=BLACK, width=2)
        draw.line((x + 10, y, x + 10, y + 3), fill=BLACK, width=2)
        for dx, dy in ((3, 8), (7, 8), (11, 8), (3, 11), (7, 11)):
            draw.point((x + dx, y + dy), fill=BLACK)
    elif kind == "person":
        draw.ellipse((x + 4, y, x + 10, y + 6), fill=BLACK)
        draw.chord((x + 1, y + 7, x + 13, y + 19), 180, 360, fill=BLACK)
    elif kind == "bell":
        draw.chord((x + 2, y + 1, x + 12, y + 13), 180, 360, fill=BLACK)
        draw.rectangle((x + 2, y + 7, x + 12, y + 10), fill=BLACK)
        draw.line((x, y + 11, x + 14, y + 11), fill=BLACK, width=2)
        draw.ellipse((x + 5, y + 12, x + 9, y + 15), fill=BLACK)
    elif kind == "bolt":
        draw.polygon(((x + 8, y), (x + 2, y + 8), (x + 7, y + 8), (x + 5, y + 15), (x + 12, y + 6),
                      (x + 7, y + 6)), fill=BLACK)
    elif kind == "snow":
        cx, cy = x + 7, y + 8
        for dx, dy in ((0, 7), (6, 3.5), (6, -3.5)):
            draw.line((cx - dx, cy - dy, cx + dx, cy + dy), fill=BLACK, width=2)
    elif kind == "clock":
        draw.ellipse((x, y + 1, x + 14, y + 15), outline=BLACK, width=2)
        draw.line((x + 7, y + 4, x + 7, y + 8, x + 10, y + 10), fill=BLACK, width=2)


def _heading(draw: ImageDraw.ImageDraw, x: int, y: int, text: str, icon: str | None = None,
             font=None) -> None:
    """A section heading: an icon and the name in bold."""
    font = font or _font(16)
    if icon:
        _icon(draw, x, y + 2, icon)
        x += 20
    _bold(draw, (x, y), text, font)


def _bold(draw: ImageDraw.ImageDraw, xy: tuple[float, float], text: str, font) -> None:
    """Bold from the one font: the text drawn twice, a pixel apart."""
    draw.text(xy, text, font=font, fill=BLACK)
    draw.text((xy[0] + 1, xy[1]), text, font=font, fill=BLACK)


def _panel(draw: ImageDraw.ImageDraw, box: tuple[float, float, float, float]) -> None:
    draw.rounded_rectangle(box, radius=8, outline=BLACK, width=1)


def _job_label(job: dict[str, Any]) -> str:
    name = job["name"]
    if job.get("stage_name") and job.get("stage_count"):
        name += f": {job['stage_name']} ({job.get('stage_number')}/{job['stage_count']})"
    return name


def _bullet(draw: ImageDraw.ImageDraw, x: int, y: int, job: dict[str, Any], ink: int = BLACK) -> None:
    """BR-SCR-04: a circle for a routine job, a square for the rest; filled when overdue,
    half filled when in progress, open otherwise."""
    box = (x, y + 4, x + 9, y + 13)
    shape = draw.ellipse if job.get("routine") else draw.rectangle
    if job.get("overdue"):
        shape(box, fill=ink)
    elif job.get("status") == "in_progress":
        shape(box, outline=ink, width=1)
        draw.rectangle((x, y + 9, x + 9, y + 13), fill=ink) if not job.get("routine") else \
            draw.chord(box, 0, 180, fill=ink)
    else:
        shape(box, outline=ink, width=1)


def screen_sections(day: dict[str, Any]) -> list[dict[str, Any]]:
    """BR-SCR-04: each person's section, its jobs in screen order. Anyone's jobs aren't shown.

    Within a section: routine jobs first, then overdue ones, then the rest, each in the
    day's own order (BR-JOB-06).
    """
    people = []
    for group in (day.get("jobs") or {}).get("groups") or []:
        if group["person"] is None:
            continue
        jobs = [j for room in group["rooms"] for j in room["jobs"]]
        ordered = [j for _, j in sorted(enumerate(jobs), key=lambda p: (not p[1].get("routine"),
                                                                         not p[1].get("overdue"), p[0]))]
        people.append({"name": group["name"], "person": group["person"], "count": len(ordered), "jobs": ordered})
    return people


def render_day(
    day: dict[str, Any],
    *,
    now: datetime,
    week: list[dict[str, Any]] | None = None,
    reminders: list[dict[str, Any]] | None = None,
    now_info: dict[str, Any] | None = None,
    title: str = "Clayr",
    battery: int | None = None,
    select: int | None = None,
) -> Image.Image:
    """The day as an 800x480 black-and-white image (BR-SCR-01)."""
    return _draw(day, now, week or [], reminders, now_info or {}, title, battery, select)[0]


def shown_jobs(
    day: dict[str, Any],
    *,
    now: datetime,
    week: list[dict[str, Any]] | None = None,
    reminders: list[dict[str, Any]] | None = None,
    now_info: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """BR-SCR-09: the jobs the picture shows, in the order the highlight moves through them.
    Give it what the picture was drawn from, since the other sections decide how many fit."""
    return _draw(day, now, week or [], reminders, now_info or {}, "Clayr", None, None)[1]


def _short_date(day: date) -> str:
    return f"{day.strftime('%a')} {day.day} {day.strftime('%b')}"


def _due_text(r: dict[str, Any]) -> str:
    """BR-SCR-11: "today", "tomorrow", "Fri 2 Jan (in 3 days)", "was due Mon 28 Dec"."""
    due = date.fromisoformat(r["next_due"])
    if r["days"] < 0:
        return f"was due {_short_date(due)}"
    if r["days"] == 0:
        return "due today"
    if r["days"] == 1:
        return "due tomorrow"
    return f"due {_short_date(due)} (in {r['days']} days)"


def _people_jobs(day: dict[str, Any]) -> list[dict[str, Any]]:
    return [j for g in (day.get("jobs") or {}).get("groups") or [] if g["person"]
            for r in g["rooms"] for j in r["jobs"]]


def _weather_icon(draw: ImageDraw.ImageDraw, x: int, y: int, condition: str | None,
                  ink: int = BLACK, paper: int = WHITE) -> None:
    """A 20x16 black-and-white drawing of the condition (BR-SCR-12)."""
    c = condition or ""

    def sun(cx, cy, r):
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=ink, width=2)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0), (-0.7, -0.7), (0.7, 0.7), (-0.7, 0.7), (0.7, -0.7)):
            draw.line((cx + dx * (r + 2), cy + dy * (r + 2), cx + dx * (r + 4), cy + dy * (r + 4)), fill=ink)

    def cloud(cx, cy):
        for box in ((cx - 9, cy - 1, cx - 1, cy + 6), (cx - 5, cy - 6, cx + 4, cy + 3), (cx, cy - 2, cx + 9, cy + 6)):
            draw.ellipse(box, outline=ink, fill=paper, width=1)
        draw.rectangle((cx - 6, cy + 1, cx + 6, cy + 5), fill=paper)
        draw.line((cx - 6, cy + 6, cx + 6, cy + 6), fill=ink)

    if c == "sunny":
        sun(x + 10, y + 8, 4)
    elif c == "clear-night":
        draw.ellipse((x + 4, y + 2, x + 16, y + 14), fill=ink)
        draw.ellipse((x + 8, y, x + 19, y + 11), fill=paper)
    elif c == "partlycloudy":
        sun(x + 7, y + 6, 3)
        cloud(x + 12, y + 9)
    elif c in ("rainy", "pouring", "lightning-rainy", "snowy", "snowy-rainy", "hail"):
        cloud(x + 10, y + 6)
        for dx in (4, 9, 14):
            if c.startswith("snowy"):
                draw.point((x + dx, y + 15), fill=ink)
            else:
                draw.line((x + dx, y + 13, x + dx - 1, y + 16), fill=ink)
    elif c in ("lightning",):
        cloud(x + 10, y + 6)
        draw.line((x + 10, y + 12, x + 8, y + 15, x + 12, y + 15, x + 10, y + 18), fill=ink)
    elif c in ("fog", "windy", "windy-variant"):
        for dy in (4, 8, 12):
            draw.line((x + 2, y + dy, x + 18, y + dy), fill=ink)
    elif c:
        cloud(x + 10, y + 8)


def _week_strip(draw, week: list[dict[str, Any]], shown: str, y0: int, height: int) -> None:
    """BR-SCR-12: the 7 days as tiles across the top, as the card's week strip, with the day
    shown white on black."""
    small, mid = _font(13), _font(15)
    n = max(len(week), 1)
    gap = 4
    tile_w = (WIDTH - 2 * 6 - gap * (n - 1)) / n
    for i, d in enumerate(week):
        x0 = int(6 + i * (tile_w + gap))
        x1 = int(x0 + tile_w)
        on = d["date"] == shown
        ink, paper = (WHITE, BLACK) if on else (BLACK, WHITE)
        if on:
            draw.rounded_rectangle((x0, y0, x1, y0 + height), radius=7, fill=BLACK)
        else:
            draw.rounded_rectangle((x0, y0, x1, y0 + height), radius=7, outline=BLACK, width=1)
        when = date.fromisoformat(d["date"])
        draw.text((x0 + 6, y0 + 4), "Today" if d.get("today") else when.strftime("%a"), font=mid, fill=ink)
        num = str(when.day)
        draw.text((x1 - 6 - draw.textlength(num, font=mid), y0 + 4), num, font=mid, fill=ink)
        w = d.get("weather") or {}
        _weather_icon(draw, x0 + 6, y0 + 24, w.get("condition"), ink, paper)
        if w.get("high") is not None:
            draw.text((x0 + 30, y0 + 25), f"{round(w['high'])}°", font=mid, fill=ink)
        jobs = _people_jobs(d)
        late = sum(1 for j in jobs if j.get("overdue"))
        marks = []
        if d.get("events"):
            ne = len(d["events"])
            marks.append(f"{ne} event{'s' if ne != 1 else ''}")
        if jobs:
            marks.append(f"{len(jobs)} job{'s' if len(jobs) != 1 else ''}")
        line = " · ".join(marks) or "Nothing"
        draw.text((x0 + 6, y0 + 46), _fit(draw, line, small, int(tile_w) - 10), font=small, fill=ink)
        if late:
            sq = (x1 - 14, y0 + 28, x1 - 6, y0 + 36)
            draw.rectangle(sq, fill=ink)


def _now_line(info: dict[str, Any]) -> str:
    """BR-SCR-13: "Now 30° outside, 27° inside"."""
    parts = []
    if info.get("outside") is not None:
        parts.append(f"{round(info['outside'])}° outside")
    if info.get("inside") is not None:
        parts.append(f"{round(info['inside'])}° inside")
    return ("Now " + ", ".join(parts)) if parts else ""


def _kw(value: float) -> str:
    return f"{value:.1f} kW"


def energy_line(e: dict[str, Any]) -> str:
    """BR-SCR-15: "Using 0.2 kW · Solar 3.6 kW · Battery 22% · Car charging 7.2 kW"."""
    return " · ".join(energy_parts(e))


def energy_parts(e: dict[str, Any]) -> list[str]:
    parts = []
    if e.get("use_kw") is not None:
        parts.append(f"Using {_kw(e['use_kw'])}")
    if e.get("solar_kw") is not None:
        parts.append(f"Solar {_kw(max(e['solar_kw'], 0.0))}")
    if e.get("battery_pct") is not None:
        parts.append(f"Battery {round(e['battery_pct'])}%")
    if e.get("car_charging"):
        parts.append("Car charging" + (f" {_kw(e['car_kw'])}" if e.get("car_kw") else ""))
    elif e.get("car_plugged"):
        parts.append("Car plugged in, not charging")
    elif e.get("car_plugged") is False or e.get("car_charging") is False:
        parts.append("Car not plugged in")
    return parts


def air_con_lines(ac: dict[str, Any]) -> tuple[str, list[tuple[dict[str, Any], str, str]], list[str]]:
    """BR-SCR-16: the status line; per zone its name and "26.7° · set 23°"; and the flags."""
    if ac.get("mode") and ac["mode"].casefold() != "off":
        if ac.get("running"):
            status = f"{ac['mode']} · running"
        elif ac.get("calling"):
            status = f"{ac['mode']} · idle"
        else:
            status = f"{ac['mode']} · idle, no zone calling"
    elif ac.get("mode"):
        status = "Off"
    else:
        status = "Running" if ac.get("running") else "Idle" if ac.get("running") is False else ""
    zones = []
    for z in ac.get("zones") or []:
        temps = []
        if z.get("temperature") is not None:
            temps.append(f"{z['temperature']:.1f}°")
        if z.get("target") is not None:
            temps.append(f"set {z['target']:g}°")
        zones.append((z, z["name"], " · ".join(temps)))
    zs = ac.get("zones") or []

    def which(test) -> str:
        names = [z["name"] for z in zs if test(z)]
        return "all zones" if len(names) == len(zs) and len(zs) > 1 else ", ".join(names)

    flags = []
    if any(z.get("thermostat") is False for z in zs):
        flags.append(f"Thermostat off: {which(lambda z: z.get('thermostat') is False)}")
    if any(z.get("offline") for z in zs):
        flags.append(f"Sensor offline: {which(lambda z: z.get('offline'))}")
    flags += [label for key, label in (("pause", "Price spike pause"), ("smart_off", "Smart control off"),
                                       ("guard", "Supply guard on")) if ac.get(key)]
    return status, zones, flags


def _draw(day, now, week, reminders, now_info, title, battery, select):
    img = Image.new("L", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"  # no anti-aliasing: the screen has no greys
    mid24, body, small = _font(24), _font(16), _font(13)
    today = now.date()
    the_day = date.fromisoformat(day["date"])
    shown: list[dict[str, Any]] = []
    people = screen_sections(day)

    def job_row(job, x, y, width, font, height) -> None:
        """One job, highlighted (white on black) when it's the selected one (BR-SCR-09)."""
        selected = select is not None and len(shown) == select
        shown.append(job)
        fill = BLACK
        if selected:
            draw.rectangle((x - 3, y, x + width, y + height - 1), fill=BLACK)
            fill = WHITE
        _bullet(draw, x, y + (height - 17) // 2, job, fill)
        draw.text((x + 15, y + (1 if font is body else 2)), _fit(draw, _job_label(job), font, width - 17),
                  font=font, fill=fill)

    # ---- top: the week as tiles (BR-SCR-12), then the day, its weather and its temperatures
    strip_h = 64 if week else 0
    if week:
        _week_strip(draw, week, day["date"], 4, strip_h)
    y0 = strip_h + 10 if week else 10
    _bold(draw, (_PAD, y0), _fit(draw, _day_title(the_day, today), mid24, 450), mid24)
    now_text = _now_line(now_info) if day.get("today") else ""
    line2 = " · ".join(t for t in (now_text, _weather_line(day.get("weather"))) if t)
    draw.text((_PAD, y0 + 30), _fit(draw, line2, body, 450), font=body, fill=BLACK)
    header_bottom = y0 + 56
    _graph(draw, day.get("hourly") or [], (480, y0 - 4, WIDTH - _PAD, header_bottom - 2),
           now if day.get("today") else None)

    top, bottom = header_bottom + 10, HEIGHT - _FOOTER_H - 8
    line_h = 21
    job_h, job_font = 18, _font(14)  # BR-SCR-04: jobs in a smaller size

    col_w = (WIDTH - _LEFT_W - 3 * _PAD) // 2
    cols = [_LEFT_W + _PAD, _LEFT_W + 2 * _PAD + col_w]
    jobs_bottom = bottom

    # ---- right, at the bottom: energy now (BR-SCR-15)
    parts = energy_parts(now_info.get("energy") or {}) if day.get("today") else []
    if parts:
        rows_e = (len(parts) + 1) // 2
        y = bottom - 24 - 20 * rows_e + 2
        jobs_bottom = y - 16
        _panel(draw, (cols[0] - 8, y - 6, WIDTH - 6, bottom + 2))
        _heading(draw, cols[0], y - 1, "Energy", "bolt")
        y += 24
        cell = (WIDTH - _PAD - cols[0]) // 2
        for n_p, part in enumerate(parts):
            draw.text((cols[0] + (n_p % 2) * cell, y + (n_p // 2) * 20), _fit(draw, part, body, cell - 8),
                      font=body, fill=BLACK)

    # ---- right, above that: jobs with reminders and when they're due (BR-SCR-11)
    if reminders is not None:
        rows = reminders[:4] if len(reminders) <= 4 else reminders[:3]
        height = 24 + 18 * max(1, len(rows) + (len(reminders) > 4))
        y = jobs_bottom - height + 2
        _panel(draw, (cols[0] - 8, y - 6, WIDTH - 6, jobs_bottom + 2))
        jobs_bottom = y - 16
        _heading(draw, cols[0], y - 1, "Reminders", "bell")
        y += 24
        if not reminders:
            draw.text((cols[0] + 15, y + 2), "No reminders coming up", font=small, fill=DARK)
        for r in rows:
            _bullet(draw, cols[0], y, {"overdue": r["overdue"]})
            when = _due_text(r)
            ww = draw.textlength(when, font=small)
            draw.text((WIDTH - _PAD - ww, y + 2), when, font=small, fill=BLACK)
            draw.text((cols[0] + 15, y + 1), _fit(draw, r["name"], body, WIDTH - _PAD - ww - cols[0] - 30),
                      font=body, fill=BLACK)
            y += 18
        if len(reminders) > 4:
            draw.text((cols[0] + 15, y + 2), f"+{len(reminders) - 3} more", font=small, fill=DARK)

    # ---- right: a column for each person (BR-SCR-04)
    col, y = 0, top
    hidden = 0

    def room_for(height: int) -> bool:
        nonlocal col, y
        if y + height <= jobs_bottom:
            return True
        if col == 0:
            col, y = 1, top
            return True
        return False

    if not people:
        draw.text((cols[0], y), "No jobs", font=body, fill=DARK)
    for i, section in enumerate(people):
        if i == 1 and len(people) == 2:
            col, y = 1, top  # two people: one column each
        if not room_for(24 + job_h):
            hidden += len(section["jobs"])
            continue
        _heading(draw, cols[col], y, f"{section['name']} ({section['count']})", "person")
        y += 24
        if not section["jobs"]:
            draw.text((cols[col], y), "Nothing today", font=job_font, fill=DARK)
            y += job_h
        for job in section["jobs"]:
            if not room_for(job_h):
                hidden += 1
                continue
            job_row(job, cols[col], y, col_w, job_font, job_h)
            y += job_h
        y += 6
    if hidden:
        draw.text((cols[1] + 15, jobs_bottom - 16), f"+{hidden} more", font=small, fill=DARK)

    # ---- left, bottom: the air con (BR-SCR-16)
    events_bottom = bottom
    ac = now_info.get("air_con") if day.get("today") else None
    if ac:
        status, zone_lines, flags = air_con_lines(ac)
        rows = bool(status) + len(zone_lines[:4]) + len(flags[:3])
        y = bottom - 24 - 18 * rows + 2
        events_bottom = y - 16
        width = _LEFT_W - 2 * _PAD
        _panel(draw, (6, y - 6, _LEFT_W - 6, bottom + 2))
        _heading(draw, _PAD, y - 1, "Air con", "snow")
        y += 24
        if status:
            draw.text((_PAD, y + 1), _fit(draw, status, small, width), font=small, fill=BLACK)
            y += 18
        for z, name, temps in zone_lines[:4]:
            box = (_PAD, y + 4, _PAD + 8, y + 12)
            if z.get("open"):
                draw.ellipse(box, fill=BLACK)
            else:
                draw.ellipse(box, outline=BLACK)
            tw = draw.textlength(temps, font=small)
            draw.text((_LEFT_W - _PAD - tw, y + 1), temps, font=small, fill=BLACK)
            draw.text((_PAD + 14, y + 1), _fit(draw, name, small, int(width - 20 - tw)), font=small, fill=BLACK)
            y += 18
        for flag in flags[:3]:
            draw.text((_PAD, y + 1), _fit(draw, flag, small, width), font=small, fill=BLACK)
            y += 18

    # ---- left: the day's events and to-dos (BR-SCR-05)
    y = top
    _heading(draw, _PAD, y, "Events", "calendar")
    y += 24
    events = day.get("events") or []
    if not events:
        draw.text((_PAD, y), "Nothing on", font=body, fill=DARK)
        y += line_h
    for n_ev, ev in enumerate(events):
        if y + 2 * line_h > events_bottom and n_ev < len(events) - 1:
            draw.text((_PAD, y), f"+{len(events) - n_ev} more", font=small, fill=DARK)
            y += line_h
            break
        if ev.get("all_day"):
            when, past = "All day", False
        else:
            start = datetime.fromisoformat(ev["start"]) if ev.get("start") else None
            end = datetime.fromisoformat(ev["end"]) if ev.get("end") else None
            when = _clock(start) if start else ""
            past = bool(day.get("today") and end and end <= now)
        draw.text((_PAD, y), when, font=small, fill=BLACK)
        title_text = _fit(draw, ev["title"], body, _LEFT_W - 62 - _PAD)
        draw.text((_PAD + 62, y - 2), title_text, font=body, fill=LIGHT if past else BLACK)
        y += line_h
    todos = day.get("todos") or []
    if todos and y + 24 + line_h <= events_bottom:
        y += 6
        _heading(draw, _PAD, y, "To-dos")
        y += 24
        for n_td, t in enumerate(todos):
            if y + 2 * line_h > events_bottom and n_td < len(todos) - 1:
                draw.text((_PAD, y), f"+{len(todos) - n_td} more", font=small, fill=DARK)
                break
            draw.text((_PAD, y), "late" if t.get("overdue") else "", font=small, fill=BLACK)
            draw.text((_PAD + 36, y - 2), _fit(draw, t["title"], body, _LEFT_W - 36 - _PAD), font=body, fill=BLACK)
            y += line_h
    # ---- left: the rest of the week's events (BR-SCR-14)
    later = []
    for d in week:
        if d["date"] > day["date"]:
            for ev in d.get("events") or []:
                if not ev.get("continues"):
                    later.append((date.fromisoformat(d["date"]), ev))
    if later and y + 30 + 18 <= events_bottom:
        y += 8
        _heading(draw, _PAD, y, "Later this week", "clock")
        y += 24
        for n_l, (when, ev) in enumerate(later):
            if y + 2 * 18 > events_bottom and n_l < len(later) - 1:
                draw.text((_PAD, y), f"+{len(later) - n_l} more", font=small, fill=DARK)
                break
            label = f"{when.strftime('%a')} {when.day}"
            if not ev.get("all_day") and ev.get("start"):
                label += " " + _clock(datetime.fromisoformat(ev["start"]))
            draw.text((_PAD, y + 1), label, font=small, fill=BLACK)
            lw = max(54, int(draw.textlength(label, font=small)) + 6)
            draw.text((_PAD + lw, y), _fit(draw, ev["title"], body, _LEFT_W - _PAD - lw - _PAD), font=body,
                      fill=BLACK)
            y += 19
    _panel(draw, (6, top - 6, _LEFT_W - 6, events_bottom + 2))
    _panel(draw, (cols[0] - 8, top - 6, WIDTH - 6, jobs_bottom + 2))

    # ---- footer
    foot = f"{title} · updated {_clock(now)}"
    draw.text((_PAD, HEIGHT - _FOOTER_H + 5), foot, font=small, fill=DARK)
    x = WIDTH - _PAD
    for label, sample in (("in progress", {"status": "in_progress"}), ("overdue", {"overdue": True}),
                          ("routine", {"routine": True})):
        x -= draw.textlength(label, font=small)
        draw.text((x, HEIGHT - _FOOTER_H + 5), label, font=small, fill=DARK)
        x -= 15
        _bullet(draw, x, HEIGHT - _FOOTER_H + 2, sample)
        x -= 18
    if battery is not None:
        text = f"battery {battery}%"
        draw.text((x - draw.textlength(text, font=small), HEIGHT - _FOOTER_H + 5), text, font=small, fill=DARK)
    return _black_and_white(img), shown


def _black_and_white(img: Image.Image) -> Image.Image:
    """BR-SCR-02: every pixel black or white; light grey becomes every other pixel and the
    faintest grey one pixel in four."""
    solid = img.point(lambda v: BLACK if v < 128 else WHITE)
    grey = img.point(lambda v: 255 if 128 <= v < 213 else 0)
    faint = img.point(lambda v: 255 if 213 <= v < 250 else 0)
    out = Image.composite(_checker(), solid, grey)
    return Image.composite(_sparse(), out, faint)


@lru_cache(maxsize=1)
def _sparse() -> Image.Image:
    out = Image.new("L", (WIDTH, HEIGHT), WHITE)
    tile = Image.new("L", (4, 4), WHITE)
    tile.putpixel((0, 0), BLACK)
    tile.putpixel((2, 2), BLACK)
    for x in range(0, WIDTH, 4):
        for y in range(0, HEIGHT, 4):
            out.paste(tile, (x, y))
    return out


@lru_cache(maxsize=1)
def _checker() -> Image.Image:
    tile = Image.new("L", (2, 2), WHITE)
    tile.putpixel((0, 0), BLACK)
    tile.putpixel((1, 1), BLACK)
    out = Image.new("L", (WIDTH, HEIGHT), WHITE)
    for x in range(0, WIDTH, tile.width):
        for y in range(0, HEIGHT, tile.height):
            out.paste(tile, (x, y))
    return out


def png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()
