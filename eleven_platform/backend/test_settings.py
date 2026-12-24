"""Checks for the admin panel's Settings and Keys. Run: python3 test_settings.py   (throwaway database, no real service is called)"""
import json
import logging
import os
import sqlite3
import subprocess
import sys
import tempfile

T = tempfile.mkdtemp()
os.environ.update(ELEVEN_DB_PATH=f"{T}/t.db", HARIKSON_ADMIN_EMAILS="boss@x.in", ELEVEN_JWT_SECRET="s" * 40, OPENAI_API_KEY="sk-from-the-file-9999")
for k in ("SMTP_HOST", "GEMINI_API_KEY", "CASHFREE_APP_ID", "CASHFREE_SECRET", "HARIKSON_S3_URL"):
    os.environ.pop(k, None)

from fastapi.testclient import TestClient  # noqa: E402

import billing  # noqa: E402
import db  # noqa: E402
import llm  # noqa: E402
import server  # noqa: E402
import settings  # noqa: E402

logging.disable(logging.CRITICAL)
db.init_db()
c = TestClient(server.app)
S, K, PW, KEY = "/api/admin/settings", "/api/admin/keys", "pw-123456", "AIza-very-secret-key-1234"


def ok(r, code=200):
    assert r.status_code == code, (r.status_code, r.text)
    return r.json()


def acc(name):
    return {"Authorization": f"Bearer {ok(c.post('/api/auth/register', json={'email': f'{name}@x.in', 'password': PW, 'owner_name': name}))['token']}"}


U = acc("asha")
acc("boss")
A = {"Authorization": f"Bearer {ok(c.post('/api/auth/admin', json={'email': 'boss@x.in', 'password': PW}))['token']}"}
put = lambda values={}, reset=[], h=A: c.put(S, json={"values": values, "reset": reset}, headers=h)  # noqa: E731,B006
lock = lambda values={}, reset=[], pw=PW, h=A: c.put(K, json={"values": values, "reset": reset, "password": pw}, headers=h)  # noqa: E731,B006
field = lambda d, k: next(f for g in d["groups"] for f in g["fields"] if f["key"] == k)  # noqa: E731

# ---------- Only the super admin ----------
for h in (U, {}):
    for r in (c.get(S, headers=h), c.get(K, headers=h), put({"F_CHAT": False}, h=h), lock({"GEMINI_API_KEY": KEY}, h=h), c.post(K + "/test", json={"group": "ai"}, headers=h)):
        assert r.status_code in (401, 403), r.text

# ---------- Numbers and texts work at once, and go back ----------
d = ok(c.get(S, headers=A))
assert field(d, "RING_SECONDS")["value"] == 25 and field(d, "WARRANTY")["value"] == 365 and not field(d, "RING_SECONDS")["changed"]
d = ok(put({"RING_SECONDS": 40, "WARRANTY": 730, "AI_DOWN": "One moment please.", "DUPLEX": False, "EDGE_RATE": "+0%"}))
import speech  # noqa: E402
assert (server.RING_SECONDS, db.WARRANTY, server.AI_DOWN, server.DUPLEX, speech.EDGE_RATE) == (40, 730 * 86400, "One moment please.", False, "+0%")
assert field(d, "RING_SECONDS")["changed"] and field(d, "RING_SECONDS")["default"] == 25
server.RING_SECONDS = 25; settings._saved = None; settings.apply(); assert server.RING_SECONDS == 40  # still there after a restart
ok(put(reset=["RING_SECONDS", "WARRANTY", "AI_DOWN", "DUPLEX", "EDGE_RATE"]))
assert (server.RING_SECONDS, db.WARRANTY, server.DUPLEX, speech.EDGE_RATE) == (25, 365 * 86400, True, "+10%")

# ---------- Bad values: refused, and nothing of that save is kept ----------
for bad in ({"RING_SECONDS": 5}, {"RING_SECONDS": "40"}, {"RING_SECONDS": True}, {"RING_SECONDS": 30.5}, {"RING_SECONDS": 1e400}, {"F_CHAT": 1}, {"GOAL_AM": "8:00"}, {"GOAL_AM": "16:00"}, {"EDGE_RATE": "+500%"},
            {"GREETING_TEXT": ""}, {"GREETING_TEXT": "x" * 161}, {"SITE_INSTAGRAM": "javascript:alert(1)"}, {"SITE_PHONE": "abc"}, {"HARIKSON_GSTIN": "123"},
            {"JWT_SECRET": "x"}, {"GEMINI_API_KEY": KEY}, {"SMTP_HOST": "evil.test"}):
    if bad == {"RING_SECONDS": 1e400}:
        continue  # not JSON
    r = put({"MEMORY_MAX": 77, **bad}); assert r.status_code == 400, (bad, r.text)
assert db.MEMORY_MAX == 50 and lock({"F_CHAT": False}).status_code == 400

# ---------- Switches ----------
ok(put({"F_CHAT": False, "F_SIGNUP": False, "F_BUY": False, "F_GROUPS": False, "F_CALLS": False, "F_OFF_TEXT": "Back on Monday."}))
lead = {"name": "Ravi", "phone": "9876543210"}
for path, body, h in (("/api/chat", {"text": "hi"}, U), ("/api/auth/register", {"email": "n@x.in", "password": PW, "owner_name": "N"}, {}), ("/api/leads", lead, {}), ("/api/circles", {"name": "Family"}, U)):
    assert ok(c.post(path, json=body, headers=h), 503)["detail"] == "Back on Monday."
import asyncio  # noqa: E402
assert asyncio.run(server.run_tool(None, {}, {}, "start_call", {"to": "x"})) == "Back on Monday."
assert c.get("/api/circles", headers=U).status_code == 200 and c.post("/api/sos", json={}, headers=U).status_code != 503  # reading and emergency help go on
ok(put(reset=["F_CHAT", "F_SIGNUP", "F_BUY", "F_GROUPS", "F_CALLS"])); ok(c.post("/api/leads", json=lead))

# ---------- AI keys: models and a test before saving, against a pretend provider ----------
import requests  # noqa: E402

real, sent = (llm.HTTP.get, llm.HTTP.post), []


def resp(code, body, raw=None):
    r = requests.Response(); r.status_code, r._content, r.encoding = code, (raw or json.dumps(body)).encode(), "utf-8"; r._content_consumed = True
    return r


def ai_get(url, headers, **_):
    good = "good-key" in str(headers)
    if "googleapis" in url:
        m = lambda n, how="generateContent": {"name": f"models/{n}", "supportedGenerationMethods": [how]}  # noqa: E731
        return resp(200, {"models": [m("gemini-9-a"), m("gemini-9-b"), m("gemini-9-image"), m("gemini-live", "bidi"), m("gemma-3")]}) if good else resp(400, {"error": {"message": "API key not valid. Please pass a valid API key."}})
    return resp(200, {"data": [{"id": x} for x in ("gpt-9", "whisper-1", "gpt-9-audio", "o9")]}) if good else resp(401, {"error": {"message": "Incorrect API key provided: sk-bad"}})


def ai_post(url, json=None, headers=None, **_):
    sent.append((url, json, headers)); think = (json.get("generationConfig") or {}).get("thinkingConfig") or {}
    if "gone" in url: return resp(404, {"error": {"message": "models/gone is not found"}})
    if "full" in url: return resp(429, [{"error": {"message": "Quota"}}])
    if "gemini-9-b" in url and think.get("thinkingLevel") == "minimal": return resp(400, {"error": {"message": "Thinking level MINIMAL is not supported for this model."}})
    return resp(200, None, 'data: {"candidates":[{"content":{"parts":[{"text":"%s"}]}}]}\n\n' % ("" if "quiet" in url else "Hello!"))


llm.HTTP.get, llm.HTTP.post = ai_get, ai_post
T_ = lambda path, h=A, **b: c.post(f"{K}/{path}", json=b, headers=h)  # noqa: E731
assert T_("models", U, group="gemini", key="good-key-0001").status_code == 403 and T_("try", U, group="gemini", key="good-key-0001").status_code == 403
assert ok(T_("models", group="gemini"), 400)["detail"] == "Type the key first" and T_("try", group="gemini", key="two words").status_code == 400
assert ok(T_("models", group="gemini", key="good-key-0001"))["models"] == ["gemini-9-b", "gemini-9-a"] and ok(T_("models", group="openai", key="good-key-0001"))["models"] == ["o9", "gpt-9"]
for g in ("gemini", "openai"):
    assert "not accepted" in ok(T_("models", group=g, key="sk-bad-0001"), 400)["detail"] and "sk-bad" not in T_("models", group=g, key="sk-bad-0001").text
r = ok(T_("try", group="gemini", key="good-key-0001", model="gemini-9-a")); assert r["ok"] and "Hello!" in r["info"] and len(sent) == 1
assert sent[0][2]["x-goog-api-key"] == "good-key-0001" and sent[0][1]["tools"] and sent[0][1]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "minimal"}
sent.clear(); assert ok(T_("try", group="gemini", key="good-key-0001", model="gemini-9-b"))["ok"] and len(sent) == 2 and ok(T_("try", group="gemini", key="good-key-0001", model="gemini-9-b"))["ok"] and len(sent) == 3  # learns what this model allows
for m, words_ in {"gone": "Choose another", "full": "limit or credit", "quiet": "said nothing"}.items():
    r = ok(T_("try", group="gemini", key="good-key-0001", model=m)); assert not r["ok"] and words_ in r["info"], r
assert not llm.key_set("gemini") and "good-key" not in c.get("/api/admin/audit", headers=A).text and "good-key" not in "\n".join(sqlite3.connect(f"{T}/t.db").iterdump())  # a tried key is kept nowhere
L = "/api/admin/llm"; r = ok(c.put(L, json={"provider": "claude", "model": "claude-x", "use": False}, headers=A)); assert r["active"] == "gemini" and next(p for p in r["providers"] if p["name"] == "claude")["model"] == "claude-x"
assert ok(T_("try", group="custom"), 400)["detail"].startswith("Set the address")
llm.HTTP.get, llm.HTTP.post = real

# ---------- Goal times ----------
assert [server.goal_slot(t) for t in ("07:59", "08:00", "10:59", "11:00", "15:30", "20:00", "22:00")] == ["", "am", "am", "", "mid", "pm", ""]
ok(put({"GOAL_AM": "06:30"})); assert server.goal_slot("06:30") == "am" and server.goal_slot("09:30") == ""

# ---------- Website ----------
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend", "index.html"), encoding="utf-8").read()
for k, x in settings.FIELDS.items():  # a changed page must not silently break a setting
    assert "at" not in x or x["at"].format(x["default"]) in src, k
    assert "section" not in x or f'id="{x["section"]}"' in src, k
ok(put({"SITE_H1": "Meet <script>alert(1)</script>", "SITE_BUY": "Order", "SITE_PHONE": "+91 90000 00001", "SITE_EMAIL": "hi@x.in", "SITE_SHOW_FAMILY": False, "SITE_W1": r"\1 Order"}))
page = settings.page(src)
assert "<script>alert(1)" not in page and "Meet &lt;script&gt;" in page and page.count(">Order<") == 3 and r">\1 Order<" in page
assert "tel:+919000000001" in page and "wa.me/919000000001" in page and "9202243725" not in page and "mailto:hi@x.in" in page and 'id="family" hidden' in page
assert page[page.rindex("<script>"):] == src[src.rindex("<script>"):]
if hasattr(server, "serve_site"):
    assert "Meet &lt;script&gt;" in c.get("/").text and "Meet" not in c.get("/privacy/").text

# ---------- Keys ----------
assert ok(lock({"GEMINI_API_KEY": KEY}, pw="wrong"), 400)["detail"] == "Password is wrong" and not llm.key_set("gemini")
before = field(ok(c.get(K, headers=A)), "OPENAI_API_KEY"); assert before["from_file"] and before["last4"] == "9999" and "value" not in before
r = lock({"GEMINI_API_KEY": KEY, "CASHFREE_APP_ID": "app1", "CASHFREE_SECRET": "cf-secret-value-5678", "SMTP_PASS": "short"})
d = ok(r); g = field(d, "GEMINI_API_KEY")
assert g["set"] and g["last4"] == "1234" and field(d, "SMTP_PASS")["last4"] == "" and llm.key_set("gemini") and settings.get("GEMINI_API_KEY") == KEY
assert billing.configured() and billing._headers()["x-client-secret"] == "cf-secret-value-5678" and billing.mode() == "sandbox"
ok(lock({"OPENAI_API_KEY": "sk-from-the-panel-0001"})); assert settings.get("OPENAI_API_KEY").endswith("0001")  # the panel wins over the file
ok(lock(reset=["OPENAI_API_KEY"])); assert settings.get("OPENAI_API_KEY").endswith("9999")
assert lock({"GEMINI_API_KEY": "two words"}).status_code == 400 and lock({"HARIKSON_BACKUP_KEY": "x"}).status_code == 400
raw = "\n".join(sqlite3.connect(f"{T}/t.db").iterdump())
seen = [r.text, json.dumps(ok(c.get(K, headers=A))), c.get(S, headers=A).text, c.get("/api/admin/audit", headers=A).text, c.get("/api/tenant/export", headers=U).text, raw]
for s in seen:
    assert KEY not in s and "cf-secret" not in s and "sk-from" not in s and f'"{PW}"' not in s and f'\\"{PW}' not in s
assert "GEMINI_API_KEY" in seen[3]  # the log says which key was changed
assert ok(c.post(K + "/test", json={"group": "email"}, headers=A), 400)["detail"].startswith("Save the keys first")
r = subprocess.run([sys.executable, "backup.py", "--test"], capture_output=True, text=True); assert r.returncode == 1 and "still missing" in r.stdout, r
for _ in range(5):
    lock({"GEMINI_API_KEY": "x" * 20}, pw="guess")
assert lock({"GEMINI_API_KEY": "x" * 20}).status_code == 429 and settings.get("GEMINI_API_KEY") == KEY  # guessing the password is stopped
os.environ["ELEVEN_JWT_SECRET"] = "t" * 40; settings._saved = None
assert settings.get("GEMINI_API_KEY") == "" and settings.get("GOAL_AM") == "06:30"  # another server secret: keys must be typed again, the rest stays
print("all settings checks passed")
