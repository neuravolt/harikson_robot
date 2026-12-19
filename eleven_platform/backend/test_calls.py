"""Calls, checked with simulated robots that follow the firmware's state machine (Prabhu_WS_Client.ino):
which turn numbers it accepts in which state, when it opens its mic, when it stops listening.
old = firmware 0.1.0 (mic closes at each pause), new = 0.2.0 keeps the mic open during a call,
duplex = 0.3.0: both sides talk at once, over Opus.
Real time, about 55 s each; run them at once: for f in old new duplex; do python3 test_calls.py $f & done; wait"""
import asyncio
import json
import logging
import os
import sys
import tempfile
import time

os.environ["ELEVEN_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["HARIKSON_VAPID_KEY"] = os.path.join(tempfile.mkdtemp(), "v.pem")
import numpy as np  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402
import opus  # noqa: E402
import server  # noqa: E402

logging.getLogger("httpx2").setLevel(logging.WARNING)
db.init_db()
db.VOICE_DIR = tempfile.mkdtemp()
server.RING_SECONDS, server.CALL_GRACE = 6, 3
spoken, pushes, stt_calls = [], [], []


async def fake_tts(text, voice=""):
    spoken.append(text)
    return server.CALL_TONE * 2
server.tts_pcm_async = fake_tts
server.push_to = lambda t, title, *a, **k: pushes.append((t, title))
server.describe_voice_sync = lambda *a: None

WORDS = {}  # loudness of a fake spoken phrase -> its text


def voice(level, ms=500):
    """A square wave: its loudness says who spoke or which words they said."""
    return [np.full(320, level, "<i2").tobytes()] * (ms // 20)


def fake_stt(pcm, voice=""):
    peak = int(np.abs(np.frombuffer(pcm, "<i2")).max()) if pcm else 0
    stt_calls.append(peak)
    return WORDS.get(peak, "")
server.stt_sync = fake_stt


def phrase(text):
    level = 2000 + 10 * len(WORDS)
    WORDS[level] = text
    return voice(level)


class Robot:
    def __init__(self, did, token, new, duplex=False):
        self.did, self.token, self.new, self.can_duplex, self.duplex = did, token, new, duplex, False
        self.codec, self.bytes_up, self.bytes_down = opus.Link() if duplex else None, 0, 0
        self.inbox, self.mic, self.heard, self.log = asyncio.Queue(), [], [], []
        self.state, self.turn, self.play, self.ended, self.follow, self.open_at, self.in_call = "IDLE", 7, None, False, False, 0, False
        self.buf, self.silent, self.spoke, self.listen, self.cmd, self.muted = [], 0, False, 0, False, False

    # WebSocket side used by the server
    async def accept(self): pass
    async def close(self, code=1000): await self.inbox.put({"type": "websocket.disconnect"})
    async def receive(self): return await self.inbox.get()

    async def send_bytes(self, b):
        self.bytes_down += len(b)
        if self.codec:
            b = self.codec.decode(b)
            assert len(b) == 640
        if self.state == "CALL":
            self.buf.append(b)
        elif self.state == "SPEAKING" and self.play == self.turn:
            self.buf.append(b)

    async def send_text(self, t):
        m = json.loads(t)
        self.log.append(m)
        kind, turn = m["type"], m.get("turn")
        if kind == "speak_start":
            if turn != self.turn:
                if self.state not in ("IDLE", "CALL"):
                    return
                self.turn = turn
            self.buf, self.ended, self.follow, self.play, self.state = [], False, False, turn, "SPEAKING"
        elif kind == "speak_end" and turn == self.play:
            self.ended, self.follow = True, m.get("follow_up", False)
        elif kind == "turn_end" and turn == self.turn:
            if self.state == "LISTENING":
                self.state = "WAIT"
            elif self.state == "WAIT":
                self.open_at = time.monotonic() + 0.15 if m.get("follow_up") else 0
                self.state = "IDLE"
        elif kind == "call" and self.new:
            self.in_call = m["state"] == "active"
            self.duplex = self.in_call and self.can_duplex and m.get("duplex", False)
            if (self.state == "CALL" and not self.duplex) or (self.duplex and self.state == "LISTENING" and not self.cmd):
                self.state = "IDLE"
        elif kind == "welcome" and self.can_duplex:
            assert m["audio"] == "opus"

    async def up(self, f):
        for p in self.codec.encode(f) if self.codec else [f]:
            self.bytes_up += len(p)
            await self.inbox.put({"type": "websocket.receive", "bytes": p})

    async def tx(self, **m): await self.inbox.put({"type": "websocket.receive", "text": json.dumps(m)})

    async def start_turn(self, mode):
        if self.state in ("SPEAKING", "WAIT"):
            await self.tx(type="interrupt", turn=self.turn)
            self.buf = []
        self.turn += 1
        self.open_at, self.silent, self.spoke, self.listen, self.cmd, self.state = 0, 0, False, 0, mode == "wake_word", "LISTENING"
        await self.tx(type="wake", turn=self.turn, mode=mode)

    async def say(self, frames, wake=False):
        if wake:
            await self.start_turn("wake_word")
        self.mic += frames

    async def run(self):
        srv = asyncio.create_task(server.device_ws(self))
        await self.tx(type="hello", device_id=self.did, token=self.token, duplex=self.can_duplex, audio="opus" if self.codec else "pcm16")
        nxt = time.monotonic()
        try:
            while not srv.done():
                if self.duplex and self.state == "IDLE":
                    self.state, self.open_at, self.buf = "CALL", 0, []
                if self.state == "CALL":  # both ways at once; silence is not sent
                    if self.buf:
                        self.heard.append(int(np.abs(np.frombuffer(self.buf.pop(0), "<i2")).max()))
                    if self.mic:
                        await self.up(self.mic.pop(0))
                elif self.state == "SPEAKING":
                    if self.buf:
                        self.heard.append(int(np.abs(np.frombuffer(self.buf.pop(0), "<i2")).max()))
                    elif self.ended:
                        self.state = "IDLE"
                        self.open_at = time.monotonic() + (0.25 if self.in_call else 0.45) if self.follow else 0
                elif self.state == "IDLE" and self.open_at and time.monotonic() >= self.open_at:
                    await self.start_turn("follow_up")
                elif self.state == "LISTENING":
                    f = self.mic.pop(0) if self.mic else b"\0" * 640
                    await self.up(f)
                    self.listen += 20
                    if any(f):
                        self.spoke, self.silent = True, 0
                    else:
                        self.silent += 20
                    open_mic = self.in_call and not self.cmd
                    if not open_mic and ((self.spoke and self.silent >= 600) or (not self.spoke and self.listen >= 6500)):
                        self.state = "WAIT"
                        await self.tx(type="speech_end", turn=self.turn, reason="silence" if self.spoke else "no_speech")
                nxt += 0.02
                await asyncio.sleep(max(0, nxt - time.monotonic()))
        finally:
            srv.cancel()

    def on(self):
        self.task = asyncio.create_task(self.run())
        return self

    async def drop(self):
        await self.inbox.put({"type": "websocket.disconnect"})
        await self.task


async def until(what, secs=12, why=""):
    t0 = time.monotonic()
    while not what():
        assert time.monotonic() - t0 < secs, f"timeout: {why} spoken={spoken[-6:]}"
        await asyncio.sleep(0.02)


c = TestClient(server.app)


def person(name):
    h = {"Authorization": "Bearer " + c.post("/api/auth/register", json={"email": f"{name}@x.in", "password": "pw-123456", "owner_name": name}).json()["token"]}
    with db.get_conn() as conn:
        return h, conn.execute("SELECT tenant_id FROM tenants WHERE email = ?", (f"{name}@x.in",)).fetchone()[0]


def robot(tid, did, new):
    with db.get_conn() as conn:
        conn.execute("INSERT INTO devices (device_id, tenant_id, device_token, name) VALUES (?,?,?,?)", (did, tid, "tok-" + did, "Bot " + did))
        conn.execute("INSERT INTO device_inventory (device_id, factory_secret_hash, token_hash, created_at) VALUES (?,'x',?,0)", (did, db._sha("tok-" + did)))
    return lambda: Robot(did, "tok-" + did, new)


async def scenario(new):
    """Two people, then three. Every step goes through voice, like on the real robots."""
    n = "n" if new else "o"
    (ha, ta), (hb, tb), (hc, tc) = (person(x + n) for x in ("asha", "bina", "chand"))
    with db.get_conn() as conn:
        conn.execute("UPDATE tenants SET quiet_start = '', quiet_end = ''")
    cid = server.db.create_circle(ta, "Trio" + n)
    cid = cid["id"] if isinstance(cid, dict) else cid
    with db.get_conn() as conn:
        for t in (tb, tc):
            conn.execute("INSERT INTO circle_members (circle_id, tenant_id, role, joined_at) VALUES (?,?,'member',0)", (cid, t))
    mk = {x: robot(t, f"{x}{n}", new) for x, t in (("A", ta), ("B", tb), ("C", tc))}
    A, B = mk["A"]().on(), mk["B"]().on()
    await until(lambda: {A.did, B.did} <= set(server.ACTIVE_DEVICES), why="login")
    ten = lambda t: db.get_tenant_by_id(t)  # noqa: E731
    call = lambda to: server.start_call(ten(ta), A.did, to)  # noqa: E731
    in_call = lambda *r: all(server.call_of(x.did)[1] and server.call_of(x.did)[1]["state"] == "in" for x in r)  # noqa: E731

    # ring, answer by voice, talk both ways, speech never reaches the speech-to-text service
    assert (await call("bina" + n))[0]
    server.say_soon(A.did, "Calling")
    assert (await call("bina" + n))[1].startswith("You are already")
    await until(lambda: B.state == "LISTENING", why="B hears the ring and its mic opens")
    assert any("is calling" in p[1] and p[0] == tb for p in pushes)
    await B.say(phrase("answer"))
    await until(lambda: in_call(A, B) and server.call_of(A.did)[0]["state"] == "active", why="answered")
    await until(lambda: A.state == B.state == "LISTENING", why="both mics open")
    await asyncio.sleep(0.5)
    n_stt, lag = len(stt_calls), time.monotonic()
    await A.say(voice(5000, 1200))
    await until(lambda: 5000 in B.heard, why="B hears A")
    assert time.monotonic() - lag < 0.6
    await until(lambda: B.state == "LISTENING", why="B may talk again")
    assert 55 <= B.heard.count(5000) <= 60 and 5000 not in A.heard                # whole sentence, start included; no echo
    await B.say(voice(6000, 800))
    await until(lambda: A.heard.count(6000) >= 38, why="A hears B")
    await until(lambda: A.state == "LISTENING", why="A may talk again")
    assert len(stt_calls) == n_stt

    # both at once: one side only, nothing mixed
    A.heard.clear(); B.heard.clear()
    await A.say(voice(5000, 600)); await asyncio.sleep(0.2); await B.say(voice(6000, 300))
    await until(lambda: B.heard.count(5000) >= 28, why="first speaker goes through")

    # an alarm is spoken in the call and the call goes on
    await server.push_tts_to_device(A.did, "Take your medicine")
    assert "Take your medicine" in spoken and in_call(A, B)
    await until(lambda: A.state == "LISTENING", why="mic open after the alarm")

    # mute and unmute after the wake word
    await A.say(phrase("mute"), wake=True)
    await until(lambda: server.call_of(A.did)[1]["muted"], why="muted")
    await until(lambda: A.state == "LISTENING", why="listening while muted")
    B.heard.clear()
    await A.say(voice(5000, 400)); await asyncio.sleep(1.2)
    assert 5000 not in B.heard
    await A.say(phrase("un mute"), wake=True)
    await until(lambda: not server.call_of(A.did)[1]["muted"], why="unmuted")
    assert not any(2000 <= h < 3000 for h in B.heard), "command words must stay private"

    # link drops: the place is kept, the new connection is back in the call, the old one's end changes nothing
    old, A = A, mk["A"]().on()
    await until(lambda: server.ACTIVE_DEVICES[A.did]["ws"] is A, why="new link")
    await old.drop()
    assert server.ACTIVE_DEVICES[A.did]["ws"] is A
    await A.drop()
    assert server.call_of(B.did)[0]["members"][A.did]["state"] == "gone"
    A = mk["A"]().on()
    await until(lambda: in_call(A, B), why="reconnected")
    await until(lambda: A.state == B.state == "LISTENING", why="mics open after reconnect")
    await asyncio.sleep(0.6)
    await until(lambda: A.state == B.state == "LISTENING", why="prompts over")
    B.heard.clear()
    await A.say(voice(5000, 500))
    await until(lambda: 5000 in B.heard, why="talk after reconnect")

    # hang up by voice
    await until(lambda: B.state == "LISTENING", why="B open")
    await B.say(phrase("end call"), wake=True)
    await until(lambda: not server.CALLS and not server.IN_CALL, why="hung up")
    await until(lambda: "The call has ended." in spoken, why="A is told")
    ha_, hb_ = db.call_history(ta)[0], db.call_history(tb)[0]
    assert (ha_["direction"], ha_["result"], hb_["direction"], hb_["result"], hb_["peer"]) == ("out", "answered", "in", "answered", "asha" + n) and ha_["seconds"] >= 3
    await until(lambda: A.state == B.state == "IDLE", why="robots idle after the call")

    # nobody answers: the receptionist says that it records, then takes the message
    pushes.clear()
    assert (await call("bina" + n))[0]
    await until(lambda: any("I can record a message" in x for x in spoken[-6:]), 14, "receptionist")
    assert not server.CALLS and any(p == (tb, f"Missed call from asha{n}") for p in pushes) and db.call_history(tb)[0]["result"] == "missed"
    await until(lambda: server.ACTIVE_DEVICES[A.did]["state"].get("recording"), why="recording on")
    await until(lambda: A.state == "LISTENING", why="caller may speak")
    await A.say(voice(7000, 900))
    await until(lambda: A.state in ("WAIT", "IDLE"), why="pause")
    await until(lambda: A.state == "LISTENING", why="still recording")
    await A.say(phrase("send"))
    await until(lambda: db.unheard_messages(tb), why="voicemail arrives")
    assert db.unheard_messages(tb)[0]["audio"]
    db.mark_heard(tb, [m["id"] for m in db.unheard_messages(tb)])

    # declined: no "missed" notice, the caller is not told that it was declined
    pushes.clear(); del spoken[:]
    assert (await call("bina" + n))[0]
    await until(lambda: any("Say answer" in x for x in spoken) and B.state == "LISTENING", why="rings")
    await B.say(phrase("no not now"))
    await until(lambda: any("I can record a message" in x for x in spoken), why="receptionist after decline")
    assert not any("Missed" in p[1] for p in pushes) and db.call_history(tb)[0]["result"] == "declined" and not any("decline" in x for x in spoken if "Say answer" not in x)
    await until(lambda: A.state == "LISTENING", why="prompt over")
    await A.say(phrase("cancel"))
    await until(lambda: "Cancelled. Nothing was sent." in spoken, why="no consent, no recording")

    # a call cuts into a message being read out; the message is not lost. An alarm is said again at once
    await until(lambda: A.state == B.state == "IDLE" and not server.DELIVERING, why="quiet before the next call")
    db.add_message(tb, "Nani", "A long story", to_device=B.did)
    short, server.CALL_TONE = server.CALL_TONE, server.CALL_TONE * 30
    reading = asyncio.create_task(server.deliver_messages(B.did))
    await until(lambda: B.state == "SPEAKING", why="reading the message")
    server.CALL_TONE = short
    del spoken[:]
    assert (await call("bina" + n))[0]
    await until(lambda: any("Say answer" in x for x in spoken) and B.state == "LISTENING", 4, "the call cuts in")
    assert await reading == 0 and [m["text"] for m in db.unheard_messages(tb)] == ["A long story"]
    await B.tx(type="call_button")
    await until(lambda: in_call(A, B), why="answered")
    await B.tx(type="call_button")
    await until(lambda: not db.unheard_messages(tb), 25, "the message is read after the call")

    # quiet hours, away, calls off, blocked: the robot stays silent
    server.db.set_away(tb, True)
    ok, say = await call("bina" + n)
    assert not ok and "record a message" in say and not server.CALLS
    server.db.set_away(tb, False)
    server.ACTIVE_DEVICES[A.did]["state"]["recording"] = None
    db.set_call_mode(tb, "off")
    assert (await call("bina" + n)) == (False, f"bina{n} is not taking calls.")
    db.set_call_mode(tb, "ring")
    with db.get_conn() as conn:
        conn.execute("INSERT INTO user_blocks VALUES (?,?,0)", (tb, ta))
    assert (await call("bina" + n)) == (False, f"bina{n} is not taking calls.")
    with db.get_conn() as conn:
        conn.execute("DELETE FROM user_blocks")
        conn.execute("UPDATE tenants SET suspended = 1 WHERE tenant_id = ?", (ta,))
    assert "cannot call other people" in (await call("bina" + n))[1]
    with db.get_conn() as conn:
        conn.execute("UPDATE tenants SET suspended = 0")

    # circle call: button answers, one leaves and comes back with "call back", the rest go on
    C = mk["C"]().on()
    await until(lambda: C.did in server.ACTIVE_DEVICES, why="C login")
    assert (await call("trio" + n))[0]
    await B.tx(type="call_button"); await C.tx(type="call_button")
    await until(lambda: in_call(A, B, C), why="three in the call")
    await until(lambda: A.state == B.state == C.state == "LISTENING", why="three mics open")
    await asyncio.sleep(1)
    await until(lambda: A.state == B.state == C.state == "LISTENING", why="prompts over")
    await C.say(voice(8000, 500))
    await until(lambda: 8000 in A.heard and 8000 in B.heard, why="both hear C")
    await C.tx(type="call_button")
    await until(lambda: not server.call_of(C.did)[0], why="C left")
    assert in_call(A, B)
    assert (await server.call_again(ten(tc), C.did))[1] == "Joining the call again."
    assert in_call(A, B, C)
    await C.drop()
    await until(lambda: not server.call_of(C.did)[0], why="grace over: C is out")
    assert in_call(A, B)
    await A.tx(type="call_button")
    await until(lambda: not server.CALLS and not server.IN_CALL, why="everyone out")
    for r in (A, B):
        await r.drop()


async def duplex():
    """Both talk at the same time and both are heard, over Opus; a robot without echo cancelling makes it turn-based."""
    tens = [person(x)[1] for x in ("dia", "esha", "farah")]
    cid = db.create_circle(tens[0], "Duo")["id"]
    with db.get_conn() as conn:
        conn.execute("UPDATE tenants SET quiet_start = '', quiet_end = ''")
        for t in tens[1:]:
            conn.execute("INSERT INTO circle_members (circle_id, tenant_id, role, joined_at) VALUES (?,?,'member',0)", (cid, t))
    for t, d in zip(tens, "DEF"):
        robot(t, d, True)
    tone = lambda hz: [f.tobytes() for f in (9000 * np.sin(2 * np.pi * hz * np.arange(320 * 60) / 16000)).astype("<i2").reshape(-1, 320)]  # noqa: E731
    D, E, F = (Robot(d, "tok-" + d, True, d != "F").on() for d in "DEF")
    await until(lambda: set("DEF") <= set(server.ACTIVE_DEVICES), why="login")
    ten = db.get_tenant_by_id(tens[0])
    assert (await server.start_call(ten, "D", "esha"))[0]
    server.say_soon("D", "Calling")
    await until(lambda: D.state == "LISTENING", why="caller listening")
    await E.tx(type="call_button")
    await until(lambda: D.state == E.state == "CALL", why="both in two-way mode")
    await asyncio.sleep(3)
    await until(lambda: D.state == E.state == "CALL", why="prompts over")
    D.heard.clear(); E.heard.clear(); D.bytes_up = E.bytes_down = 0
    await asyncio.gather(D.say(tone(300)), E.say(tone(500)))
    await until(lambda: sum(x > 6000 for x in D.heard) > 50 and sum(x > 6000 for x in E.heard) > 50, 3, "both heard at once")
    assert D.state == E.state == "CALL" and D.bytes_up < 60 * 160, D.bytes_up  # under 64 kbit/s instead of 256
    # a command in the middle stays private, then two-way talk goes on
    await until(lambda: not D.mic and not E.buf and server.call_of("E")[1]["q"].empty(), why="line quiet")
    await asyncio.sleep(0.2)
    E.heard.clear()
    heard_cmd, server.stt_sync = [], lambda pcm, voice="": heard_cmd.append(len(pcm)) or "mute"
    await D.say(tone(400), wake=True)
    await until(lambda: server.call_of("D")[1]["muted"], why="muted")
    await until(lambda: D.state == "CALL", why="back to two-way")
    await D.say(tone(300)); await asyncio.sleep(0.6)
    assert max(heard_cmd) >= 640 * 55, heard_cmd
    leaked = sum(x > 6000 for x in E.heard)
    assert leaked == 0, f"{leaked} frames leaked"
    server.call_of("D")[1]["muted"] = False
    # an alarm in the call, a lost link, hanging up
    await server.push_tts_to_device("E", "Medicine")
    await until(lambda: E.state == "CALL", why="two-way after an alarm")
    await D.drop()
    D = Robot("D", "tok-D", True, True).on()
    await until(lambda: D.state == "CALL", why="two-way after reconnect")
    await D.tx(type="call_button")
    await until(lambda: not server.CALLS and D.state == E.state == "IDLE", why="hung up")
    # older robot on the other end
    assert (await server.start_call(ten, "D", "farah"))[0]
    await F.tx(type="call_button")
    await until(lambda: D.state == F.state == "LISTENING" and D.in_call, why="turn-based")
    assert not D.duplex and not server.call_of("D")[0]["duplex"]
    await asyncio.sleep(3)
    await until(lambda: D.state == F.state == "LISTENING", why="prompts over")
    await D.say(tone(300)[:40])
    await until(lambda: sum(x > 6000 for x in F.heard) > 30, why="F hears D")
    await D.tx(type="call_button")
    await until(lambda: not server.CALLS, why="over")
    for r in (D, E, F):
        await r.drop()


async def main():
    for f in sys.argv[1:] or ["old", "new", "duplex"]:
        await asyncio.wait_for(duplex() if f == "duplex" else scenario(f == "new"), 110)
        print("calls ok:", f)


asyncio.run(main())

# Other accounts cannot see or touch a call; settings are checked
h, _ = person("eve")
assert c.get("/api/calls", headers=h).json() == {"mode": "receptionist", "history": [], "live": []}
assert c.post("/api/calls", json={"device_id": "Bn", "to": "x"}, headers=h).status_code == 404
assert c.post("/api/calls/abc/end", json={"device_id": "Bn"}, headers=h).status_code == 404
assert c.put("/api/tenant/calls", json={"mode": "x"}, headers=h).status_code == 400
assert c.put("/api/tenant/calls", json={"mode": "off"}, headers=h).json() == {"mode": "off"}
assert c.get("/api/calls").status_code == 401
print("all call checks passed")
