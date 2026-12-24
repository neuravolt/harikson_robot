"""Harikson Calendar: a person's own events, kept in our database. Google Calendar is an extra that is only read (gcal.py).

An event belongs to one account. shared = everyone in that person's home sees it. device_id = the robot that says the reminder
(it also gets it ahead of time, see db.robot_alarms, so it still beeps without internet).
Times are epoch seconds; an all-day event runs from midnight to midnight. remind = minutes before the start, None = never
(for a whole day it may be negative: -540 = at 9 in the morning of that day). next_ring is worked out from that, 0 = nothing to come.
"""

import calendar
import os
import re
import secrets
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import db

TZ = ZoneInfo(os.environ.get("ELEVEN_TZ", "Asia/Kolkata"))
REPEATS = ("", "week", "month", "year")


def starts(ev: dict, after: int) -> Iterator[int]:
    """Every start of this event that is later than `after`. A repeat never ends; 31 Jan every month falls on the last day of shorter ones."""
    first = datetime.fromtimestamp(ev["at"], TZ)
    if not ev["repeat"]:
        if ev["at"] > after:
            yield ev["at"]
        return
    want = datetime.fromtimestamp(max(after, ev["at"]), TZ)
    if ev["repeat"] == "week":
        k, step = max(0, (want.date() - first.date()).days // 7 - 1), None
    else:
        step = 12 if ev["repeat"] == "year" else 1
        k = max(0, ((want.year - first.year) * 12 + want.month - first.month) // step - 1)
    while True:
        if step:
            y, m = divmod(first.year * 12 + first.month - 1 + k * step, 12)
            t = first.replace(year=y, month=m + 1, day=min(first.day, calendar.monthrange(y, m + 1)[1]))
        else:
            t = first + timedelta(days=7 * k)
        if (at := int(t.timestamp())) > after:
            yield at
        k += 1


def next_ring(ev: dict, now: int) -> int:
    if ev["remind"] is None:
        return 0
    at = next(starts(ev, now + ev["remind"] * 60), 0)
    return at - ev["remind"] * 60 if at else 0


def _time(date: str, hhmm: str) -> datetime:
    try:
        return datetime.strptime(f"{date} {hhmm}", "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    except ValueError:
        raise ValueError("Which day and time do you mean?")


def build(title: str, date: str, hhmm: str = "", end_date: str = "", end_time: str = "", repeat: str = "", place: str = "",
          remind: int | None = None, shared: bool = False, device_id: str = "") -> dict:
    """Checked fields of an event, or ValueError with words for the person. No time = the whole day."""
    title, place = (re.sub(r"\s+", " ", x or "").strip() for x in (title, place))
    if not title:
        raise ValueError("What is the event called?")
    if repeat not in REPEATS:
        raise ValueError("It can repeat every week, month or year")
    start = _time(date, hhmm or "00:00")
    if hhmm:
        end = _time(end_date or date, end_time) if end_time or end_date else start + timedelta(hours=1)
    else:
        end = _time(end_date or date, "00:00") + timedelta(days=1)
    if not 2000 <= start.year <= 2100 or not start < end <= start + timedelta(days=62):
        raise ValueError("The end must be after the start, and at most two months later")
    if not repeat and end.timestamp() < time.time():
        raise ValueError("That day is already over. Which date do you mean?")
    if remind is not None and not (-1439 if not hhmm else 0) <= remind <= 28 * 1440:
        raise ValueError("A reminder can come up to four weeks before")
    return {"title": title[:80], "place": place[:120], "at": int(start.timestamp()), "end": int(end.timestamp()), "all_day": int(not hhmm),
            "repeat": repeat, "remind": remind, "shared": int(bool(shared)), "device_id": device_id}


COLS = ("title", "place", "at", "end", "all_day", "repeat", "remind", "shared", "device_id", "next_ring")
_SET = ", ".join(f'"{c}" = ?' for c in COLS)


def save(account: str, ev: dict, event_id: str = "") -> dict | None:
    """Add, or change the one with event_id. None = not this person's event, or the calendar is full."""
    ev = {**ev, "next_ring": next_ring(ev, int(time.time()))}
    vals = [ev[c] for c in COLS]
    with db.get_conn() as conn:
        if event_id:
            if not conn.execute(f"UPDATE events SET {_SET} WHERE id = ? AND tenant_id = ?", (*vals, event_id, account)).rowcount:
                return None
        else:
            if conn.execute("SELECT COUNT(*) FROM events WHERE tenant_id = ?", (account,)).fetchone()[0] >= db.EVENTS_MAX:
                return None
            event_id = "evt_" + secrets.token_hex(5)
            conn.execute(f"INSERT INTO events (id, tenant_id, {', '.join(chr(34) + c + chr(34) for c in COLS)}) VALUES (?, ?{', ?' * len(COLS)})",
                         (event_id, account, *vals))
    return get(account, event_id)


def get(account: str, event_id: str) -> dict | None:
    with db.get_conn() as conn:
        r = conn.execute("SELECT * FROM events WHERE id = ? AND tenant_id = ?", (event_id, account)).fetchone()
    return dict(r) if r else None


def delete(account: str, event_id: str) -> bool:
    with db.get_conn() as conn:
        return conn.execute("DELETE FROM events WHERE id = ? AND tenant_id = ?", (event_id, account)).rowcount > 0


def visible(account: str, home: set[str]) -> list[dict]:
    """My events, and those the others in my home share."""
    marks = ", ".join("?" * len(home))
    with db.get_conn() as conn:
        return [dict(r) for r in conn.execute(f"SELECT * FROM events WHERE tenant_id = ? OR (shared = 1 AND tenant_id IN ({marks}))", (account, *home))]


def between(evs: list[dict], lo: int, hi: int) -> list[dict]:
    """Each time one of these events happens between lo and hi, in time order."""
    out = []
    for e in evs:
        long = e["end"] - e["at"]
        for at in starts(e, lo - long):
            if at >= hi:
                break
            out.append({**e, "at": at, "end": at + long})
    return sorted(out, key=lambda e: e["at"])


def due(now: int) -> list[dict]:
    """Reminders whose time has come, each moved on to its next one. After a long stop of the server, nothing is said about what is over."""
    out = []
    with db.get_conn() as conn:
        for r in conn.execute("SELECT * FROM events WHERE next_ring > 0 AND next_ring <= ?", (now,)).fetchall():
            e = dict(r)
            conn.execute("UPDATE events SET next_ring = ? WHERE id = ?", (next_ring(e, now), e["id"]))
            at = e["next_ring"] + e["remind"] * 60
            e["over"] = now > (at + e["end"] - e["at"] if e["all_day"] else at + 600)
            out.append({**e, "end": at + e["end"] - e["at"], "at": at})
    return out
