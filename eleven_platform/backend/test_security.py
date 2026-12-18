"""Security checks for robot login, registration and pairing. Run: python3 test_security.py
Uses a throwaway database; never touches eleven.db."""

import json
import logging
import os
import tempfile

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
db.create_alarm(db.ensure_dev_device("PR-2", new)["tenant_id"], "PR-2", "alarm", "old", 1, False)
with db.get_conn() as conn:
    conn.execute("UPDATE alarms SET fired = 1 WHERE label = 'old'")
assert all(i["label"] != "old" for i in db.robot_alarms("PR-2"))  # fired alarms not sent

# Indexes exist
with db.get_conn() as conn:
    assert conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'").fetchone()[0] == 8

with db.get_conn() as conn:
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"

# AI provider switch: super admin only, validated, used by robot replies
import llm  # noqa: E402
assert c.get("/api/admin/llm", headers=A).status_code == 403
assert c.put("/api/admin/llm", json={"provider": "claude"}, headers=A).status_code == 403
assert c.get("/api/tenant/me", headers=A).json()["is_admin"] is False
BOSS = auth("boss@x.in")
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
def fake_stream(cfg, system, turns):
    seen.update(cfg=cfg, turns=turns)
    yield "Hello there. "
    yield "How can I help?"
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

print("all security checks passed")
