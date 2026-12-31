"""Decide what the board says and whether it should be on screen. No Home Assistant imports."""
from __future__ import annotations

from dataclasses import dataclass
import re
from datetime import datetime, time, timedelta

try:
    from .render import Board, Item
except ImportError:  # tests load this file on its own
    from render import Board, Item


@dataclass
class Event:
    title: str
    start: datetime
    end: datetime
    location: str = ""


@dataclass
class Window:
    start: datetime | None
    end: datetime | None

    def active(self, now: datetime) -> bool:
        return self.start is not None and self.end is not None and self.start <= now < self.end


def _hm(t: datetime) -> str:
    h = t.hour % 12 or 12
    return f"{h}:{t.minute:02d}"


def _span(e: Event) -> str:
    return f"{_hm(e.start)} to {_hm(e.end)}"


def _at(day: datetime, hhmmss: str) -> datetime:
    parts = [int(p) for p in hhmmss.split(":")] + [0, 0]
    return day.replace(hour=parts[0], minute=parts[1], second=parts[2], microsecond=0)


def window(events: list[Event], now: datetime, opts: dict, art_change: str | None) -> Window:
    if not events:
        return Window(None, None)
    first = min(e.start for e in events)
    last = max(e.end for e in events)
    if opts["start_mode"] == "fixed":
        start = _at(now, opts["start_time"])
    else:
        start = first - timedelta(minutes=float(opts["start_offset"]))
    if art_change:
        start = max(start, _at(now, art_change))
    if opts["end_mode"] == "fixed":
        end = _at(now, opts["end_time"])
    else:
        end = last + timedelta(minutes=float(opts["end_offset"]))
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = max(start, day_start)
    end = min(end, day_start + timedelta(days=1))
    return Window(start, end) if start < end else Window(None, None)


def board_for(events: list[Event], now: datetime, weather: str | None, icon: str | None = None) -> Board:
    events = sorted(events, key=lambda e: (e.start, e.end))
    ongoing = [e for e in events if e.start <= now < e.end]
    upcoming = [e for e in events if e.start > now]
    cur = max(ongoing, key=lambda e: e.start) if ongoing else None

    if cur:
        now_item = Item(cur.title, _span(cur))
    elif upcoming:
        now_item = None  # nothing on right now: show only Next and Later
    else:
        now_item = Item("", "")

    nxt = Item(upcoming[0].title, _span(upcoming[0])) if upcoming else None
    later = [(_hm(e.start), e.title) for e in upcoming[1:]]
    return Board(
        weekday=now.strftime("%A"),
        date=f"{now.strftime('%B')} {now.day}",
        weather=weather,
        now=now_item,
        next=nxt,
        later=later,
        weather_icon=icon if weather else None,
        now_label="Now" if (cur or upcoming) else "Nothing else today",
    )


_URL = re.compile(r"https?://\S+|\b[\w.-]+\.(?:zoom\.us|webex\.com)/\S*", re.I)
_SERVICES = [("zoom.us", "Zoom"), ("teams.microsoft", "Teams"), ("teams.live", "Teams"), ("meet.google", "Google Meet"),
             ("webex", "Webex"), ("gotomeet", "GoTo Meeting"), ("goto.com", "GoTo Meeting"), ("whereby", "Whereby"),
             ("chime.aws", "Chime"), ("facetime", "FaceTime"), ("slack.com", "Slack huddle")]


def clean_location(raw: str) -> str:
    """A short, safe place: links become the service name (no join codes or passwords), addresses keep their first line."""
    if not raw:
        return ""
    links = _URL.findall(raw)
    service = ""
    for link in links:
        low = link.lower()
        service = next((name for key, name in _SERVICES if key in low), "") or service or "Online"
    text = _URL.sub(" ", raw)
    first = next((ln.strip(" ,;·-") for ln in text.splitlines() if ln.strip(" ,;·-")), "")
    first = re.sub(r"\s{2,}", " ", first)
    if service and first and service.lower() not in first.lower():
        return f"{first} · {service}"
    return first or service


def _entry(e: Event) -> dict:
    return {"title": e.title, "start": e.start.isoformat(), "end": e.end.isoformat(),
            "time": _hm(e.start), "when": _span(e), "location": clean_location(e.location)}


def _day_label(day: datetime, now: datetime) -> str:
    if day.date() == (now + timedelta(days=1)).date():
        return "Tomorrow"
    return f"{day.strftime('%A')}, {day.strftime('%B')} {day.day}"


def next_day(ahead: list[Event], now: datetime) -> dict | None:
    """The first day after today that has timed meetings, with all of that day's meetings."""
    later = sorted([e for e in ahead if e.start.date() > now.date()], key=lambda e: (e.start, e.end))
    if not later:
        return None
    d = later[0].start.date()
    day = [e for e in later if e.start.date() == d]
    return {"date": d.isoformat(), "label": _day_label(day[0].start, now), "events": [_entry(e) for e in day]}


def agenda(events: list[Event], now: datetime, ahead: list[Event] | None = None) -> dict:
    """Today's agenda as plain data, by the same rules as the board.

    state: in_meeting (something is on now), free (nothing now, more later), done (all past),
    clear (no timed meetings today).
    """
    events = sorted(events, key=lambda e: (e.start, e.end))
    ongoing = [e for e in events if e.start <= now < e.end]
    upcoming = [e for e in events if e.start > now]
    cur = max(ongoing, key=lambda e: e.start) if ongoing else None
    if not events:
        state = "clear"
    elif cur:
        state = "in_meeting"
    elif upcoming:
        state = "free"
    else:
        state = "done"
    return {
        "state": state,
        "now": _entry(cur) if cur else None,
        "next": _entry(upcoming[0]) if upcoming else None,
        "later": [_entry(e) for e in upcoming[1:]],
        "events_today": len(events),
        "remaining": len(upcoming) + (1 if cur else 0),
        "next_day": next_day(ahead or [], now),
    }


def signature(board: Board) -> tuple:
    return (board.weekday, board.date, board.weather, board.weather_icon, board.now_label,
            board.now and (board.now.title, board.now.when),
            board.next and (board.next.title, board.next.when),
            tuple(board.later))
