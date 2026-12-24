"""Everything the super admin can change without touching code. One list (GROUPS) is the whole system: the admin page draws
itself from it, and the server checks every value against it. To add a setting, add one line.

Where a value comes from: what was saved in the panel > /etc/harikson.env (same name) > the default.

A field is one of:
  const="module.NAME"  a fixed number or text in the code: saving changes it at once (x = how many of the code's units one is)
  at=("...{}...",)     words on the website: the default, in that place in index.html, is swapped for the new text
  otherwise            code asks settings.get("KEY")
Secrets are stored encrypted with ELEVEN_JWT_SECRET and never leave the server again; the panel sees only the last 4 characters.
Only in /etc/harikson.env, on purpose: ELEVEN_JWT_SECRET, HARIKSON_ADMIN_EMAILS, HARIKSON_BACKUP_KEY and the folders.
"""

import base64
import hashlib
import html
import os
import re
import sqlite3

from cryptography.fernet import Fernet, InvalidToken

import db


def f(key: str, label: str, type: str = "text", default=None, **k) -> dict:
    return {"key": key, "label": label, "type": type, "default": default, **k}


def words(key: str, label: str, default: str, at: str = ">{}<", **k) -> dict:
    return f("SITE_" + key, label, default=default, at=at, **k)


GROUPS = [
    {"id": "features", "title": "Switch things on or off", "note": "Off: nobody can start it, and people see the message below. Emergency help can’t be switched off.", "fields": [
        f("F_SIGNUP", "New accounts", "bool", True), f("F_BUY", "Buy now queue on the website", "bool", True),
        f("F_CHAT", "Talking to Harikson in the app", "bool", True), f("F_CALLS", "Calls between robots", "bool", True),
        f("F_MESSAGES", "Messages between people", "bool", True), f("F_PEOPLE", "Connecting with new people", "bool", True),
        f("F_GROUPS", "Making and joining groups", "bool", True), f("F_UPLOADS", "Adding photos, videos and voice to groups", "bool", True),
        f("F_CALENDAR", "Connecting Google Calendar", "bool", True), f("F_MUSIC", "Playing songs", "bool", True),
        f("F_OFF_TEXT", "What people see when something is off", default="This is switched off for now. Please try again later.", max=160)]},
    {"id": "site", "title": "Website words", "note": "The robot drawing, colours and layout stay in the code.", "fields": [
        words("TITLE", "Name in Google and the browser tab", "Harikson, the talking robot for your family", "{}", max=80),
        words("ABOUT", "Short description for Google", "A small home robot that talks in English and Hindi, sets alarms, remembers what you tell it, and calls your family's robots.", "{}", max=200, long=True),
        words("H1", "Headline, first part", "A robot that", ">{} "), words("W1", "Headline, coloured words 1", "talks,", '<span class="w">{}<'),
        words("W2", "Headline, coloured words 2", "remembers", '<span class="w">{}<'), words("W3", "Headline, coloured words 3", "calls your family", '<span class="w">{}<'),
        words("BUY", "Buy button", "Buy now", max=20), words("H_SAY", "Heading: examples", "Just say it"),
        words("H_FAMILY", "Heading: family", "Two cities, one family"), words("H_MIC", "Heading: microphone", "Slide it. The microphone loses power."),
        words("H_SETUP", "Heading: setup", "Ready in three steps"), words("H_END", "Heading: last section", "Bring Harikson home"),
        words("BUY_TITLE", "Buy form, title", "Get your Harikson"),
        words("BUY_TEXT", "Buy form, text", "Robots aren’t shipping yet. Join the queue and we’ll tell you the price when it’s your turn. You pay nothing now.", max=300, long=True),
        f("SITE_SHOW_FAMILY", "Show the family section", "bool", True, section="family"), f("SITE_SHOW_MIC", "Show the microphone section", "bool", True, section="private"),
        f("SITE_SHOW_SETUP", "Show the setup section", "bool", True, section="setup")]},
    {"id": "contact", "title": "Contact and company", "note": "Shown at the bottom of the website.", "fields": [
        words("EMAIL", "Email", "info@neuravolt.in", "{}", like=r"[^@\s]+@[^@\s]+\.[^@\s]+"),
        words("PHONE", "Phone and WhatsApp, with +91", "+91 92022 43725", "{}", like=r"\+\d[\d ]{9,16}"),
        words("OFFICE", "Office address", "E Block 511, Amity Innovation Center, Gwalior, Madhya Pradesh 474020", max=200),
        words("REGISTERED", "Registered office", "House No 2, Sai Dham Colony, DD Nagar, Gwalior, Madhya Pradesh 474005", max=200),
        words("INSTAGRAM", "Instagram link", "https://www.instagram.com/we.neuravolt", '"{}"', like=r"https://\S+"),
        words("LINKEDIN", "LinkedIn link", "https://www.linkedin.com/company/neuravolt-technology/", '"{}"', like=r"https://\S+"),
        words("GITHUB", "GitHub link", "https://github.com/neuravolt-technologies", '"{}"', like=r"https://\S+")]},
    {"id": "robot", "title": "How the robot talks", "note": "Works at once on every robot.", "fields": [
        f("AI_RULES", "How it answers", const="server.AI_RULES", long=True, max=2500, note="The AI follows these rules in every answer. Longer means slower and dearer. The safety rules for health, danger and children are fixed and not shown here."),
        f("ROBOT_EXTRA", "Extra rules for its answers", default="", long=True, optional=True, max=1500, note="Added to what the AI is told. Example: If someone asks the price, tell them to look at harikson.neuravolt.in."),
        f("GREETING_TEXT", "Hello message", const="server.GREETING_TEXT", max=160), f("ASK_SONG_TEXT", "When it asks which song", const="server.ASK_SONG_TEXT", max=160),
        f("AI_DOWN", "When the AI does not answer", const="server.AI_DOWN", max=160),
        f("LLM_TIMEOUT", "Wait for the AI, seconds", "number", const="llm.TIMEOUT", min=4, max=60),
        f("EDGE_RATE", "Speaking speed", "choice", const="speech.EDGE_RATE", of=[["-20%", "Much slower"], ["-10%", "Slower"], ["+0%", "Normal"], ["+10%", "A little faster"], ["+20%", "Faster"]])]},
    {"id": "care", "title": "Goals and medicine", "fields": [
        f("GOAL_AM", "Ask for the goals at", "time", "08:00"), f("GOAL_MID", "Remind about open goals at", "time", "15:00"), f("GOAL_PM", "Ask how they went at", "time", "20:00"),
        f("MEDICINE_AGAIN", "Medicine not taken: ask again after, minutes", "number", const="server.MEDICINE_AGAIN", x=60, min=5, max=120),
        f("MEDICINE_ASKS", "How many times to ask before telling the family", "number", const="server.MEDICINE_ASKS", min=1, max=10)]},
    {"id": "calls", "title": "Calls", "fields": [
        f("RING_SECONDS", "Ring for, seconds", "number", const="server.RING_SECONDS", min=10, max=90), f("CALL_MAX_SECONDS", "Longest call, minutes", "number", const="server.CALL_MAX_SECONDS", x=60, min=5, max=240),
        f("CALL_MAX_MEMBERS", "Most people in one call", "number", const="server.CALL_MAX_MEMBERS", min=2, max=20),
        f("DUPLEX", "Both sides can talk at the same time", "bool", const="server.DUPLEX", note="Switch off if robots echo. For new connections."),
        f("CALL_RMS", "How loud counts as talking", "number", const="server.CALL_RMS", min=20, max=2000, note="Higher: ignores more background noise")]},
    {"id": "limits", "title": "Limits", "note": "A lower limit never deletes what people already have, except for the number of days.", "fields": [
        f("CHAT_PER_MIN", "App messages to Harikson per person, a minute", "number", 20, min=3, max=100),
        f("PROFILE_MAX", "People in one home", "number", const="db.PROFILE_MAX", min=2, max=50), f("CIRCLE_MAX_MEMBERS", "People in one group", "number", const="db.CIRCLE_MAX_MEMBERS", min=2, max=500),
        f("VAULT_MB", "Photo space per group, MB", "number", const="db.VAULT_MB", min=100, max=100000),
        f("VAULT_RECOVER_DAYS", "Keep deleted photos for, days", "number", const="db.VAULT_RECOVER_DAYS", min=1, max=90, note="The privacy page says 30 days. Change it there too."),
        f("MEMORY_MAX", "Things it remembers per person", "number", const="db.MEMORY_MAX", min=10, max=500),
        f("EVENTS_MAX", "Calendar events per person", "number", const="db.EVENTS_MAX", min=50, max=20000),
        f("ALARMS_MAX", "Alarms and reminders in one home", "number", const="db.ALARMS_MAX", min=20, max=2000, note="A robot itself keeps the next 20 for when the internet is down"),
        f("VOICE_MAX_SECONDS", "Longest voice message, seconds", "number", const="server.VOICE_MAX_SECONDS", min=10, max=120),
        f("VOICE_KEEP_DAYS", "Keep voice messages for, days", "number", const="db.VOICE_KEEP_DAYS", min=7, max=365),
        f("TICKETS_OPEN_MAX", "Open support requests per person", "number", const="db.TICKETS_OPEN_MAX", min=1, max=50),
        f("WARRANTY", "Warranty, days", "number", const="db.WARRANTY", x=86400, min=30, max=3650, note="For robots added from now on"),
        f("HARIKSON_SMS_DAY", "SMS codes a day, all people together", "number", 300, min=0, max=100000, note="Each one costs money")]},
    {"id": "invoice", "title": "Invoice details", "note": "Plans and prices are under Users & Money. Older invoices show the new details too when they are opened again.", "fields": [
        f("HARIKSON_BILLING_NAME", "Company name", default="NeuraVolt Technology"), f("HARIKSON_BILLING_ADDRESS", "Address", default="", optional=True, max=200),
        f("HARIKSON_BILLING_STATE", "State", default="Delhi", note="Decides CGST + SGST or IGST, so it must be your GST state"),
        f("HARIKSON_GSTIN", "GSTIN", default="", optional=True, like=r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]")]},
    # Keys: need the admin password again, and secrets are never shown
    {"id": "ai", "keys": True, "title": "AI and voice", "note": "Type a key, choose its model, and test it before you save.", "fields": [
        f("GEMINI_API_KEY", "Google Gemini key", "secret", ai="gemini"), f("ANTHROPIC_API_KEY", "Anthropic Claude key", "secret", ai="claude"), f("OPENAI_API_KEY", "OpenAI key", "secret", ai="openai", note="Also for the paid voice and listening, if you choose them on the AI page."),
        f("DEEPGRAM_API_KEY", "Deepgram key, for listening", "secret", ai="deepgram"), f("CUSTOM_LLM_API_KEY", "Key of your own AI server", "secret", ai="custom", note="Its address and model are on the AI page.")]},
    {"id": "google", "keys": True, "title": "Google Calendar", "note": "From console.cloud.google.com. Return address there: {portal}/app/", "fields": [
        f("GOOGLE_CLIENT_ID", "Client ID", default="", optional=True), f("GOOGLE_CLIENT_SECRET", "Client secret", "secret")]},
    {"id": "swiggy", "keys": True, "title": "Groceries from Swiggy Instamart", "note": "No key needed, but Swiggy must first allow our return address: {portal}/app/ . Apply at mcp.swiggy.com/builders/access. The test only says hello, it orders nothing.", "fields": [
        f("SWIGGY_BASE", "Mode", "choice", "off", of=[["off", "Off"], ["https://mcp-staging.swiggy.com", "Swiggy’s test server, no real orders"], ["https://mcp.swiggy.com", "Live, real orders"]])]},
    {"id": "sms", "keys": True, "title": "SMS codes (MSG91)", "ask": "Your mobile number", "note": "The test sends one real SMS.", "fields": [
        f("MSG91_AUTHKEY", "Auth key", "secret"), f("MSG91_TEMPLATE_ID", "Template ID", default="", optional=True)]},
    {"id": "email", "keys": True, "title": "Email", "note": "For password reset and sign-up codes. Once the server address is set, new accounts must type an email code. The test sends a mail to you.", "fields": [
        f("SMTP_HOST", "Mail server address", default="", optional=True, like=r"[A-Za-z0-9.-]+"), f("SMTP_PORT", "Port", "number", 587, min=1, max=65535),
        f("SMTP_USER", "User", default="", optional=True), f("SMTP_PASS", "Password", "secret"), f("SMTP_FROM", "Sent from", default="", optional=True)]},
    {"id": "pay", "keys": True, "title": "Payments (Cashfree)", "fields": [
        f("CASHFREE_ENV", "Mode", "choice", "sandbox", of=[["sandbox", "Test, no real money"], ["production", "Live, real money"]]),
        f("CASHFREE_APP_ID", "App ID", default="", optional=True), f("CASHFREE_SECRET", "Secret key", "secret")]},
    {"id": "backup", "keys": True, "title": "Backup outside this server", "note": "Any S3 storage, for example Cloudflare R2. It also needs HARIKSON_BACKUP_KEY in the server file: that one stays out of the panel, so nobody can open your backups from here.", "fields": [
        f("HARIKSON_S3_URL", "Storage address with the bucket", default="", optional=True, like=r"https://\S+"), f("HARIKSON_S3_REGION", "Region", default="auto", like=r"[a-z0-9-]+"),
        f("HARIKSON_S3_ID", "Access key ID", default="", optional=True), f("HARIKSON_S3_SECRET", "Secret access key", "secret")]},
]
FIELDS = {x["key"]: {**x, "group": g["id"], "locked": g.get("keys", False)} for g in GROUPS for x in g["fields"]}
_saved: dict | None = None  # one server process, so this copy is always right; backup.py reads it fresh each night
_modules: dict = {}


def _box() -> Fernet | None:
    s = os.environ.get("ELEVEN_JWT_SECRET")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"panel-keys:" + s.encode()).digest())) if s else None


def saved() -> dict:
    global _saved
    if _saved is None:
        try:
            plain, locked = db.get_setting("panel", {}) or {}, db.get_setting("panel_keys", {}) or {}
        except sqlite3.OperationalError:
            return {}  # no database yet
        out, box = {k: v for k, v in plain.items() if k in FIELDS}, _box()
        for k, v in locked.items():
            try:
                if k in FIELDS and box:
                    out[k] = box.decrypt(v.encode()).decode()
            except InvalidToken:
                pass  # the server's secret was changed: type this key again
        _saved = out
    return _saved


def get(key: str):
    x = FIELDS[key]
    if key in saved():
        return saved()[key]
    env = os.environ.get(key)
    if env and "at" not in x:
        return int(env) if x["type"] == "number" else env
    return "" if x["type"] == "secret" else x["default"]


def bind(**modules) -> None:
    """Once, at start: remember what the code says, so "back to default" works, then put the saved values in."""
    _modules.update(modules)
    for x in FIELDS.values():
        if "const" in x:
            mod, name = x["const"].split(".")
            v = getattr(_modules[mod], name)
            x["default"] = v if x["type"] in ("bool", "text", "choice") else v / x.get("x", 1)
            if x["type"] == "number" and x["default"] == int(x["default"]):
                x["default"] = int(x["default"])


def apply(keys=None) -> None:
    """Put values into the code's constants: all saved ones, or just `keys` (then also back to the default)."""
    for k in keys if keys is not None else saved():
        x = FIELDS[k]
        if "const" in x:
            mod, name = x["const"].split(".")
            v = get(k) if k in saved() else x["default"]
            setattr(_modules[mod], name, v * x["x"] if "x" in x else v)


def clean(x: dict, v):
    """The value to store, or ValueError with words for the admin."""
    t = x["type"]
    if t == "bool":
        if type(v) is not bool:
            raise ValueError(f"{x['label']}: on or off")
        return v
    if t == "number":
        if type(v) not in (int, float) or v != int(v) or not x["min"] <= v <= x["max"]:
            raise ValueError(f"{x['label']}: a whole number from {x['min']} to {x['max']}")
        return int(v)
    if not isinstance(v, str):
        raise ValueError(f"{x['label']}: text")
    v = v.strip() if x.get("long") else re.sub(r"\s+", " ", v).strip()
    if not v and (x.get("optional") or t == "secret"):
        return v
    if not v or len(v) > x.get("max", 500 if x["locked"] else 100) or any(ord(c) < 32 and c != "\n" for c in v):
        raise ValueError(f"{x['label']}: " + ("write something" if not v else f"up to {x.get('max', 100)} letters"))
    if t == "time" and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
        raise ValueError(f"{x['label']}: a time like 08:00")
    if t == "choice" and v not in [o[0] for o in x["of"]]:
        raise ValueError(f"{x['label']}: choose one from the list")
    if "like" in x and not re.fullmatch(x["like"], v):
        raise ValueError(f"{x['label']}: this does not look right")
    if t == "secret" and re.search(r"\s|[\"\\]", v):
        raise ValueError(f"{x['label']}: a key has no spaces or quotes")
    return v


def save(values: dict, reset: list, locked: bool) -> None:
    """All or nothing. locked: which of the two kinds this call may change."""
    global _saved
    if any(k not in FIELDS or FIELDS[k]["locked"] != locked for k in [*values, *reset]):
        raise ValueError("Unknown setting")
    new = {k: clean(FIELDS[k], v) for k, v in values.items()}
    now = {**saved(), **{k: v for k, v in new.items() if k not in reset}}
    if "GOAL_AM" in now or "GOAL_MID" in now or "GOAL_PM" in now:
        a = [now.get(k) or FIELDS[k]["default"] for k in ("GOAL_AM", "GOAL_MID", "GOAL_PM")]
        if not a[0] < a[1] < a[2]:
            raise ValueError("The three goal times must follow each other: morning, reminder, evening")
    secret = {k for k in new if FIELDS[k]["type"] == "secret"}
    if secret and not _box():
        raise ValueError("Set ELEVEN_JWT_SECRET in the server file first: keys are locked with it")
    drop = {*reset, *(k for k in secret if not new[k])}
    plain, keys = db.get_setting("panel", {}) or {}, db.get_setting("panel_keys", {}) or {}
    plain.update({k: v for k, v in new.items() if k not in secret})
    keys.update({k: _box().encrypt(new[k].encode()).decode() for k in secret if new[k]})
    db.set_setting("panel", {k: v for k, v in plain.items() if k not in drop})
    db.set_setting("panel_keys", {k: v for k, v in keys.items() if k not in drop})
    _saved = None
    apply([*values, *reset])


def view(locked: bool, portal: str = "") -> list[dict]:
    """What the panel shows. A secret is only: is it there, from where, and its last 4 characters."""
    out = []
    for g in GROUPS:
        if g.get("keys", False) != locked:
            continue
        rows = []
        for x in g["fields"]:
            r = {k: FIELDS[x["key"]].get(k) for k in ("key", "label", "type", "note", "min", "max", "of", "long", "optional", "ai") if FIELDS[x["key"]].get(k) is not None}
            v, r["changed"] = get(x["key"]), x["key"] in saved()
            r["from_file"] = not r["changed"] and bool(os.environ.get(x["key"])) and "at" not in x
            if x["type"] == "secret":
                r.update(set=bool(v), last4=v[-4:] if len(v) >= 12 else "")
            else:
                r["value"] = v if "const" not in x or r["changed"] else FIELDS[x["key"]]["default"]
                r["default"] = FIELDS[x["key"]]["default"]
            rows.append(r)
        out.append({"id": g["id"], "title": g["title"], "note": g.get("note", "").replace("{portal}", portal), "ask": g.get("ask", ""), "fields": rows})
    return out


def page(text: str) -> str:
    """index.html with the saved words in. Only the part before its own script: words never become code."""
    cut = text.rindex("<script>")
    head, tail = text[:cut], text[cut:]
    swaps = {}
    for k, x in FIELDS.items():
        if "section" in x and get(k) is False:
            head = head.replace(f'id="{x["section"]}"', f'id="{x["section"]}" hidden').replace(f'href="#{x["section"]}"', f'href="#{x["section"]}" hidden')
        elif "at" in x and k in saved():
            swaps[x["at"].format(x["default"])] = x["at"].format(html.escape(saved()[k]))
            if k == "SITE_PHONE":  # the tel: and WhatsApp links
                swaps[re.sub(r"\D", "", x["default"])] = re.sub(r"\D", "", saved()[k])
    if swaps:  # all in one pass, so a new text is never searched again
        head = re.sub("|".join(re.escape(s) for s in sorted(swaps, key=len, reverse=True)), lambda m: swaps[m[0]], head)
    return head + tail
