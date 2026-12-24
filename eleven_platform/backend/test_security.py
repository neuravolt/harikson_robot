"""Security checks for robot login, registration and pairing. Run: python3 test_security.py
Uses a throwaway database; never touches eleven.db."""

import json
import logging
import os
import tempfile
import time

os.environ["ELEVEN_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ.pop("ELEVEN_ALLOW_TEST_TOKEN", None)
os.environ["HARIKSON_ADMIN_EMAILS"] = "boss@x.in"

from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

import db  # noqa: E402
import server  # noqa: E402


async def _no_tts(*_a, **_k):  # no network TTS in tests
    return b""
server.tts_pcm_async = _no_tts

logging.getLogger("httpx").setLevel(logging.WARNING)
db.init_db()
c = TestClient(server.app)


def auth(email):
    r = c.post("/api/auth/register", json={"email": email, "password": "pw-123456"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def pair(headers, device_id, code):
    return c.post("/api/devices/pair", json={"device_id": device_id, "pair_code": code}, headers=headers)


def hello(ws, device_id, token):
    ws.send_text(json.dumps({"type": "hello", "device_id": device_id, "token": token}))
    return json.loads(ws.receive_text())


# No accounts yet: test-token must not create a default admin account
db.ALLOW_TEST_TOKEN = True
assert db.ensure_dev_device("PR-0", "test-token") is None
with db.get_conn() as conn:
    assert conn.execute("SELECT COUNT(*) FROM tenants").fetchone()[0] == 0

A, B = auth("a@x.in"), auth("b@x.in")

# Database file cannot be downloaded through the web-app route
assert not c.get("/..%2f..%2fbackend%2feleven.db").content.startswith(b"SQLite format 3"), "database leaked"

# Website at /, customer app at /app/, admin panel at /admin/ (needs the built frontend, as in CI)
if os.path.isdir(server.FRONTEND_DIST):
    go = lambda p: c.get(p, follow_redirects=False)  # noqa: E731
    assert "Buy now" in go("/").text and 'id="root"' in go("/app/").text and "Harikson admin" in go("/admin/").text
    assert go("/privacy/").status_code == 200 and go("/nothing").status_code == 404
    assert go("/admin/").headers["x-frame-options"] == "DENY"
    assert go("/app?join=X").headers["location"] == "/app/?join=X"
    assert go("/?pair=PR-1").headers["location"] == "/app/?pair=PR-1"   # stickers printed before the move

# test-token: off by default; dev mode binds a new robot to the first account (A)
db.ALLOW_TEST_TOKEN = False
assert db.ensure_dev_device("PR-1", "test-token") is None
db.ALLOW_TEST_TOKEN = True
assert db.ensure_dev_device("PR-1", "test-token")
db.ALLOW_TEST_TOKEN = False
assert db.ensure_dev_device("PR-1", "test-token") is None  # stored test-token refused outside dev mode

# /v1/register: factory secret -> per-robot token; re-register rotates it
secret = db.add_inventory("PR-2")
assert c.post("/v1/register", json={"device_id": "PR-2", "factory_secret": "wrong"}).status_code == 401
assert c.post("/v1/register", json={"device_id": "PR-9", "factory_secret": secret}).status_code == 401
old = c.post("/v1/register", json={"device_id": "PR-2", "factory_secret": secret}).json()["device_token"]
tok = c.post("/v1/register", json={"device_id": "PR-2", "factory_secret": secret}).json()["device_token"]
assert db.ensure_dev_device("PR-2", old) is None
assert db.ensure_dev_device("PR-2", tok) == {"device_id": "PR-2", "tenant_id": None}  # registered, not paired
db.ALLOW_TEST_TOKEN = True
assert db.ensure_dev_device("PR-2", "test-token") is None  # registered robot never takes test-token
db.ALLOW_TEST_TOKEN = False

# Unpaired robot gets a pairing code over its connection; pairing makes it log in again
with c.websocket_connect("/v1/device") as ws:
    ws.send_text("not json")  # bad JSON does not drop the connection
    msg = hello(ws, "PR-2", tok)
    assert msg["type"] == "pair_required" and len(msg["pair_code"]) == 6
    assert pair(B, "PR-2", "000000" if msg["pair_code"] != "000000" else "111111").status_code == 400
    r = pair(B, "PR-2", msg["pair_code"])
    assert r.status_code == 200 and "device_token" not in r.json()["device"]
    try:
        while True:
            ws.receive_text()
    except WebSocketDisconnect as e:
        assert e.code == 4000
    assert pair(B, "PR-2", msg["pair_code"]).status_code == 400  # code is one-time
assert db.ensure_dev_device("PR-2", tok)["tenant_id"]

# Paired robot logs in with its token; tokens never reach the portal
with c.websocket_connect("/v1/device") as ws:
    assert hello(ws, "PR-2", tok)["type"] == "welcome"
assert all("device_token" not in d for d in c.get("/api/devices", headers=B).json()["devices"])

# Wrong codes lock the code after 5 tries
code = db.new_pair_code("PR-2")
for _ in range(5):
    pair(A, "PR-2", "999999" if code != "999999" else "888888")
assert pair(A, "PR-2", code).status_code == 400

# Ownership checks on alarms, routines, mesh nodes (A owns PR-1, B owns PR-2)
assert c.post("/api/alarms", json={"device_id": "PR-1", "label": "x"}, headers=B).status_code == 404
assert c.post("/api/routines", json={"device_id": "PR-1", "name": "r", "trigger_time": "07:00", "actions": []}, headers=B).status_code == 404
assert c.post("/api/alarms", json={"device_id": "PR-2", "label": "x"}, headers=B).status_code == 200
node = {"node_id": "n1", "name": "lamp"}
assert c.post("/api/mesh/nodes", json={**node, "gateway_device_id": "PR-1"}, headers=B).status_code == 404
assert c.post("/api/mesh/nodes", json={**node, "gateway_device_id": "PR-1"}, headers=A).status_code == 200
assert c.post("/api/mesh/nodes", json={**node, "gateway_device_id": "PR-2"}, headers=B).status_code == 409

# Transfer: A pairs PR-2 with a fresh code; B's alarms on it are removed, B loses access
assert pair(A, "PR-2", db.new_pair_code("PR-2")).status_code == 200
assert c.get("/api/alarms", headers=B).json()["alarms"] == []
assert c.post("/api/alarms", json={"device_id": "PR-2", "label": "x"}, headers=B).status_code == 404

# Re-register without reset keeps the owner (token refresh only)
tok = c.post("/v1/register", json={"device_id": "PR-2", "factory_secret": secret}).json()["device_token"]
assert db.ensure_dev_device("PR-2", tok)["tenant_id"]

# BOOT-button factory reset: robot unpaired, old owner's alarms gone, old token dead
assert c.post("/api/alarms", json={"device_id": "PR-2", "label": "wake"}, headers=A).status_code == 200
new = c.post("/v1/register", json={"device_id": "PR-2", "factory_secret": secret, "reset": True}).json()["device_token"]
assert db.ensure_dev_device("PR-2", tok) is None
assert db.ensure_dev_device("PR-2", new) == {"device_id": "PR-2", "tenant_id": None}
assert all(a["device_id"] != "PR-2" for a in c.get("/api/alarms", headers=A).json()["alarms"])
assert all(d["device_id"] != "PR-2" for d in c.get("/api/devices", headers=A).json()["devices"])

# Lost-device block: owner pairs PR-2 again, marks it lost
assert pair(A, "PR-2", db.new_pair_code("PR-2")).status_code == 200
assert c.post("/api/devices/PR-2/lost", json={"lost": True}, headers=B).status_code == 404  # not B's robot
assert c.post("/api/devices/PR-1/lost", json={"lost": True}, headers=A).status_code == 400  # test-token robot
assert c.post("/api/devices/PR-2/lost", json={"lost": True}, headers=A).status_code == 200
assert next(d for d in c.get("/api/devices", headers=A).json()["devices"] if d["device_id"] == "PR-2")["lost"] == 1
assert db.ensure_dev_device("PR-2", new) is None  # cannot log in
assert c.post("/v1/register", json={"device_id": "PR-2", "factory_secret": secret, "reset": True}).status_code == 401  # BOOT reset does not escape
assert any(d["device_id"] == "PR-2" for d in c.get("/api/devices", headers=A).json()["devices"])  # owner kept
assert c.post("/api/devices/PR-2/lost", json={"lost": False}, headers=A).status_code == 200
assert db.ensure_dev_device("PR-2", new)["tenant_id"]  # found: same token works again

# OTA: versions compare as numbers; offer only when newer; download needs the robot's token
import hashlib  # noqa: E402
assert db.version_key("0.10.0") > db.version_key("0.9.9") and db.version_key("x") == ()
db.RELEASES_DIR = os.path.join(os.path.dirname(os.environ["ELEVEN_DB_PATH"]), "releases")
os.makedirs(db.RELEASES_DIR, exist_ok=True)
image = b"\xe9" + os.urandom(5000)
open(os.path.join(db.RELEASES_DIR, "0.10.0.bin"), "wb").write(image)
db.add_release("0.10.0", hashlib.sha256(image).hexdigest(), len(image))
db.add_release("0.9.0", "x" * 64, 1)
assert server.ota_offer("0.10.0") is None
offer = server.ota_offer("0.9.9")
assert offer["version"] == "0.10.0" and offer["size"] == len(image)
with c.websocket_connect("/v1/device") as ws:
    ws.send_text(json.dumps({"type": "hello", "device_id": "PR-2", "token": new, "fw": "0.1.0"}))
    assert json.loads(ws.receive_text())["type"] == "welcome"
    assert json.loads(ws.receive_text())["type"] == "alarms"
    assert json.loads(ws.receive_text()) == offer
get = lambda tok, dev="PR-2", v="0.10.0": c.get(f"/v1/firmware/{v}", headers={"X-Device-Id": dev, "Authorization": f"Bearer {tok}"})  # noqa: E731
assert get("wrong").status_code == 401
assert get(new, dev="PR-1").status_code == 401  # someone else's token
assert get(new, v="0.9.0").status_code == 404  # only the latest is served
r = get(new)
assert r.status_code == 200 and hashlib.sha256(r.content).hexdigest() == offer["sha256"]

# Alarms on the robot: list at login, resent when the owner adds or deletes one
db.RELEASES_DIR = "/nonexistent"  # no OTA offer from here on
db.add_release("0.0.1", "y" * 64, 1)
with db.get_conn() as conn:
    conn.execute("DELETE FROM firmware_releases WHERE version != '0.0.1'")
with c.websocket_connect("/v1/device") as ws:
    ws.send_text(json.dumps({"type": "hello", "device_id": "PR-2", "token": new, "fw": "0.1.0"}))
    assert json.loads(ws.receive_text())["type"] == "welcome"
    start = json.loads(ws.receive_text())
    assert start["type"] == "alarms"
    r = c.post("/api/alarms", json={"device_id": "PR-2", "label": "school " * 20, "trigger_at": 2000000000, "repeat_daily": True}, headers=A)
    aid = r.json()["alarm"]["id"]
    items = json.loads(ws.receive_text())["items"]
    mine = next(i for i in items if i["id"] == aid)
    assert mine["at"] == 2000000000 and mine["daily"] is True and len(mine["label"]) == 40
    assert c.delete(f"/api/alarms/{aid}", headers=B).json() == {"ok": True}  # other account: nothing happens
    assert c.delete(f"/api/alarms/{aid}", headers=A).status_code == 200
    assert all(i["id"] != aid for i in json.loads(ws.receive_text())["items"])
    # Volume + / - on the robot: the app shows it; nonsense is ignored, the link stays up
    vol = lambda: next(d["volume"] for d in c.get("/api/devices", headers=A).json()["devices"] if d["device_id"] == "PR-2")  # noqa: E731
    for sent, want in ((40, 40), ("x", 40), (None, 40), (True, 40), (250, 100), (-5, 0), (70, 70)):
        ws.send_text(json.dumps({"type": "volume", "volume": sent}))
        ws.send_text(json.dumps({"type": "status", "rssi": -50}))
        for _ in range(50):
            if vol() == want: break
            time.sleep(.02)
        assert vol() == want, (sent, vol())
db.create_alarm(db.ensure_dev_device("PR-2", new)["tenant_id"], "PR-2", "alarm", "old", 1, False)
with db.get_conn() as conn:
    conn.execute("UPDATE alarms SET fired = 1 WHERE label = 'old'")
assert all(i["label"] != "old" for i in db.robot_alarms("PR-2"))  # fired alarms not sent

# Indexes exist
with db.get_conn() as conn:
    assert conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'").fetchone()[0] >= 12

with db.get_conn() as conn:
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"

# AI provider switch: super admin only, validated, used by robot replies
import llm  # noqa: E402
assert c.get("/api/admin/llm", headers=A).status_code == 403
assert c.put("/api/admin/llm", json={"provider": "claude"}, headers=A).status_code == 403
assert c.get("/api/tenant/me", headers=A).json()["is_admin"] is False
CUST = auth("boss@x.in")
assert c.get("/api/admin/llm", headers=CUST).status_code == 403   # the customer app's login never opens the admin panel
assert c.get("/api/tenant/me", headers=CUST).json()["is_admin"] is False
ADM = lambda e, p="pw-123456": c.post("/api/auth/admin", json={"email": e, "password": p})  # noqa: E731
assert ADM("a@x.in").status_code == 401                           # right password, not an admin
BOSS = {"Authorization": f"Bearer {ADM('boss@x.in').json()['token']}"}
assert server.jwt.decode(BOSS["Authorization"][7:], server.JWT_SECRET, algorithms=["HS256"])["exp"] <= time.time() + 7200
assert [ADM("boss@x.in", "wrong").status_code for _ in range(6)] == [401] * 5 + [429]
assert ADM("boss@x.in").status_code == 429                        # locked for this IP, even with the right password
server.ADMIN_FAILS.clear()
assert c.get("/api/tenant/me", headers=BOSS).json()["is_admin"] is True
assert server.llm_config()["provider"] == "gemini"  # default
assert c.put("/api/admin/llm", json={"provider": "nope"}, headers=BOSS).status_code == 400
assert c.put("/api/admin/llm", json={"provider": "custom"}, headers=BOSS).status_code == 400  # needs URL
assert c.put("/api/admin/llm", json={"provider": "custom", "base_url": "file:///etc/passwd"}, headers=BOSS).status_code == 400
assert c.put("/api/admin/llm", json={"provider": "claude", "model": "x; rm -rf"}, headers=BOSS).status_code == 400
r = c.put("/api/admin/llm", json={"provider": "claude", "model": "claude-haiku-5-5"}, headers=BOSS)
assert r.status_code == 200 and r.json()["active"] == "claude"
assert server.llm_config() == {"provider": "claude", "model": "claude-haiku-5-5", "base_url": ""}
assert "key" not in json.dumps(r.json()).replace("key_set", "")  # keys never sent to the portal
seen = {}
def fake_stream(cfg, system, turns, tools=None):
    seen.update(cfg=cfg, turns=turns)
    yield "Hello there. "
    yield "How can I help?"
REAL_STREAM = llm.stream_reply
llm.stream_reply = fake_stream
import asyncio  # noqa: E402
async def run_turn():
    q = asyncio.Queue()
    await asyncio.to_thread(server.stream_llm_sentences_sync, "hi", [], db.get_tenant_by_id(
        server.jwt.decode(BOSS["Authorization"][7:], server.JWT_SECRET, algorithms=["HS256"])["sub"]), q, asyncio.get_running_loop())
    out = []
    while (s := await q.get()) is not None:
        out.append(s)
    return out
assert asyncio.run(run_turn()) == ["Hello there.", "How can I help?"]
assert seen["cfg"]["provider"] == "claude" and seen["turns"][-1] == {"role": "user", "content": "hi"}
for k in ("GEMINI_API_KEY", "OPENAI_API_KEY"):
    os.environ.pop(k, None)
os.environ["ANTHROPIC_API_KEY"] = "x"
llm.check_latency = lambda cfg: {"ok": True, "first_ms": 5, "total_ms": 9, "reply": "hi"}
res = c.post("/api/admin/llm/check", json={}, headers=BOSS).json()["results"]
assert [x["provider"] for x in res] == ["claude"], res  # only providers with a key

# AI tools: every value the AI sends is checked; actions really happen
class FakeWS:
    def __init__(self): self.sent = []
    async def send_text(self, t): self.sent.append(json.loads(t))
boss_tid = server.jwt.decode(BOSS["Authorization"][7:], server.JWT_SECRET, algorithms=["HS256"])["sub"]
boss = db.get_tenant_by_id(boss_tid)
st = {"tenant_id": boss_tid, "device_id": "PR-TOOLS", "volume": 70}
ws = FakeWS()
tool = lambda n, a: asyncio.run(server.run_tool(ws, st, boss, n, a))  # noqa: E731
assert tool("set_volume", {"level": 150}) == "Volume set to 100 percent." and st["volume"] == 100
assert ws.sent[-1] == {"type": "config", "volume": 100}
assert "did not catch" in tool("set_volume", {"level": "loud"})
assert tool("set_timer", {"seconds": 300}) == "Timer set for 5 minutes."
assert "24 hours" in tool("set_timer", {"seconds": 0})
assert "could not understand" in tool("set_alarm", {"time": "25:00", "kind": "alarm"})
assert "could not understand" in tool("set_alarm", {"time": "06:00", "date": "2020-01-01", "kind": "alarm"})
r = tool("set_alarm", {"time": "06:30", "kind": "alarm", "daily": True})
assert r.startswith("Alarm set for 6:30 AM") and r.endswith("every day."), r
r = tool("set_alarm", {"time": "21:00", "kind": "reminder", "label": "take medicine"})
assert r.startswith("I will remind you to take medicine at 9:00 PM"), r
mine = [a for a in db.list_alarms(boss_tid) if a["device_id"] == "PR-TOOLS"]
assert sorted(a["kind"] for a in mine) == ["alarm", "reminder", "timer"]
assert "take medicine" in tool("list_alarms", {}) and tool("list_alarms", {"kind": "alarm"}).startswith("You have 1:")
assert tool("cancel_alarm", {"time": "6:30"}) == "Cancelled."
assert "could not find" in tool("cancel_alarm", {"time": "07:45"})
assert tool("add_to_list", {"item": "milk", "list": "todo"}) == "Added milk to your to-do list."
assert tool("my_list", {"action": "read", "list": "todo"}) == "Your to-do list has 1: milk." and tool("my_list", {"action": "read"}) == "Your shopping list is empty."
for x in ("Amul milk", "milk powder", "rice"): tool("add_to_list", {"item": x})
assert tool("my_list", {"action": "read"}) == "Your shopping list has 3: Amul milk, milk powder, rice."
assert tool("my_list", {"action": "remove", "item": "milk"}).startswith("Which one") and "not on your" in tool("my_list", {"action": "remove", "item": "ice"}) and "not on your" in tool("my_list", {"action": "remove"})
assert tool("my_list", {"action": "remove", "item": "amul milk"}) == "I took Amul milk off your shopping list." and tool("my_list", {"action": "remove", "item": "milk", "list": "todo"}) == "I took milk off your to-do list."
# one kind only: "cancel the timer" leaves the 9 o'clock medicine, and an alarm at 9 is not that medicine
tool("set_timer", {"seconds": 600}); tool("set_alarm", {"time": "21:05", "kind": "medicine", "label": "BP tablet"}); tool("set_alarm", {"time": "21:05", "kind": "alarm"})
assert "9 minutes" in tool("list_alarms", {"kind": "timer"}) or "10 minutes left" in tool("list_alarms", {"kind": "timer"})
assert tool("cancel_alarm", {"all": True, "kind": "timer"}).startswith("Cancelled") and tool("cancel_alarm", {"all": True, "kind": "timer"}) == "You have no timer set."
assert tool("cancel_alarm", {"time": "21:05", "kind": "alarm"}) == "Cancelled." and "BP tablet" in tool("list_alarms", {"kind": "reminder"}) and tool("cancel_alarm", {"time": "21:05", "kind": "alarm"}) == "You have no alarm set at that time."
assert tool("set_alarm", {"time": "21:10", "kind": "reminder", "label": "gas band karna"}).endswith(": gas band karna.")
# Tomorrow's weather: the right day, and only the hours that are still to come
sky = lambda d, *rain: {"date": d, "maxtempC": "26", "mintempC": "16", "hourly": [{"time": str(i * 300), "chanceofrain": str(r), "weatherDesc": [{"value": "Clear "}]} for i, r in enumerate(rain)]}  # noqa: E731
week = [sky("2026-12-24", 90, 0, 0, 0, 0, 0, 0, 5), sky("2026-12-25", 0, 0, 0, 0, 70, 0, 0, 0), sky("2026-12-26", 0, 0, 0, 0, 0, 0, 40, 0)]
at = server.datetime(2026, 12, 24, 14, 0)
assert server.say_forecast("Delhi", week, "tomorrow", at) == "Tomorrow in Delhi: clear, 16 to 26 degrees Celsius. It will probably rain, the chance is 70 percent."
assert "unlikely, the chance is 5 percent" in server.say_forecast("Delhi", week, "today", at) and "It may rain, the chance is 40" in server.say_forecast("Delhi", week, "day_after", at) and server.say_forecast("Delhi", week, "today", at.replace(hour=23))
# The weather card in the app
week[1]["hourly"][5]["weatherDesc"][0]["value"] = "Smoky haze"  # 3 o'clock: Noon shows 12 o'clock, like the big picture
week[0]["hourly"][4]["weatherDesc"][0]["value"] = "Patchy rain nearby"
now_ = {"current_condition": [{"temp_C": "17", "FeelsLikeC": "16", "weatherDesc": [{"value": "Smoke"}]}], "nearest_area": [{"longitude": "77.2", "areaName": [{"value": "Delhi"}]}], "weather": week}
v = server.weather_view("Delhi", now_, "", at)
assert (v["temp"], v["feels"], v["kind"], v["rain"], v["high"], v["low"]) == (17, 16, "fog", 5, 26, 16) and [d["kind"] for d in v["days"]] == ["rain", "sun", "sun"], v
v = server.weather_view("Delhi", now_, "tomorrow", at)
assert v["date"] == "2026-12-25" and v["rain"] == 70 and [(p["name"], p["kind"], p["rain"]) for p in v["parts"]] == [("Morning", "sun", 0), ("Noon", "sun", 70), ("Evening", "sun", 0), ("Night", "moon", 0)], v
assert [p["name"] for p in server.weather_view("Delhi", now_, "today", at.replace(hour=19))["parts"]] == ["Evening", "Night"]
class Sky:
    def raise_for_status(self): pass
    def json(self): return now_
real_get, real_dt = server.requests.get, server.datetime
class Then(real_dt):
    @classmethod
    def now(cls, tz=None): return real_dt(2026, 12, 24, 14, 0, tzinfo=tz)
server.requests.get, server.datetime = lambda *a, **k: Sky(), Then
shown = []; assert server.fetch_weather_sync("weather", "Delhi", "", shown).startswith("In Delhi, it is 17") and shown[0]["text"].startswith("In Delhi")
bad_, now_["weather"] = now_["weather"], []; shown = []
assert server.fetch_weather_sync("weather", "Delhi", "", shown).startswith("In Delhi, it is 17") and shown == []  # no card, but still the words
now_["weather"] = bad_
r = c.post("/api/chat", json={"text": "kal barish hogi kya"}, headers=BOSS).json(); assert r["weather"][0]["when"] == "tomorrow" and r["weather"][0]["text"] == r["reply"], r
assert "weather" not in c.post("/api/chat", json={"text": "12 times 12"}, headers=BOSS).json()
# "weather in Mumbai and should I wear a jacket": the AI looks it up, then answers all of it. If it cannot, the weather is the answer
asked = []
def two_steps(cfg, system, turns, tools=None):
    asked.append((system, turns, tools))
    return iter([{"tool": "get_weather", "args": {"city": "Mumbai"}}] if tools else ["No jacket needed, ", "it is 17 degrees."])
was, llm.quick_reply = llm.quick_reply, two_steps
r = c.post("/api/chat", json={"text": "weather in mumbai and should i wear a jacket"}, headers=BOSS).json()
assert r["reply"] == "No jacket needed, it is 17 degrees." and r["weather"][0]["place"] == "Mumbai" and len(asked) == 2 and "In Mumbai, it is 17" in asked[1][0] and asked[1][1][-1]["content"].endswith("jacket"), r
def limit(cfg, system, turns, tools=None):
    if tools: return iter([{"tool": "get_weather", "args": {"city": "Mumbai"}}])
    raise ValueError("limit")
llm.quick_reply = limit
assert [t["name"] for t in asked[0][2] if t.get("must")] == ["get_weather"]  # Gemini may not guess it
assert c.post("/api/chat", json={"text": "weather in mumbai and should i wear a jacket"}, headers=BOSS).json()["reply"].startswith("In Mumbai, it is 17")
llm.quick_reply = was
server.requests.get, server.datetime = real_get, real_dt
r = c.post("/api/chat", json={"text": "wave your hand"}, headers=BOSS).json(); assert "robot" in r["reply"] and not r["did"], r  # no robot is on: says so
# "make it 6": the name, the day and the repeat stay
day2 = (server.datetime.now(server.IST) + server.timedelta(days=2)).strftime("%Y-%m-%d")
tool("set_alarm", {"time": "17:03", "date": day2, "kind": "reminder", "label": "dentist"})
r = tool("change_alarm", {"time": "17:03", "new_time": "18:04"}); assert r.startswith("Changed: dentist is now at 6:04 PM"), r
a_ = [a for a in db.list_alarms(boss_tid) if a["label"] == "dentist"]; assert len(a_) == 1 and server.datetime.fromtimestamp(a_[0]["trigger_at"], server.IST).strftime("%Y-%m-%d %H:%M") == day2 + " 18:04" and a_[0]["kind"] == "reminder"
assert "could not find" in tool("change_alarm", {"time": "17:03", "new_time": "18:04"}) and "understand" in tool("change_alarm", {"time": "18:04", "new_time": "99:00"}) and any(a["label"] == "dentist" for a in db.list_alarms(boss_tid))
assert tool("change_event", {"title": "dentist", "new_time": "19:05"}).startswith("Changed: dentist is now at 7:05 PM") and "calendar" in tool("change_event", {"title": "plumber", "new_time": "19:05"})
assert tool("cancel_event", {"title": "Dentist"}) == "Cancelled: dentist." and not any(a["label"] == "dentist" for a in db.list_alarms(boss_tid))
# Some weekdays, and no "today, every day"
r = tool("set_alarm", {"time": "07:00", "kind": "alarm", "days": ["fri", "mon", "x"]}); assert r == "Alarm set for 7:00 AM every Monday, Friday.", r
a_ = next(a for a in db.list_alarms(boss_tid) if a["days"]); assert a_["days"] == "15" and time.gmtime(a_["trigger_at"] + 19800).tm_wday in (0, 4) and not a_["repeat_daily"]; db.delete_alarm(boss_tid, a_["id"])
assert tool("set_alarm", {"time": "07:00", "kind": "alarm", "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}) == "Alarm set for 7:00 AM every day."; db.delete_alarm(boss_tid, next(a for a in db.list_alarms(boss_tid) if a["repeat_daily"])["id"])
# Hindi from an AI that does not name its charset
raw = server.requests.Response(); raw.status_code, raw.raw = 200, __import__("io").BytesIO('data: {"x": "नमस्ते é"}\n\n'.encode()); raw.headers["Content-Type"] = "text/event-stream"
raw.encoding = server.requests.utils.get_encoding_from_headers(raw.headers); assert list(llm._sse_json(raw)) == [{"x": "नमस्ते é"}]
# These never ask the AI
def no_ai(*a, **k): raise AssertionError("the AI was asked")
def without_ai(text, history=()):
    async def go():
        q = asyncio.Queue()
        await asyncio.to_thread(server.stream_llm_sentences_sync, text, list(history), boss, q, asyncio.get_running_loop(), 70)
        out = []
        while (x := await q.get()) is not None: out.append(x)
        return out
    was, llm.quick_reply = llm.quick_reply, no_ai
    try: return asyncio.run(go())
    finally: llm.quick_reply = was
assert without_ai("What is 12 times 12?") == ["12 times 12 is 144."] and without_ai("what's on my shopping list")[0]["tool"] == "my_list" and without_ai("remind me to call mummy at 6 pm")[0]["args"]["label"] == "call mummy"
old = {"user_text": "weather", "reply_text": "It is hot.", "created_at": time.time()}
assert without_ai("say that again", [old]) == ["It is hot."] and without_ai("say that again", [{**old, "reply_text": "I read out the calendar."}]) != ["I read out the calendar."] and without_ai("say that again", [{**old, "created_at": 5}]) != ["It is hot."]
assert tool("gesture", {"name": "raise"}) == "Sure!" and ws.sent[-1]["name"] == "raise"
assert tool("no_such_tool", {}) == ""
assert tool("cancel_alarm", {"all": True}).startswith("Cancelled")

# Tool calls reach the robot in order with the spoken text
def fake_tools(cfg, system, turns, tools):
    assert {t["name"] for t in tools} >= {"set_alarm", "set_volume"}
    yield "Okay. "
    yield {"tool": "set_volume", "args": {"level": 20}}
llm.stream_reply = fake_tools
async def collect():
    q = asyncio.Queue()
    await asyncio.to_thread(server.stream_llm_sentences_sync, "quieter", [], boss, q, asyncio.get_running_loop(), 70)
    out = []
    while (x := await q.get()) is not None:
        out.append(x)
    return out
assert asyncio.run(collect()) == ["Okay.", {"tool": "set_volume", "args": {"level": 20}}]

# Provider adapters turn each API's tool-call format into the same dict
import importlib  # noqa: E402
llm = importlib.reload(llm)
class FakeResp:
    def __init__(self, lines): self.lines = lines
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def raise_for_status(self): pass
    def iter_lines(self, decode_unicode=True): return iter(self.lines)
llm.HTTP.post = lambda *a, **k: FakeResp([
    'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"name":"set_timer","arguments":"{\\"sec"}}]}}]}',
    'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"onds\\": 60}"}}]}}]}',
    "data: [DONE]"])
assert list(llm.stream_reply({"provider": "openai"}, "s", [], server.TOOLS)) == [{"tool": "set_timer", "args": {"seconds": 60}}]
llm.HTTP.post = lambda *a, **k: FakeResp([
    'data: {"candidates":[{"content":{"parts":[{"text":"Sure. "},{"functionCall":{"name":"gesture","args":{"name":"wave"}}}]}}]}'])
assert list(llm.stream_reply({"provider": "gemini"}, "s", [], server.TOOLS)) == ["Sure. ", {"tool": "gesture", "args": {"name": "wave"}}]
# Google can break off in the middle of an answer: it is asked again, or ends with the last full sentence. Never half a sentence
chunk = lambda t: "data: " + json.dumps({"candidates": [{"content": {"parts": [{"text": t}]}}]})  # noqa: E731
BUSY = 'data: {"error": {"code": 503, "message": "high demand"}}'


def answers(*tries):
    left, keep = list(tries), (llm.HTTP.post, server.llm, server.llm_config)
    llm.HTTP.post = lambda *a, **k: FakeResp(left.pop(0)); server.llm = llm; server.llm_config = lambda: {"provider": "gemini", "model": "gemini-3.5-flash-lite"}

    async def go():
        q_, out = asyncio.Queue(), []
        await asyncio.to_thread(server.stream_llm_sentences_sync, "tell me about the sea", [], boss, q_, asyncio.get_running_loop())
        while (x := await q_.get()) is not None: out.append(x)
        return out
    try: return asyncio.run(go())
    finally: llm.HTTP.post, server.llm, server.llm_config = keep


assert answers([chunk("The sea is"), BUSY], [chunk("The sea is big.")]) == ["The sea is big."]
assert answers([chunk("The sea is big. It is al"), BUSY]) == ["The sea is big."]
assert answers([chunk("The sea"), BUSY], [chunk("The"), BUSY]) == [server.AI_DOWN]
post = llm.HTTP.post; two = [[chunk("Once upon a"), BUSY], [chunk("Once upon a time.")]]; llm.HTTP.post = lambda *a, **k: FakeResp(two.pop(0))
assert llm.whole({"provider": "gemini", "model": "gemini-3.5-flash-lite"}, "s", []) == "Once upon a time."
llm.HTTP.post = post
sent, plain_post = [], llm.HTTP.post
llm.HTTP.post = lambda *a, **k: sent.append(k["json"]) or plain_post()
must = [{**t, "must": True} if t["name"] == "get_weather" else t for t in server.TOOLS]
for p_ in ("gemini", "openai"): list(llm.stream_reply({"provider": p_}, "s", [], must)); list(llm.stream_reply({"provider": p_}, "s", [], server.TOOLS))
assert sent[0]["toolConfig"]["functionCallingConfig"] == {"mode": "ANY", "allowedFunctionNames": ["get_weather"]} and "toolConfig" not in sent[1]
assert sent[2]["tool_choice"]["function"]["name"] == "get_weather" and "tool_choice" not in sent[3] and '"must"' not in json.dumps(sent)
llm.HTTP.post = plain_post

# Super admin panel: admins only; firmware upload checked like release.py
for path in ("/api/admin/overview", "/api/admin/users", "/api/admin/robots", "/api/admin/firmware"):
    assert c.get(path, headers=A).status_code == 403, path
    assert c.get(path, headers=BOSS).status_code == 200, path
ov = c.get("/api/admin/overview", headers=BOSS).json()
assert ov["users"] >= 3 and "usage" in ov
users = c.get("/api/admin/users", headers=BOSS).json()["users"]
assert all("password_hash" not in u for u in users) and any(u["email"] == "boss@x.in" for u in users)
robots = c.get("/api/admin/robots", headers=BOSS).json()["robots"]
assert any(r["device_id"] == "PR-2" for r in robots) and all("token" not in json.dumps(r) for r in robots)
assert c.post("/api/admin/factory", json={"device_ids": ["PR-ABCDEF12"]}, headers=A).status_code == 403
assert c.post("/api/admin/factory", json={"device_ids": ["bad id"]}, headers=BOSS).status_code == 400
fac = c.post("/api/admin/factory", json={"device_ids": ["pr-abcdef12"]}, headers=BOSS).json()["robots"][0]
assert fac["device_id"] == "PR-ABCDEF12" and len(fac["secret"]) > 30 and fac["qr_svg"].startswith("<svg")
assert c.post("/api/admin/factory", json={"device_ids": ["PR-ABCDEF12"]}, headers=BOSS).json()["robots"][0]["error"]
assert c.post("/v1/register", json={"device_id": "PR-ABCDEF12", "factory_secret": fac["secret"]}).status_code == 200
assert c.post("/api/admin/robots/PR-ABCDEF12/lost", json={"lost": True}, headers=A).status_code == 403
assert c.post("/api/admin/robots/PR-ABCDEF12/lost", json={"lost": True}, headers=BOSS).status_code == 200
assert c.post("/v1/register", json={"device_id": "PR-ABCDEF12", "factory_secret": fac["secret"]}).status_code != 200
assert c.post("/api/admin/robots/PR-ABCDEF12/lost", json={"lost": False}, headers=BOSS).status_code == 200
assert c.post("/api/admin/robots/PR-NOPE/lost", json={"lost": True}, headers=BOSS).status_code == 404
db.RELEASES_DIR = tempfile.mkdtemp()
up = lambda data, v, h=BOSS: c.post(f"/api/admin/firmware?version={v}", content=data, headers=h)  # noqa: E731
top = (db.latest_release() or {}).get("version", "0.0.0")
nxt = ".".join(map(str, db.version_key(top)[:-1] + (db.version_key(top)[-1] + 1,)))
assert up(b"\xe9" + b"x" * 100, "9.9.9", A).status_code == 403
assert up(b"MZ" + b"x" * 100, nxt).status_code == 400          # not an ESP32 image
assert up(b"\xe9" + b"x" * 100, "abc").status_code == 400       # bad version
r = up(b"\xe9" + b"x" * 100, nxt)
assert r.status_code == 200 and r.json()["size"] == 101, r.text
assert up(b"\xe9" + b"x" * 100, nxt).status_code == 400        # not higher than the last
assert c.get("/api/admin/firmware", headers=BOSS).json()["releases"][0]["version"] == nxt
os.remove(os.path.join(db.RELEASES_DIR, f"{nxt}.bin"))

# Speech providers: admin only, key needed, paid failure falls back to free
import speech  # noqa: E402
assert c.get("/api/admin/speech", headers=A).status_code == 403
assert c.get("/api/admin/speech", headers=BOSS).json()["stt"] == "google"
os.environ.pop("DEEPGRAM_API_KEY", None)
assert c.put("/api/admin/speech", json={"stt": "deepgram", "tts": "edge"}, headers=BOSS).status_code == 400  # no key
assert c.put("/api/admin/speech", json={"stt": "x", "tts": "edge"}, headers=BOSS).status_code == 400
os.environ["DEEPGRAM_API_KEY"] = "test-not-real"
r = c.put("/api/admin/speech", json={"stt": "deepgram", "tts": "edge", "openai_voice": "coral"}, headers=BOSS)
assert r.status_code == 200 and r.json()["stt"] == "deepgram"
calls = []
speech._deepgram = lambda wav, lang: (_ for _ in ()).throw(RuntimeError("down"))
speech._google = lambda wav, lang: calls.append(lang) or "hello"
assert speech.transcribe(b"wav", "hi-IN", server.speech_config()) == "hello" and calls == ["hi-IN"]
assert "Devanagari" in server._system_prompt({**boss, "tts_voice": "hi-IN-SwaraNeural"})
assert "Devanagari" not in server._system_prompt(boss)
assert server._extract_song_query("अरिजीत सिंह का गाना बजाओ") == "अरिजीत सिंह"
assert server._extract_song_query("gaana bajao") == ""
c.put("/api/admin/speech", json={"stt": "google", "tts": "edge"}, headers=BOSS)

# Personal memory: by voice (tools) and portal; only the owner's own
assert tool("remember", {"fact": "Mother's birthday is 5 March"}) == "Okay, I will remember that."
mid = db.list_memories(boss_tid)[-1]["id"]
assert "5 March" in server._system_prompt(boss) and f"{mid}: " in server._system_prompt(boss)
assert c.get("/api/memories", headers=A).json()["memories"] == []           # other accounts see nothing
assert c.delete(f"/api/memories/{mid}", headers=A).status_code == 404       # nor delete it
r = c.post("/api/memories", json={"text": "Likes masala chai"}, headers=BOSS)
assert r.status_code == 200 and len(c.get("/api/memories", headers=BOSS).json()["memories"]) == 2
assert c.post("/api/memories", json={"text": ""}, headers=BOSS).status_code == 422
assert tool("forget", {"id": mid}) == "Okay, I forgot it." and "could not find" in tool("forget", {"id": mid})
assert c.delete(f"/api/memories/{r.json()['id']}", headers=BOSS).status_code == 200

# Circles: invite code joins; roles; messages by person, circle or own robot; block; mute; quiet hours
tid_of = lambda h: server.jwt.decode(h["Authorization"][7:], server.JWT_SECRET, algorithms=["HS256"])["sub"]  # noqa: E731
tA, tB = tid_of(A), tid_of(B)
with db.get_conn() as conn:
    conn.execute("UPDATE tenants SET owner_name = 'Sunita' WHERE tenant_id = ?", (tB,))
    for did, t, n in (("PR-MSG-A", tA, "Kitchen Robot"), ("PR-MSG-A2", tA, "Bedroom Robot"), ("PR-MSG-B", tB, "Mummy Robot")):
        conn.execute("INSERT INTO devices (device_id, tenant_id, name, device_token) VALUES (?, ?, ?, ?)", (did, t, n, "x" * 40))
tenA = db.get_tenant_by_id(tA)
send = lambda to, text, h=A: c.post("/api/messages", json={"to": to, "text": text}, headers=h)  # noqa: E731
assert send("Sunita", "hello").status_code == 400                     # no shared circle
circ = c.post("/api/circles", json={"name": "College Gang", "kind": "graduation", "college": "IIT", "grad_year": 2026}, headers=A).json()
assert circ["my_role"] == "owner" and len(circ["invite_code"]) == 8
assert c.post("/api/circles/join", json={"code": "WRONGCOD"}, headers=B).status_code == 400
joined = c.post("/api/circles/join", json={"code": circ["invite_code"].lower()}, headers=B).json()
assert joined["my_role"] == "member" and "invite_code" not in joined     # members do not see the code
assert c.post("/api/circles/join", json={"code": circ["invite_code"]}, headers=B).status_code == 400  # twice
cid = circ["id"]
assert c.post(f"/api/circles/{cid}/code", headers=B).status_code == 403  # member cannot reset the code
assert c.delete(f"/api/circles/{cid}/members/{tA}", headers=B).status_code == 403
assert c.get(f"/api/circles", headers=C).json()["circles"] == [] if (C := auth("c@x.in")) else False
assert c.put(f"/api/circles/{cid}", json={"name": "x"}, headers=C).status_code == 404  # outsiders see nothing
r = send("sunita", "Dinner at 8")
assert r.status_code == 200 and "online" in r.json()["detail"], r.text
inboxB = c.get("/api/messages", headers=B).json()["messages"]
assert inboxB[0]["text"] == "Dinner at 8" and inboxB[0]["circle_name"] == "College Gang" and not inboxB[0]["heard"]
assert send("College Gang", "Reunion?").status_code == 200              # whole circle
assert [m["text"] for m in db.messages_to_announce("PR-MSG-B")] == ["Dinner at 8", "Reunion?"]
c.put(f"/api/circles/{cid}/me", json={"muted": True}, headers=B)
assert db.messages_to_announce("PR-MSG-B") == [] and len(db.unheard_messages(tB)) == 2  # muted: inbox only
c.put(f"/api/circles/{cid}/me", json={"muted": False, "device_id": "PR-MSG-A"}, headers=B)  # not B's robot
assert c.put(f"/api/circles/{cid}/me", json={"device_id": "PR-MSG-A"}, headers=B).status_code == 404
assert send("kitchen", "Come down").status_code == 200                 # own robots
assert [m["text"] for m in db.messages_to_announce("PR-MSG-A")] == ["Come down"]
assert db.messages_to_announce("PR-MSG-A2") == []                      # only the robot it was for
assert server.message_targets(tenA, "kitchen robot", from_device="PR-MSG-A")[1] == []  # not to itself
spoken = []
async def fake_push(did, text, **k):
    spoken.append((did, text)); return True
real_push, server.push_tts_to_device = server.push_tts_to_device, fake_push
server.ACTIVE_DEVICES["PR-MSG-B"] = {"ws": None, "state": {"tenant_id": tB}}
with db.get_conn() as conn:
    conn.execute("UPDATE tenants SET quiet_start = '00:00', quiet_end = '23:59' WHERE tenant_id = ?", (tB,))
assert asyncio.run(server.deliver_messages("PR-MSG-B")) == 0           # quiet hours
assert asyncio.run(server.deliver_messages("PR-MSG-B", force=True)) == 2  # "play my messages" still works
assert spoken[0] == ("PR-MSG-B", f"Message from {tenA['owner_name']} in College Gang: Dinner at 8")
assert not db.unheard_messages(tB)
server.ACTIVE_DEVICES.pop("PR-MSG-B")
server.push_tts_to_device = real_push
assert c.put("/api/tenant/quiet", json={"start": "22:00", "end": ""}, headers=B).status_code == 400
assert c.put("/api/tenant/quiet", json={"start": "22:00", "end": "07:00"}, headers=B).status_code == 200
assert c.put("/api/tenant/quiet", json={"start": "25:00", "end": "07:00"}, headers=B).status_code == 422
assert c.post("/api/blocks", json={"tenant_id": tid_of(C)}, headers=B).status_code == 404  # not in a shared circle
assert c.post("/api/blocks", json={"tenant_id": tA}, headers=B).status_code == 200
assert send("Sunita", "still there?").status_code == 400               # blocked
c.delete(f"/api/blocks/{tA}", headers=B)
assert c.put(f"/api/circles/{cid}/members/{tB}", json={"role": "admin"}, headers=A).status_code == 200
c.delete(f"/api/circles/{cid}/me", headers=A)                          # owner leaves: B takes over
assert c.get("/api/circles", headers=B).json()["circles"][0]["my_role"] == "owner"
assert c.delete(f"/api/circles/{cid}", headers=B).status_code == 200
assert send("Sunita", "gone?").status_code == 400
for i in range(db.MESSAGE_INBOX_MAX + 5):
    db.add_message(tB, "x", str(i))
assert len(db.inbox(tB, 1000)) == db.MESSAGE_INBOX_MAX

# Memory suggestions wait for approval; edit; search past conversations
sid = db.add_memory(boss_tid, "Likes cricket", approved=False)["id"]
assert "cricket" not in server._system_prompt(boss)
assert c.put(f"/api/memories/{sid}", json={"approved": True, "text": "Loves cricket"}, headers=BOSS).status_code == 200
assert "Loves cricket" in server._system_prompt(boss)
assert c.put(f"/api/memories/{sid}", json={"approved": True}, headers=A).status_code == 404
assert db.add_memory(boss_tid, "loves CRICKET") is None                 # no duplicates
db.add_conversation(boss_tid, "PR-TOOLS", "My doctor appointment is on Friday", "Noted.", "chat")
assert "Friday" in tool("search_conversations", {"words": "doctor"})
st.pop("pending_memory", None)
assert tool("offer_memory", {"fact": "Daughter is called Riya"}).startswith("Should I remember that daughter")
assert st["pending_memory"] == "Daughter is called Riya"
llm.stream_reply = lambda cfg, system, turns, tools=None: iter(["Wife's name is Meena\n", "NONE"])
db.add_conversation(boss_tid, "PR-TOOLS", "My wife Meena loves gardening", "Nice.", "chat")
assert server.scan_facts_sync({"tenant_id": boss_tid, "facts_scanned_at": 0}) == 1
assert any(m["text"] == "Wife's name is Meena" and not m["approved"] for m in db.list_memories(boss_tid, approved_only=False))
assert "Good" in server.greeting_for(boss) and boss["owner_name"] in server.greeting_for(boss)

# Robot history and unpair
ev = [e["event"] for e in db.device_events("PR-ABCDEF12")]
assert "made" in ev and "registered" in ev and "lost" in ev and "found" in ev, ev
assert c.get("/api/devices/PR-MSG-A/events", headers=B).status_code == 404
assert c.delete("/api/devices/PR-MSG-A2", headers=B).status_code == 404
assert c.delete("/api/devices/PR-MSG-A2", headers=A).status_code == 200 and not db.device_owned(tA, "PR-MSG-A2")
assert c.get("/api/admin/robots/PR-MSG-A2/events", headers=BOSS).json()["events"][0]["event"] == "unpaired"

# Account: change password signs other logins out; reset link is one-use; export; delete
assert c.post("/api/auth/register", json={"email": "short@x.in", "password": "1234"}).status_code == 400
D = auth("del@x.in")
dt = tid_of(D)
assert c.put("/api/tenant/password", json={"current": "wrong", "new": "newpass-123"}, headers=D).status_code == 400
assert c.put("/api/tenant/password", json={"current": "pw-123456", "new": "short"}, headers=D).status_code == 422
r = c.put("/api/tenant/password", json={"current": "pw-123456", "new": "newpass-123"}, headers=D)
assert r.status_code == 200
assert c.get("/api/memories", headers=D).status_code == 401                 # old login is out
D = {"Authorization": "Bearer " + r.json()["token"]}
assert c.get("/api/memories", headers=D).status_code == 200
sent = []
server.send_email = lambda to, subj, body: sent.append((to, body)) or True
assert c.post("/api/auth/forgot", json={"email": "nobody@x.in"}).json()["ok"]  # same answer: no account leak
assert c.post("/api/auth/forgot", json={"email": "del@x.in"}).status_code == 200
import time as _t  # noqa: E402
_t.sleep(0.2)
assert len(sent) == 1 and sent[0][0] == "del@x.in"
token = sent[0][1].split("?reset=")[1].split()[0]
c.post("/api/auth/forgot", json={"email": "del@x.in"}); _t.sleep(0.2)
assert len(sent) == 1                                                     # one per minute
assert c.post("/api/auth/reset", json={"token": "x" * 30, "new": "another-123"}).status_code == 400
assert c.post("/api/auth/reset", json={"token": token, "new": "another-123"}).status_code == 200
assert c.post("/api/auth/reset", json={"token": token, "new": "again-12345"}).status_code == 400  # one use
assert c.get("/api/memories", headers=D).status_code == 401                 # reset signs out too
assert c.post("/api/auth/login", json={"email": "del@x.in", "password": "another-123"}).status_code == 200
D = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": "del@x.in", "password": "another-123"}).json()["token"]}
c.post("/api/memories", json={"text": "secret fact"}, headers=D)
with db.get_conn() as conn:
    conn.execute("INSERT INTO devices (device_id, tenant_id, name, device_token) VALUES ('PR-DEL', ?, 'R', ?)", (dt, "y" * 40))
ex = c.get("/api/tenant/export", headers=D).json()
assert ex["account"]["email"] == "del@x.in" and ex["memories"][0]["text"] == "secret fact" and ex["robots"][0]["device_id"] == "PR-DEL"
dump = json.dumps(ex)
assert "password" not in dump and "y" * 40 not in dump
assert c.request("DELETE", "/api/tenant", json={"password": "wrong"}, headers=D).status_code == 400
assert c.request("DELETE", "/api/tenant", json={"password": "another-123"}, headers=D).status_code == 200
assert db.get_tenant_by_id(dt) is None and db.list_memories(dt) == [] and not db.list_devices(dt)
assert c.post("/api/auth/login", json={"email": "del@x.in", "password": "another-123"}).status_code == 401

# Mic mute by voice reaches the robot
ws.sent.clear()
with db.get_conn() as conn:
    conn.execute("INSERT OR IGNORE INTO devices (device_id, tenant_id, name, device_token) VALUES ('PR-TOOLS', ?, 'T', ?)", (boss_tid, "z" * 40))
assert "Microphone off" in tool("mute_mic", {}) and ws.sent[-1] == {"type": "config", "muted": True}
assert [d for d in db.list_devices(boss_tid) if d["device_id"] == "PR-TOOLS"][0]["muted"] == 1

# Billing: server confirms payments (never the browser); webhook needs a valid signature;
# amount must match; one activation per order; admin plans, free days, refund
import base64 as _b64, hashlib as _hl, hmac as _hm, billing  # noqa: E401,E402
os.environ.pop("CASHFREE_APP_ID", None)
assert c.post("/api/billing/order", json={"plan_id": "monthly", "phone": "9876543210", "state": "Delhi"}, headers=A).status_code == 503
os.environ.update(CASHFREE_APP_ID="app", CASHFREE_SECRET="sec")
orders = {}
billing.create_order = lambda order_id, amount, *a, **k: orders.setdefault(order_id, {"amount": amount}) and {"payment_session_id": "sess_" + order_id}
billing.get_order = lambda oid: {"order_status": orders[oid].get("status", "ACTIVE"), "order_amount": orders[oid]["amount"]}
bad = {"plan_id": "monthly", "phone": "12345", "state": "Delhi"}
assert c.post("/api/billing/order", json=bad, headers=A).status_code == 422
assert c.post("/api/billing/order", json={**bad, "phone": "9876543210", "state": "Atlantis"}, headers=A).status_code == 400
r = c.post("/api/billing/order", json={**bad, "phone": "+919876543210"}, headers=A).json()
oid = r["order_id"]
assert r["payment_session_id"] == "sess_" + oid
assert c.post("/api/billing/verify", json={"order_id": oid}, headers=B).status_code == 404   # not B's order
assert c.post("/api/billing/verify", json={"order_id": oid}, headers=A).json()["status"] == "created"  # not paid yet
assert not c.get("/api/billing", headers=A).json()["subscription"]["active"]
orders[oid]["status"] = "PAID"
v = c.post("/api/billing/verify", json={"order_id": oid}, headers=A).json()
assert v["status"] == "paid" and v["subscription"]["active"] and v["subscription"]["plan"] == "monthly"
until = v["subscription"]["until"]
def hook(body, secret="sec"):
    raw = json.dumps(body).encode(); ts = "1700000000"
    sig = _b64.b64encode(_hm.new(secret.encode(), ts.encode() + raw, _hl.sha256).digest()).decode()
    return c.post("/v1/cashfree/webhook", content=raw, headers={"x-webhook-timestamp": ts, "x-webhook-signature": sig})
paid_body = {"type": "PAYMENT_SUCCESS_WEBHOOK", "data": {"order": {"order_id": oid, "order_amount": 199}, "payment": {"payment_status": "SUCCESS"}}}
assert hook(paid_body).status_code == 200
assert db.subscription(tA)["until"] == until                           # same order twice: no extra days
assert hook(paid_body, secret="wrong").status_code == 401
r2 = c.post("/api/billing/order", json={**bad, "phone": "9876543210", "plan_id": "yearly"}, headers=A).json()["order_id"]
hook({"data": {"order": {"order_id": r2, "order_amount": 1}, "payment": {"payment_status": "SUCCESS"}}})
assert db.get_payment(r2)["status"] == "failed"                        # wrong amount never activates
inv = c.get(f"/api/billing/invoice/{oid}", headers=A)
assert inv.status_code == 200 and "HK/" in inv.text and "CGST" in inv.text and "168.64" in inv.text, inv.text[:400]
assert c.get(f"/api/billing/invoice/{oid}", headers=B).status_code == 404
assert c.get("/api/admin/billing", headers=A).status_code == 403
ab = c.get("/api/admin/billing", headers=BOSS).json()
assert ab["paid_total"] == 199 and ab["active_subscribers"] >= 1
assert c.put("/api/admin/billing/plans", json={"plans": [{"id": "Bad Id", "name": "x", "price": 5, "days": 1}]}, headers=BOSS).status_code == 400
assert c.put("/api/admin/billing/plans", json={"plans": [{"id": "monthly", "name": "Plus", "price": 249, "days": 30}]}, headers=BOSS).status_code == 200
assert db.plans()[0]["price"] == 249
assert c.post("/api/admin/billing/grant", json={"tenant_id": tB, "days": 7}, headers=BOSS).json()["subscription"]["active"]
refunds = []
billing.refund = lambda oid_, rid, amount, note: refunds.append((oid_, amount)) or {}
assert c.post("/api/admin/billing/refund", json={"order_id": oid}, headers=A).status_code == 403
assert c.post("/api/admin/billing/refund", json={"order_id": oid}, headers=BOSS).status_code == 200
assert refunds == [(oid, 199)] and db.get_payment(oid)["status"] == "refunded" and not db.subscription(tA)["active"]
assert c.post("/api/admin/billing/refund", json={"order_id": oid}, headers=BOSS).status_code == 400  # once

# Shared Memory Vault: members only, file types and size, capsules hidden until open,
# comments/reactions, soft delete + restore + purge, export zip, play needs an online robot
import zipfile as _zf, io as _io, time  # noqa: E401,E402
from datetime import datetime  # noqa: E402
db.VAULT_DIR = tempfile.mkdtemp()
V = auth("v1@x.in"); W = auth("v2@x.in"); X = auth("v3@x.in")
vc = c.post("/api/circles", json={"name": "Batch 26", "kind": "graduation", "college": "IIT", "batch": "CSE", "grad_year": 2026}, headers=V).json()
cid = vc["id"]
c.post("/api/circles/join", json={"code": vc["invite_code"]}, headers=W)
JPG = b"\xff\xd8\xff" + b"x" * 1000
up = lambda h, kind="photo", mime="image/jpeg", data=JPG, **q: c.post(f"/api/vault/upload/{cid}", params={"kind": kind, **q}, content=data, headers={**h, "content-type": mime})
assert up(X).status_code == 404                                            # not a member
assert up(V, mime="application/x-msdownload").status_code == 400           # wrong type
assert up(V, kind="voice", mime="image/jpeg").status_code == 400           # type must match kind
assert up(V, kind="note", mime="text/plain", data=b"", caption="").status_code == 400
assert up(V, data=b"").status_code == 413
pid = up(V, caption="Farewell night", taken_at=1767225600).json()["id"]
nid = up(W, kind="note", mime="text/plain", data=b"", caption="Canteen samosas forever").json()["id"]
cap = up(V, caption="Open in 2031", unlock_at=int(time.time()) + 86400 * 365 * 5).json()["id"]
assert up(V, unlock_at=1000).status_code == 400                            # capsule must open in the future
r = c.get(f"/api/vault/{pid}/file", headers=W)
assert r.status_code == 200 and r.content == JPG and r.headers["content-type"] == "image/jpeg"
assert c.get(f"/api/vault/{pid}/file", headers=X).status_code == 404
items = {i["id"]: i for i in c.get(f"/api/circles/{cid}/vault", headers=W).json()["items"]}
assert items[cap]["locked"] and items[cap]["caption"] == "" and c.get(f"/api/vault/{cap}/file", headers=W).status_code == 403
assert c.get(f"/api/vault/{cap}/file", headers=V).status_code == 200    # the uploader still sees it
assert c.get(f"/api/circles/{cid}/vault", headers=V).json()["used"] == 2 * len(JPG)
assert c.post(f"/api/vault/{pid}/comments", json={"text": "Best night!"}, headers=W).status_code == 200
assert c.post(f"/api/vault/{cap}/comments", json={"text": "peek"}, headers=W).status_code == 400
assert c.put(f"/api/vault/{pid}/reaction", json={"emoji": "❤️"}, headers=W).status_code == 200
assert c.put(f"/api/vault/{pid}/reaction", json={"emoji": "💩"}, headers=W).status_code == 400
it = next(i for i in c.get(f"/api/circles/{cid}/vault", headers=V).json()["items"] if i["id"] == pid)
assert it["reactions"] == {"❤️": 1} and it["comments"][0]["text"] == "Best night!"
assert c.put(f"/api/vault/{pid}", json={"caption": "hacked"}, headers=W).status_code == 403   # not uploader, not admin
assert c.delete(f"/api/vault/{pid}", headers=W).status_code == 403
assert c.put(f"/api/vault/{nid}", json={"archived": True}, headers=V).status_code == 200      # owner may
assert c.delete(f"/api/vault/{pid}", headers=V).status_code == 200
assert pid not in [i["id"] for i in c.get(f"/api/circles/{cid}/vault", headers=V).json()["items"]]
assert pid in [i["id"] for i in c.get(f"/api/circles/{cid}/vault?deleted=true", headers=V).json()["items"]]
assert c.post(f"/api/vault/{pid}/restore", headers=V).status_code == 200
assert c.post(f"/api/vault/{pid}/play", json={}, headers=V).status_code == 409   # no robot online
z = c.get(f"/api/circles/{cid}/vault/export", headers=W)
names = _zf.ZipFile(_io.BytesIO(z.content)).namelist()
assert z.status_code == 200 and "memories.csv" in names and len(names) == 2, names   # photo + csv; capsule and note excluded as files
assert "Canteen samosas" in _zf.ZipFile(_io.BytesIO(z.content)).read("memories.csv").decode()
c.delete(f"/api/circles/{cid}/me", headers=W)                       # leaving keeps what W shared
assert nid in [i["id"] for i in c.get(f"/api/circles/{cid}/vault", headers=V).json()["items"]]
db.update_vault_item(pid, deleted_at=int(time.time()) - 31 * 86400)
assert db.purge_vault() == 1 and not os.path.exists(db.vault_path(cid, pid))
c.post("/api/circles/join", json={"code": vc["invite_code"]}, headers=W)

# Time-capsule messages: hidden from the inbox until due; sender can list and cancel
assert c.post("/api/messages", json={"to": "Batch 26", "text": "Open me", "deliver_at": 5}, headers=V).status_code == 400
r = c.post("/api/messages", json={"to": "Batch 26", "text": "Hello future us", "deliver_at": int(time.time()) + 3600}, headers=V)
assert r.status_code == 200 and "delivered on" in r.json()["detail"]
assert not [m for m in c.get("/api/messages", headers=W).json()["messages"] if m["text"] == "Hello future us"]
sch = c.get("/api/messages/scheduled", headers=V).json()["scheduled"]
assert len(sch) == 1 and sch[0]["recipients"] == 1
assert c.delete(f"/api/messages/scheduled/{sch[0]['id']}", headers=W).status_code == 404
assert c.delete(f"/api/messages/scheduled/{sch[0]['id']}", headers=V).status_code == 200 and not c.get("/api/messages/scheduled", headers=V).json()["scheduled"]

# Dates and polls
assert c.post(f"/api/circles/{cid}/dates", json={"label": "Riya's birthday", "month": 2, "day": 30}, headers=W).status_code == 400
assert c.post(f"/api/circles/{cid}/dates", json={"label": "Riya's birthday", "month": 2, "day": 29}, headers=W).status_code == 200
assert c.post(f"/api/circles/{cid}/dates", json={"label": "x", "month": 1, "day": 1}, headers=X).status_code in (404, 422)
nw = datetime(2027, 2, 28, 9, 0)
before = len(db.unheard_messages(tid_of(V)))
db.add_circle_date(cid, tid_of(V), "Graduation day", 2, 28)
db.set_setting("capsules_checked_at", 0)
assert server.daily_circle_jobs(nw) >= 2
assert any("Graduation day" in m["text"] for m in db.unheard_messages(tid_of(V)))
assert c.post(f"/api/circles/{cid}/polls", json={"question": "Reunion where?", "options": ["Goa", "goa"]}, headers=V).status_code == 400
pl = c.post(f"/api/circles/{cid}/polls", json={"question": "Reunion where?", "options": ["Goa", "Manali"], "days": 3}, headers=V).json()["polls"][0]
assert any("Reunion where?" in m["text"] for m in db.unheard_messages(tid_of(W)))
assert c.post(f"/api/polls/{pl['id']}/vote", json={"choice": 1}, headers=W).json()["polls"][0]["votes"] == [0, 1]
assert c.post(f"/api/polls/{pl['id']}/vote", json={"choice": 0}, headers=W).json()["polls"][0]["votes"] == [1, 0]   # change vote
assert c.post(f"/api/polls/{pl['id']}/vote", json={"choice": 0}, headers=X).status_code == 404
assert c.delete(f"/api/polls/{pl['id']}", headers=W).status_code == 404 and c.delete(f"/api/polls/{pl['id']}", headers=V).status_code == 200

# Recorded voice messages: real sound stored once, transcript + summary + urgency added,
# only the recipient can play it; away mode holds and tells; recordings expire
db.VOICE_DIR = tempfile.mkdtemp()
import subprocess as _sp, numpy as _np  # noqa: E401,E402
tone = (_np.sin(_np.arange(16000 * 5) * 0.1) * 8000).astype("<i2").tobytes()
heard = {"text": "Call me back tonight, papa is in hospital"}
server.stt_sync = lambda pcm, voice="": heard["text"]
llm.stream_reply = lambda *a, **k: iter(["URGENT\nPapa is in hospital, call back tonight."])
webm = _sp.run(["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "pipe:0", "-f", "ogg", "pipe:1"], input=tone, capture_output=True).stdout
assert webm, "ffmpeg missing"
voice_up = lambda h, to, data: c.post("/api/messages/voice", params={"to": to}, content=data, headers=h)
evil = b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n#EXT-X-ENDLIST\n"
assert voice_up(V, "Batch 26", evil).status_code == 400 and voice_up(V, "Batch 26", b"").status_code == 413
assert voice_up(V, "Nobody", webm).status_code == 400
tV, tW = tid_of(V), tid_of(W)
db.mark_heard(tW)
assert voice_up(V, "Batch 26", webm).status_code == 200
for _ in range(50):
    vm = c.get("/api/messages", headers=W).json()["messages"][0]
    if vm["summary"]:
        break
    time.sleep(0.05)
assert vm["voice"] and vm["urgent"] and vm["text"] == heard["text"] and "hospital" in vm["summary"], vm
r = c.get(f"/api/messages/{vm['id']}/audio", headers=W)
assert r.status_code == 200 and r.content[:4] == b"RIFF" and len(r.content) > 100000
assert c.get(f"/api/messages/{vm['id']}/audio", headers=V).status_code == 404   # sender's id space is not the recipient's
assert c.get(f"/api/messages/{vm['id']}/audio", headers=X).status_code == 404
assert c.post(f"/api/messages/{vm['id']}/remind", json={}, headers=W).status_code == 200   # no robot yet: the phone reminds
assert c.put("/api/tenant/away", json={"on": True, "note": "back at 6"}, headers=W).status_code == 200
wname = db.get_tenant_by_id(tW)["owner_name"]
db.update_circle(cid, name="Batch 26")
r = c.post("/api/messages", json={"to": "Batch 26", "text": "hi"}, headers=V).json()["detail"]
assert "is away: back at 6" in r, r
server.ACTIVE_DEVICES["PR-W"] = {"ws": None, "state": {"tenant_id": tW, "device_id": "PR-W"}}
assert asyncio.run(server.deliver_messages("PR-W")) == 0            # away: nothing spoken to an empty room
played, said = [], []
async def fp(did, text, **k): said.append(text); return True
async def ff(did, path): played.append(path); return True
keep = server.push_tts_to_device, server.push_file_to_device
server.push_tts_to_device, server.push_file_to_device = fp, ff
assert asyncio.run(server.deliver_messages("PR-W", force=True)) >= 2
assert said[0].startswith("Urgent voice message from") and len(played) == 1   # urgent first, in the sender's own voice
server.push_tts_to_device, server.push_file_to_device = keep
server.ACTIVE_DEVICES.pop("PR-W")
with db.get_conn() as conn:
    conn.execute("UPDATE messages SET created_at = created_at - 91 * 86400 WHERE id = ?", (vm["id"],))
for f in os.listdir(db.VOICE_DIR):
    os.utime(os.path.join(db.VOICE_DIR, f), (1, 1))
db.purge_voice()
assert c.get(f"/api/messages/{vm['id']}/audio", headers=W).status_code == 404 and db.inbox_message(tW, vm["id"])["text"] == heard["text"]

# Whole robot turns: recording over several pauses, PIN, private memory, permissions
class TurnWS:
    def __init__(self): self.sent = []
    async def send_text(self, t): self.sent.append(json.loads(t))
    async def send_bytes(self, b): pass
tts_said = []
async def fake_tts(text, voice=""): tts_said.append(text); return b""
server.tts_pcm_async = fake_tts
tws = TurnWS()
rs = {"device_id": "PR-V", "tenant_id": tV, "turn": 1, "mode": "follow_up", "awaiting_song": False, "volume": 70}
def turn(text, pcm=tone, reason="silence", mode="follow_up"):
    heard["text"] = text
    rs["mode"] = mode
    n = len(tts_said)
    asyncio.run(server.process_device_turn(tws, 1, pcm, reason, rs))
    return tts_said[-1] if len(tts_said) > n else ""
vten = db.get_tenant_by_id(tV)
vt = lambda n, a={}: asyncio.run(server.run_tool(tws, rs, {**vten, "profile": server.active_profile(rs)}, n, a))  # noqa: E731
sent = []
async def fake_send(ten, to, pcm, from_device=""): sent.append((to, len(pcm))); return {"ok": True, "say": "Message sent."}
real_send, server.send_voice_message = server.send_voice_message, fake_send
assert vt("record_message", {"to": "Batch 26"}).startswith("Recording for Batch 26")
assert turn("part one") == "" and tws.sent[-1]["follow_up"] and turn("part two") == "" and not sent   # pauses do not end it
assert turn("", b"", "no_speech") == "Message sent." and sent == [("Batch 26", 2 * len(tone))]
vt("record_message", {"to": "Batch 26"})
turn("only this"); assert turn("Send.", tone[:64000]) == "Message sent." and sent.pop() == ("Batch 26", len(tone))   # "send" itself is not in it
vt("record_message", {"to": "Batch 26"})
assert turn("cancel", tone[:64000]).startswith("Cancelled") and len(sent) == 1 and not rs["recording"]
server.send_voice_message = real_send

F = lambda m, path, **j: getattr(c, m)(f"/api/family{path}", headers=V, **({"json": j} if j else {}))  # noqa: E731
assert vt("message_briefing").startswith("You have")                        # no family set up: works as before
assert F("post", "", name="Papa", role="owner", pin="12").status_code == 422
ps = F("post", "", name="Papa", role="owner", pin="1234").json()["profiles"]
assert F("post", "", name="Papa2", role="owner", pin="1234").status_code == 400
F("post", "", name="Priya", role="adult", pin="5678")
ps = {p["name"]: p["id"] for p in F("post", "", name="Chintu", role="minor", pin="1111").json()["profiles"]}
assert "pin_hash" not in json.dumps(F("get", "").json())
assert "Only the owner" in vt("message_briefing") and "Only the owner" in vt("forget", {"id": 1})
assert "first say who you are" in vt("send_message", {"to": "Batch 26", "message": "hi"})
assert "do not have that family member" in vt("switch_profile", {"name": "Ravi"})
assert "say your PIN" in vt("switch_profile", {"name": "priya"})
assert "locked" in turn("hello there") and not server.active_profile(rs)
vt("switch_profile", {"name": "Priya"})
assert turn("one one one one") == "That PIN is not right."
vt("switch_profile", {"name": "Priya"})
assert turn("five six सात aath").startswith("Welcome Priya")
assert vt("remember", {"fact": "My diary is in the blue box"}).startswith("Okay")
assert not any("five six" in x["user_text"] for x in db.get_recent_conversations(tV, 50, ps["Priya"]))   # PIN never stored
db.add_conversation(tV, "PR-V", "secret plan", "ok", "chat", ps["Priya"])
assert "secret plan" in vt("search_conversations", {"words": "secret"})
assert "blue box" in server._system_prompt({**vten, "profile": server.active_profile(rs)})
assert "Only the owner" in vt("play_messages")                              # an adult is not the owner
assert vt("lock_profile").startswith("Locked")
assert "could not find" in vt("search_conversations", {"words": "secret"}) and "blue box" not in server._system_prompt(vten)
everything = json.dumps([c.get("/api/memories", headers=V).json(), c.get("/api/activity", headers=V).json(), db.export_tenant(tV)])
assert "blue box" not in everything and "secret plan" not in everything     # nor for the account owner in the portal
mid = db.list_memories(tV, profile_id=ps["Priya"])[-1]["id"]
assert c.put(f"/api/memories/{mid}", json={"text": "x"}, headers=V).status_code == 404 and c.delete(f"/api/memories/{mid}", headers=V).status_code == 404
assert F("post", f"/{ps['Priya']}/open", pin="5678").json()["memories"][0]["text"].endswith("blue box")
assert F("put", f"/{ps['Priya']}", pin="9999").status_code == 403            # the owner cannot reset an adult's PIN
assert F("put", f"/{ps['Priya']}", pin="9999", old_pin="5678").status_code == 200
assert c.post(f"/api/family/{ps['Priya']}/open", json={"pin": "9999"}, headers=W).status_code == 404
for _ in range(5):
    F("post", f"/{ps['Priya']}/open", pin="0000")
assert "Too many" in F("post", f"/{ps['Priya']}/open", pin="9999").json()["detail"]   # right PIN, but locked out
vt("switch_profile", {"name": "Chintu"}); assert turn("1111").startswith("Welcome Chintu")
assert "a child" in server._system_prompt({**vten, "profile": server.active_profile(rs)})
hm = db.add_memory(tV, "House Wi-Fi is upstairs")["id"]
assert "could not find" in vt("forget", {"id": hm})                         # children cannot delete household memories
assert "ask a parent" in vt("send_message", {"to": "Batch 26", "message": "hi"})
F("put", f"/{ps['Chintu']}", can_message=True)
assert "parent" not in vt("send_message", {"to": "Batch 26", "message": "hi"})
F("put", f"/{ps['Chintu']}", quiet_start="00:00", quiet_end="23:59")
assert "quiet time" in turn("tell me a story")
vt("switch_profile", {"name": "Papa"}); assert turn("12 34").startswith("Welcome Papa")
assert vt("message_briefing").startswith("You have") and vt("set_away", {"on": True, "note": "at work"}).startswith("Okay")
assert vt("set_away", {"on": False}).startswith("Welcome back! You have")
rs["profile_until"] = 1
assert server.active_profile(rs) is None                                    # locks itself
assert F("delete", f"/{ps['Priya']}").status_code == 200 and not [m for m in db.list_memories(tV, profile_id=ps["Priya"]) if m["profile_id"]]


# ---------- Batch 4: support desk, reports, rollout, AI cost, notifications, audit ----------
import push  # noqa: E402
import usage  # noqa: E402
P1, P2 = auth("p1@x.in"), auth("p2@x.in")
me1, me2 = (c.get("/api/tenant/me", headers=h).json()["tenant"]["tenant_id"] for h in (P1, P2))
J = lambda m, path, h, **j: getattr(c, m)(path, headers=h, **({"json": j} if j else {}))  # noqa: E731
for m, path in (("get", "tickets"), ("get", "audit"), ("get", "health"), ("get", "ai-usage"), ("get", "announcements"), ("post", "moderate"), ("post", "tickets/1")):
    assert getattr(c, m)(f"/api/admin/{path}", headers=P1).status_code in (403, 422), path   # admins only
    assert getattr(c, m)(f"/api/admin/{path}").status_code == 401, path
assert J("post", "/api/admin/moderate", P1, tenant_id=me2, on=True).status_code == 403

# robots of P1: bought two, one is returned and replaced
facs = {r["device_id"]: r["secret"] for r in J("post", "/api/admin/factory", BOSS, device_ids=["PR-0A0A0A01", "PR-0A0A0A02"]).json()["robots"]}
tok1 = c.post("/v1/register", json={"device_id": "PR-0A0A0A01", "factory_secret": facs["PR-0A0A0A01"]}).json()["device_token"]
assert db.inventory("PR-0A0A0A01")["activated_at"] == 0
assert pair(P1, "PR-0A0A0A01", db.new_pair_code("PR-0A0A0A01")).status_code == 200
inv = db.inventory("PR-0A0A0A01")
assert inv["activated_at"] and inv["warranty_until"] - inv["activated_at"] == db.WARRANTY
assert J("get", "/api/devices", P1).json()["devices"][0]["warranty_until"] == inv["warranty_until"]

# tickets: only mine, reply both ways, return with replacement
assert J("post", "/api/support", P1, category="return", text="It does not turn on").status_code == 400                       # which robot?
assert J("post", "/api/support", P2, category="return", text="It does not turn on", device_id="PR-0A0A0A01").status_code == 404  # not yours
tk = J("post", "/api/support", P1, category="return", subject="Dead", text="It does not turn on", device_id="PR-0A0A0A01").json()
assert tk["rma_status"] == "requested" and tk["status"] == "open" and "about_tenant" not in tk
assert J("get", "/api/support", P2).json()["tickets"] == [] and J("post", f"/api/support/{tk['id']}/messages", P2, text="hi").status_code == 404
AT = lambda **j: J("post", f"/api/admin/tickets/{tk['id']}", BOSS, **j)  # noqa: E731
assert AT(text="Please send a photo").json()["ticket"]["status"] == "answered"
assert J("post", f"/api/support/{tk['id']}/messages", P1, text="Here it is").json()["status"] == "open"
assert AT(rma_status="stolen").status_code == 400 and AT(rma_status="approved").json()["ticket"]["rma_status"] == "approved"
assert AT(rma_status="replaced", replacement_id="PR-0A0A0A01").status_code == 400
assert AT(rma_status="replaced", replacement_id="PR-NOPE").status_code == 400
assert AT(rma_status="replaced", replacement_id="pr-0a0a0a02").status_code == 200
assert db.inventory("PR-0A0A0A02")["warranty_until"] == inv["warranty_until"] and db.inventory("PR-0A0A0A01")["lost"] == 1
assert AT(rma_status="received").status_code == 400                                                                    # finished
assert J("post", f"/api/support/{tk['id']}/close", P1, x=1).json()["status"] == "closed"
assert "Dead" in json.dumps(J("get", "/api/tenant/export", P1).json()["support"])
for i in range(db.TICKETS_OPEN_MAX):
    assert J("post", "/api/support", P2, category="help", text="hello there").status_code == 200
assert J("post", "/api/support", P2, category="help", text="hello there").status_code == 429
with db.get_conn() as conn:
    conn.execute("UPDATE tickets SET status = 'closed' WHERE tenant_id = ?", (me2,))

# reports and suspension
circ = J("post", "/api/circles", P1, name="Reported Gang", kind="friends").json()
J("post", "/api/circles/join", P2, code=circ["invite_code"])
note = c.post(f"/api/vault/upload/{circ['id']}?kind=note&caption=rude%20words", headers=P1).json()
item = db.vault_list(circ["id"], me1)[0]["id"]
assert J("post", "/api/support", P1, category="report", text="bad", message_id=999999).status_code == 404
assert J("post", "/api/support", BOSS, category="report", text="bad", item_id=item).status_code == 404                  # not in that circle
J("post", "/api/messages", P2, to="Reported Gang", text="a nasty message")
mid = next(m["id"] for m in J("get", "/api/messages", P1).json()["messages"] if "nasty" in m["text"])
rp = J("post", "/api/support", P1, category="report", text="This hurts", message_id=mid).json()
assert "p2@x.in" not in json.dumps(rp)                                                                                   # reporter learns no email
adm_t = next(t for t in J("get", "/api/admin/tickets", BOSS).json()["tickets"] if t["id"] == rp["id"])
assert adm_t["about_email"] == "p2@x.in" and "nasty" in adm_t["messages"][0]["text"]
MOD = lambda **j: J("post", "/api/admin/moderate", BOSS, **j).status_code  # noqa: E731
assert MOD(tenant_id=me2, on=True, reason="Nasty messages") == 200 and MOD(tenant_id="ten_nope", on=True) == 404
assert "suspended" in J("post", "/api/circles", P2, name="New one", kind="friends").json()["detail"]
assert c.post(f"/api/vault/upload/{circ['id']}?kind=note&caption=x", headers=P2).status_code == 403
assert J("post", "/api/messages", P2, to="Reported Gang", text="again").status_code == 400
assert any("appeal" in m["text"] and "Nasty" in m["text"] for m in J("get", "/api/messages", P2).json()["messages"])
assert J("post", "/api/support", P2, category="appeal", text="It was a joke, sorry").status_code == 200                  # can still appeal
assert MOD(tenant_id=me2, on=False) == 200 and J("post", "/api/messages", P2, to="Reported Gang", text="sorry").status_code == 200
assert MOD(circle_id=circ["id"], on=True) == 200 and c.post(f"/api/vault/upload/{circ['id']}?kind=note&caption=x", headers=P1).status_code == 403
assert J("post", "/api/messages", P2, to="Reported Gang", text="x").status_code == 400 and MOD(circle_id=circ["id"], on=False) == 200
assert MOD(item_id=item, on=True) == 200 and db.vault_list(circ["id"], me1) == []
assert c.post(f"/api/vault/{item}/restore", headers=P1).status_code == 403 and MOD(item_id=item, on=False) == 200 and db.vault_list(circ["id"], me1)

# diagnostics only while the owner shares them
pair_dev = J("get", "/api/admin/robots/PR-0A0A0A01/events", BOSS)
assert pair_dev.status_code == 403 and "owner" in pair_dev.json()["detail"]
assert J("put", "/api/devices/PR-0A0A0A01/diagnostics", P2, on=True).status_code == 404
assert J("put", "/api/devices/PR-0A0A0A01/diagnostics", P1, on=True).status_code == 200
assert J("get", "/api/admin/robots/PR-0A0A0A01/events", BOSS).json()["robot"]["fw_version"]
J("put", "/api/devices/PR-0A0A0A01/diagnostics", P1, on=False)
assert J("get", "/api/admin/robots/PR-0A0A0A01/events", BOSS).status_code == 403
assert "rssi" not in json.dumps(J("get", "/api/admin/robots", BOSS).json())

# rollout: share, pause, three strikes per robot, stops by itself when it goes wrong
db.RELEASES_DIR = tempfile.mkdtemp()
assert c.post("/api/admin/firmware?version=5.0.0&rollout=30", content=b"\xe9" + b"x" * 100, headers=BOSS).status_code == 200
got = {f"R{i}" for i in range(400) if server.ota_offer("1.0.0", f"R{i}")}
assert 80 < len(got) < 160 and got == {f"R{i}" for i in range(400) if server.ota_offer("1.0.0", f"R{i}")}                # about 30 %, always the same ones
ROLL = lambda **j: J("put", "/api/admin/firmware/5.0.0", BOSS, **j).status_code  # noqa: E731
assert ROLL(rollout=101) == 422 and ROLL(rollout=100) == 200 and all(server.ota_offer("1.0.0", f"R{i}") for i in range(50))
assert ROLL(paused=True) == 200 and server.ota_offer("1.0.0", "R1") is None and ROLL(paused=False) == 200
for i in range(db.OTA_MAX_FAILS):
    db.ota_mark("R1", "5.0.0", "downloading"); assert db.ota_seen("R1", "1.0.0") == ""
assert (server.ota_offer("1.0.0", "R1") or {}).get("version") != "5.0.0" and server.ota_offer("1.0.0", "R2")["version"] == "5.0.0"
db.ota_mark("R2", "5.0.0", "downloading"); db.ota_seen("R2", "5.0.0"); db.ota_seen("R2", "5.0.0")
rel = J("get", "/api/admin/firmware", BOSS).json()["releases"][0]
assert (rel["updated"], rel["failed"], rel["paused"]) == (1, 1, 0)
assert db.ota_seen("R2", "1.0.0") == ""                                                                                # worked, then rolled back
db.ota_mark("R3", "5.0.0", "downloading"); assert db.ota_seen("R3", "1.0.0") == "5.0.0"                                 # third robot: paused
assert J("get", "/api/admin/firmware", BOSS).json()["releases"][0]["paused"] == 1

# AI usage and cost
usage.TENANT.set(me1)
with db.get_conn() as conn:
    conn.execute("DELETE FROM ai_usage")
llm.stream_reply = REAL_STREAM
llm.HTTP.post = lambda *a, **k: FakeResp(['data: {"candidates":[{"content":{"parts":[{"text":"Hi."}]}}],"usageMetadata":{"promptTokenCount":1000000,"candidatesTokenCount":100000}}'])
assert "".join(llm.stream_reply({"provider": "gemini", "model": "gemini-2.5-flash"}, "s", [])) == "Hi."
cut = llm.stream_reply({"provider": "gemini", "model": "gemini-2.5-flash"}, "s" * 400, []); next(cut); cut.close()         # reply cut: still counted
usage.TENANT.set("")
assert J("put", "/api/admin/ai-rates", BOSS, usd_inr=100, prices={"gemini-2.5-flash": [1, 10]}).status_code == 200
assert J("put", "/api/admin/ai-rates", BOSS, usd_inr=100, prices={"m": [-1]}).status_code == 400
rep = J("get", "/api/admin/ai-usage", BOSS).json()
assert rep["users"][0]["who"] == "p1@x.in" and rep["models"][0]["calls"] == 2 and rep["models"][0]["units_in"] == 2000000 and rep["total_inr"] == 400

# notifications: only real push services, once per message, gone browsers forgotten
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
keys = {"p256dh": push.b64(push._point(ec.generate_private_key(ec.SECP256R1()).public_key())), "auth": push.b64(b"a" * 16)}
for bad in ("http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://evil.in/fcm.googleapis.com", "https://fcm.googleapis.com.evil.in/x", "https://fcm.googleapis.com:8443/x", "https://a@fcm.googleapis.com/x"):
    assert J("post", "/api/push", P1, endpoint=bad, **keys).status_code == 400, bad
assert J("post", "/api/push", P1, endpoint="https://fcm.googleapis.com/fcm/send/1", p256dh="AA", auth=keys["auth"]).status_code == 400
assert J("post", "/api/push", P1, endpoint="https://fcm.googleapis.com/fcm/send/1", **keys).status_code == 200
assert len(J("get", "/api/push", P1).json()["key"]) == 87 and oct(os.stat(push.KEY_FILE).st_mode)[-3:] == "600"
posts = []
class PushReply: status_code = 201  # noqa: E701
push.requests.post = lambda url, **k: posts.append((url, k)) or PushReply
with db.get_conn() as conn:
    left = conn.execute("UPDATE messages SET pushed = 1 WHERE pushed = 0").rowcount
db.add_message(me1, "Sunita", "Dinner at 8", from_tenant=me2)
db.add_message(me1, "Me", "from my own robot", from_tenant=me1)
db.add_message(me1, "Sunita", "Happy birthday", from_tenant=me2, deliver_at=int(time.time()) + 3600)
due = db.take_unpushed()
assert [m["text"] for m in due] == ["Dinner at 8"], (left, due)
assert db.take_unpushed() == []
server.push_messages(due)
assert len(posts) == 1 and b"Dinner" not in posts[0][1]["data"] and posts[0][1]["headers"]["Authorization"].startswith("vapid t=") and not posts[0][1]["allow_redirects"]
PushReply.status_code = 410
assert J("post", "/api/push/test", P1, x=1).json() == {"sent": 0} and db.push_subs(me1) == []

# announcements are public; audit has who, what, failures; health
assert J("post", "/api/admin/announcements", BOSS, kind="incident", title="Voice is slow", text="We are on it").status_code == 200
ann = c.get("/api/announcements").json()["announcements"]
assert ann[0]["title"] == "Voice is slow"
J("post", "/api/admin/announcements", BOSS, id=ann[0]["id"], kind="incident", title="Voice is slow", text="Fixed", active=False)
assert c.get("/api/announcements").json()["announcements"] == []
assert c.post("/api/auth/login", json={"email": "p1@x.in", "password": "wrong-pass"}, headers={"X-Real-IP": "203.0.113.9"}).status_code == 401
# Buy now queue: anyone can join, only an admin can read it
LEAD = lambda **j: J("post", "/api/leads", {}, **j)  # noqa: E731
assert LEAD(name="Ravi", phone="12345").status_code == 400 and LEAD(name=" ", phone="9876500001").status_code in (400, 422)
server.LEAD_TIMES.clear()
n1 = LEAD(name="Ravi", phone="+91 98765 00001", city="Pune").json()["place"]
assert LEAD(name="Other", phone="09876500001").json()["place"] == n1            # same phone keeps its place
assert LEAD(name="Meena", phone="98765-00002").json()["place"] > n1
LEAD(name="Bot", phone="9876500003", website="http://spam")
assert LEAD(name="Six", phone="9876500004").status_code == 200
assert [LEAD(name="Six", phone="9876500004").status_code for _ in range(20)][-1] == 429
assert J("get", "/api/admin/leads", A).status_code == 403 and c.get("/api/admin/leads").status_code == 401
lds = J("get", "/api/admin/leads", BOSS).json()["leads"]
assert [(x["name"], x["phone"]) for x in lds] == [("Ravi", "9876500001"), ("Meena", "9876500002"), ("Six", "9876500004")]
assert J("put", f"/api/admin/leads/{n1}", BOSS, status="contacted").json()["leads"][0]["status"] == "contacted"
assert J("put", f"/api/admin/leads/{n1}", BOSS, status="x").status_code == 422
assert len(c.delete(f"/api/admin/leads/{n1}", headers=BOSS).json()["leads"]) == 2
server.LEAD_TIMES.clear()
assert LEAD(name="Six", phone="9876500004").json()["place"] == 2                 # the queue closes up after a delete

log_ = J("get", "/api/admin/audit", BOSS).json()["audit"]
assert any(a["action"] == "sign-in failed" and a["ip"] == "203.0.113.9" and not a["ok"] for a in log_)
assert any(a["actor"] == "boss@x.in" and a["action"] == "POST /moderate" and "Nasty" in a["detail"] and a["ok"] for a in log_)
assert any(a["action"] == "POST /moderate" and "ten_nope" in a["detail"] and not a["ok"] for a in log_)
assert any(a["actor"] == "p1@x.in" and a["detail"] == "not an admin" for a in log_)
assert "wrong-pass" not in json.dumps(log_) and "pw-123456" not in json.dumps(log_)
assert {h["name"] for h in J("get", "/api/admin/health", BOSS).json()["checks"]} >= {"Disk", "Last backup", "Email"}

# Reunion by voice: plan, vote, status, fix; only members, only the planner or an admin fixes
tP, tQ, tR = [(h, tid_of(h)) for h in (auth(f"reu{i}@x.in") for i in range(3))]
rc = db.create_circle(tP[1], "Hostel Gang")["id"]
assert c.post("/api/circles/join", json={"code": db.circle_detail(rc, tP[1])["invite_code"]}, headers=tQ[0]).status_code == 200
day = lambda n: (server.datetime.now(server.IST) + server.timedelta(days=n)).strftime("%Y-%m-%d")  # noqa: E731
reu = lambda who, tool, **a: (lambda f: asyncio.run(f()))(lambda: _reu(who, tool, a))  # noqa: E731
async def _reu(who, tool, a): return server.reunion_tool(db.get_tenant_by_id(who[1]), tool, a)
assert "Join or create" in reu(tR, "plan_reunion", dates=[day(20), day(27)])
assert "two possible days" in reu(tP, "plan_reunion", dates=[day(20), day(-3), "soon", day(20)])
assert "two possible days" in reu(tP, "plan_reunion", dates="2027")
assert "could not find" in reu(tP, "plan_reunion", circle="Nobody", dates=[day(20), day(27)])
assert "I asked 1 person in Hostel Gang" in reu(tP, "plan_reunion", circle="hostel gang circle", place="Goa", dates=[day(27), day(20)])
assert "planning a reunion in Goa" in db.unheard_messages(tQ[1])[0]["text"] and not db.unheard_messages(tP[1])
assert "Nobody has voted" in reu(tP, "reunion_status") and "no clear winner" in reu(tP, "fix_reunion")
assert "days to choose from" in reu(tQ, "vote_reunion", date=day(21)) and "is in" in reu(tQ, "vote_reunion", date=day(27))
assert "has 1 vote" in reu(tP, "reunion_status") and "1 still to vote" in reu(tP, "reunion_status")
assert "Only the person" in reu(tQ, "fix_reunion")
assert "Done. Hostel Gang reunion in Goa" in reu(tP, "fix_reunion", time="17:00") and "already fixed" in reu(tQ, "vote_reunion", date=day(20))
pl = c.get(f"/api/circles/{rc}/polls", headers=tQ[0]).json()["polls"][0]
assert pl["reunion"]["fixed"] == day(27) and pl["reunion"]["time"] == "17:00" and pl["closed"]
assert "at 17:00" in reu(tQ, "reunion_status")
with db.get_conn() as conn:
    later = conn.execute("SELECT to_tenant, deliver_at FROM messages WHERE circle_id = ? AND deliver_at > ?", (rc, int(time.time()) + 86400)).fetchall()
assert {r[0] for r in later} == {tP[1], tQ[1]}
assert reu(tR, "reunion_status").startswith("Join or create")

print("all security checks passed")
