"""Finding an address: by words, by PIN code, or from where the person is.

Two free services without a key. They only get the words or the point, never who is asking:
  Photon (photon.komoot.io), OpenStreetMap data: streets, areas, places. Made for search while typing.
  India Post list (api.postalpincode.in): every PIN code with its areas.
ponytail: neither promises to be up, and Photon slows heavy use. With many customers run our own Photon, or pay for a map service.
"""
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import requests

PHOTON, POST = "https://photon.komoot.io", "https://api.postalpincode.in"
INDIA = "68,6,98,37.5"  # west, south, east, north
HTTP = requests.Session()
HTTP.headers["User-Agent"] = "address-form/1.0"  # both refuse the standard name of Python's requests
_seen: dict[str, tuple[float, list]] = {}  # words -> (when, answer), for a day. A person's position is never kept.


class Down(Exception):
    """Neither service answered."""


def _get(url: str):
    r = HTTP.get(url, timeout=(4, 8))
    r.raise_for_status()
    return r.json()


def _place(street, area, city, state, pin, name="") -> dict:
    parts = [str(x or "").strip() for x in (name, street, area, city, state, pin)]
    return {"title": ", ".join(dict.fromkeys(p for p in parts if p)), "street": ", ".join(dict.fromkeys(p for p in parts[:2] if p)),
            "area": parts[2], "city": parts[3], "state": parts[4], "pin": parts[5] if re.fullmatch(r"[1-9]\d{5}", parts[5]) else ""}


def _photon(path: str) -> list[dict]:
    out = []
    for x in _get(PHOTON + path).get("features") or []:
        p = x.get("properties") or {}
        if p.get("countrycode") != "IN":
            continue
        kind, name, area = p.get("type"), p.get("name", ""), p.get("district") or p.get("locality") or ""
        city = p.get("city") or p.get("county") or ""
        if kind == "street":
            row = _place(name, area, city, p.get("state"), p.get("postcode"))
        elif kind == "house":
            row = _place(" ".join(y for y in (p.get("housenumber"), p.get("street")) if y), area, city, p.get("state"), p.get("postcode"), name)
        elif kind in ("district", "locality"):
            row = _place("", name, city, p.get("state"), p.get("postcode"))
        elif kind == "city":
            row = _place("", "", name, p.get("state"), p.get("postcode"))
        else:
            continue
        out.append(row)
    return out


def _post(path: str) -> list[dict]:
    d = _get(POST + path)
    offices = (d[0] if isinstance(d, list) and d else {}).get("PostOffice") or []
    return [_place("", re.sub(r"\s+[SBGH]\.?O\.?$", "", o["Name"]), o.get("District"), o.get("State"), o.get("Pincode")) for o in offices]


def search(q: str) -> list[dict]:
    """Up to 25 places for a PIN code, 8 for words."""
    q = " ".join(q.split()).lower()
    if q in _seen and _seen[q][0] > time.time() - 86400:
        return _seen[q][1]
    pin, enc = re.fullmatch(r"[1-9]\d{5}", q.replace(" ", "")), urllib.parse.quote(q, safe="")
    jobs = [lambda: _post(f"/pincode/{pin[0]}")] if pin else [lambda: _photon(f"/api/?q={enc}&limit=8&lang=en&bbox={INDIA}"), lambda: _post(f"/postoffice/{enc}")]
    found, down = [], 0

    def run(job):
        try:
            return job()
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            return None
    with ThreadPoolExecutor(2) as pool:
        for r in pool.map(run, jobs):
            down += r is None
            found.append(r or [])
    if down == len(jobs):
        raise Down
    rows = found[0] if pin else found[0][:5] + found[1][:3] + found[0][5:]  # streets first, but always a few post areas
    out = list({r["title"]: r for r in rows}.values())[:25 if pin else 8]
    if not down:
        if len(_seen) > 2000:
            _seen.clear()
        _seen[q] = (time.time(), out)
    return out


def at(lat: float, lng: float) -> dict | None:
    """The address at a point."""
    try:
        return next(iter(_photon(f"/reverse?lat={lat:.6f}&lon={lng:.6f}&lang=en")), None)
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        raise Down from None
