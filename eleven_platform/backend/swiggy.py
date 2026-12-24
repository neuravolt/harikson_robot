"""Groceries from Swiggy Instamart, paid in cash at the door. Docs: https://mcp.swiggy.com/builders/docs/

Their rules that shape this file:
  - No order without a yes to the items, the total and the address. That yes never goes through the AI: see server.answer_order.
  - checkout is sent ONCE. Swiggy does not catch doubles, so after a lost answer we look in the order list, and never send it again.
  - Their data is only for the task at hand: carts and orders live in memory for ten minutes and are not shown to the AI.
    We keep the encrypted key, the id and short name ("Home") of the address, and how much was spent today.

Setup: apply at https://mcp.swiggy.com/builders/access/ with the return address {portal}/app/ ; http://localhost works without it.
"""

import base64
import hashlib
import json
import math
import logging
import re
import secrets
import threading
import time
import urllib.parse
import uuid
from collections import defaultdict

import requests
from cryptography.fernet import Fernet, InvalidToken

import db
import settings

log = logging.getLogger("harikson")
KEEP = 600                      # an order waits this long for its yes
ORDERS: dict[str, dict] = {}    # account -> the order waiting for a yes  # ponytail: one server process, lost on restart
OURS: dict[str, dict] = {}      # account -> what we put in their cart, to tell it from what they put there themselves
PLACED: dict[str, dict] = {}   # account -> what they ordered last
SAME: set[tuple] = set()       # (account, address in the list, same address in the cart)
LOCKS: dict[str, threading.RLock] = defaultdict(threading.RLock)  # one cart per person: one thing at a time
CARE = "To cancel your order, please call Swiggy customer care at 080-67466729."


class Say(Exception):
    """Words for the person: why it cannot be done."""


class Gone(Exception):
    """Swiggy no longer accepts our key: connect again."""


class Unsure(Exception):
    """No clear answer from Swiggy."""


def base() -> str:
    return settings.get("SWIGGY_BASE")


def ready() -> bool:
    return base().startswith("http")


def _box(secret: str) -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"swiggy:" + secret.encode()).digest()))


# ---------- Connecting an account (OAuth with PKCE) ----------
def client_id(back: str) -> str:
    """Our name at Swiggy: registered by itself, once for each server and return address."""
    key, known = f"{base()} {back}", db.get_setting("swiggy_clients", {}) or {}
    if key not in known:
        r = requests.post(base() + "/auth/register", timeout=15, json={
            "client_name": "Harikson", "redirect_uris": [back], "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"], "token_endpoint_auth_method": "none", "scope": "mcp:tools"})
        r.raise_for_status()
        known[key] = r.json()["client_id"]
        db.set_setting("swiggy_clients", known)
    return known[key]


def auth_url(account: str, back: str, secret: str) -> str:
    verifier = secrets.token_urlsafe(48)
    state = "sw." + _box(secret).encrypt(json.dumps([account, verifier]).encode()).decode()  # encrypted: the verifier must stay ours
    return base() + "/auth/authorize?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id(back), "redirect_uri": back, "scope": "mcp:tools", "state": state,
        "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("="), "code_challenge_method": "S256"})


def _token(**form) -> dict:
    r = requests.post(base() + "/auth/token", timeout=15, json=form)
    if r.status_code in (400, 401, 419):
        raise Gone
    r.raise_for_status()
    t = r.json()
    return {"access": t["access_token"], "refresh": t.get("refresh_token") or t["access_token"], "until": int(time.time()) + int(t["expires_in"])}


def connect(account: str, code: str, state: str, back: str, secret: str) -> None:
    try:
        who, verifier = json.loads(_box(secret).decrypt(state.removeprefix("sw.").encode(), ttl=900))
    except (InvalidToken, ValueError):
        who, verifier = "", ""
    if who != account:  # the one who started must be the one who finishes
        raise Say("This took too long, or you changed accounts. Tap Connect again.")
    try:
        t = _token(grant_type="authorization_code", code=code, code_verifier=verifier, client_id=client_id(back), redirect_uri=back)
    except Gone:
        raise Say("This link was used already, or it is too old. Tap Connect again.") from None
    try:
        t = _token(grant_type="refresh_token", refresh_token=t["refresh"])  # the first key lasts 5 days, a renewed one 30
    except (Gone, requests.RequestException):
        pass
    db.save_swiggy(account, _box(secret).encrypt(json.dumps(t).encode()).decode())
    try:
        found = addresses(account, secret)
        if len(found) == 1:
            choose_address(account, secret, found[0]["id"])
    except (Say, Unsure):
        pass  # they pick it in the app


def drop(account: str, secret: str, tell: bool = False) -> None:
    link = db.swiggy_link(account)
    if link and tell and ready():
        try:
            requests.post(base() + "/auth/logout", timeout=10, headers={"Authorization": f"Bearer {_open(link, secret)['access']}"})
        except (Gone, requests.RequestException):
            pass  # our copy is deleted either way
    db.delete_swiggy(account)
    ORDERS.pop(account, None)
    OURS.pop(account, None)


def _open(link: dict, secret: str) -> dict:
    try:
        return json.loads(_box(secret).decrypt(link["token"].encode()))
    except InvalidToken:
        raise Gone from None


def _access(account: str, secret: str, renew: bool = False) -> str:
    link = db.swiggy_link(account)
    if not link:
        raise Say("Connect Swiggy first: in the app, open Profile, then Connected apps.")
    t = _open(link, secret)
    # ponytail: renewed only when used, so after about 30 days without an order they connect again; a daily job would keep it alive
    if renew or t["until"] - time.time() < 10 * 86400:
        try:
            t = _token(grant_type="refresh_token", refresh_token=t["refresh"])
            db.save_swiggy(account, _box(secret).encrypt(json.dumps(t).encode()).decode())
        except (requests.RequestException, Gone):
            if renew or t["until"] < time.time():
                raise Gone from None
    return t["access"]


# ---------- Calling their tools ----------
def _once(access: str, tool: str, args: dict) -> dict:
    cid, t0, status = uuid.uuid4().hex, time.monotonic(), 0
    try:
        r = requests.post(base() + "/im", timeout=20, headers={"Authorization": f"Bearer {access}", "Accept": "application/json, text/event-stream", "X-Correlation-Id": cid},
                          json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}})
        status, body = r.status_code, r.json()
    except (requests.RequestException, ValueError):
        if status in (401, 419):
            raise Gone from None
        raise Unsure from None
    finally:
        log.info("swiggy %s status=%s ms=%d id=%s", tool, status, (time.monotonic() - t0) * 1000, cid)  # never what was in it
    fault = body.get("error") if isinstance(body, dict) and "result" not in body else None
    if status in (401, 419) or (isinstance(fault, dict) and fault.get("code") == -32001):
        raise Gone
    if status == 429 or status >= 500 or not isinstance(body, dict) or not isinstance(body.get("result"), dict):
        raise Unsure
    res = body["result"]
    data = res.get("structuredContent") or {}
    text = next((b.get("text", "") for b in res.get("content") or [] if b.get("type") == "text"), "")
    if not data:
        try:
            data = json.loads(text)
        except ValueError:
            data = {}
    if res.get("isError") or (data.get("success") is False and data.get("error")):
        err = data.get("error")
        raise Say("Instamart says: " + str((err.get("message") if isinstance(err, dict) else err) or text or "that did not work")[:200])
    return data["data"] if isinstance(data.get("data"), dict) else data


def call(account: str, secret: str, tool: str, **args) -> dict:
    try:
        return _once(_access(account, secret), tool, args)
    except Gone:  # refused before anything was done, so sending it again is safe
        try:
            return _once(_access(account, secret, renew=True), tool, args)
        except Gone:
            drop(account, secret)
            raise
    except Unsure:
        if tool in ("checkout", "create_address"):  # sent twice, it would be done twice
            raise
        time.sleep(0.6)  # everything else only reads, or sets the whole cart
        return _once(_access(account, secret), tool, args)


# ---------- Address ----------
def addresses(account: str, secret: str) -> list[dict]:
    out = []
    for page in range(1, 6):  # 10 on a page; ponytail: 50 addresses are enough
        d = call(account, secret, "get_addresses", page=page)
        out += [{"id": a["id"], "label": str(a.get("addressTag") or a.get("addressCategory") or "Saved address")[:30], "line": a.get("addressLine", "")} for a in d.get("addresses", [])]
        if not (d.get("pagination") or {}).get("hasMore"):
            break
    return out


def add_address(account: str, secret: str, name: str, phone: str, flat: str, street: str, area: str, city: str, pin: str, kind: str,
                state: str = "", lat: float | None = None, lng: float | None = None) -> bool:
    """A new address in their Swiggy account, and we deliver there from now on. We keep only its short name.
    False: it is saved, but they must pick it from the list themselves."""
    with LOCKS[account]:
        old = {a["id"] for a in addresses(account, secret)}
        saved = True
        try:
            call(account, secret, "create_address", fullAddress=", ".join(x for x in (flat, street, area, " ".join(x for x in (city, state, pin) if x)) if x), addressLine=f"{flat}, {street}", addressLine2="",
                       **({"locality": area} if area else {}), **({"latitude": lat, "longitude": lng} if lat and lng else {}), city=city, postalCode=pin, addressCategory=kind, userName=name, userPhone=phone)
        except Unsure:
            saved = False  # or maybe it is: the list tells
        for wait in (0, 1, 2):  # the ID it answers with is not the one in the list, so look for what is new there
            time.sleep(wait)
            new = next((a["id"] for a in addresses(account, secret) if a["id"] not in old), None)
            if new:
                choose_address(account, secret, new)
                return True
        if not saved:
            raise Say("Swiggy did not answer, and the address is not in your list. Please try again.")
        return False


def choose_address(account: str, secret: str, address_id: str) -> None:
    with LOCKS[account]:
        a = next((a for a in addresses(account, secret) if a["id"] == address_id), None)
        if not a:
            raise Say("That address is not in your Swiggy account any more.")
        cancel(account, secret)  # a cart belongs to one address
        db.set_swiggy(account, address_id=a["id"], address=a["label"])


# ---------- One order ----------
def _rupees(x) -> float | None:
    m = re.search(r"\d[\d,]*(?:\.\d+)?", str(x or ""))
    return float(m.group().replace(",", "")) if m else None


def money(x: float) -> str:
    return f"₹{x:,.2f}".removesuffix(".00")


IMAGES = "https://media-assets.swiggy.com/swiggy/image/upload/"
UNITS = {"ml": 1, "l": 1000, "ltr": 1000, "litre": 1000, "liter": 1000, "g": 1, "gm": 1, "gram": 1, "grams": 1, "kg": 1000}


def _image(url) -> str:
    """Their picture in a small size, and only from their own picture server."""
    url = str(url or "")
    return IMAGES + "f_auto,q_auto,c_fit,w_240,h_240/" + url.removeprefix(IMAGES) if url.startswith(IMAGES) else ""


def _sizes(text: str) -> set[float]:
    return {float(n) * UNITS[u] for n, u in re.findall(r"(\d+(?:\.\d+)?)\s*(ml|ltr|litre|liter|l|kg|grams|gram|gm|g)\b", text.lower())}


def _option(p: dict, v: dict) -> dict:
    price = v.get("price") or {}
    return {"spinId": v["spinId"], "skuId": v["skuId"], "max": v.get("maxQuantity") or 20, "name": str(v.get("displayName") or p.get("displayName") or "")[:90],
            "size": str(v.get("quantityDescription") or "")[:30], "price": price.get("offerPrice"), "mrp": price.get("mrp"), "image": _image(v.get("imageUrl")),
            "ad": bool(p.get("isPromoted")), "eta": str((v.get("sla") or {}).get("value") or "")}


def _near(price, want: int) -> bool:
    return price is not None and abs(price - want) <= max(2, want * 0.15)


def _find(account: str, secret: str, address: str, query: str, usual: list[dict], want_price: int = 0) -> list[dict]:
    """Up to 10 things in stock for these words: one of each product, then other sizes of the first.
    The size they named comes first, then what they often buy; advertised ones come last. One packet before a pack of 4.
    With a price: every size of the right products, the closest price first."""
    words, want = re.findall(r"\w+", query.lower()), _sizes(query)
    mine = [p for p in usual if all(w in f"{p.get('displayName', '')} {p.get('brand', '')}".lower() for w in words)]
    found = call(account, secret, "search_products", addressId=address, query=query).get("products", [])

    def off(v):
        size = str(v.get("quantityDescription") or "")
        return bool(want) and not want & _sizes(size), bool(re.search(r"\bx\s*\d|pack of", size.lower()))
    rows, seen = [], set()
    for n, p in enumerate(mine + found):
        vs = sorted((v for v in p.get("variations", []) if v.get("isInStockAndAvailable") and v["spinId"] not in seen), key=off)
        seen |= {v["spinId"] for v in vs}
        if vs:
            rows.append((off(vs[0])[0], n >= len(mine), bool(p.get("isPromoted")), n, [_option(p, v) for v in vs]))
    if want_price and rows:
        named = [r for r in rows if all(w in r[-1][0]["name"].lower() for w in words)] or rows[:3]  # or a cheap thing of another kind would win
        flat = [((bool(want) and not want & _sizes(o["size"])), abs((o["price"] or 10 ** 6) - want_price), o["ad"], r[3], o) for r in named for o in r[-1]]
        return [x[-1] for x in sorted(flat, key=lambda x: x[:4])][:10]
    rows = [r[-1] for r in sorted(rows, key=lambda r: r[:4])]
    return [r[0] for r in rows[:7]] + rows[0][1:4] if rows else []


def _in_cart(cart: dict) -> dict[str, int]:
    return {i["spinId"]: int(i["quantity"]) for i in cart.get("items") or []}


def _own(cart: dict) -> list[dict]:
    """What they put in the cart themselves, in the form of things asked for, so it stays and can be changed on the card too."""
    return [{"query": i["itemName"], "n": int(i["quantity"]), "at": 0, "own": True, "options": [
        {"spinId": i["spinId"], "skuId": i["skuId"], "max": max(int(i.get("maxQuantity") or 20), int(i["quantity"])), "name": str(i["itemName"])[:90], "size": str(i.get("itemVariant") or "")[:30],
         "price": i.get("discountedFinalPrice"), "mrp": i.get("mrp"), "image": _image(i.get("imageUrl")), "ad": False, "eta": ""}]} for i in cart.get("items") or []]


def _cart(account: str, secret: str) -> dict:
    try:
        return call(account, secret, "get_cart")
    except Say as exc:
        if re.search(r"empty|no (?:active |existing )?cart|no items|cart (?:is |was )?not found", str(exc), re.I):
            return {}  # they have none yet
        raise _closed(account, exc) from None  # never take an error for an empty cart: their things would be overwritten


def _closed(account: str, exc: Say) -> Say:
    """Swiggy's "not serviceable" in plain words. It gives no reason."""
    if "serviceable" not in str(exc):
        return exc
    return Say(f"Instamart is not delivering to your address “{db.swiggy_link(account)['address']}” right now. It may be closed at this hour. "
               "Try again later, or choose another address under Connected apps.")


def _same_place(account: str, secret: str, address_id: str, there: dict) -> bool:
    """Is the cart for the address they chose? Swiggy's cart has another ID for it than the list, so the words are compared, once for each pair."""
    if not there.get("id") or there["id"] == address_id or (account, address_id, there["id"]) in SAME:
        return True
    text, pin = " ".join(str(there.get("address") or "").lower().split()), re.compile(r"\b[1-9]\d{5}\b")
    lines = {a["id"]: " ".join(a["line"].lower().split()) for a in addresses(account, secret)}
    fits = {k for k, line in lines.items() if text and text[:40] in line}
    mine, theirs = pin.findall(lines.get(address_id, "")), pin.findall(text)
    if (fits and address_id not in fits) or (mine and theirs and mine[-1] != theirs[-1]):
        return False
    SAME.add((account, address_id, there["id"]))
    return True


def _review(account: str, secret: str, cart: dict, wants: list[dict], missing: list[str], own: list[dict], note: str = "") -> dict:
    """What is really in the cart becomes the question. So what is said is what is ordered, also when Swiggy changed something."""
    link = db.swiggy_link(account)
    total = _rupees(((cart.get("billBreakdown") or {}).get("toPay") or {}).get("value"))
    chosen = {w["options"][w["at"]]["spinId"]: n for n, w in reversed(list(enumerate(wants)))}  # thing in the cart -> what they asked for
    items = []
    for i in cart.get("items") or []:
        n = chosen.get(i["spinId"])
        p = wants[n]["options"][wants[n]["at"]] if n is not None else {}
        size = p.get("size") or str(i.get("itemVariant") or "")
        items.append({"name": f"{i['itemName']} {size}".strip()[:120], "title": str(i["itemName"])[:90], "size": size, "quantity": int(i["quantity"]), "i": n, "own": n is None or bool(wants[n].get("own")),
                      "price": p.get("price"), "mrp": p.get("mrp"), "max": int(i.get("maxQuantity") or p.get("max") or 20), "image": _image(i.get("imageUrl")) or p.get("image", "")})
    if not items or total is None:
        raise Say("Instamart has none of that right now.")
    stop = fix = ""
    blocked = True  # it cannot come at all, so not only our own rules stop it
    there = cart.get("selectedAddressDetails") or {}
    if not _same_place(account, secret, link["address_id"], there):
        stop, fix = "The cart is for another address. Choose the address again under Connected apps.", "Choose the address"
    elif cart.get("addressWarning") or cart.get("unserviceableItems"):
        stop = "Instamart can’t bring all of this to your address right now."
    elif (cart.get("cartWarning") or {}).get("message"):
        stop = f"Instamart says: {str(cart['cartWarning']['message'])[:160]}"
    else:
        blocked = False
    if blocked:
        pass
    elif total < 99:
        stop = "Instamart needs an order of at least ₹99. What else shall I add?"
    elif spent_today(link) + total > link["day_limit"]:
        stop, fix = f"That is over your limit of {money(link['day_limit'])} a day. You can change it under Connected apps.", "Change the limit"
    elif not (call(account, secret, "get_payment_options").get("cod") or {}).get("available"):
        stop = "Cash on delivery isn’t possible for this order. It is ready in the cart of your Swiggy app, where you can pay."
    o = {"id": secrets.token_hex(6), "at": time.time(), "wants": wants, "missing": missing, "items": items, "total": total,
         "address": link["address"], "stop": stop, "fix": fix, "blocked": blocked, "own": own, "note": note, "cart": _in_cart(cart),
         "more": [len(w["options"]) > 1 for w in wants if not w.get("own")] == [True],
         "bill": [[str(x.get("label"))[:40], str(x.get("value"))[:20]] for x in (cart.get("billBreakdown") or {}).get("lineItems") or [] if x.get("label")][:10],
         "eta": max((w["options"][w["at"]]["eta"] for w in wants if w["options"][w["at"]]["eta"].isdigit()), key=int, default=""),
         "point": (there.get("lat"), there.get("lng"))}
    ORDERS[account], OURS[account] = o, {"cart": o["cart"], "own": own}
    return o


def prepare(account: str, secret: str, things: list[tuple], add: bool = False) -> dict:
    """Find the things (words, how many, and the price if they named one), put them in the cart next to what they put there
    themselves, and return the order to ask about."""
    with LOCKS[account]:
        _access(account, secret)
        link, old = db.swiggy_link(account), current(account)
        if not link["address_id"]:
            raise Say("Choose your address first: in the app, open Profile, then Connected apps.")
        cart, ours = _cart(account, secret), OURS.get(account)
        if ours and _in_cart(cart) == ours["cart"] and (old or not add):  # as we left it: an order they never said yes to makes place for this one
            own = ours["own"]
            wants = list(old["wants"]) if add else list(own)
        else:
            own = _own(cart)
            wants = list(own)
        before, missing, notes = len(wants), [], []
        try:
            usual = call(account, secret, "your_go_to_items", addressId=link["address_id"]).get("products", [])
        except Say:
            usual = []
        for query, n, *price in things:
            price = price[0] if price else 0
            options = _find(account, secret, link["address_id"], query, usual, price)
            if options:
                if price and not _near(options[0]["price"], price):
                    notes.append(f"I found no {query} for {money(price)}. The closest is {money(options[0]['price'] or 0)}.")
                wants.append({"query": query, "n": n, "options": options, "at": 0})
            else:
                missing.append(query)
        if len(wants) == before:
            raise Say(f"Instamart has no {' or '.join(missing)} right now.")
        return _fill(account, secret, link["address_id"], wants, missing, own, " ".join(notes))


def _fill(account: str, secret: str, address: str, wants: list[dict], missing: list[str], own: list[dict], note: str = "") -> dict:
    count: dict[str, dict] = {}
    one: dict[str, dict] = {}
    for w in wants:  # the same thing twice is one line; the newer one knows what else there is
        spin = w["options"][w["at"]]["spinId"]
        had = one.get(spin)
        one[spin] = {**w, "n": w["n"] + had["n"], "base": had["n"] if had.get("own") else had.get("base", 0)} if had else w
    wants = list(one.values())
    for w in wants:
        p = w["options"][w["at"]]
        n = count.get(p["spinId"], {}).get("quantity", 0) + w["n"]
        count[p["spinId"]] = {"spinId": p["spinId"], "skuId": p["skuId"], "quantity": min(n, int(p["max"]))}
    try:
        call(account, secret, "update_cart", selectedAddressId=address, items=list(count.values()))
    except Say as exc:
        raise _closed(account, exc) from None  # the search still finds things for such an address; only the cart says no
    OURS[account] = {"cart": {k: v["quantity"] for k, v in count.items()}, "own": own}
    return _review(account, secret, call(account, secret, "get_cart"), wants, missing, own, note)


def _swap(o: dict, w: dict, at: int) -> list[dict]:
    """Another product instead. If some of the old one were theirs before, those stay."""
    if not w.get("base") or at == w["at"]:
        return [{**w, "at": at}]
    spin = w["options"][w["at"]]["spinId"]
    return [x for x in o["own"] if x["options"][0]["spinId"] == spin] + [{**w, "at": at, "n": max(1, w["n"] - w["base"]), "base": 0}]


def another(account: str, secret: str, order_id: str) -> dict:
    """The next brand or size instead."""
    with LOCKS[account]:
        o = _waiting(account, order_id)
        if not o.get("more"):
            raise Say("I have no other one to offer.")
        return _fill(account, secret, db.swiggy_link(account)["address_id"],
                     [x for w in o["wants"] for x in ([w] if w.get("own") else _swap(o, w, (w["at"] + 1) % len(w["options"])))], [], o["own"])


def change(account: str, secret: str, order_id: str, i: int, spin: str = "", n: int | None = None) -> dict | None:
    """Another product, or more or less of it, tapped in the app. None: nothing is left of the order."""
    with LOCKS[account]:
        o = _waiting(account, order_id)
        if not 0 <= i < len(o["wants"]):
            raise Say("That order has changed. Please look again.")
        wants = [dict(w) for w in o["wants"]]
        if n is not None:
            wants[i]["n"] = n
        if spin:
            wants[i:i + 1] = _swap(o, wants[i], next((k for k, p in enumerate(wants[i]["options"]) if p["spinId"] == spin), wants[i]["at"]))
        wants = [w for w in wants if w["n"] > 0]
        if not wants:
            cancel(account, secret)
            return None
        return _fill(account, secret, db.swiggy_link(account)["address_id"], wants, o["missing"], o["own"])


def current(account: str) -> dict | None:
    o = ORDERS.get(account)
    if o and time.time() - o["at"] > KEEP:
        ORDERS.pop(account, None)
        o = None
    return o


def _waiting(account: str, order_id: str) -> dict:
    o = current(account)
    if not o or o["id"] != order_id:
        raise Say("That order is no longer waiting. Please ask for it again.")
    return o


def cancel(account: str, secret: str) -> None:
    with LOCKS[account]:
        ORDERS.pop(account, None)
        if OURS.get(account):
            try:
                if _in_cart(_cart(account, secret)) == OURS[account]["cart"]:  # never throw out what they added themselves
                    own = [{**{k: w["options"][0][k] for k in ("spinId", "skuId")}, "quantity": w["n"]} for w in OURS[account]["own"]]
                    if own:
                        call(account, secret, "update_cart", selectedAddressId=db.swiggy_link(account)["address_id"], items=own)
                    else:
                        call(account, secret, "clear_cart")
            except (Say, Unsure, Gone):
                pass
            OURS.pop(account, None)


def keep(account: str, secret: str, order_id: str) -> dict:
    """Do not order, but leave everything in their Swiggy cart. From now on it is theirs."""
    with LOCKS[account]:
        o = _waiting(account, order_id)
        ORDERS.pop(account, None)
        OURS.pop(account, None)
        return o


def look(account: str, secret: str) -> dict:
    """What is in their Swiggy cart now, as an order they can say yes to. Changes nothing in the cart."""
    with LOCKS[account]:
        _access(account, secret)
        if not db.swiggy_link(account)["address_id"]:
            raise Say("Choose your address first: in the app, open Profile, then Connected apps.")
        cart, old, ours = _cart(account, secret), current(account), OURS.get(account)
        if not _in_cart(cart):
            raise Say("Your Swiggy cart is empty.")
        if old and ours and _in_cart(cart) == ours["cart"]:
            return _review(account, secret, cart, old["wants"], old["missing"], old["own"], old["note"])
        own = _own(cart)
        return _review(account, secret, cart, own, [], own)


def spent_today(link: dict) -> float:
    return link["spent"] if link["spent_on"] == time.strftime("%Y-%m-%d", time.gmtime(time.time() + 19800)) else 0


def _order_ids(account: str, secret: str) -> set[str]:
    return {o["orderId"] for o in call(account, secret, "get_orders", count=20).get("orders", [])}


def yes(account: str, secret: str, order_id: str) -> dict:
    """They said yes to exactly this order. Returns {"done": words}, or a new order to ask about if something changed."""
    with LOCKS[account]:
        o = _waiting(account, order_id)
        if o["stop"]:
            raise Say(o["stop"])
        ORDERS.pop(account)  # one yes, one order: a second tap finds nothing
        cart, known = call(account, secret, "get_cart"), {w["options"][w["at"]]["spinId"] for w in o["wants"]}
        added = [w for w in _own(cart) if w["options"][0]["spinId"] not in known]  # in the Swiggy app, meanwhile
        new = _review(account, secret, cart, o["wants"] + added, [], o["own"] + added)
        if new["stop"] or (new["cart"], new["total"], new["address"]) != (o["cart"], o["total"], o["address"]):
            new["changed"] = True
            return new
        ORDERS.pop(account)
        before = _order_ids(account, secret)
        try:
            r = call(account, secret, "checkout", addressId=db.swiggy_link(account)["address_id"], paymentMethod="Cash")  # their list calls it COD, but checkout only takes Cash
            many = r.get("orders") or []
            placed = bool(r.get("orderId")) or (bool(many) and bool(r.get("successCount")))
            part = bool(many) and not r.get("allSucceeded")
            oid = str(r.get("orderId") or (many[0].get("orderId") if many else "") or "")
        except Say:  # Swiggy refused it, so nothing was ordered: keep it, so they can change it or say yes again
            ORDERS[account] = o
            raise
        except Unsure:
            placed, part, oid = False, False, ""
        if not placed:
            time.sleep(3)
            try:
                oid = next(iter(_order_ids(account, secret) - before), "")
                placed = bool(oid)
            except (Say, Unsure, Gone):
                pass
        db.add_swiggy_spent(account, time.strftime("%Y-%m-%d", time.gmtime(time.time() + 19800)), o["total"])  # also when unsure
        OURS.pop(account, None)
        if not placed:
            return {"done": "I’m not sure if the order went through, so I did not send it again. Please look in your Swiggy app before you order again."}
        if part:
            return {"done": "Only a part of your Instamart order was placed. Please look in your Swiggy app."}
        PLACED[account] = {"at": time.time(), "id": oid, "items": o["items"], "total": o["total"], "address": o["address"], "point": o["point"]}
        return {"done": f"Instamart order placed successfully. {money(o['total'])}, cash on delivery, to {o['address']}."}


def last(account: str) -> dict | None:
    """What they ordered here in the last 3 hours, for the card in the chat. Only in memory."""
    p = PLACED.get(account)
    if p and time.time() - p["at"] > 3 * 3600:
        PLACED.pop(account, None)
        p = None
    return p


def _km(a: tuple, b: tuple) -> float:
    x = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371 * math.hypot(x, math.radians(b[0] - a[0]))


def track(account: str, secret: str) -> dict:
    """Where the order is: {"on", "over", "words", "eta", "store", "away": km of the rider, "wait": seconds until asking again}."""
    mine, orders = last(account), call(account, secret, "get_orders", count=10).get("orders", [])
    o = next((o for o in orders if mine and o["orderId"] == mine["id"]), None) or next((o for o in orders if o.get("isActive")), None)
    if not o:
        return {"on": False}
    out = {"on": True, "over": not o.get("isActive"), "words": str(o.get("statusMessage") or o.get("currentStatus") or o.get("status") or "On its way")[:120], "eta": "", "store": str(o.get("storeName") or "")[:60], "away": None, "wait": 30}
    if out["over"]:
        return out
    point = mine["point"] if mine and o["orderId"] == mine["id"] else (None, None)
    try:
        if not all(point):
            raise Say("")  # only the cart tells where the address is
        t = call(account, secret, "track_order", orderId=o["orderId"], lat=point[0], lng=point[1])
        st, rider = t.get("status") or {}, (t.get("mapInfo") or {}).get("riderLocation") or {}
        out.update(words=str(st.get("statusMessage") or out["words"])[:120], eta=str(st.get("etaText") or (f"{st['etaMinutes']} mins" if st.get("etaMinutes") else ""))[:40],
                   store=str((t.get("storeInfo") or {}).get("name") or out["store"])[:60], wait=t.get("pollingIntervalSeconds"))
        if rider.get("latitude") and rider.get("longitude"):
            out["away"] = round(_km((rider["latitude"], rider["longitude"]), point), 1)
    except (Say, Unsure):
        try:
            t = call(account, secret, "get_delivery_status", orderId=o["orderId"], addressId=(o.get("deliveryAddress") or {}).get("id") or db.swiggy_link(account)["address_id"])
            out.update(eta=str(t.get("etaText") or "")[:40], wait=t.get("pollIntervalSec"), over=bool(t.get("delivered") or t.get("cancelled")))
        except (Say, Unsure):
            pass
    out["wait"] = max(20, int(out["wait"] or 30))
    return out


def status(t: dict) -> str:
    """track() in words."""
    if not t["on"]:
        return "You have no Instamart order on the way."
    eta = "" if t["over"] else t["eta"]
    return f"Your Instamart order: {t['words'].rstrip('.')}." + (f" Arriving in {eta}." if eta[:1].isdigit() else f" {eta}." if eta else "")


def names(items: list[dict]) -> str:
    return ", ".join(f"{i['quantity']} {i['name']}" for i in items)


def ask(o: dict) -> str:
    """The order as a question."""
    if "done" in o:
        return o["done"]
    lost = f" I could not find {' or '.join(o['missing'])}." if o["missing"] else ""
    head = ("Something changed. " if o.get("changed") else "") + "From Instamart: " + names([i for i in o["items"] if not i["own"]])
    own = names([i for i in o["items"] if i["own"]])
    if own and head.endswith(": "):  # only looking at the cart; three are enough to hear
        head = head.replace("From Instamart: ", "In your Swiggy cart: ") + names(o["items"][:3]) + (f" and {len(o['items']) - 3} more" if len(o["items"]) > 3 else "")
    elif own:
        head += f". Already in your cart: {own}"
    return f"{head}. Total {money(o['total'])}.{lost}{' ' + o['note'] if o.get('note') else ''} " + (o["stop"] or f"Cash on delivery, to {o['address']}. Shall I order?")
