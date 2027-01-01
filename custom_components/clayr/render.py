"""The e-paper screen's picture of one day (BR-SCR-*), in plain Python and Pillow.

`render_day` turns one day from `model.build_days` into an 800x480 picture for a 7.5"
black-and-white e-paper screen (ESPHome drives it in black and white only): every pixel
is black or white and text isn't anti-aliased. Nothing here reads Home Assistant; the
integration hands in the day and the time.

The picture (BR-SCR-01): the week along the top (BR-SCR-12); on the left the weekday and the
date, the day's events (BR-SCR-05), a line, and the coming days' events (BR-SCR-14); on the
right the weather (BR-SCR-19), a black bar when the weather will change (BR-SCR-20), the day's
temperatures (BR-SCR-03) and the next reminders (BR-SCR-11). Text is DejaVu Sans (fonts/),
with Pillow's own font if it can't be loaded.
"""

from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache
import io
from itertools import pairwise
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 800, 480
BLACK, WHITE = 0, 255

# ---- layout. Sizes are given as designed and drawn at FONT_SCALE of that.
FONT_SCALE = 0.92
MARGIN = 20
TILE_TOP, TILE_BOTTOM, TILE_PAD = 10, 70, 10
# Left: the day and its events.
LEFT, LEFT_END = 20, 392
WEEKDAY_SIZE, WEEKDAY_BASE = 40, 121
DATE_SIZE, DATE_BASE = 22, 148
EVENT_SIZE, TIME_SIZE, ROW = 26, 19, 36
FIRST_EVENT_BASE = 190
TIME_COL = 94           # from the left edge to an event's name
MAX_DAY_ROWS = 4
COMING_ROW, BETWEEN_DAYS = 34, 10
LIST_BOTTOM = 462       # the lowest a coming row's baseline may sit
# Right: the weather and the reminders.
RIGHT, RIGHT_END = 440, 780
ICON_SIZE, ICON_TOP = 62, 93
TOP_SIZE, TOP_BASE, NOTE_SIZE = 52, 142, 20
BAR_TOP, BAR_H, BAR_SIZE = 172, 36, 24
GRAPH_BOTTOM = 440
REMINDER_SIZE, REMINDER_WHO_SIZE, REMINDER_ROW = 22, 18, 32
LAST_REMINDER_BASE = 459
MAX_REMINDERS = 2

_FONT_DIR = Path(__file__).parent / "fonts"
_WEIGHTS = {"regular": "DejaVuSans.ttf", "bold": "DejaVuSans-Bold.ttf"}


@lru_cache(maxsize=48)
def _font(size: int, weight: str = "regular") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """DejaVu Sans at `size` as designed (drawn at FONT_SCALE of it); Pillow's own font if
    it can't be loaded (BR-SCR-01)."""
    px = round(size * FONT_SCALE)
    try:
        return ImageFont.truetype(str(_FONT_DIR / _WEIGHTS[weight]), px)
    except (OSError, KeyError):
        return _fallback(px)


@lru_cache(maxsize=16)
def _fallback(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except (TypeError, ImportError, OSError):
        return ImageFont.load_default()


def _fit(draw: ImageDraw.ImageDraw, text: str, font, width: float) -> str:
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


def degrees(value: float) -> str:
    """27°, −2° (a true minus sign)."""
    n = round(value)
    return f"−{-n}°" if n < 0 else f"{n}°"


def _cap(font) -> float:
    """The height of a capital letter above the baseline."""
    box = font.getbbox("H", anchor="ls")
    return -box[1]


def _text(draw: ImageDraw.ImageDraw, x: float, base: float, text: str, font, anchor: str = "ls",
          fill: int = BLACK) -> None:
    """Text on a baseline; anchor "rs" puts its right end at x."""
    draw.text((x, base), text, font=font, fill=fill, anchor=anchor)


def _beside(draw: ImageDraw.ImageDraw, x: float, row_base: float, row_font, text: str, font,
            anchor: str = "ls", fill: int = BLACK) -> None:
    """Smaller text centred on a row: its capitals' middle on the row's capitals' middle."""
    base = row_base - _cap(row_font) / 2 + _cap(font) / 2
    _text(draw, x, base, text, font, anchor, fill)


# ---------------------------------------------------------------- the weather (BR-SCR-19, -20)
def temperature_range(day: dict[str, Any]) -> tuple[float | None, float | None]:
    """BR-SCR-19: the day's top and bottom temperature: the forecast's high and low or what the
    hours reached (recorded or forecast), whichever goes further. The headline, the tile and
    the graph all use these."""
    weather = day.get("weather") or {}
    temps = [float(h["temp"]) for h in day.get("hourly") or [] if h.get("temp") is not None]
    highs = temps + ([float(weather["high"])] if weather.get("high") is not None else [])
    lows = temps + ([float(weather["low"])] if weather.get("low") is not None else [])
    return (max(highs) if highs else None, min(lows) if lows else None)


BAR_FROM, BAR_UNTIL = 6, 22     # the black bar looks at 6am to 10pm
RAIN_MM = 0.5                   # an hour with this much rain or more counts as rain
COOL_CHANGE = 8.0               # a drop of this many degrees within two hours
_STORMS = ("lightning", "lightning-rainy")


def _hour_at(h: int) -> str:
    return _clock(datetime(2000, 1, 1, h % 24))


def weather_bar(day: dict[str, Any], now: datetime | None) -> str:
    """BR-SCR-20: one line about a change in the weather you wouldn't guess by looking out, or ""."""
    hours = []
    for h in day.get("hourly") or []:
        hour = datetime.fromisoformat(h["time"]).hour
        if BAR_FROM <= hour < BAR_UNTIL:
            hours.append((hour, h.get("rain_mm"), h.get("condition"), h.get("temp"), bool(h.get("past"))))
    if not hours:
        return ""
    start = max(BAR_FROM, now.hour) if now is not None else BAR_FROM
    ahead = [h for h in hours if h[0] >= start and not (now is not None and h[4] and h[0] < now.hour)]
    if not ahead:
        return ""
    # Storms first.
    storms = [h for h in ahead if h[2] in _STORMS]
    if storms:
        return f"Storms from {_hour_at(storms[0][0])}"
    # Then rain coming or clearing; rain all the way through says nothing the icon doesn't.
    wet = [(h[1] or 0) >= RAIN_MM for h in ahead]
    if any(wet) and not all(wet):
        if not wet[0]:
            return f"Rain from {_hour_at(ahead[wet.index(True)][0])}"
        last = max(i for i, w in enumerate(wet) if w)
        if not any(wet[last + 1:]) and last + 1 < len(ahead):
            return f"Rain until {_hour_at(ahead[last + 1][0])}"
    # Then a cool change.
    temps = [(h[0], h[3]) for h in ahead if h[3] is not None]
    for i, (hour, temp) in enumerate(temps):
        later = [(h2, t2) for h2, t2 in temps[i + 1:] if h2 - hour <= 2]
        if later:
            h2, t2 = min(later, key=lambda p: p[1])
            if temp - t2 >= COOL_CHANGE:
                return f"Drops to {degrees(t2)} at {_hour_at(h2)}"
    return ""


# ---------------------------------------------------------------- weather drawings
_RAINY = ("rainy", "pouring", "lightning-rainy", "snowy", "snowy-rainy", "hail")


def _icon(condition: str | None, size: int, ink: int = BLACK, paper: int = WHITE) -> Image.Image | None:
    """A drawing of the condition on a 24-unit grid, drawn large and scaled down to `size`,
    then made black and white (BR-SCR-12, BR-SCR-19). None for no condition."""
    c = condition or ""
    if not c:
        return None
    k = 16  # pixels per unit while drawing
    im = Image.new("L", (24 * k, 24 * k), paper)
    d = ImageDraw.Draw(im)
    w = int(1.9 * k)

    def p(x: float, y: float) -> tuple[float, float]:
        return (x * k, y * k)

    def sun(cx: float, cy: float, r: float) -> None:
        d.ellipse([*p(cx - r, cy - r), *p(cx + r, cy + r)], outline=ink, width=w)
        for i in range(8):
            a = i * math.pi / 4
            d.line([p(cx + math.cos(a) * (r + 1.8), cy + math.sin(a) * (r + 1.8)),
                    p(cx + math.cos(a) * (r + 4), cy + math.sin(a) * (r + 4))], fill=ink, width=w)

    def cloud(dx: float = 0, dy: float = 0, gap: bool = True) -> None:
        def blob(g: float, fill: int) -> None:
            for x, y, r in ((9, 16.5, 4), (14, 13, 5), (18, 17, 3.5)):
                d.ellipse([*p(x + dx - r - g, y + dy - r - g), *p(x + dx + r + g, y + dy + r + g)], fill=fill)
            d.rectangle([*p(9 + dx, 14 + dy - g), *p(18 + dx, 20.5 + dy + g)], fill=fill)
        if gap:
            blob(1.6, paper)
        blob(0, ink)
        blob(-1.9, paper)

    def moon(cx: float, cy: float, r: float) -> None:
        d.ellipse([*p(cx - r, cy - r), *p(cx + r, cy + r)], fill=ink)
        d.ellipse([*p(cx - r + 3.2, cy - r - 1.6), *p(cx + r + 2.2, cy + r - 2.6)], fill=paper)

    if c == "sunny":
        sun(12, 12, 5)
    elif c == "clear-night":
        moon(12, 12, 7)
    elif c == "partlycloudy":
        sun(9, 9, 4)
        cloud()
    elif c == "cloudy":
        cloud(-1.5, -3, gap=False)
    elif c in _RAINY:
        cloud(-1.5, -5, gap=False)
        for i, x in enumerate((8, 12.5, 17)):
            if c == "snowy" or (c == "snowy-rainy" and i == 1):
                d.ellipse([*p(x - 1.1, 20 - 1.1), *p(x + 1.1, 20 + 1.1)], fill=ink)
            elif c == "hail":
                d.ellipse([*p(x - 1.7, 20 - 1.7), *p(x + 1.7, 20 + 1.7)], outline=ink, width=int(w * 0.7))
            elif c == "lightning-rainy" and i == 1:
                continue
            else:
                d.line([p(x, 17.5), p(x - 1.3, 21.5)], fill=ink, width=w)
        if c == "lightning-rainy":
            d.line([p(13, 16), p(11, 19.5), p(14, 19.5), p(12, 23)], fill=ink, width=w)
    elif c == "lightning":
        cloud(-1.5, -5, gap=False)
        d.line([p(13, 15.5), p(10.5, 19.5), p(14, 19.5), p(11.5, 23.5)], fill=ink, width=w)
    elif c == "fog":
        for y, x0, x1 in ((7, 3, 21), (12, 5, 19), (17, 3, 21)):
            d.line([p(x0, y), p(x1, y)], fill=ink, width=w)
    elif c in ("windy", "windy-variant"):
        for y, x1, r in ((8, 15, 2.5), (13, 19, 2.5), (18, 12, 2)):
            d.line([p(2, y), p(x1, y)], fill=ink, width=w)
            d.arc([*p(x1 - r, y - 2 * r), *p(x1 + r, y)], 270, 180, fill=ink, width=w)
    else:  # exceptional and anything new
        d.polygon([p(12, 3), p(22, 20.5), p(2, 20.5)], outline=ink, width=w)
        d.line([p(12, 9), p(12, 14.5)], fill=ink, width=w)
        d.ellipse([*p(11, 16.5), *p(13, 18.5)], fill=ink)
    small = im.resize((size, size), Image.LANCZOS)
    cut = (ink + paper) / 2
    return small.point(lambda v: ink if (v < cut) == (ink < paper) else paper)


def _paste_icon(img: Image.Image, condition: str | None, xy: tuple[int, int], size: int,
                ink: int = BLACK, paper: int = WHITE) -> bool:
    icon = _icon(condition, size, ink, paper)
    if icon is None:
        return False
    img.paste(icon, xy)
    return True


def _bell(size: int, ink: int = BLACK, paper: int = WHITE) -> Image.Image:
    """BR-SCR-11: a bell, drawn large and scaled down."""
    k = 16
    im = Image.new("L", (24 * k, 24 * k), paper)
    d = ImageDraw.Draw(im)
    w = int(2 * k)
    pts = [(5, 17), (6.5, 14.5), (6.5, 10)]
    pts += [(12 + 5.5 * math.cos(a), 10 + 5.5 * math.sin(a)) for a in [math.pi + i * math.pi / 24 for i in range(25)]]
    pts += [(17.5, 14.5), (19, 17)]
    path = [(x * k, y * k) for x, y in pts]
    d.line([*path, path[0], path[1]], fill=ink, width=w, joint="curve")
    d.line([(12 * k, 2.6 * k), (12 * k, 4.6 * k)], fill=ink, width=w)
    d.pieslice((9.4 * k, 17 * k, 14.6 * k, 22 * k), 0, 180, fill=ink)
    small = im.resize((size, size), Image.LANCZOS)
    return small.point(lambda v: ink if v < 128 else paper)


# ---------------------------------------------------------------- the week (BR-SCR-12)
def _tiles(img: Image.Image, draw: ImageDraw.ImageDraw, week: list[dict[str, Any]], shown: str) -> None:
    if not week:
        return
    width = (WIDTH - 2 * MARGIN) / len(week)
    name_f, temp_f = _font(18, "bold"), _font(20)
    for i, d in enumerate(week):
        x = MARGIN + i * width
        on = d["date"] == shown
        ink, paper = (WHITE, BLACK) if on else (BLACK, WHITE)
        if on:
            draw.rounded_rectangle((x, TILE_TOP, x + width - 8, TILE_BOTTOM), radius=8, fill=BLACK)
        px = x + TILE_PAD
        when = date.fromisoformat(d["date"])
        draw.text((px, TILE_TOP + 5), f"{when.strftime('%a')} {when.day}", font=name_f, fill=ink)
        top, _ = temperature_range(d)
        weather = d.get("weather") or {}
        if _paste_icon(img, weather.get("condition"), (int(px) - 2, TILE_TOP + 28), 28, ink, paper):
            if top is not None:
                draw.text((px + 32, TILE_TOP + 30), degrees(top), font=temp_f, fill=ink)
        else:
            draw.text((px, TILE_TOP + 30), degrees(top) if top is not None else "–", font=temp_f, fill=ink)


# ---------------------------------------------------------------- the events (BR-SCR-05, -14)
def _all_day(ev: dict[str, Any]) -> bool:
    return bool(ev.get("all_day") or not ev.get("start"))


def _sorted_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """All-day events first, then timed ones by start."""
    return sorted(events, key=lambda ev: (not _all_day(ev), ev.get("start") or ""))


def _when(ev: dict[str, Any]) -> str:
    return "" if _all_day(ev) else _clock(datetime.fromisoformat(ev["start"]))


def coming_days(day: dict[str, Any], week: list[dict[str, Any]]) -> list[tuple[date, list[dict[str, Any]]]]:
    """BR-SCR-14: the days after the one shown that have events, each with its events, an event
    listed once, on its first day."""
    out = []
    for d in week:
        if d["date"] > day["date"]:
            events = [ev for ev in d.get("events") or [] if not ev.get("continues")]
            if events:
                out.append((date.fromisoformat(d["date"]), _sorted_events(events)))
    return out


def _date_line(draw: ImageDraw.ImageDraw, day: date, font, width: float) -> str:
    """"30 September", or "30 Sep" when the month doesn't fit."""
    text = f"{day.day} {day.strftime('%B')}"
    return text if draw.textlength(text, font=font) <= width else f"{day.day} {day.strftime('%b')}"


def _left_half(draw: ImageDraw.ImageDraw, day: dict[str, Any], now: datetime, week: list[dict[str, Any]]) -> None:
    x, end = LEFT, LEFT_END
    the_day = date.fromisoformat(day["date"])
    weekday_f = _font(WEEKDAY_SIZE, "bold")
    _text(draw, x, WEEKDAY_BASE, _fit(draw, the_day.strftime("%A"), weekday_f, end - x), weekday_f)
    date_f = _font(DATE_SIZE)
    _text(draw, x, DATE_BASE, _date_line(draw, the_day, date_f, end - x), date_f)
    event_f, bold_f = _font(EVENT_SIZE), _font(EVENT_SIZE, "bold")
    time_f, all_day_f = _font(TIME_SIZE, "bold"), _font(TIME_SIZE)

    # The day shown (BR-SCR-05): a time column, then the name; four rows at most.
    y = FIRST_EVENT_BASE
    events = _sorted_events(day.get("events") or [])
    if not events:
        _text(draw, x, y, "Nothing on today" if day.get("today") else "Nothing on", event_f)
        y += ROW
    shown = events if len(events) <= MAX_DAY_ROWS else events[:MAX_DAY_ROWS - 1]
    for ev in shown:
        when = _when(ev)
        _beside(draw, x, y, event_f, when or "all day", time_f if when else all_day_f)
        title = _fit(draw, ev["title"], event_f, end - x - TIME_COL)
        _text(draw, x + TIME_COL, y, title, event_f)
        end_at = datetime.fromisoformat(ev["end"]) if ev.get("end") else None
        if day.get("today") and not _all_day(ev) and end_at and end_at <= now:  # ended: struck through
            mid = y - _cap(event_f) / 2
            draw.line((x + TIME_COL, mid, x + TIME_COL + draw.textlength(title, font=event_f), mid),
                      fill=BLACK, width=2)
        y += ROW
    if len(shown) < len(events):
        _text(draw, x + TIME_COL, y, f"+{len(events) - len(shown)} more", event_f)
        y += ROW

    # A line, then the coming days (BR-SCR-14): bold day, the name, the time small at the right.
    later = coming_days(day, week)
    if not later:
        return
    y -= ROW // 2
    draw.line((x, y, end, y), fill=BLACK, width=1)
    y += ROW
    rows = []
    for i, (d, evs) in enumerate(later):
        if i:
            y += BETWEEN_DAYS
        for n, ev in enumerate(evs):
            rows.append((y, d.strftime("%a") if n == 0 else "", ev))
            y += COMING_ROW
    if rows[-1][0] > LIST_BOTTOM:
        keep = [r for r in rows if r[0] <= LIST_BOTTOM]
        while keep and keep[-1][0] + COMING_ROW > LIST_BOTTOM:
            keep.pop()
        more_at = keep[-1][0] + COMING_ROW if keep else rows[0][0]
        more = len(rows) - len(keep)
        rows = keep
    else:
        more = 0
    for base, label, ev in rows:
        if label:
            _text(draw, x, base, label, bold_f)
        when = _when(ev)
        ww = draw.textlength(when, font=time_f) + 12 if when else 0
        _text(draw, x + TIME_COL, base, _fit(draw, ev["title"], event_f, end - x - TIME_COL - ww), event_f)
        if when:
            _beside(draw, end, base, event_f, when, time_f, anchor="rs")
    if more:
        _text(draw, x, more_at, f"+{more} more", event_f)


# ---------------------------------------------------------------- the graph (BR-SCR-03)
def _hours(day: dict[str, Any]) -> list[tuple[float, float, bool]]:
    points = []
    for h in day.get("hourly") or []:
        if h.get("temp") is None:
            continue
        t = datetime.fromisoformat(h["time"])
        points.append((t.hour + t.minute / 60, float(h["temp"]), bool(h.get("past"))))
    return sorted(points)


def _hits(box: tuple[float, float, float, float], path: list[tuple[float, float]]) -> bool:
    """Whether the path passes through the box."""
    x0, y0, x1, y1 = box
    for a, b in pairwise(path):
        steps = max(1, int(math.dist(a, b) / 2))
        for i in range(steps + 1):
            px, py = a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps
            if x0 <= px <= x1 and y0 <= py <= y1:
                return True
    return False


def _label_place(dot: tuple[float, float], tw: float, th: float, path: list[tuple[float, float]],
                 area: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """The nearest spot to the dot, within `area`, where a tw x th label clears the line (with
    room for its width) and the dot; below-left of the dot when that's clear."""
    dx, dy = dot
    best, best_d = None, None
    for oy in range(-80, 81, 4):
        for ox in range(-160, 161, 4):
            cx, cy = dx + ox - tw / 2, dy + oy - th / 2
            box = (cx - 4, cy - 2, cx + tw + 4, cy + th + 2)
            if box[0] < area[0] or box[2] > area[2] or box[1] < area[1] or box[3] > area[3]:
                continue
            if box[0] - 8 <= dx <= box[2] + 8 and box[1] - 8 <= dy <= box[3] + 8:
                continue
            if _hits((box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3), path):
                continue
            dist = math.hypot(ox + tw / 2 - 6, oy - 26)  # prefer just below, ending at the dot
            if best_d is None or dist < best_d:
                best, best_d = box, dist
    if best is None:  # nowhere clear: just below the dot
        cx = max(area[0] + 4, min(dx - tw / 2, area[2] - tw - 4))
        best = (cx - 4, dy + 12, cx + tw + 4, dy + 14 + th)
    return best


def now_label_box(day: dict[str, Any], now: datetime, now_temp: float | None,
                  top: float | None = None, bottom: float = GRAPH_BOTTOM) -> tuple[float, ...] | None:
    """Where _graph puts "Now 26°", for tests: x0, y0, x1, y1."""
    probe = ImageDraw.Draw(Image.new("L", (WIDTH, HEIGHT), WHITE))
    return _graph(probe, day, now, now_temp, BAR_TOP if top is None else top, bottom)


def _graph(draw: ImageDraw.ImageDraw, day: dict[str, Any], now: datetime | None, now_temp: float | None,
           top: float, bottom: float) -> tuple[float, ...] | None:
    """BR-SCR-03: the whole day's temperature, midnight to midnight, with only time labels:
    a thin line for the hours gone, a thick one for the hours ahead, the hours with rain shaded under
    the line, and on today a dot at now with "Now 26°", kept clear of the line. Returns where
    that label went."""
    x0, x1, y0, y1 = RIGHT, RIGHT_END, top, bottom
    points = _hours(day)
    if not points:
        return None
    lo, hi = min(p[1] for p in points), max(p[1] for p in points)
    span = max(hi - lo, 1.0)

    def xy(hour: float, temp: float) -> tuple[float, float]:
        return (x0 + (x1 - x0) * hour / 24, y1 - 6 - (temp - lo) / span * (y1 - y0 - 12))

    label = _font(16)
    for hour, name in ((0, "12am"), (6, "6am"), (12, "12pm"), (18, "6pm")):
        lx = x0 + (x1 - x0) * hour / 24
        draw.text((max(x0, lx - draw.textlength(name, font=label) / 2), y1 + 8), name, font=label, fill=BLACK)

    for h in day.get("hourly") or []:  # rain: hatched under the line through each hour with any
        if (h.get("rain_mm") or 0) > 0 and h.get("temp") is not None:
            hour = datetime.fromisoformat(h["time"]).hour
            for gx in range(int(xy(hour, 0)[0]), int(xy(hour + 1, 0)[0]), 5):
                gy = _line_y(points, (gx - x0) / (x1 - x0) * 24, xy)
                if gy is not None:
                    draw.line((gx, gy + 4, gx, y1), fill=BLACK, width=1)

    if now is None:
        if len(points) > 1:
            draw.line([xy(h, t) for h, t, _ in points], fill=BLACK, width=4, joint="curve")
        return None
    hour_now = now.hour + now.minute / 60
    before = [(h, t) for h, t, _ in points if h <= hour_now]
    after = [(h, t) for h, t, _ in points if h > hour_now]
    if before and after:
        (h0, t0), (h1, t1) = before[-1], after[0]
        t_now = t0 + (t1 - t0) * (hour_now - h0) / (h1 - h0)
    else:
        t_now = before[-1][1] if before else after[0][1]
    dot = xy(hour_now, t_now)
    past = [xy(h, t) for h, t in before] + [dot]
    ahead = [dot] + [xy(h, t) for h, t in after]
    if len(past) > 1:
        draw.line(past, fill=BLACK, width=1)
    if len(ahead) > 1:
        draw.line(ahead, fill=BLACK, width=4, joint="curve")
    draw.ellipse((dot[0] - 6, dot[1] - 6, dot[0] + 6, dot[1] + 6), fill=BLACK)
    text = f"Now {degrees(now_temp if now_temp is not None else t_now)}"
    font = _font(18, "bold")
    tw, th = draw.textlength(text, font=font), 20
    box = _label_place(dot, tw, th, past + ahead, (x0, y0 - 6, x1, y1 - 2))
    draw.text((box[0] + 4, box[1] + 2), text, font=font, fill=BLACK)
    return box


def _line_y(points, hour, xy) -> float | None:
    """The line's height at `hour`, between the hours either side."""
    for (h0, t0, _), (h1, t1, _) in pairwise(points):
        if h0 <= hour <= h1 and h1 > h0:
            return xy(hour, t0 + (t1 - t0) * (hour - h0) / (h1 - h0))[1]
    return None


def _right_half(img: Image.Image, draw: ImageDraw.ImageDraw, day: dict[str, Any], now: datetime,
                now_info: dict[str, Any], reminders: list[dict[str, Any]]) -> None:
    x, end = RIGHT, RIGHT_END
    weather = day.get("weather")
    top, low = temperature_range(day)
    today = bool(day.get("today"))
    if weather or top is not None:
        tx = x
        if weather and _paste_icon(img, weather.get("condition"), (x - 5, ICON_TOP), ICON_SIZE):
            tx = x + ICON_SIZE + 8
        if top is not None:
            big = _font(TOP_SIZE, "bold")
            _text(draw, tx, TOP_BASE, degrees(top), big)
            nx = tx + draw.textlength(degrees(top), font=big) + 10
            note = _font(NOTE_SIZE)
            _text(draw, nx, TOP_BASE - 25, "top", note)
            if low is not None:
                _text(draw, nx, TOP_BASE, f"low {degrees(low)}", note)
    else:
        _text(draw, x, TOP_BASE - 10, "No forecast", _font(32, "bold"))

    bar = weather_bar(day, now if today else None)
    graph_top = BAR_TOP
    if bar:
        draw.rounded_rectangle((x, BAR_TOP, end, BAR_TOP + BAR_H), radius=8, fill=BLACK)
        font = _font(BAR_SIZE, "bold")
        base = BAR_TOP + BAR_H / 2 + _cap(font) / 2  # centred in the bar
        _text(draw, x + 12, base, _fit(draw, bar, font, end - x - 24), font, fill=WHITE)
        graph_top = BAR_TOP + BAR_H + 14

    shown = reminders[:MAX_REMINDERS]
    graph_bottom = GRAPH_BOTTOM if not shown else 392 - REMINDER_ROW * len(shown)
    _graph(draw, day, now if today else None, now_info.get("outside") if today else None, graph_top, graph_bottom)

    # The next reminders (BR-SCR-11), under a line, with a bell.
    if shown:
        y = LAST_REMINDER_BASE - REMINDER_ROW * (len(shown) - 1)
        draw.line((x, y - 36, end, y - 36), fill=BLACK, width=1)
        img.paste(_bell(28), (x - 2, int(y + REMINDER_ROW / 2 * (len(shown) - 1) - 22)))
        task_f, who_f = _font(REMINDER_SIZE), _font(REMINDER_WHO_SIZE)
        for r in shown:
            who = r.get("who") or ""
            ww = draw.textlength(who, font=who_f) + 8 if who else 0
            _text(draw, x + 36, y, _fit(draw, r["name"], task_f, end - x - 36 - ww), task_f)
            if who:
                _beside(draw, end, y, task_f, who, who_f, anchor="rs")
            y += REMINDER_ROW


# ---------------------------------------------------------------- the picture
def render_day(
    day: dict[str, Any],
    *,
    now: datetime,
    week: list[dict[str, Any]] | None = None,
    reminders: list[dict[str, Any]] | None = None,
    now_info: dict[str, Any] | None = None,
) -> Image.Image:
    """The day as an 800x480 black-and-white image (BR-SCR-01, BR-SCR-02)."""
    img = Image.new("L", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"  # no anti-aliasing: the screen has no greys
    _tiles(img, draw, week or [], day["date"])
    _left_half(draw, day, now, week or [])
    _right_half(img, draw, day, now, now_info or {}, reminders or [])
    return img.point(lambda v: BLACK if v < 128 else WHITE)


# ---------------------------------------------------------------- the electricity screen (BR-SCR-21)
def _kw(value: float | None) -> str:
    return "–" if value is None else f"{value:.1f} kW"


def render_power(energy: dict[str, Any], *, now: datetime) -> Image.Image:
    """BR-SCR-21: the house's electricity now, for the green button. A plain placeholder
    until its layout is settled: everything it draws is in this one function."""
    img = Image.new("L", (WIDTH, HEIGHT), WHITE)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"
    title, note, name_f, value_f = _font(40, "bold"), _font(22), _font(28), _font(28, "bold")
    _text(draw, LEFT, WEEKDAY_BASE, "House electricity", title)
    _text(draw, LEFT, DATE_BASE, f"At {_clock(now)}", note)
    if energy.get("car_charging"):
        car = f"Charging, {_kw(energy.get('car_kw'))}" if energy.get("car_kw") is not None else "Charging"
    elif energy.get("car_plugged") is None:
        car = "–"
    else:
        car = "Plugged in" if energy["car_plugged"] else "Not plugged in"
    battery = energy.get("battery_pct")
    rows = [("Using", _kw(energy.get("use_kw"))), ("Solar", _kw(energy.get("solar_kw"))),
            ("Home battery", "–" if battery is None else f"{round(battery)}%"), ("Car", car)]
    y = FIRST_EVENT_BASE + 20
    for name, value in rows:
        _text(draw, LEFT, y, name, name_f)
        _text(draw, LEFT + 260, y, value, value_f)
        y += 56
    return img.point(lambda v: BLACK if v < 128 else WHITE)


def png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()
