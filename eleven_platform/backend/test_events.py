"""Checks for the Harikson Calendar. Run: python3 test_events.py   (throwaway database)"""
import asyncio
import logging
import os
import tempfile
import time
from datetime import datetime, timedelta

os.environ["ELEVEN_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ.pop("SMTP_HOST", None)

from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402
import events  # noqa: E402
import server  # noqa: E402

logging.disable(logging.CRITICAL)
db.init_db()
c = TestClient(server.app)
said, pushed = [], []


async def _say(did, text, **_):
    said.append((did, text)); return True
server.push_tts_to_device = _say
server.push_to = lambda t, title, body, *a: pushed.append((t, title, body))


def ok(r, code=200):
    assert r.status_code == code, (r.status_code, r.text)
    return r.json()


def acc(name):
    r = ok(c.post("/api/auth/register", json={"email": f"{name.lower()}@x.in", "password": "pw-123456", "owner_name": name}))
    return {"Authorization": f"Bearer {r['token']}"}, r["tenant"]["tenant_id"]


ts = lambda s: int(datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=events.TZ).timestamp())  # noqa: E731
show = lambda t: datetime.fromtimestamp(t, events.TZ).strftime("%Y-%m-%d %H:%M")  # noqa: E731
day = lambda n: (datetime.now(events.TZ) + timedelta(days=n)).strftime("%Y-%m-%d")  # noqa: E731

# ---------- Repeats and reminder times ----------
E = {"at": ts("2028-01-31 17:00"), "end": ts("2028-01-31 18:00"), "repeat": "month", "remind": 30}
g = events.starts(E, ts("2028-01-31 17:00")); assert [show(next(g)) for _ in range(3)] == ["2028-02-29 17:00", "2028-03-31 17:00", "2028-04-30 17:00"]
Y = {"at": ts("2028-02-29 00:00"), "end": ts("2028-03-01 00:00"), "repeat": "year", "remind": -540}
g = events.starts(Y, ts("2030-05-01 00:00")); assert [show(next(g)) for _ in range(2)] == ["2031-02-28 00:00", "2032-02-29 00:00"]
assert show(events.next_ring(Y, ts("2029-02-28 08:59"))) == "2029-02-28 09:00" and show(events.next_ring(Y, ts("2029-02-28 09:00"))) == "2030-02-28 09:00"
W = {**E, "repeat": "week"}; assert show(events.next_ring(W, ts("2040-06-01 00:00")))[11:] == "16:30" and list(events.starts({**E, "repeat": ""}, E["at"])) == []
assert [show(x["at"])[:10] for x in events.between([W], ts("2028-02-01 00:00"), ts("2028-03-01 00:00"))] == ["2028-02-07", "2028-02-14", "2028-02-21", "2028-02-28"]
trip = {"at": ts("2028-01-10 00:00"), "end": ts("2028-01-13 00:00"), "repeat": "", "remind": None}
assert [len(events.between([trip], ts(f"2028-01-{d} 00:00"), ts(f"2028-01-{d + 1} 00:00"))) for d in (10, 12, 13)] == [1, 1, 0]

# ---------- In the app ----------
A, tA = acc("Asha"); V, tV = acc("Vikram"); S, tS = acc("Stranger")
body = {"title": "Dentist", "date": day(2), "time": "17:00", "place": "Salt Lake", "remind": 30}
eid = ok(c.post("/api/events", json=body, headers=A))["id"]
got = ok(c.get(f"/api/events?day={day(2)}", headers=A)); assert got["google"] == "off" and [(e["title"], e["mine"], show(e["end"])[11:]) for e in got["events"]] == [("Dentist", True, "18:00")]
assert ok(c.get(f"/api/events/{eid}", headers=A))["time"] == "17:00" and ok(c.get(f"/api/events?day={day(1)}", headers=A))["events"] == []
for h in (V, S):  # nobody else sees, changes or deletes it
    assert ok(c.get(f"/api/events?day={day(0)}&days=30", headers=h))["events"] == [] and c.get(f"/api/events/{eid}", headers=h).status_code == 404
    assert c.put(f"/api/events/{eid}", json=body, headers=h).status_code == 404 and c.delete(f"/api/events/{eid}", headers=h).status_code == 200
assert events.get(tA, eid) and c.get("/api/events").status_code in (401, 403)
for bad in ({"title": " "}, {"date": "2027-02-30"}, {"date": "x"}, {"time": "25:00"}, {"date": day(-3)}, {"end_time": "16:00"}, {"repeat": "day"}, {"remind": 999999}, {"end_date": day(200)}):
    assert c.post("/api/events", json={**body, **bad}, headers=A).status_code == 400, bad
assert c.get("/api/events?day=9999-12-31&days=62", headers=A).status_code == 400 and c.get("/api/events?days=400", headers=A).status_code == 422
assert c.post("/api/events", json={**body, "device_id": "PR-NOTMINE"}, headers=A).status_code in (403, 404)
ok(c.put(f"/api/events/{eid}", json={**body, "time": "", "end_date": day(4), "remind": -540}, headers=A))
x = ok(c.get(f"/api/events/{eid}", headers=A)); assert (x["time"], x["date"], x["end_date"]) == ("", day(2), day(4))

# ---------- One home: shared or not ----------
code = ok(c.post("/api/home/invite", json={"name": "Vikram", "role": "adult"}, headers=A))["code"]
ok(c.post("/api/home/join", json={"code": code}, headers=V))
see = lambda h: [e["title"] for e in ok(c.get(f"/api/events?day={day(0)}&days=40", headers=h))["events"]]  # noqa: E731
assert see(V) == []; ok(c.post("/api/events", json={**body, "title": "Puja", "shared": True}, headers=A)); assert see(V) == ["Puja"]
e = ok(c.get(f"/api/events?day={day(0)}&days=40", headers=V))["events"][0]; assert not e["mine"] and e["by"] == "Asha" and c.delete(f"/api/events/{e['id']}", headers=V).status_code == 200 and see(V) == ["Puja"]

# ---------- By voice ----------
DID = "PR-0000CA1E"; db.add_inventory(DID); ok(c.post("/api/devices/pair", json={"device_id": DID, "pair_code": db.new_pair_code(DID)}, headers=A))
ten = lambda: db.get_tenant_by_id(tA)  # noqa: E731
tool = lambda name, st=None, **a: asyncio.run(server.run_tool(None, {"tenant_id": tA, "device_id": DID, "profile": 0, "profile_until": 0, **(st or {})}, ten(), name, a))  # noqa: E731
r = tool("add_event", title="Meeting with Ravi", date=day(3), time="16:00"); assert r.startswith("Saved: Meeting with Ravi on ") and "at 4 PM" in r and "30 minutes before" in r, r
r = tool("add_event", title="Priya's birthday", date=day(5), repeat="year"); assert "every year" in r and "that morning" in r, r
r = tool("add_event", title="Delhi trip", date=day(8), end_date=day(10), remind_minutes=-1); assert "until" in r and "remind" not in r, r
assert "already over" in tool("add_event", title="Old", date="2020-01-01") and "What is" in tool("add_event", title="", date=day(1)) and "Which day" in tool("add_event", title="X", date="Friday")
assert "Ravi at 4 PM" in tool("calendar_events", date=day(3)) and "Priya's birthday" in tool("calendar_events", find="Priya birthday") and "free" in tool("calendar_events", date=day(20))
assert "Dentist" not in tool("calendar_events", days=20) and "private" in tool("calendar_events", days=20) and "Puja" in tool("calendar_events", days=20)  # phone-only: not said to just anyone
me = {"person": ten(), "account": tA}; assert "Dentist" in tool("calendar_events", me, days=20)
assert "Moved" in (r := tool("change_event", title="Ravi", new_date=day(4), new_time="11:30")) and "11:30 AM" in r, r
assert "could not find" in tool("cancel_event", title="Dentist") and "Removed Dentist" in tool("cancel_event", me, title="dentist")
tool("add_event", title="Meeting with Ravi", date=day(6), time="10:00"); assert "Which day" in tool("cancel_event", title="Ravi") and "Removed" in tool("cancel_event", title="Ravi", date=day(6))
assert events.get(tA, eid) is None and "Meeting with Ravi" in see(A)
tool("add_event", me, title="Surprise", date=day(7), time="10:00"); assert next(e for e in events.visible(tA, set()) if e["title"] == "Surprise")["device_id"] == ""  # a phone in a shared home: not aloud

# ---------- Reminders, and the robot's own copy ----------
items = db.robot_alarms(DID); assert [i["label"] for i in items] == ["Meeting with Ravi", "Priya's birthday"] and all(len(i["id"]) < 24 for i in items)
for i in range(30):
    ok(c.post("/api/events", json={"title": f"Class {i}", "date": day(12 + i), "time": "09:00", "remind": 0, "device_id": DID}, headers=A))
items = db.robot_alarms(DID); assert len(items) == 20 and items[-1]["label"] == "Class 17" and items == sorted(items, key=lambda i: i["at"])  # always the next 20
ok(c.post("/api/alarms", json={"device_id": DID, "kind": "alarm", "label": "Wake up", "trigger_at": int(time.time()) + 3600}, headers=A)); assert db.robot_alarms(DID)[0]["label"] == "Wake up"
ravi = next(e for e in events.visible(tA, set()) if "Ravi" in e["title"]); bday = next(e for e in events.visible(tA, set()) if "Priya" in e["title"])
now = ravi["at"] - 1800; hit = events.due(now); assert [e["title"] for e in hit if not e["over"]][-1] == "Meeting with Ravi" and events.due(now) == []
now = bday["at"] + 9 * 3600; assert [e["title"] for e in events.due(now)] == ["Priya's birthday"]; assert show(events.get(tA, bday["id"])["next_ring"])[5:] == show(bday["at"])[5:10] + " 09:00"  # next year again
with db.get_conn() as conn: conn.execute('UPDATE events SET "at" = ?, "end" = ?, next_ring = ? WHERE id = ?', (int(time.time()) - 7200, int(time.time()) - 3600, int(time.time()) - 9000, ravi["id"]))
assert [e["over"] for e in events.due(int(time.time()))] == [True]  # the server was off too long: nothing is said
soon = int(time.time()) + 1800
asyncio.run(server.ring_event({"id": "e", "tenant_id": tA, "title": "Puja", "place": "Home", "at": soon, "end": soon, "all_day": 0, "shared": 1, "device_id": DID}))
assert said[-1] == (DID, "Reminder, in 30 minutes: Puja.") and {p[0] for p in pushed} == {tA, tV} and pushed[-1][2].endswith("Home")
n = len(said); asyncio.run(server.ring_event({"id": "e", "tenant_id": tS, "title": "Secret", "place": "", "at": soon, "end": soon, "all_day": 0, "shared": 0, "device_id": DID})); assert len(said) == n  # not on a robot of another home
with db.get_conn() as conn: conn.execute("UPDATE devices SET tenant_id = ? WHERE device_id = ?", (tS, DID))
assert not [i for i in db.robot_alarms(DID) if i["label"].startswith("Class")]  # the robot was sold: no events of the old owner

# ---------- Limits, export, deleting ----------
db.EVENTS_MAX = 1; assert "full" in c.post("/api/events", json=body, headers=A).json()["detail"]; db.EVENTS_MAX = 1000
for i in range(25):  # phone alarms of one person do not use up another's
    ok(c.post("/api/alarms", json={"kind": "reminder", "label": "x", "seconds_from_now": 5000}, headers=S))
ok(c.post("/api/alarms", json={"kind": "reminder", "label": "Pick up Priya", "seconds_from_now": 5000}, headers=A)); assert "Pick up Priya" in see(A)
assert "Delhi trip" in c.get("/api/tenant/export", headers=A).text
ok(c.request("DELETE", "/api/tenant", json={"password": "pw-123456"}, headers=A))
with db.get_conn() as conn: assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0
print("all calendar checks passed")
