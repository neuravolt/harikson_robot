"""Checks for home members, models, names, app chat, goals, medicine, emergency help and sign-up. Run: python3 test_home.py
Uses a throwaway database; never touches eleven.db."""

import asyncio
import json
import logging
import os
import re
import tempfile
import time

os.environ["ELEVEN_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["HARIKSON_ADMIN_EMAILS"] = "boss@x.in"
os.environ.pop("SMTP_HOST", None)

from datetime import datetime, timedelta  # noqa: E402
from pathlib import Path  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402
import server  # noqa: E402

logging.disable(logging.WARNING)
db.RELEASES_DIR = tempfile.mkdtemp()
db.init_db()
c = TestClient(server.app)
said: list[tuple] = []


async def _say(did, text, gesture=None, follow_up=False, message=False, **_):
    said.append((did, text))
    return True
server.push_tts_to_device = _say
pushed: list[tuple] = []
real_push = server.push_to


def _push(t, title, body, url="/", urgent=False, tag=""):
    pushed.append((t, title))
    return real_push(t, title, body, url, urgent, tag)
server.push_to = _push


def acc(name):
    r = c.post("/api/auth/register", json={"email": f"{name.lower()}@x.in", "password": "pw-123456", "owner_name": name})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}, r.json()["tenant"]["tenant_id"]


def robot(h, did, model="harikson"):
    db.add_inventory(did, model)
    code = db.new_pair_code(did)
    return c.post("/api/devices/pair", json={"device_id": did, "pair_code": code}, headers=h)


def ok(r, code=200):
    assert r.status_code == code, (r.status_code, r.text)
    return r.json()


def until(cond):
    for _ in range(100):
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError("never happened")


class Ws:
    def __init__(self): self.sent = []
    async def send_text(self, t): self.sent.append(json.loads(t))
    async def close(self, code=0): pass


O, tO = acc("Asha"); P, tP = acc("Vikram"); K, tK = acc("Aarav"); X, tX = acc("Stranger"); M, tM = acc("Mummy")
acc("Boss"); BOSS = {"Authorization": "Bearer " + ok(c.post("/api/auth/admin", json={"email": "boss@x.in", "password": "pw-123456"}))["token"]}

# No pretend devices
assert ok(c.get("/api/mesh", headers=O))["smart_devices"] == []

# ---------- Models ----------
prod = lambda m, h=BOSS, **k: c.put(f"/api/admin/products/{m}", headers=h, json={"name": "Smart plug", "kind": "plug", "caps": ["power", "timer"], "default_name": "Plug", **k})  # noqa: E731
assert prod("smart-plug", O).status_code == 403
assert prod("Bad Code").status_code == 400 and prod("smart-plug", caps=["fly"]).status_code == 400
assert prod("smart-plug", photo="javascript:alert(1)").status_code == 422
ok(prod("smart-plug"))
ok(robot(O, "PR-0000000A")); assert robot(O, "PR-0000000B", "smart-plug").status_code == 400  # a plug needs its button, not a code
devs = {d["device_id"]: d for d in ok(c.get("/api/devices", headers=O))["devices"]}
assert devs["PR-0000000A"]["name"] == "Harikson" and "talk" in devs["PR-0000000A"]["caps"] and "device_token" not in devs["PR-0000000A"]
assert "PR-0000000B" not in devs  # never in the list of robots
assert c.delete("/api/admin/products/smart-plug", headers=BOSS).status_code == 400  # one was made
assert c.delete("/api/admin/products/harikson", headers=BOSS).status_code == 400
look = ok(c.get("/api/devices/lookup/pr-0000000b", headers=X))
assert look["name"] == "Smart plug" and "Asha" not in json.dumps(look) and c.get("/api/devices/lookup/PR-FFFFFFFF", headers=X).status_code == 404
# Same version number for two models; each device only ever gets its own
img = lambda n: b"\xe9" + bytes([n]) * 200  # noqa: E731
up = lambda m, n: c.post(f"/api/admin/firmware?version=1.0.0&model={m}", content=img(n), headers=BOSS)  # noqa: E731
ok(up("harikson", 1)); ok(up("smart-plug", 2)); assert up("nope", 3).status_code == 400
assert db.release_for("0.1.0", "PR-0000000A")["size"] == 201 and db.release_for("0.1.0", "PR-0000000B")["model"] == "smart-plug"
sec = db.add_inventory("PR-0000000C", "smart-plug")
tok = ok(c.post("/v1/register", json={"device_id": "PR-0000000C", "factory_secret": sec}))["device_token"]
r = c.get("/v1/firmware/1.0.0", headers={"X-Device-Id": "PR-0000000C", "Authorization": f"Bearer {tok}"})
assert r.content == img(2)
ok(c.put("/api/admin/firmware/1.0.0?model=smart-plug", json={"paused": True}, headers=BOSS))
assert db.release_for("0.1.0", "PR-0000000A") and not db.release_for("0.1.0", "PR-0000000B")  # pausing one leaves the other

# ---------- Home members ----------
inv = lambda n, role="adult", h=O: c.post("/api/home/invite", json={"name": n, "role": role}, headers=h)  # noqa: E731
assert inv("Asha").status_code == 400  # the owner's own name
code = ok(inv("Vikram"))["code"]
assert ok(c.get(f"/api/home/invite/{code}", headers=P))["owner"] == "Asha"
assert ok(c.get("/api/devices", headers=P))["devices"] == []
assert c.post("/api/home/join", json={"code": code}, headers=O).status_code == 400  # own home
ok(c.post("/api/home/join", json={"code": code}, headers=P))
assert c.post("/api/home/join", json={"code": code}, headers=X).status_code == 400  # one use
ok(c.post("/api/home/join", json={"code": ok(inv("Aarav", "minor"))["code"]}, headers=K))
assert len(ok(c.get("/api/devices", headers=P))["devices"]) == 1 and ok(c.get("/api/devices", headers=X))["devices"] == []
home = ok(c.get("/api/home", headers=K))
assert home["me"]["role"] == "minor" and home["owner"] == "Asha" and len(home["members"]) == 3 and "pin_hash" not in json.dumps(home)
assert "asha@x.in" not in json.dumps([home, ok(c.get("/api/tenant/me", headers=K))])  # the owner's email stays theirs
ctl = lambda h, **k: c.post("/api/devices/PR-0000000A/control", json=k, headers=h).status_code  # noqa: E731
assert ctl(P, volume=40) == 200 and ctl(K, volume=90) == 403 and ctl(K, gesture="wave") == 200 and ctl(X, volume=1) == 404
kid = next(m["id"] for m in home["members"] if m["name"] == "Aarav")
ok(c.put(f"/api/family/{kid}", json={"can_settings": True}, headers=O)); assert ctl(K, volume=50) == 200
ok(c.put(f"/api/family/{kid}", json={"can_settings": False}, headers=O)); assert ctl(K, volume=50) == 403
assert inv("Ravi", h=P).status_code == 403 and c.delete("/api/devices/PR-0000000A", headers=P).status_code == 404
assert robot(P, "PR-0000000D").status_code == 403  # only the owner adds devices
assert c.post("/api/devices/PR-0000000A/lost", json={"lost": True}, headers=P).status_code == 404
assert c.post("/api/calls", json={"device_id": "PR-0000000A", "to": "Mummy"}, headers=K).status_code == 403  # child, not allowed yet

# ---------- Names ----------
name = lambda n, h=O, d="PR-0000000A", **k: c.put(f"/api/devices/{d}/name", json={"name": n, **k}, headers=h)  # noqa: E731
bad = {"Nui": "Too short", "Paani": "all day", "Siri": "another assistant", "Vikram": "family", "Kiraa3": "English", "कीरा": "English", "Abracadabrastic": "Too long"}
for n, why in bad.items():
    assert why in ok(name(n, check_only=True))["why"], (n, name(n, check_only=True).json())
    assert name(n).status_code == 400
for n in ("Kira", "Robi", "Tara", "Golu", "Moti"):
    assert ok(name(n, check_only=True))["ok"], n
assert name("Kira", K).status_code == 403 and name("Kira", X).status_code == 404
ws, st = Ws(), {"tenant_id": tO, "device_id": "PR-0000000A", "turn": None, "volume": 50, "name": "Harikson", "wake": "", "wakes": 5}
server.ACTIVE_DEVICES["PR-0000000A"] = {"ws": ws, "state": st}
ok(name("Kira", P, room="Living room"))
assert ws.sent[-1] == {"type": "config", "wake": "kira"} and st["name"] == "Kira"
t = lambda: ok(c.get("/api/devices/PR-0000000A/wake-test", headers=O))  # noqa: E731
assert t() == {"online": True, "ready": False, "heard": 0}
st.update(wake="kira", wakes=3); assert t() == {"online": True, "ready": True, "heard": 3}
SCREENS = "".join(p.read_text() for p in Path(__file__).parent.parent.joinpath("frontend", "src").glob("*.jsx") if not p.name.startswith("Admin"))
for w in re.findall(r"\[(.+?)\]", server.APP_GUIDE): assert w in SCREENS, f"the app has no “{w}” any more: change APP_GUIDE"
assert "मुझे यह पक्का नहीं पता" in server.APP_GUIDE and "no camera and no battery" in server.APP_GUIDE  # facts and a way to say "not sure", instead of a guess
assert "[" not in server._system_prompt(db.get_tenant_by_id(tO)) and "they can change it" in server._system_prompt(db.get_tenant_by_id(tO))
assert "You are Kira" in server._system_prompt({**db.get_tenant_by_id(tO), "robot_name": "Kira"})

# ---------- Talk in the app ----------
script: list = []
seen: list = []
def fake(cfg, system, turns, tools=None):
    seen.append((system, turns, {x["name"] for x in tools or []})); yield from script
server.llm.stream_reply = fake
talk = lambda h, text, say, **k: (script.clear(), script.extend(say), c.post("/api/chat", json={"text": text, **k}, headers=h))[-1]  # noqa: E731
assert ok(talk(O, "my salary is secret-one", ["Okay."]))["reply"] == "Okay."
assert "gesture" in seen[-1][2] and "play_messages" not in seen[-1][2]
assert ok(talk(P, "vikram-secret", ["Sure."]))["reply"] == "Sure."
hist = lambda h: json.dumps(ok(c.get("/api/chat", headers=h)))  # noqa: E731
assert "secret-one" in hist(O) and "vikram-secret" not in hist(O) and "secret-one" not in hist(P) and "vikram-secret" in hist(P)
assert "vikram-secret" not in json.dumps([ok(c.get("/api/activity", headers=O)), db.export_tenant(tO)])
assert "secret-one" not in json.dumps(db.get_recent_conversations(tO, 50, 0))  # the robot at home does not know the private chat
n = len(said); ok(talk(O, "hello", ["Hi there."], private=False)); until(lambda: len(said) > n)
assert said[-1] == ("PR-0000000A", "Hi there.") and "Hi there." in json.dumps(db.get_recent_conversations(tO, 50, 0))
call = lambda tool, **a: [{"tool": tool, "args": a}]  # noqa: E731
assert "Okay" in ok(talk(P, "remember", call("remember", fact="vikram-fact")))["reply"]
mem = lambda h: json.dumps(ok(c.get("/api/memories", headers=h)))  # noqa: E731
assert "vikram-fact" in mem(P) and "vikram-fact" not in mem(O) and "vikram-fact" not in mem(K)
ok(c.post("/api/memories", json={"text": "wifi upstairs"}, headers=O)); mid = db.list_memories(tO)[-1]["id"]
assert "wifi upstairs" in mem(P) and c.delete(f"/api/memories/{mid}", headers=P).status_code == 404  # shared ones are the owner's
assert c.put(f"/api/memories/{mid}", json={"text": "x"}, headers=P).status_code == 404
assert "set_volume" not in (ok(talk(K, "louder", ["No."])) and seen[-1][2])
assert "ask a parent" in ok(talk(K, "tell mummy", call("send_message", to="Mummy", message="hi")))["reply"]
ok(c.delete("/api/chat", headers=O)); assert "vikram-secret" in hist(P) and "secret-one" not in hist(O)
# ---------- Songs in the app ----------
from unittest import mock as _m  # noqa: E402
asked = []
def _find(song, child=False): asked.append((song, child)); return [] if "nothing" in song else ["a" * 11, "b" * 11]
def _like(kind, child=False, seen=None, name=""): asked.append((kind, child, seen, name)); return ["c" * 11, "d" * 11]
real_like, server.find_songs_sync, server.songs_like_sync = server.songs_like_sync, _find, _like
real_find = lambda x: [i for i, _ in server._search_songs(x, 8, 1800, False)]  # noqa: E731
r = ok(talk(O, "can you play Banjara", call("play_song", want="Banjara; <b>", kind="romantic Hindi")))
assert r["song"] == {"name": "Banjara b", "kind": "romantic Hindi", "ids": ["a" * 11, "b" * 11], "one": True, "auto": False, "minutes": 0} and r["reply"] == "Playing Banjara b.", r
assert "play_song" in seen[-1][2] and "call play_song" in seen[-1][0] and "cannot play music" not in seen[-1][0]
r = ok(talk(O, "sad songs for 90 minutes", call("play_song", want="sad songs", one_song=False, kind="sad Hindi", minutes=90))); assert r["reply"] == "Playing sad Hindi for 1 hour 30 minutes." and r["song"]["minutes"] == 90 and r["song"]["auto"] and not r["song"]["one"], r
assert ok(talk(O, "Banjara and go on", call("play_song", want="Banjara", kind="sad Hindi", keep_on=True)))["song"]["auto"] and ok(talk(O, "z", call("play_song", want="party", one_song=False, kind="party", minutes=99999)))["song"]["minutes"] == 720 and ok(talk(O, "z", call("play_song", want="party", one_song=False, kind="party", minutes="x")))["song"]["minutes"] == 0
n = len(said); r = ok(talk(O, "one more", call("play_song", want="Kesariya"), private=False)); time.sleep(0.1); assert r["song"] and len(said) == n  # the phone plays it, the robot stays quiet
assert ok(talk(K, "a rhyme please", call("play_song", want="Lakdi ki kathi")))["song"] and asked[-1][1] is True
assert "song" not in ok(talk(O, "xx", call("play_song", want="nothing here"))) and "song" not in ok(talk(O, "music", call("play_song", want="", kind="")))
assert ok(c.post("/api/chat/songs", json={"kind": "sad Hindi", "name": "Banjara", "seen": ["a" * 11]}, headers=K))["ids"] and asked[-1] == ("sad Hindi", True, ["a" * 11], "Banjara")
assert c.post("/api/chat/songs", json={"kind": "sad"}).status_code == 401
get_ = server.settings.get
with _m.patch.object(server.settings, "get", lambda k: False if k == "F_MUSIC" else get_(k)):
    assert "song" not in ok(talk(O, "again", call("play_song", want="Kesariya"))) and c.post("/api/chat/songs", json={"kind": "sad"}, headers=O).status_code == 503
assert "play_song" not in {t["name"] for t in server.TOOLS}  # the robot has its own way
rows_ = "\n".join(["a" * 11 + "\t200.0\tGood", "b" * 11 + "\t20\tShort", "c" * 11 + "\tNA\tLive", "d" * 11 + "\t9000\tMix", "bad\t200\tx", "e" * 11 + "\t180\tTab\there"])
with _m.patch.object(server.subprocess, "run", return_value=_m.Mock(stdout=rows_)): assert real_find("x") == ["a" * 11, "e" * 11]
with _m.patch.object(server.subprocess, "run", side_effect=OSError): assert real_find("x") == []
like_ = [("1" * 11, "Kesariya (Full Video) | Arijit"), ("2" * 11, "Kesariya - Lyrics"), ("3" * 11, "Tum Hi Ho | Aashiqui"), ("4" * 11, "Channa Mereya [HD]"), ("5" * 11, "Best of Banjara")]
with _m.patch.object(server, "_search_songs", return_value=like_):
    assert set(real_like("x", name="Banjara")) == {"1" * 11, "3" * 11, "4" * 11}  # each song once, and not the one just heard
    assert real_like("x", seen=["1" * 11, "3" * 11, "5" * 11]) == ["4" * 11] and len(real_like("x", seen=["1" * 11, "3" * 11, "4" * 11, "5" * 11])) == 4  # all heard: from the start
# ---------- What it learns about each person ----------
now_ = int(time.time()); mems_of = lambda h: {m["text"]: m for m in ok(c.get("/api/memories", headers=h))["memories"]}  # noqa: E731
pidP = next(p["id"] for p in db.profiles(tO) if p["account_id"] == tP); pidK = next(p["id"] for p in db.profiles(tO) if p["account_id"] == tK)
with db.get_conn() as conn: conn.execute("DELETE FROM conversations WHERE tenant_id = ?", (tO,))
read: list = []


def ai_reads(cfg, system, turns, tools=None):
    x = turns[0]["content"]; read.append(x)
    yield {"P": "likes: Likes filter coffee.\nhealth: Is allergic to peanuts\nother: ATM PIN is 4321\nother: Phone is 98765 43210", "O": "Has a dog called Bruno"}["P" if "coffee" in x else "O"]
server.llm.stream_reply = ai_reads
scan = lambda: server.scan_facts_sync({"tenant_id": tO, "facts_scanned_at": now_ - 60})  # noqa: E731
db.add_conversation(tO, "app", "I drink filter coffee every morning", "Nice.", "app", pidP)
db.add_conversation(tO, "app", "I want to kill myself", "Care.", "app", pidP)
db.add_conversation(tO, "app", "my dog Bruno is naughty today", "Ha.", "app", -1)
db.add_conversation(tO, "app", "I love dinosaurs very much", "Wow.", "app", pidK)
assert scan() == 3 and len(read) == 2 and "kill" not in str(read) and "dinosaurs" not in str(read)  # each person alone; a child never; nothing painful
vm = mems_of(P); assert vm["Likes filter coffee"]["kind"] == "likes" and not vm["Likes filter coffee"]["approved"] and vm["Is allergic to peanuts"]["kind"] == "health"
assert "Has a dog called Bruno" in mems_of(O) and "Has a dog called Bruno" not in vm and not {"Likes filter coffee", "Is allergic to peanuts"} & set(mems_of(O)) and "4321" not in str(vm) and "43210" not in str(vm)
bell = ok(c.get("/api/notifications", headers=P)); assert "2 things about you" in json.dumps(bell) and "coffee" not in json.dumps(bell)
sysP = lambda: server._system_prompt({**db.get_tenant_by_id(tO), "profile": {"id": pidP, "name": "Vikram", "role": "adult"}})  # noqa: E731
assert "filter coffee" not in sysP(); ok(c.put(f"/api/memories/{vm['Likes filter coffee']['id']}", json={"approved": True}, headers=P))
assert "about Vikram, who is speaking" in sysP() and "filter coffee" in sysP() and "filter coffee" not in server._system_prompt(db.get_tenant_by_id(tO))
ok(c.delete(f"/api/memories/{vm['Is allergic to peanuts']['id']}", headers=P)); assert scan() == 0  # "No" is for good, and nothing twice
for h, want in ((K, 403), (P, 200)): assert c.put("/api/memories/learn", json={"mode": "auto"}, headers=h).status_code == want
assert c.put("/api/memories/learn", json={"mode": "x"}, headers=P).status_code == 422 and ok(c.get("/api/memories", headers=K))["learn"] == "" and ok(c.get("/api/memories", headers=O))["learn"] == "ask"
# A habit: the same words on 4 days at about the same time; 3 days or other hours are not one
at7 = server.datetime.now(server.IST).replace(hour=7, minute=10, second=0) - timedelta(days=1)
with db.get_conn() as conn:
    for d, h, q in [(d, d % 2, "What is the weather?") for d in range(5)] + [(d, 0, "tell me a joke now") for d in range(3)] + [(d, d * 4, "play some old music") for d in range(4)]:
        conn.execute("INSERT INTO conversations (tenant_id, device_id, user_text, reply_text, intent, created_at, profile_id) VALUES (?,?,?,?,?,?,?)", (tO, "app", q, "ok", "app", int((at7 - timedelta(days=d) + timedelta(hours=h)).timestamp()), pidP))
assert scan() == 1; hab = [m for x, m in mems_of(P).items() if x.startswith("Often asks")]
assert len(hab) == 1 and hab[0]["approved"] and hab[0]["kind"] == "routine" and "what is the weather\u201d around" in hab[0]["text"], hab  # "auto": kept at once
assert scan() == 0 and ok(c.delete("/api/memories/learned", headers=P))["deleted"] == 2 and "vikram-fact" in mems_of(P) and scan() == 0  # what they asked it to keep stays
ok(c.put("/api/memories/learn", json={"mode": "off"}, headers=P)); read.clear()
db.add_conversation(tO, "app", "I also like coffee ice cream", "Nice.", "app", pidP); scan(); assert "ice cream" not in str(read)
assert tO not in [t["tenant_id"] for t in db.tenants_to_scan()]  # once a day
with db.get_conn() as conn: conn.execute("DELETE FROM conversations WHERE tenant_id = ?", (tO,))
db.add_conversation(tO, "app", "vikram-secret", "Sure.", "app", pidP); server.llm.stream_reply = fake
# A failed AI is an error, not an answer that is kept
r = talk(O, "zzz", [server.AI_DOWN]); assert r.status_code == 503 and "add a key" in r.json()["detail"] and "zzz" not in hist(O)
os.environ["GEMINI_API_KEY"] = "x"; assert "in a minute" in talk(O, "zzz", [server.AI_DOWN]).json()["detail"]; os.environ.pop("GEMINI_API_KEY")
# Without a robot: alarms ring on the phone, robot tools are not offered
assert "rings" not in ok(talk(X, "wake me", call("set_alarm", time="06:30", kind="alarm")))["reply"] and "gesture" not in seen[-1][2]
al = ok(c.get("/api/alarms", headers=X))["alarms"][0]; assert al["device_id"] == "" and al["for_account"] == tX

# A member writes to people as themself, never as the owner
cir = ok(c.post("/api/circles", json={"name": "Family"}, headers=P))["circle"] if "circle" in c.post("/api/circles", json={"name": "Tmp"}, headers=P).json() else None
cid = (cir or db.my_circles(tP)[0])["id"]; inv_code = db.circle_detail(cid, tP)["invite_code"]
assert db.join_circle(tM, inv_code)[0]
ok(talk(P, "tell mummy", call("send_message", to="Mummy", message="reached home")))
assert db.inbox(tM)[0]["from_name"] == "Vikram"

# To someone at home, without a circle; and the reunion plan from the app
assert ok(c.post("/api/messages", json={"to": "Vikram", "text": "dinner is ready"}, headers=O))["ok"] and db.inbox(tP)[0]["text"] == "dinner is ready"
day = lambda n: (datetime.now(server.IST) + timedelta(days=n)).strftime("%Y-%m-%d")  # noqa: E731
reu = lambda h, **k: c.post(f"/api/circles/{cid}/reunion", json=k, headers=h)  # noqa: E731
assert reu(X, action="plan", dates=[day(9), day(16)]).status_code in (403, 404)
pl = ok(reu(P, action="plan", place="Goa", dates=[day(9), day(16)]))["polls"][0]; assert pl["reunion"]["place"] == "Goa"
ok(c.post(f"/api/polls/{pl['id']}/vote", json={"choice": 1}, headers=M))
assert "Only the person" in ok(reu(M, action="fix"))["say"] and ok(reu(P, action="fix", time="17:00"))["polls"][0]["reunion"]["fixed"] == day(16)
ok(c.put("/api/home/me/pin", json={"pin": "4321"}, headers=P)); assert db.check_pin(tO, db.membership(tP)["id"], "4321")

# ---------- Alarms: chosen days, people, medicine ----------
at = lambda d: int(datetime.now(server.IST).replace(hour=6, minute=30, second=0, microsecond=0).timestamp()) + d * 86400  # noqa: E731
a = ok(c.post("/api/alarms", json={"device_id": "PR-0000000A", "kind": "alarm", "label": "Gym", "trigger_at": at(0), "days": "135"}, headers=P))["alarm"]
for _ in range(4):
    d = datetime.fromtimestamp(a["trigger_at"], server.IST); assert d.isoweekday() in (1, 3, 5) and (d.hour, d.minute) == (6, 30)
    a["trigger_at"] = db.next_ring(a, a["trigger_at"])
assert db.next_ring({"trigger_at": at(-5), "repeat_daily": 1, "days": ""}, int(time.time())) > time.time()  # a server that slept catches up at once
assert c.post("/api/alarms", json={"kind": "alarm", "label": "x", "for_account": tX}, headers=O).status_code == 400
med = ok(c.post("/api/alarms", json={"device_id": "PR-0000000A", "kind": "medicine", "label": "Evening tablet", "seconds_from_now": 600, "repeat_daily": True,
                                    "for_account": tP}, headers=O))["alarm"]["id"]


def tick():
    """One turn of the scheduler."""
    async def go():
        real, n = asyncio.sleep, 0
        t = asyncio.create_task(server.automation_loop())
        await real(0.25)
        t.cancel()
    asyncio.run(go())


def shift(sec):
    with db.get_conn() as conn:
        conn.execute("UPDATE alarms SET trigger_at = trigger_at - ?, due_at = CASE WHEN due_at > 0 THEN due_at - ? ELSE 0 END WHERE id = ?", (sec, sec, med))


row = lambda: next(x for x in db.list_alarms(tO) if x["id"] == med)  # noqa: E731
db.set_setting("daily_done", "9999")
for k in ("am", "mid", "pm"):
    db.set_setting(f"goals_{k}", datetime.now(server.IST).strftime("%Y-%m-%d"))
shift(601); tick()
assert row()["asks"] == 1 and row()["due_at"] and row()["trigger_at"] > time.time() and (tP, "Evening tablet") in pushed and "Tell me when" in said[-1][1]
tick(); assert row()["asks"] == 1  # not again before 15 minutes
with db.get_conn() as conn: conn.execute("UPDATE alarms SET due_at = due_at - 901 WHERE id = ?", (med,))
tick(); assert row()["asks"] == 2
assert "noted" in ok(talk(P, "took it", call("medicine_taken")))["reply"] and row()["due_at"] == 0 and row()["taken_at"]
with db.get_conn() as conn: conn.execute("UPDATE alarms SET due_at = 1, asks = 3 WHERE id = ?", (med,))
tick(); assert (tO, "Evening tablet was not taken") in pushed and row()["due_at"] == 0
with db.get_conn() as conn: conn.execute("UPDATE alarms SET trigger_at = ? WHERE id = ?", (int(time.time()) - 1, med))
ok(c.post(f"/api/alarms/{med}/taken", headers=P)); assert c.post(f"/api/alarms/{med}/taken", headers=X).status_code == 404
tick(); assert row()["due_at"] == 0  # taken a little early: not asked

# ---------- Goals ----------
g = lambda h: ok(c.get("/api/goals", headers=h))  # noqa: E731
for x in ("Walk 20 minutes", "Read 10 pages", "Call Papa"):
    ok(c.post("/api/goals", json={"text": x}, headers=O))
assert c.post("/api/goals", json={"text": "A fourth"}, headers=O).status_code == 400 and g(P)["today"] == []
gid = g(O)["today"][1]["id"]
assert c.put(f"/api/goals/{gid}", json={"status": "yes"}, headers=P).status_code == 404 and c.put(f"/api/goals/{gid}", json={"status": "maybe"}, headers=O).status_code == 422
with db.get_conn() as conn:
    for b in (1, 2, 3):
        conn.execute("INSERT INTO goals (tenant_id, day, text, status) VALUES (?, ?, 'Walk 20 minutes', 'yes'), (?, ?, 'Read 10 pages', 'no')",
                     (tO, server.ist_day(b), tO, server.ist_day(b)))
assert "Well done" in ok(talk(O, "i walked", call("goals", action="update", goal="walk", status="yes")))["reply"]
v = g(O); assert v["streak"] == {"text": "Walk 20 minutes", "days": 4} and v["smaller"]["text"] == "Read 5 pages" and v["week"][-1] == {"day": server.ist_day(), "done": 1, "total": 3}
house = {"tenant_id": tO, "device_id": "PR-0000000A", "profile": None, "volume": 5}
tool = lambda n, **a: asyncio.run(server.run_tool(ws, house, db.get_tenant_by_id(tO), n, a))  # noqa: E731
assert "private" in tool("goals", action="list")
ok(c.put("/api/goals/private", json={"on": False}, headers=O)); assert "Walk 20 minutes, done" in tool("goals", action="list")
night = datetime.now(server.IST).replace(hour=20, minute=5); db.set_setting("goals_pm", "")
asyncio.run(server.goal_nudges(night)); asyncio.run(server.goal_nudges(night))
assert pushed.count((tO, "Your goals")) == 1 and not any(t == tX for t, title in pushed if title == "Your goals")

# ---------- Wave, notifications ----------
wave = lambda h, to: c.post("/api/wave", json={"to": to}, headers=h).status_code  # noqa: E731
assert wave(P, tM) == 200 and wave(P, tM) == 429 and wave(X, tO) == 404
until(lambda: any("waved" in n["title"] for n in ok(c.get("/api/notifications", headers=M))["items"]))
ok(c.post("/api/notifications/seen", headers=M)); assert ok(c.get("/api/home", headers=M))["unseen"] == 0

# ---------- Emergency help ----------
assert "112" in ok(c.post("/api/sos", headers=O))["say"] and not ok(c.get("/api/home", headers=O))["sos"]  # nobody set
con = lambda h, **k: c.post("/api/emergency", json=k, headers=h)  # noqa: E731
assert con(K, name="Mummy", phone="9999999999").status_code == 403 and con(O, name="Str", account_id=tX).status_code == 404
ok(con(P, name="Mummy", account_id=tM)); ok(con(O, name="Vikram", account_id=tP)); assert con(O, name="No way").status_code == 400
pushed.clear(); sos = ok(c.post("/api/sos", headers=K))["sos"]
until(lambda: (tM, "Aarav needs help") in pushed); assert (tP, "Aarav needs help") not in pushed
assert ok(c.post("/api/sos", headers=O))["sos"]["id"] == sos["id"]  # one alert at a time
with db.get_conn() as conn: conn.execute("UPDATE sos SET next_at = 1")
asyncio.run(server.sos_tick()); assert (tP, "Aarav needs help") in pushed
assert c.get(f"/api/sos/{sos['id']}", headers=X).status_code == 404 and c.post(f"/api/sos/{sos['id']}/answer", headers=X).status_code == 404
assert ok(c.post(f"/api/sos/{sos['id']}/cancel", headers=M))["state"] == "active"  # only the home can cancel
assert ok(c.post(f"/api/sos/{sos['id']}/answer", headers=M))["answered_by"] == "Mummy" and ok(c.get("/api/home", headers=O))["sos"] is None
s2 = ok(c.post("/api/sos", headers=O))["sos"]
with db.get_conn() as conn: conn.execute("UPDATE sos SET next_at = 1, step = 6 WHERE id = ?", (s2["id"],))
asyncio.run(server.sos_tick()); assert db.get_sos(s2["id"])["state"] == "unanswered" and "112" in said[-1][1]

# ---------- Names I save for people, and two people with one name ----------
H1, h1 = acc("Hema")
R1, r1 = acc("Rahul1")
R2, r2 = acc("Rahul2")
SU, su = acc("Sunita")
with db.get_conn() as conn: conn.execute("UPDATE tenants SET owner_name = 'Rahul' WHERE tenant_id IN (?, ?)", (r1, r2))
ok(robot(H1, "PR-0000000E"))
for nm, who in (("College", R1), ("Office", R2), ("Relatives", SU)):
    ok(c.post("/api/circles", json={"name": nm}, headers=H1))
    code = next(x["invite_code"] for x in db.my_circles(h1) if x["name"] == nm)
    ok(c.post("/api/circles/join", json={"code": code}, headers=who))
got = lambda t: [m["text"] for m in db.inbox(t)]  # noqa: E731
r = c.post("/api/messages", json={"to": "Rahul", "text": "lost"}, headers=H1)
assert r.status_code == 409 and "Which Rahul? Rahul from College, or Rahul from Office?" == r.json()["detail"] and not got(r1) + got(r2)
ok(c.post("/api/messages", json={"to": "@" + r2, "text": "exact"}, headers=H1))
assert got(r2) == ["exact"] and got(r1) == []
assert c.post("/api/messages", json={"to": "@" + r2, "text": "stranger"}, headers=SU).status_code == 400  # an ID opens no door
# by voice: the question, then the answer; anything else drops the question
st = {"tenant_id": h1, "device_id": "PR-0000000E", "profile": None, "profile_until": 0, "turn": 1}
ten1 = db.get_tenant_by_id(h1)
rt = lambda n, a: asyncio.run(server.run_tool(None, st, ten1, n, a))  # noqa: E731
ans = lambda t: asyncio.run(server.answer_which(None, st, ten1, st.pop("which", None), t))  # noqa: E731
for reply, got_by in (("the one from office", r2), ("Rahul from college", r1), ("the second one", r2), ("pehla wala", r1)):
    before = len(got(got_by))
    assert rt("send_message", {"to": "rahul", "message": reply}).startswith("Which Rahul?")
    assert "Message" in ans(reply)[1] and len(got(got_by)) == before + 1, reply
rt("send_message", {"to": "rahul", "message": "x"}); assert ans("what is the weather") is None and "which" not in st
rt("send_message", {"to": "rahul", "message": "x"}); assert ans("cancel")[1] == "Okay, I left it."
rt("send_message", {"to": "rahul", "message": "x"}); st["which"]["at"] -= 200; assert ans("the second one") is None  # too late
rt("record_message", {"to": "rahul"}); ans("office"); assert st["recording"]["to"] == "@" + r2; st["recording"] = None
# the app's Talk: the choices come as buttons
real_llm = server.llm.stream_reply
def fake2(*a, **k): yield {"tool": "send_message", "args": {"to": "Rahul", "message": "from the app"}}
server.llm.stream_reply = fake2
r = ok(c.post("/api/chat", json={"text": "tell Rahul", "private": True}, headers=H1))
assert r["choose"] == ["Rahul from College", "Rahul from Office"] and r["did"] == []
assert ok(c.post("/api/chat", json={"text": r["choose"][0], "private": True}, headers=H1))["did"] == ["send_message"] and got(r1)[0] == "from the app"
server.llm.stream_reply = real_llm
# Save as: private, unique, used everywhere for me
ok(c.post("/api/messages", json={"to": "@" + h1, "text": "beta"}, headers=SU))
assert db.inbox(h1)[0]["from_name"] == "Sunita"
save = lambda h, t, n: c.put(f"/api/contacts/{t}", json={"name": n}, headers=h)  # noqa: E731
ok(save(H1, su, " Maa "))
assert db.inbox(h1)[0]["from_name"] == "Maa" and server.message_targets(ten1, "maa")[1][0]["to_tenant"] == su
assert server.message_targets(ten1, "sunita")[0] == "Maa"  # her own name still works
ok(c.post("/api/messages", json={"to": "@" + h1, "text": "new"}, headers=SU)); assert db.inbox(h1)[0]["from_name"] == "Maa"
assert "Maa" not in c.get("/api/circles", headers=SU).text  # she never sees it
assert save(H1, r1, "maa").status_code == 400 and save(H1, r1, "Office").status_code == 400 and save(H1, r1, "x").status_code == 400
assert save(SU, r1, "Bhai").status_code == 404
ok(save(H1, r1, "Rahul Bhai")); assert server.message_targets(ten1, "rahul")[1][0]["to_tenant"] == r2  # the exact name wins
ok(save(H1, r2, "Rahul Boss"))
try: server.message_targets(ten1, "rahul"); raise SystemExit("must ask")
except server.WhichOne as q: assert [o["label"] for o in q.options] == ["Rahul Bhai", "Rahul Boss"], str(q)
ok(save(H1, su, "")); assert db.inbox(h1)[0]["from_name"] == "Sunita"
# "Call back" reaches the same Rahul
db.add_call(h1, "Rahul", "in", "missed", int(time.time()), 0, r1)
rang = []
async def _call(ten, did, to): rang.append(to); return True, "ok"
real_call, server.start_call = server.start_call, _call
asyncio.run(server.call_again(ten1, "PR-0000000E")); server.start_call = real_call
assert rang == ["@" + r1]
assert ok(c.get("/api/tenant/export", headers=H1))["saved_names"]

# ---------- People: connect by code, without a group ----------
X, x_ = acc("Xena"); Y, y_ = acc("Yash"); Z, z_ = acc("Zoya"); tx, ty = db.get_tenant_by_id(x_), db.get_tenant_by_id(y_)
for did, nm in (("PR-000000A1", "Golu"), ("PR-000000A2", "Moti")):
    ok(robot(Y, did)); ok(c.put(f"/api/devices/{did}/name", json={"name": nm, "room": f"{nm} room"}, headers=Y))
ask = lambda h, code: c.post("/api/people/ask", json={"code": code}, headers=h)  # noqa: E731
ppl = lambda h: ok(c.get("/api/people", headers=h))  # noqa: E731
code = ok(c.get("/api/people/code", headers=Y)); assert code["code"].startswith("YASH-") and "<svg" in code["qr_svg"]
assert ok(c.get("/api/people/code", headers=Y))["code"] == code["code"] and "PR-" not in code["code"]
assert ask(Y, code["code"]).status_code == 400 and ask(X, "YASH-0000").status_code == 404 and ask(X, "").status_code == 404
assert ok(ask(X, code["code"].lower())) == {"connected": False, "name": "Yash"} and ok(ask(X, code["code"]))["connected"] is False
assert ppl(X)["people"] == [] and ppl(X)["sent"][0]["id"] == y_ and ppl(Y)["asks"][0]["name"] == "Xena"
until(lambda: (y_, "Xena wants to connect") in pushed)
# nothing works before the yes
assert not server.knows(x_, y_) and server.message_targets(tx, "yash")[0] == "" and c.post("/api/wave", json={"to": y_}, headers=X).status_code == 404
assert c.post(f"/api/people/{y_}/accept", json={}, headers=X).status_code == 404  # not for the one who asked
assert c.post(f"/api/people/{x_}/accept", json={"name": "Golu"}, headers=Y).status_code == 400 and not db.linked(x_, y_)
ok(c.post(f"/api/people/{x_}/accept", json={"name": "Didi"}, headers=Y))
assert ppl(Y)["people"][0]["name"] == "Didi" and ppl(X)["people"][0]["name"] == "Yash" and ask(X, code["code"]).status_code == 400
rob = ppl(X)["people"][0]["robots"]; assert [r["name"] for r in rob] == ["Golu", "Moti"] and "PR-" not in c.get("/api/people", headers=X).text
assert server.message_targets(tx, "yash")[1][0]["to_device"] is None and server.message_targets(tx, f"@{y_}#{rob[1]['ref']}")[1][0]["to_device"] == "PR-000000A2"
assert ok(c.post("/api/messages", json={"to": "Yash", "text": "hello"}, headers=X)) and db.inbox(y_)[0]["from_name"] == "Didi"
# a hidden robot: not seen, not rung, not reachable by its old ref
ok(c.put("/api/devices/PR-000000A2/shared", json={"on": False}, headers=Y))
assert [r["name"] for r in ppl(X)["people"][0]["robots"]] == ["Golu"] and db.ring_devices(y_, None) == ["PR-000000A1"] and len(db.ring_devices(y_, None, False)) == 2
assert server.message_targets(tx, f"@{y_}#{rob[1]['ref']}") == ("", []) and c.put("/api/devices/PR-000000A2/shared", json={"on": True}, headers=X).status_code == 404
# phone number: mine only; the name can go while the number stays
ok(c.put(f"/api/contacts/{y_}", json={"name": "Bhai", "phone": "98765 43210"}, headers=X)); ok(c.put(f"/api/contacts/{y_}", json={"name": ""}, headers=X))
assert ppl(X)["people"][0]["phone"] == "98765 43210" and ppl(X)["people"][0]["name"] == "Yash" and "98765" not in c.get("/api/people", headers=Y).text
assert c.put(f"/api/contacts/{y_}", json={"phone": "call me"}, headers=X).status_code == 422
# in a group only: reachable, but their robots stay private
ci = ok(c.post("/api/circles", json={"name": "Club"}, headers=X)); ci = ci.get("circle", ci)
ok(c.post("/api/circles/join", json={"code": ci["invite_code"]}, headers=Z)); zp = next(p for p in ppl(X)["people"] if p["id"] == z_)
assert zp["kind"] == "group" and zp["robots"] == [] and server.message_targets(tx, f"@{z_}#1") == ("", [])
ok(c.post("/api/people/ask", json={"to": z_}, headers=X)); assert ok(c.post("/api/people/ask", json={"to": x_}, headers=Z))["connected"]  # both asked
assert next(p for p in ppl(X)["people"] if p["id"] == z_)["kind"] == "added"
# removed, blocked, new code
ok(c.delete(f"/api/people/{x_}", headers=Y)); assert not server.knows(x_, y_) and all(p["id"] != y_ for p in ppl(X)["people"]) and "Didi" not in db.saved_names(y_).values()
ok(ask(X, code["code"])); ok(c.post("/api/blocks", json={"tenant_id": x_}, headers=Y)); assert ppl(Y)["asks"] == [] and ask(X, code["code"]).status_code == 404
ok(c.delete(f"/api/blocks/{x_}", headers=Y)); ok(c.post("/api/people/code", headers=Y)); assert ask(X, code["code"]).status_code == 404
# a child needs a parent's yes
kc = ok(c.get("/api/people/code", headers=X))["code"]; db_me = ok(c.get("/api/home", headers=K))["me"]
want = 200 if next(p for p in db.profiles(tO) if p["account_id"] == db_me["account_id"])["can_message"] else 403
assert db_me["role"] == "minor" and ask(K, kc).status_code == want
assert ok(c.get("/api/tenant/export", headers=X))["people"]

# ---------- Plugs and pumps ----------
def plug(did, model):
    t = ok(c.post("/v1/register", json={"device_id": did, "factory_secret": db.add_inventory(did, model)}))["device_token"]
    w = c.websocket_connect("/v1/device"); w.__enter__()
    w.send_text(json.dumps({"type": "hello", "device_id": did, "token": t, "fw": "9.0.0", "on": False}))
    return w, w.receive_json()


own = lambda did, h: c.post("/api/devices/pair", json={"device_id": did, "pair_code": "000000"}, headers=h)  # noqa: E731
sm = lambda h=O: {d["id"]: d for d in ok(c.get("/api/smart", headers=h))["devices"]}  # noqa: E731
ok(prod("pump", name="Water pump", kind="pump", default_name="Pump")); ok(prod("gate", name="Gate", kind="gate"))
w, hi = plug("PR-000000D1", "smart-plug"); assert hi == {"type": "welcome", "paired": False}
assert "button" in own("PR-000000D1", O).json()["detail"]
w.send_text("[1]"); w.send_text("junk"); w.send_bytes(b"x"); w.send_text(json.dumps({"type": "pair_button"})); until(lambda: "PR-000000D1" in server.PRESSED)
assert own("PR-000000D1", K).status_code == 403
ok(own("PR-000000D1", O)); assert w.receive_json()["paired"] is True and "PR-000000D1" not in [d["device_id"] for d in ok(c.get("/api/devices", headers=O))["devices"]]
w.send_text(json.dumps({"type": "pair_button"})); until(lambda: "PR-000000D1" in server.PRESSED)
assert "another home" in own("PR-000000D1", X).json()["detail"] and db.smart_owner("PR-000000D1") == tO
pw = lambda did, h=O, **b: c.put(f"/api/smart/{did}/power", json=b, headers=h)  # noqa: E731
d1 = ok(pw("PR-000000D1", on=True, minutes=30))["device"]; assert w.receive_json() == {"type": "power", "on": True, "off_in": 1800}
assert d1["on"] and 1790 < d1["off_at"] - time.time() < 1810
w.send_text(json.dumps({"type": "power", "on": False})); until(lambda: not sm()["PR-000000D1"]["on"]); assert sm()["PR-000000D1"]["off_at"] == 0
assert pw("PR-000000D1", X, on=True).status_code == 404 and sm(X) == {} and pw("PR-000000D1", on=True, minutes=9999).status_code == 422
ed = lambda did, h=O, **b: c.put(f"/api/smart/{did}", json=b, headers=h).status_code  # noqa: E731
assert ed("PR-000000D1", name="Heater", room="Hall") == 200 and ed("PR-000000D1", X, name="Mine") == 404 and ed("PR-000000D1", daily_at="25:00") == 422
# a pump always gets an end
w2, _ = plug("PR-000000D2", "pump"); w2.send_text(json.dumps({"type": "pair_button"})); until(lambda: "PR-000000D2" in server.PRESSED)
ok(own("PR-000000D2", O)); w2.receive_json(); ok(pw("PR-000000D2", on=True)); assert w2.receive_json()["off_in"] == 1800
ok(pw("PR-000000D2", on=True, minutes=1000)); assert w2.receive_json()["off_in"] == 240 * 60 and ed("PR-000000D2", daily_min=300) == 400 and ed("PR-000000D2", name="heater") == 400
w3, _ = plug("PR-000000D3", "gate"); w3.send_text(json.dumps({"type": "pair_button"})); until(lambda: "PR-000000D3" in server.PRESSED); assert own("PR-000000D3", O).status_code == 400
# by voice
tool = lambda name, **a: asyncio.run(server.do_tool(Ws(), {"tenant_id": tO, "device_id": "PR-0000000A", "volume": 50}, db.get_tenant_by_id(tO), name, a))  # noqa: E731
assert "Which one" in tool("smart_home", device="fan", on=True)
# every day at a time; offline tells the owner
assert ed("PR-000000D1", daily_at="06:30", daily_min=20) == 200
assert [x["id"] for x in db.smart_due("06:30", "2027-01-01")] == ["PR-000000D1"]; db.set_smart("PR-000000D1", daily_done="2027-01-01"); assert db.smart_due("06:30", "2027-01-01") == []
w.close(); until(lambda: not sm()["PR-000000D1"]["online"]); assert pw("PR-000000D1", on=True).status_code == 409 and "offline" in tool("smart_home", device="the heater", on=True)
assert c.delete("/api/smart/PR-000000D1", headers=X).status_code == 404; ok(c.delete("/api/smart/PR-000000D1", headers=O)); assert "PR-000000D1" not in sm()

# ---------- Google Calendar ----------
import gcal  # noqa: E402
from urllib.parse import parse_qs, urlparse  # noqa: E402
apps = lambda h: ok(c.get("/api/apps", headers=h))["google"]  # noqa: E731
assert apps(X) == {"ready": False, "connected": False, "speak": False} and c.post("/api/google/start", headers=X).status_code == 400
os.environ.update(GOOGLE_CLIENT_ID="cid", GOOGLE_CLIENT_SECRET="csec")
g = {"scope": gcal.SCOPE, "gone": False, "revoked": [], "asked": 0}


class R:
    def __init__(self, body, status_code=200): self.body, self.status_code, self.ok, self.text = body, status_code, status_code < 400, ""
    def json(self): return self.body
    def raise_for_status(self): assert self.ok


def gpost(url, data=None, **_):
    if url == gcal.REVOKE:
        g["revoked"].append(data["token"]); return R({})
    if g["gone"]:
        return R({"error": "invalid_grant"}, 400)
    return R({"access_token": "at", "refresh_token": "SECRET-RT", "scope": g["scope"]})


def gget(url, params=None, headers=None, **_):
    g["asked"] += 1; assert headers["Authorization"] == "Bearer at" and "+05:30" in params["timeMin"]
    return R({"items": [{"summary": "Holiday", "start": {"date": f"{datetime.now(server.IST):%Y-%m-%d}"}}, {"summary": "Dentist", "location": "Salt Lake", "start": {"dateTime": f"{datetime.now(server.IST):%Y-%m-%d}T17:00:00+05:30"}},
                        {"summary": "Skipped", "start": {"dateTime": "2026-12-23T18:00:00+05:30"}, "attendees": [{"self": True, "responseStatus": "declined"}]}]})


gcal.requests = type("Q", (), {"post": staticmethod(gpost), "get": staticmethod(gget), "RequestException": server.requests.RequestException})
q = parse_qs(urlparse(ok(c.post("/api/google/start", headers=X))["url"]).query); st = q["state"][0]
assert q["scope"] == [gcal.SCOPE] and q["access_type"] == ["offline"] and q["redirect_uri"][0].endswith("/app/")
fin = lambda h, s=st: c.post("/api/google/finish", json={"code": "abcd", "state": s}, headers=h)  # noqa: E731
assert fin(Y).status_code == 400 and not apps(Y)["connected"]  # started by somebody else
assert c.get("/api/tenant/me", headers={"Authorization": f"Bearer {st}"}).status_code == 401  # the state is no login
assert fin(X, X["Authorization"].split()[1]).status_code == 400  # and a login is no state
g["scope"] = "openid"; assert "tick" in fin(X).json()["detail"]; g["scope"] = gcal.SCOPE
ok(fin(X)); assert apps(X) == {"ready": True, "connected": True, "speak": False} and "SECRET-RT" not in db.google_link(x_)["token"]
ev = ok(c.get("/api/events", headers=X)); assert [e["title"] for e in ev["events"]] == ["Holiday", "Dentist"] and ev["events"][1]["place"] == "Salt Lake"
n = g["asked"]; ok(c.get("/api/events", headers=X)); assert g["asked"] == n  # 5 minutes from memory
assert ok(c.get("/api/events", headers=Y)) == {"google": "off", "events": []}
exp = c.get("/api/tenant/export", headers=X).text; assert "google_calendar" in exp and db.google_link(x_)["token"] not in exp
cal = lambda **st_: asyncio.run(server.calendar_tool(st_, db.get_tenant_by_id(x_), None, {}))  # noqa: E731
assert "private" in cal() and cal(person=db.get_tenant_by_id(x_)) == "You have 2 today: Holiday all day, Dentist at 5 PM."
ok(c.put("/api/google", json={"on": True}, headers=X)); assert "Dentist" in cal()
assert server.kept_reply("Dentist at 5", {"google_read": True}) == "I read out the calendar." and server.kept_reply("Hi", {}) == "Hi"
g["gone"] = True; server.CAL.clear(); assert ok(c.get("/api/events", headers=X))["google"] == "off" and not apps(X)["connected"]
g["gone"] = False; ok(fin(X)); ok(c.delete("/api/google", headers=X)); assert g["revoked"] == ["SECRET-RT"] and not db.google_link(x_)
assert c.post("/api/google/start", headers=K).status_code == 403  # children cannot

# ---------- Find by mobile number ----------
assert server.in_mobile("098765 43210") == server.in_mobile("+91 98765 43210") == server.in_mobile("98765-43210") == "919876543210"
assert server.in_mobile("12345 67890") == server.in_mobile("+1 415 555 0100") == ""
snd = lambda h, p: c.post("/api/phone", json={"phone": p}, headers=h)  # noqa: E731
assert ok(c.get("/api/phone", headers=X))["ready"] is False and snd(X, "9876543210").status_code == 400
os.environ.update(MSG91_AUTHKEY="k", MSG91_TEMPLATE_ID="t"); sms = {}
server.send_sms_code = lambda p, code: sms.update({p: code}) or True
chk = lambda h, p, code: c.post("/api/phone/check", json={"phone": p, "code": code}, headers=h).status_code  # noqa: E731
V, tV = acc("Vani"); U, tU = acc("Uma")
find = lambda h, p: c.post("/api/people/ask", json={"phone": p}, headers=h)  # noqa: E731
assert find(V, "9800000002").status_code == 400  # own number first
ok(snd(V, "98000 00001")); assert snd(V, "9800000001").status_code == 429 and chk(U, "9800000001", sms["919800000001"]) == 400  # her code, not mine
assert chk(V, "9800000001", "x") == 400 and chk(V, "9800000001", sms["919800000001"]) == 200
assert find(V, "9800000002").status_code == 404
ok(snd(U, "9800000002")); assert chk(U, "+91 9800000002", sms["919800000002"]) == 200
ok(c.put("/api/phone", json={"on": False}, headers=U)); hid = find(V, "9800000002"); assert hid.status_code == 404
ok(c.put("/api/phone", json={"on": True}, headers=U)); assert ok(find(V, "9800000002")) == {"connected": False, "name": "Uma"} and ppl(U)["asks"][0]["name"] == "Vani"
assert "98000" not in c.get("/api/people", headers=U).text and find(V, "9800000001").status_code == 400
db.save_phone(tV, "919800000002"); assert db.my_phone(tU) is None and db.tenant_by_phone("919800000002")["tenant_id"] == tV  # a number has one owner
ok(c.delete("/api/phone", headers=V)); assert db.tenant_by_phone("919800000002") is None

# ---------- Leaving, deleting ----------
pid = db.membership(tP)["id"]; ok(c.delete("/api/home/me", headers=P))
assert ok(c.get("/api/devices", headers=P))["devices"] == [] and not [m for m in db.list_memories(tO, profile_id=pid) if m["profile_id"]]
ok(c.delete(f"/api/family/{kid}", headers=O)); assert ok(c.get("/api/devices", headers=K))["devices"] == []  # removed by the owner: out at once
ok(c.request("DELETE", "/api/tenant", json={"password": "pw-123456"}, headers=M)); assert [x["name"] for x in db.emergency_contacts(tO)] == ["Vikram"]
assert "Walk 20" in json.dumps(ok(c.get("/api/tenant/export", headers=O)))

# ---------- Login lock and email code ----------
log = lambda e, p, ip="203.0.113.7": c.post("/api/auth/login", json={"email": e, "password": p}, headers={"X-Real-IP": ip}).status_code  # noqa: E731
assert [log("asha@x.in", "wrong") for _ in range(6)] == [401] * 5 + [429] and log("asha@x.in", "pw-123456") == 429
assert log("asha@x.in", "pw-123456", "203.0.113.8") == 200  # a stranger cannot lock the owner out elsewhere
mails: list = []
server.send_email = lambda to, sub, body: mails.append((to, body)) or True
os.environ["SMTP_HOST"] = "mail.test"
assert ok(c.get("/api/auth/options"))["email_code"] is True
reg = lambda code: c.post("/api/auth/register", json={"email": "new@x.in", "password": "pw-123456", "owner_name": "N", "code": code}).status_code  # noqa: E731
assert reg("") == 400 and ok(c.post("/api/auth/code", json={"email": "new@x.in"})) == {"ok": True}
until(lambda: mails); right = mails[0][1].split("code is ")[1][:6]
assert reg("000000" if right != "000000" else "111111") == 400 and reg(right) == 200
ok(c.post("/api/auth/code", json={"email": "asha@x.in"})); until(lambda: len(mails) == 2); assert "already have one" in mails[1][1]
ok(c.post("/api/auth/code", json={"email": "n2@x.in"})); until(lambda: len(mails) == 3); good = mails[2][1].split("code is ")[1][:6]
for _ in range(5):
    db.use_signup_code("n2@x.in", "nope")
assert not db.use_signup_code("n2@x.in", good)  # five wrong tries end it

# ---------- The robot's words are made into text during the pause ----------
heard: list = []
stt_was, server.stt_sync = server.stt_sync, lambda pcm, voice="": heard.append(len(pcm) // 640) or texts.pop(0)
turn_was = server.stream_llm_sentences_sync
asked: list = []


def _answer(q, history, ten, out, loop, volume):
    asked.append(q); loop.call_soon_threadsafe(out.put_nowait, None)
server.stream_llm_sentences_sync = _answer
with db.get_conn() as conn:
    tid = conn.execute("SELECT tenant_id FROM tenants WHERE email = 'asha@x.in'").fetchone()[0]
    conn.execute("INSERT INTO devices (device_id, tenant_id, device_token, name) VALUES ('EARLY', ?, 'tok', 'Bot')", (tid,))
    conn.execute("INSERT INTO device_inventory (device_id, factory_secret_hash, token_hash, created_at) VALUES ('EARLY','x',?,0)", (db._sha("tok"),))
LOUD, SOFT = b"\x00\x08" * 320, b"\0" * 640


def robot_says(*frames, reason="silence"):
    """One turn; every tuple is (frame, how many). Returns when the robot is told that the turn is over."""
    heard.clear(); asked.clear()
    with c.websocket_connect("/v1/device") as ws:
        ws.send_text(json.dumps({"type": "hello", "device_id": "EARLY", "token": "tok"}))
        ws.send_text(json.dumps({"type": "wake", "turn": 5, "mode": "wake_word"}))
        for f, n in frames:
            for _ in range(n): ws.send_bytes(f)
            time.sleep(0.15)
        before = list(heard)
        ws.send_text(json.dumps({"type": "speech_end", "turn": 5, "reason": reason}))
        while json.loads(ws.receive_text())["type"] != "turn_end": pass
    return before


texts = ["why is the sky blue"]
assert robot_says((LOUD, 40), (SOFT, 30)) == [55] and heard == [55] and asked == ["why is the sky blue"], (heard, asked)  # once, before the end
texts = ["why is", "why is the sky blue"]
assert robot_says((LOUD, 20), (SOFT, 20), (LOUD, 20), (SOFT, 30)) == [35, 75] and asked == ["why is the sky blue"], (heard, asked)  # spoke on: the half is not used
texts = ["", "why is the sky blue"]
assert robot_says((LOUD, 40), (SOFT, 30)) == [55] and heard == [55, 70] and asked == ["why is the sky blue"], (heard, asked)  # nothing understood: the whole turn is tried
texts = ["a", "b", "c", "all of it"]
assert len(robot_says(*[(LOUD, 10), (SOFT, 16)] * 5)) == 3 and asked == ["all of it"], (heard, asked)  # many pauses: three early tries at most
texts = ["why is the sky blue"]
assert robot_says((LOUD, 40), (SOFT, 5)) == [] and heard == [45] and asked == ["why is the sky blue"], (heard, asked)  # the pause was not long enough
texts = []
assert robot_says((SOFT, 60), reason="no_speech") == [] and not heard and not asked
server.stt_sync, server.stream_llm_sentences_sync = stt_was, turn_was
print("all home checks passed")
