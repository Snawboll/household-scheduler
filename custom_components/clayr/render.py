"""The e-paper screen's picture of one day (BR-SCR-*), in plain Python and Pillow.

`render_day` turns one day from `model.build_days` into an 800x480 picture for a 7.5"
black-and-white e-paper screen (ESPHome drives it in black and white only): every pixel
is black or white and text isn't anti-aliased. Nothing here reads Home Assistant; the
integration hands in the day and the time.

The picture (BR-SCR-01): the week along the top (BR-SCR-12) over one rule; on the left the
weekday, the date, the day's events (BR-SCR-05), the coming days' events (BR-SCR-14) and the
reminders (BR-SCR-11); on the right the weather (BR-SCR-19) and the day's temperatures
(BR-SCR-03). Text is Inter (fonts/), with Pillow's own font if it can't be loaded.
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

# ---- layout
MARGIN = 20
LEFT_END = 390          # the left column's right edge
RIGHT = 430             # the right column's left edge
RIGHT_END = WIDTH - MARGIN
TILE_TOP, TILE_BOTTOM, TILE_PAD = 10, 70, 10
RULE_Y = 84
ROW = 34                # one line in the left column's lists
DATE_COL = 90           # from a coming day's date to its event's name
LIST_BOTTOM = HEIGHT - 10
GRAPH_TOP, GRAPH_BOTTOM = 318, 440

_FONT_DIR = Path(__file__).parent / "fonts"
_WEIGHTS = {"medium": "Inter-Medium.otf", "semibold": "Inter-SemiBold.otf", "bold": "Inter-Bold.otf",
            "display": "InterDisplay-Bold.otf"}


@lru_cache(maxsize=48)
def _font(size: int, weight: str = "medium") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Inter at `size` px; Pillow's own font if Inter can't be loaded (BR-SCR-01)."""
    try:
        return ImageFont.truetype(str(_FONT_DIR / _WEIGHTS[weight]), size)
    except (OSError, KeyError):
        return _fallback(size)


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


def _right(draw: ImageDraw.ImageDraw, x_end: float, y: float, text: str, font, fill: int = BLACK) -> None:
    draw.text((x_end - draw.textlength(text, font=font), y), text, font=font, fill=fill)


# ---------------------------------------------------------------- weather words (BR-SCR-19)
def temperature_range(day: dict[str, Any]) -> tuple[float | None, float | None]:
    """BR-SCR-19: the day's top and bottom temperature: the forecast's high and low or what the
    hours reached (recorded or forecast), whichever goes further. The headline, the tile and
    the graph all use these."""
    weather = day.get("weather") or {}
    temps = [float(h["temp"]) for h in day.get("hourly") or [] if h.get("temp") is not None]
    highs = temps + ([float(weather["high"])] if weather.get("high") is not None else [])
    lows = temps + ([float(weather["low"])] if weather.get("low") is not None else [])
    return (max(highs) if highs else None, min(lows) if lows else None)


_CONDITIONS = {
    "partlycloudy": "Partly cloudy", "clear-night": "Clear", "sunny": "Sunny", "cloudy": "Cloudy",
    "rainy": "Rain", "pouring": "Heavy rain", "lightning": "Storms", "lightning-rainy": "Storms and rain",
    "snowy": "Snow", "snowy-rainy": "Sleet", "hail": "Hail", "fog": "Fog", "windy": "Windy",
    "windy-variant": "Windy", "exceptional": "Wild weather",
}


def condition_line(day: dict[str, Any]) -> str:
    """BR-SCR-19: "Partly cloudy, low 17°"."""
    weather = day.get("weather") or {}
    c = weather.get("condition") or ""
    text = _CONDITIONS.get(c, c.replace("-", " ").capitalize())
    _, low = temperature_range(day)
    if low is None:
        return text
    return f"{text}, low {degrees(low)}" if text else f"Low {degrees(low)}"


RAIN_WORTH_MM = 0.2
RAIN_WORTH_CHANCE = 30


def rain_line(day: dict[str, Any]) -> str:
    """BR-SCR-19: rain in plain words, only when it's worth mentioning: "Light rain about 10pm",
    "Rain", "Heavy rain", "40% chance of rain"; "" otherwise."""
    weather = day.get("weather") or {}
    mm, chance = weather.get("rain_mm") or 0, weather.get("rain_chance") or 0
    if mm >= RAIN_WORTH_MM:
        words = "Light rain" if mm < 2 else "Rain" if mm < 10 else "Heavy rain"
        for h in day.get("hourly") or []:
            if not h.get("past") and (h.get("rain_mm") or 0) > 0:
                return f"{words} about {_clock(datetime.fromisoformat(h['time']))}"
        return words
    if chance >= RAIN_WORTH_CHANCE:
        return f"{round(chance)}% chance of rain"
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


# ---------------------------------------------------------------- the week (BR-SCR-12)
def _tiles(img: Image.Image, draw: ImageDraw.ImageDraw, week: list[dict[str, Any]], shown: str) -> None:
    if week:
        width = (WIDTH - 2 * MARGIN) / len(week)
        name_f, temp_f = _font(18, "semibold"), _font(20)
        for i, d in enumerate(week):
            x = MARGIN + i * width
            on = d["date"] == shown
            ink, paper = (WHITE, BLACK) if on else (BLACK, WHITE)
            if on:
                draw.rounded_rectangle((x, TILE_TOP, x + width - 8, TILE_BOTTOM), radius=8, fill=BLACK)
            px = x + TILE_PAD
            when = date.fromisoformat(d["date"])
            draw.text((px, TILE_TOP + 5), "Today" if d.get("today") else f"{when.strftime('%a')} {when.day}",
                      font=name_f, fill=ink)
            top, _ = temperature_range(d)
            weather = d.get("weather") or {}
            if _paste_icon(img, weather.get("condition"), (int(px) - 2, TILE_TOP + 28), 28, ink, paper):
                if top is not None:
                    draw.text((px + 32, TILE_TOP + 30), degrees(top), font=temp_f, fill=ink)
            else:
                draw.text((px, TILE_TOP + 30), degrees(top) if top is not None else "–", font=temp_f, fill=ink)
    draw.line((MARGIN, RULE_Y, WIDTH - MARGIN, RULE_Y), fill=BLACK, width=2)


# ---------------------------------------------------------------- the events (BR-SCR-05/11/14)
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


def due_text(r: dict[str, Any]) -> str:
    """BR-SCR-11: "Today", "Tomorrow", or the date it's (or was) due, "29 Jan"."""
    due = date.fromisoformat(r["next_due"])
    if r["days"] == 0:
        return "Today"
    if r["days"] == 1:
        return "Tomorrow"
    return f"{due.day} {due.strftime('%b')}"


MAX_REMINDERS = 3


def _shown_reminders(reminders: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    if len(reminders) <= MAX_REMINDERS:
        return reminders, 0
    return reminders[:MAX_REMINDERS - 1], len(reminders) - (MAX_REMINDERS - 1)


def _reminders_height(reminders: list[dict[str, Any]]) -> int:
    if not reminders:
        return 0
    shown, more = _shown_reminders(reminders)
    return 6 + 10 + ROW * (len(shown) + (1 if more else 0))


def _left(draw: ImageDraw.ImageDraw, day: dict[str, Any], now: datetime, week: list[dict[str, Any]],
          reminders: list[dict[str, Any]]) -> None:
    the_day = date.fromisoformat(day["date"])
    x, end = MARGIN, LEFT_END
    draw.text((x, 96), the_day.strftime("%A"), font=_font(50, "display"), fill=BLACK)
    draw.text((x, 156), f"{the_day.day} {the_day.strftime('%B')}", font=_font(24), fill=BLACK)
    y = 208
    bottom = LIST_BOTTOM - _reminders_height(reminders)
    title_f, time_f, date_f, name_f = _font(24, "semibold"), _font(20), _font(22, "bold"), _font(22)

    # The day shown (BR-SCR-05); an event that has ended, on today, is struck through.
    events = _sorted_events(day.get("events") or [])
    later = coming_days(day, week)
    if not events:
        draw.text((x, y), "Nothing on today" if day.get("today") else "Nothing on", font=title_f, fill=BLACK)
        y += 50
    else:
        limit = bottom - (16 + 12 + ROW if later else 0)  # room for the rule and one coming line
        for n, ev in enumerate(events):
            last = n == len(events) - 1
            if not last and y + 2 * ROW > limit:
                draw.text((x, y + 2), f"+{len(events) - n} more", font=time_f, fill=BLACK)
                y += ROW
                break
            when = _when(ev)
            ww = draw.textlength(when, font=time_f) + 12 if when else 0
            text = _fit(draw, ev["title"], title_f, end - x - ww)
            draw.text((x, y), text, font=title_f, fill=BLACK)
            if when:
                _right(draw, end, y + 3, when, time_f)
            end_at = datetime.fromisoformat(ev["end"]) if ev.get("end") else None
            if day.get("today") and not _all_day(ev) and end_at and end_at <= now:
                mid = y + 16
                draw.line((x, mid, x + draw.textlength(text, font=title_f), mid), fill=BLACK, width=2)
            y += ROW
        y += 16

    # The coming days (BR-SCR-14): the date once per day, the name, the time at the right.
    if later:
        draw.line((x, y, end, y), fill=BLACK, width=1)
        y += 12
        remaining = sum(len(evs) for _, evs in later)
        for d, evs in later:
            stop = False
            for n, ev in enumerate(evs):
                if y + ROW + (ROW if remaining > 1 else 0) > bottom:
                    stop = True
                    break
                if n == 0:
                    draw.text((x, y), f"{d.strftime('%a')} {d.day}", font=date_f, fill=BLACK)
                when = _when(ev)
                ww = draw.textlength(when, font=time_f) + 12 if when else 0
                draw.text((x + DATE_COL, y), _fit(draw, ev["title"], name_f, end - x - DATE_COL - ww),
                          font=name_f, fill=BLACK)
                if when:
                    _right(draw, end, y + 1, when, time_f)
                y += ROW
                remaining -= 1
            if stop:
                break
        if remaining:
            total = sum(len(evs) for _, evs in later)
            if remaining == total:
                draw.text((x, y + 1), f"{total} events coming up this week", font=time_f, fill=BLACK)
            else:
                draw.text((x + DATE_COL, y + 1), f"+{remaining} more", font=time_f, fill=BLACK)

    # Reminders (BR-SCR-11), hidden when there are none.
    if reminders:
        y = bottom + 6
        draw.line((x, y, end, y), fill=BLACK, width=1)
        y += 10
        shown, more = _shown_reminders(reminders)
        for r in shown:
            late = r.get("days", 0) < 0
            circle = (x + 2, y + 8, x + 14, y + 20)
            if late:
                draw.ellipse(circle, fill=BLACK)
            else:
                draw.ellipse(circle, outline=BLACK, width=2)
            due = due_text(r)
            due_f = _font(20, "bold") if late else time_f
            dw = draw.textlength(due, font=due_f) + 12
            draw.text((x + 26, y), _fit(draw, r["name"], name_f, end - x - 26 - dw), font=name_f, fill=BLACK)
            _right(draw, end, y + 1, due, due_f)
            y += ROW
        if more:
            draw.text((x + 26, y + 1), f"+{more} more", font=time_f, fill=BLACK)


# ---------------------------------------------------------------- the weather (BR-SCR-19, BR-SCR-03)
def _hours(day: dict[str, Any]) -> list[tuple[float, float, bool]]:
    points = []
    for h in day.get("hourly") or []:
        if h.get("temp") is None:
            continue
        t = datetime.fromisoformat(h["time"])
        points.append((t.hour + t.minute / 60, float(h["temp"]), bool(h.get("past"))))
    return sorted(points)


def _dotted(draw: ImageDraw.ImageDraw, path: list[tuple[float, float]]) -> None:
    """A dotted line: a 3x3 dot every 6 pixels along the path."""
    walked = 0.0
    for a, b in pairwise(path):
        length = math.dist(a, b)
        steps = max(1, int(length))
        for i in range(steps):
            if walked % 6 < 1:
                px, py = a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps
                draw.rectangle((px - 1, py - 1, px + 1, py + 1), fill=BLACK)
            walked += length / steps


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


def now_label_box(day: dict[str, Any], now: datetime, now_temp: float | None) -> tuple[float, ...] | None:
    """Where _graph puts "Now 26°", for tests: x0, y0, x1, y1."""
    probe = ImageDraw.Draw(Image.new("L", (WIDTH, HEIGHT), WHITE))
    return _graph(probe, day, now, now_temp)


def _graph(draw: ImageDraw.ImageDraw, day: dict[str, Any], now: datetime | None,
           now_temp: float | None) -> tuple[float, ...] | None:
    """BR-SCR-03: the whole day's temperature, midnight to midnight: dotted for the hours gone,
    solid for the hours ahead, and on today a dot at now with "Now 26°", kept clear of the line.
    Returns where that label went."""
    x0, x1, y0, y1 = RIGHT, RIGHT_END, GRAPH_TOP, GRAPH_BOTTOM
    points = _hours(day)
    label = _font(16)
    if not points:
        return None
    lo, hi = min(p[1] for p in points), max(p[1] for p in points)
    span = max(hi - lo, 1.0)

    def xy(hour: float, temp: float) -> tuple[float, float]:
        return (x0 + (x1 - x0) * hour / 24, y1 - 6 - (temp - lo) / span * (y1 - y0 - 10))

    draw.line((x0, y1, x1, y1), fill=BLACK, width=1)
    for hour, name in ((0, "12am"), (6, "6am"), (12, "12pm"), (18, "6pm")):
        lx = x0 + (x1 - x0) * hour / 24
        draw.line((lx, y1, lx, y1 + 5), fill=BLACK)
        draw.text((max(x0, lx - draw.textlength(name, font=label) / 2), y1 + 8), name, font=label, fill=BLACK)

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
        _dotted(draw, past)
    if len(ahead) > 1:
        draw.line(ahead, fill=BLACK, width=4, joint="curve")
    draw.ellipse((dot[0] - 6, dot[1] - 6, dot[0] + 6, dot[1] + 6), fill=BLACK)
    text = f"Now {degrees(now_temp if now_temp is not None else t_now)}"
    font = _font(20, "bold")
    tw, th = draw.textlength(text, font=font), 24
    path = past + ahead
    box = _label_place(dot, tw, th, path, (x0, GRAPH_TOP - 24, x1, y1 - 2))
    draw.text((box[0] + 4, box[1] + 2), text, font=font, fill=BLACK)
    return box


def _right_column(img: Image.Image, draw: ImageDraw.ImageDraw, day: dict[str, Any], now: datetime,
                  now_info: dict[str, Any]) -> None:
    weather = day.get("weather")
    top, _ = temperature_range(day)
    big = _font(104, "display")
    if weather and _paste_icon(img, weather.get("condition"), (RIGHT - 8, 92), 120):
        if top is not None:
            draw.text((RIGHT + 128, 84), degrees(top), font=big, fill=BLACK)
    elif weather and top is not None:
        draw.text((RIGHT, 84), degrees(top), font=big, fill=BLACK)
    elif not weather:
        draw.text((RIGHT, 110), "No forecast", font=_font(44, "display"), fill=BLACK)
    if weather:
        line = _font(24, "semibold")
        draw.text((RIGHT, 218), _fit(draw, condition_line(day), line, RIGHT_END - RIGHT), font=line, fill=BLACK)
        rain = rain_line(day)
        if rain:
            draw.text((RIGHT, 252), rain, font=_font(22), fill=BLACK)
    today = bool(day.get("today"))
    _graph(draw, day, now if today else None, now_info.get("outside") if today else None)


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
    _left(draw, day, now, week or [], reminders or [])
    _right_column(img, draw, day, now, now_info or {})
    return img.point(lambda v: BLACK if v < 128 else WHITE)


def png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()
