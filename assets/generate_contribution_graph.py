#!/usr/bin/env python3
"""Render Joshua-Sarkar's public GitHub contribution calendar as a themed GIF.

The source is GitHub's public contribution-calendar fragment:
https://github.com/users/<login>/contributions

This avoids third-party README graph hosts. The workflow publishes the GIF to
the profile repository's media branch once per day.
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import html
from html.parser import HTMLParser
import re
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

USERNAME = "Joshua-Sarkar"
WIDTH, HEIGHT = 1400, 310
BG = (11, 14, 23)
PANEL = (16, 21, 35)
INK = (239, 241, 250)
MUTED = (151, 164, 190)
ACCENT = (173, 137, 255)
TEAL = (53, 204, 178)
CELL = (34, 43, 61)
LEVELS = {
    0: (34, 43, 61),
    1: (53, 47, 91),
    2: (83, 59, 143),
    3: (42, 125, 151),
    4: (53, 204, 178),
}


def get_font(size: int, bold: bool = False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


class CalendarParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.days: dict[dt.date, int] = {}
        self.text_parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() not in {"rect", "td"}:
            return
        values = dict(attrs)
        raw_date = values.get("data-date")
        raw_level = values.get("data-level")
        if raw_date:
            try:
                day = dt.date.fromisoformat(raw_date)
                level = max(0, min(4, int(raw_level or "0")))
                self.days[day] = level
            except (ValueError, TypeError):
                pass

    def handle_data(self, data):
        clean = " ".join(data.split())
        if clean:
            self.text_parts.append(clean)


def fetch_calendar(username: str):
    today = dt.date.today()
    start = today - dt.timedelta(days=365)
    query = urllib.parse.urlencode({
        "from": start.isoformat(),
        "to": today.isoformat(),
    })
    url = f"https://github.com/users/{username}/contributions?{query}"
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "JoshuaSarkar-README-ContributionCalendar/1.0",
            "Accept": "text/html",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read().decode("utf-8", errors="replace")
    parser = CalendarParser()
    parser.feed(body)
    if not parser.days:
        raise RuntimeError(
            "GitHub's contribution fragment returned no calendar days. "
            "The source markup may have changed; no placeholder graph was generated."
        )
    if len(parser.days) < 300:
        raise RuntimeError(
            f"Expected roughly one year of GitHub calendar data; received {len(parser.days)} days."
        )
    total = None
    visible_text = html.unescape(" ".join(parser.text_parts))
    match = re.search(r"([\d,]+)\s+contributions?\s+in the last year", visible_text, re.I)
    if match:
        total = match.group(1)
    return parser.days, total


def render(days: dict[dt.date, int], total: str | None, frame: int, output_path: Path):
    today = dt.date.today()
    first = min(days)
    last = max(days)

    # GitHub lays out weeks Sunday-first.
    start_sunday = first - dt.timedelta(days=(first.weekday() + 1) % 7)
    end_saturday = last + dt.timedelta(days=(5 - last.weekday()) % 7)
    all_dates = []
    cursor = start_sunday
    while cursor <= end_saturday:
        all_dates.append(cursor)
        cursor += dt.timedelta(days=1)
    weeks = (len(all_dates) + 6) // 7

    img = Image.new("RGBA", (WIDTH, HEIGHT), (*BG, 255))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((16, 14, WIDTH - 16, HEIGHT - 14), radius=24,
                        fill=(*PANEL, 255), outline=(70, 83, 117, 220), width=2)
    d.rounded_rectangle((31, 28, WIDTH - 31, HEIGHT - 28), radius=17,
                        outline=(255, 255, 255, 24), width=1)

    title_font = get_font(23, True)
    subtitle_font = get_font(13, False)
    count_font = get_font(29, True)
    d.text((54, 43), "CONTRIBUTION CALENDAR", font=title_font, fill=INK)
    d.text((55, 76), "A rolling year of activity · sourced from GitHub", font=subtitle_font, fill=MUTED)
    count_text = f"{total} contributions" if total else "GitHub activity"
    d.text((WIDTH - 55, 57), count_text, font=count_font, fill=TEAL, anchor="ra")

    cell = 13
    gap = 5
    step = cell + gap
    grid_x = 250
    grid_y = 116

    # Day labels keep the chart readable without using tiny text.
    day_font = get_font(11, True)
    for row, label in [(0, "Sun"), (2, "Tue"), (4, "Thu"), (6, "Sat")]:
        d.text((197, grid_y + row * step + 1), label, font=day_font, fill=MUTED, anchor="ra")

    latest_active = max((day for day, level in days.items() if level > 0), default=None)
    latest_xy = None
    for week_index in range(weeks):
        dates_in_week = all_dates[week_index * 7:week_index * 7 + 7]
        for row, day in enumerate(dates_in_week):
            if day > last:
                continue
            level = days.get(day, 0)
            x = grid_x + week_index * step
            y = grid_y + row * step
            color = LEVELS[level]
            d.rounded_rectangle((x, y, x + cell, y + cell), radius=3, fill=color)
            if latest_active and day == latest_active:
                latest_xy = (x, y)

    # Month labels align with the first visible week of each month.
    month_font = get_font(12, True)
    drawn_months = set()
    for week_index in range(weeks):
        week_dates = all_dates[week_index * 7:week_index * 7 + 7]
        month_date = next((x for x in week_dates if x.day == 1), None)
        if month_date and month_date.month not in drawn_months:
            x = grid_x + week_index * step
            d.text((x, 99), month_date.strftime("%b").upper(),
                   font=month_font, fill=MUTED)
            drawn_months.add(month_date.month)

    # A subtle animated sweep and a pulsing outline make the chart feel alive
    # without changing any of the underlying contribution values.
    sweep_x = grid_x + int((weeks * step - 18) * (frame / 11))
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.line((sweep_x, grid_y - 8, sweep_x, grid_y + 7 * step + 4),
            fill=(*ACCENT, 115), width=2)
    if latest_xy:
        x, y = latest_xy
        alpha = 130 + int(100 * (0.5 + 0.5 * __import__("math").sin(frame * 0.8)))
        od.rounded_rectangle((x - 4, y - 4, x + cell + 4, y + cell + 4),
                             radius=5, outline=(*TEAL, alpha), width=2)
    img.alpha_composite(overlay.filter(ImageFilter.GaussianBlur(1)))
    d = ImageDraw.Draw(img)

    # Legend
    legend_y = HEIGHT - 49
    d.text((grid_x, legend_y), "LESS", font=day_font, fill=MUTED)
    for i, level in enumerate(range(5)):
        x = grid_x + 48 + i * 22
        d.rounded_rectangle((x, legend_y, x + 13, legend_y + 13),
                            radius=3, fill=LEVELS[level])
    d.text((grid_x + 170, legend_y), "MORE", font=day_font, fill=MUTED)
    d.text((WIDTH - 55, legend_y), today.strftime("UPDATED %d %b %Y").upper(),
           font=day_font, fill=MUTED, anchor="ra")

    return img.convert("RGB")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--username", default=USERNAME)
    parser.add_argument("--output", default="assets/generated/contributions.gif")
    args = parser.parse_args()

    days, total = fetch_calendar(args.username)
    frames = [
        render(days, total, frame, Path(args.output))
        for frame in range(12)
    ]
    palette = [frame.convert("P", palette=Image.Palette.ADAPTIVE, colors=192)
               for frame in frames]
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    palette[0].save(
        output, save_all=True, append_images=palette[1:],
        duration=220, loop=0, optimize=True, disposal=2,
    )
    print(f"Created {output} using {len(days)} calendar days; total={total or 'not exposed'}")


if __name__ == "__main__":
    main()
