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
# Drawing levels. DARK ends up black and LIGHT a dotted pattern (BR-SCR-02).
BLACK, DARK, LIGHT, WHITE = 0, 85, 170, 255

_HEADER_H = 92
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
    draw.line((x0, plot_bottom, x1, plot_bottom), fill=LIGHT)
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
    upcoming: list[dict[str, Any]] | None = None,
    reminders: list[dict[str, Any]] | None = None,
    title: str = "Clayr",
    battery: int | None = None,
    select: int | None = None,
) -> Image.Image:
    """The day as an 800x480 black-and-white image (BR-SCR-01)."""
    return _draw(day, now, upcoming or [], reminders, title, battery, select)[0]


def shown_jobs(day: dict[str, Any], *, now: datetime, reminders: list[dict[str, Any]] | None = None
               ) -> list[dict[str, Any]]:
    """BR-SCR-09: the jobs the picture shows, in the order the highlight moves through them."""
    return _draw(day, now, [], reminders, "Clayr", None, None)[1]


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


def _draw(day, now, upcoming, reminders, title, battery, select):
    img = Image.new("L", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"  # no anti-aliasing: the screen has no greys
    big, mid, body, small = _font(28), _font(17), _font(16), _font(13)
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

    # ---- header: the day, its weather and (on today) the whole day's temperatures
    draw.text((_PAD, 10), _fit(draw, _day_title(the_day, today), big, 450), font=big, fill=BLACK)
    draw.text((_PAD, 50), _fit(draw, _weather_line(day.get("weather")), mid, 450), font=mid, fill=BLACK)
    n_jobs = sum(len(p["jobs"]) for p in people)
    n_late = sum(1 for p in people for j in p["jobs"] if j.get("overdue"))
    counts = f"{n_jobs} jobs, {n_late} overdue" if n_jobs else "No jobs"
    draw.text((_PAD, 72), counts, font=small, fill=DARK)
    _graph(draw, day.get("hourly") or [], (480, 8, WIDTH - _PAD, _HEADER_H - 2),
           now if day.get("today") else None)
    draw.line((0, _HEADER_H, WIDTH, _HEADER_H), fill=BLACK, width=2)

    top, bottom = _HEADER_H + 10, HEIGHT - _FOOTER_H - 6
    line_h = 21

    # ---- right, bottom: jobs with reminders and when they're due (BR-SCR-11)
    col_w = (WIDTH - _LEFT_W - 3 * _PAD) // 2
    cols = [_LEFT_W + _PAD, _LEFT_W + 2 * _PAD + col_w]
    jobs_bottom = bottom
    if reminders is not None:
        rows = reminders[:4] if len(reminders) <= 4 else reminders[:3]
        height = 24 + 18 * max(1, len(rows) + (len(reminders) > 4))
        y = bottom - height
        jobs_bottom = y - 8
        draw.line((cols[0], y - 4, WIDTH - _PAD, y - 4), fill=LIGHT)
        draw.text((cols[0], y), "Reminders", font=mid, fill=BLACK)
        y += 24
        if not reminders:
            draw.text((cols[0] + 15, y + 2), "No jobs with a reminder", font=small, fill=DARK)
        for r in rows:
            _bullet(draw, cols[0], y, {"overdue": r["days"] < 0})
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
        draw.text((cols[0], y), "No jobs today", font=body, fill=DARK)
    for i, section in enumerate(people):
        if i == 1 and len(people) == 2:
            col, y = 1, top  # two people: one column each
        if not room_for(24 + line_h):
            hidden += len(section["jobs"])
            continue
        draw.text((cols[col], y), f"{section['name']} ({section['count']})", font=mid, fill=BLACK)
        y += 25
        if not section["jobs"]:
            draw.text((cols[col], y), "Nothing today", font=body, fill=DARK)
            y += line_h
        for job in section["jobs"]:
            if not room_for(line_h):
                hidden += 1
                continue
            job_row(job, cols[col], y, col_w, body, line_h)
            y += line_h
        y += 8
    if hidden:
        draw.text((cols[1] + 15, jobs_bottom - 16), f"+{hidden} more", font=small, fill=DARK)

    # ---- left, bottom: the next few days at a glance (BR-SCR-12)
    left_w = _LEFT_W - 2 * _PAD
    events_bottom = bottom
    if upcoming:
        y = bottom - 24 - 36 * len(upcoming[:3]) + 4
        events_bottom = y - 8
        draw.line((_PAD, y - 4, _LEFT_W - _PAD, y - 4), fill=LIGHT)
        draw.text((_PAD, y), "Next few days", font=mid, fill=BLACK)
        y += 24
        for d in upcoming[:3]:
            when = date.fromisoformat(d["date"])
            w = d.get("weather") or {}
            line1 = _short_date(when)
            if w.get("high") is not None:
                line1 += f"  {round(w['high'])}°"
                if w.get("low") is not None:
                    line1 += f"/{round(w['low'])}°"
            if (w.get("rain_mm") or 0) >= 1:
                line1 += f"  {round(w['rain_mm'])} mm rain"
            draw.text((_PAD, y), _fit(draw, line1, body, left_w), font=body, fill=BLACK)
            evs = d.get("events") or []
            n = sum(1 for g in (d.get("jobs") or {}).get("groups") or [] if g["person"]
                    for r in g["rooms"] for j in r["jobs"])
            bits = []
            if evs:
                first = evs[0]
                start = "" if first.get("all_day") or not first.get("start") else \
                    _clock(datetime.fromisoformat(first["start"])) + " "
                bits.append(start + first["title"] + (f" +{len(evs) - 1}" if len(evs) > 1 else ""))
            else:
                bits.append("No events")
            bits.append(f"{n} job{'s' if n != 1 else ''}")
            draw.text((_PAD + 10, y + 18), _fit(draw, " · ".join(bits), small, left_w - 10), font=small, fill=BLACK)
            y += 36

    # ---- left: the day's events and to-dos (BR-SCR-05)
    y = top
    draw.text((_PAD, y), "Events", font=mid, fill=BLACK)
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
        draw.text((_PAD, y), "To-dos", font=mid, fill=BLACK)
        y += 24
        for n_td, t in enumerate(todos):
            if y + 2 * line_h > events_bottom and n_td < len(todos) - 1:
                draw.text((_PAD, y), f"+{len(todos) - n_td} more", font=small, fill=DARK)
                break
            draw.text((_PAD, y), "late" if t.get("overdue") else "", font=small, fill=BLACK)
            draw.text((_PAD + 36, y - 2), _fit(draw, t["title"], body, _LEFT_W - 36 - _PAD), font=body, fill=BLACK)
            y += line_h
    draw.line((_LEFT_W, _HEADER_H + 8, _LEFT_W, bottom), fill=LIGHT, width=1)

    # ---- footer
    draw.line((0, HEIGHT - _FOOTER_H, WIDTH, HEIGHT - _FOOTER_H), fill=LIGHT)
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
    """BR-SCR-02: every pixel black or white; light grey becomes every other pixel."""
    solid = img.point(lambda v: BLACK if v < 128 else WHITE)
    grey = img.point(lambda v: 255 if 128 <= v < 213 else 0)
    return Image.composite(_checker(), solid, grey)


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
