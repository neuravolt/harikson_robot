"""Google Calendar, read only: event names, times and places. Nothing is changed or stored; only the key to
read it is kept, encrypted.

Setup (once, by the owner of Harikson) at https://console.cloud.google.com :
  1. New project > enable "Google Calendar API".
  2. OAuth consent screen: External, scope calendar.events.readonly, home page and /privacy/ links.
  3. Credentials > OAuth client > Web application, redirect address exactly: https://harikson.neuravolt.in/app/
  4. Type the client ID and secret in the admin panel, under Keys.
"""

import base64
import hashlib
import urllib.parse
from datetime import datetime

import requests
from cryptography.fernet import Fernet, InvalidToken

import settings

SCOPE = "https://www.googleapis.com/auth/calendar.events.readonly"
AUTH, TOKEN = "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token"
REVOKE, EVENTS = "https://oauth2.googleapis.com/revoke", "https://www.googleapis.com/calendar/v3/calendars/primary/events"


class Gone(Exception):
    """The person took the permission back at Google, or our key cannot open the saved one: connect again."""


class NoPermission(Exception):
    """They signed in but left the calendar box unticked."""


def ready() -> bool:
    return bool(settings.get("GOOGLE_CLIENT_ID") and settings.get("GOOGLE_CLIENT_SECRET"))


def _box(secret: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"google-calendar:" + secret.encode()).digest()))


def auth_url(state: str, back: str) -> str:
    return AUTH + "?" + urllib.parse.urlencode({
        "client_id": settings.get("GOOGLE_CLIENT_ID"), "redirect_uri": back, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state})  # offline + consent: always a lasting key


def _token(**form) -> dict:
    r = requests.post(TOKEN, timeout=15, data={"client_id": settings.get("GOOGLE_CLIENT_ID"),
                                               "client_secret": settings.get("GOOGLE_CLIENT_SECRET"), **form})
    if r.status_code == 400 and r.json().get("error") == "invalid_grant":
        raise Gone
    r.raise_for_status()
    return r.json()


def connect(code: str, back: str, secret: str) -> str:
    """The code Google sent back -> the encrypted key to save."""
    t = _token(grant_type="authorization_code", code=code, redirect_uri=back)
    if SCOPE not in t.get("scope", "").split() or not t.get("refresh_token"):
        raise NoPermission
    return _box(secret).encrypt(t["refresh_token"].encode()).decode()


def _open(saved: str, secret: str) -> str:
    try:
        return _box(secret).decrypt(saved.encode()).decode()
    except InvalidToken:
        raise Gone from None


def events(saved: str, secret: str, start: datetime, end: datetime) -> list[dict]:
    """[{title, at, end, all_day, place}] in time order. A whole day runs from midnight to midnight."""
    access = _token(grant_type="refresh_token", refresh_token=_open(saved, secret))["access_token"]
    r = requests.get(EVENTS, timeout=15, headers={"Authorization": f"Bearer {access}"}, params={
        "timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true", "orderBy": "startTime", "maxResults": 250,
        "fields": "items(summary,location,eventType,start,end,attendees(self,responseStatus))"})
    r.raise_for_status()
    out = []
    for e in r.json().get("items", []):
        said_no = any(a.get("self") and a.get("responseStatus") == "declined" for a in e.get("attendees", []))
        if said_no or e.get("eventType") == "workingLocation":
            continue
        when = e["start"].get("dateTime")
        at, end = (int((datetime.fromisoformat(x["dateTime"]) if "dateTime" in x else datetime.fromisoformat(x["date"]).replace(tzinfo=start.tzinfo)).timestamp())
                   for x in (e["start"], e.get("end") or e["start"]))
        out.append({"title": (e.get("summary") or "Busy")[:120], "place": (e.get("location") or "")[:120], "at": at,
                    "end": max(end, at + (0 if when else 86400)), "all_day": not when})
    return out


def revoke(saved: str, secret: str) -> None:
    """Best effort: our copy is deleted either way."""
    try:
        requests.post(REVOKE, data={"token": _open(saved, secret)}, timeout=10)
    except (Gone, requests.RequestException):
        pass
