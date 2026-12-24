"""Checks for ordering from Swiggy Instamart, against a pretend Swiggy (shapes from their docs). Nothing real is ever ordered.
Run: python3 test_swiggy.py      Only the pretend Swiggy, to try the app by hand: python3 test_swiggy.py serve 8797"""
import asyncio
import base64
import hashlib
import json
import logging
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse


def product(pid, name, size, price, stock=True, **k):
    return {"displayName": name, "brand": name.split()[0], "inStock": stock, "isAvail": stock, "productId": pid, "parentProductId": pid, **k,
            "variations": [{"spinId": f"spin-{pid}", "skuId": f"sku-{pid}", "quantityDescription": size, "displayName": name, "brandName": name.split()[0],
                            "price": {"mrp": price, "offerPrice": price}, "isInStockAndAvailable": stock, "maxQuantity": 6}]}


SHOP = [{"displayName": "Farm Curd", "brand": "Farm", "inStock": True, "isAvail": True, "productId": "curd", "variations": [  # sizes in the order Swiggy sends them: the big pack first
            {"spinId": f"spin-curd{i}", "skuId": f"sku-curd{i}", "quantityDescription": q, "displayName": "Farm Curd", "brandName": "Farm", "price": {"mrp": p + 5, "offerPrice": p}, "isInStockAndAvailable": True,
             "maxQuantity": 4, "imageUrl": "https://media-assets.swiggy.com/swiggy/image/upload/x/curd.png", "sla": {"value": "12", "unit": "MINS"}} for i, (q, p) in enumerate([("500 g x 4", 200), ("500 g", 60), ("1 kg", 110)])]},
        product("ad", "Sponsored Milk", "1 l", 90, isPromoted=True), product("gone", "Amul Gold Milk", "1 l", 70, stock=False),
        product("taaza", "Amul Taaza Milk", "500 ml", 60), product("nandini", "Nandini Milk", "500 ml", 55), product("bread", "Britannia Bread", "400 g", 45), product("rice", "Daawat Rice", "5 kg", 900)]
CODE = "c" * 2000  # the real ones are this long
S = {"cart": {}, "orders": [], "calls": [], "codes": {}, "access": "A1", "refresh": "R1", "n": 1, "mode": "", "cod": True, "price": {}, "usual": [], "addresses": [
    {"id": "addr1", "addressLine": "12 Test Street, Kolkata", "phoneNumber": "****", "addressCategory": "Home"}, {"id": "addr2", "addressLine": "Office Park", "phoneNumber": "****", "addressTag": "Office"}]}


def cart():
    by = {v["spinId"]: {**p, "variations": [v]} for p in SHOP for v in p["variations"]}
    price = lambda k: S["price"].get(k, by[k]["variations"][0]["price"]["offerPrice"])  # noqa: E731
    items = [{"spinId": k, "skuId": "s", "productId": "p", "itemName": by[k]["displayName"], "itemVariant": by[k]["variations"][0]["quantityDescription"], "quantity": n,
              "isInStockAndAvailable": True, "mrp": price(k), "discountedFinalPrice": price(k)} for k, n in S["cart"].items()]
    return {"cartTotalAmount": "x", "items": items, "selectedAddressDetails": {"id": "cart-" + S.get("addr", "addr1"), "lat": 22.5, "lng": 88.4,  # the real cart has another ID than the list, too
            "address": next((x["addressLine"] for x in S["addresses"] if x["id"] == S.get("addr", "addr1")), "")}, "billBreakdown": {"lineItems": [{"label": "Handling Fee", "value": "₹0"}], "toPay": {"label": "To Pay", "value": f"₹{sum(price(k) * n for k, n in S['cart'].items()):,}"}}}


def tool(name, a):
    if name == "get_addresses":
        n = a.get("page", 1); return {"addresses": S["addresses"][n * 10 - 10:n * 10], "pagination": {"total": len(S["addresses"]), "hasMore": len(S["addresses"]) > n * 10}, "resolution": {}}
    if name == "create_address":
        S["created"] = a
        if a["postalCode"] == "999999":
            raise ValueError("We could not find this place")
        if S["mode"] not in ("lost", "slow"):
            S["addresses"].append({"id": f"new{len(S['addresses'])}", "addressLine": a["fullAddress"], "addressCategory": a["addressCategory"]})
        return None if S["mode"] in ("late", "lost") else {"success": True, "data": {"addressId": "raw-" + S["addresses"][-1]["id"]}}  # the real one also answers with another ID than the list has
    if name == "your_go_to_items":
        return {"products": S["usual"], "nextOffset": ""}
    if name == "search_products":
        return {"products": [p for p in SHOP if a["query"].lower().split()[-1] in p["displayName"].lower()], "nextOffset": ""}
    if name == "update_cart":
        if S["mode"] == "far":
            raise ValueError("The selected address is not serviceable at the moment. Please choose a different delivery address.")
        S["cart"], S["addr"] = {i["spinId"]: min(i["quantity"], 6) for i in a["items"]}, a["selectedAddressId"]
        return cart()
    if name == "get_cart":
        if S["mode"] == "far":  # the real one says no here too
            raise ValueError("The selected address is not serviceable at the moment. Please choose a different delivery address.")
        if S["mode"] == "none":
            raise ValueError("Your cart is empty")
        return cart()
    if name == "clear_cart":
        S["cart"] = {}; return {"ok": True}
    if name == "get_payment_options":
        return {"cod": {"available": S["cod"], "id": "COD", "displayName": "Cash"}, "allMethods": []}
    if name == "get_orders":
        return {"orders": [o for o in S["orders"] if o["isActive"] or not a.get("activeOnly")], "hasMore": False}
    if name == "get_delivery_status":
        return {"orderId": a["orderId"], "etaText": "12 mins", "pollIntervalSec": 30}
    if name == "track_order":
        if not S.get("rider"):
            raise ValueError("no tracking")
        return {"orderId": a["orderId"], "status": {"statusMessage": "Rider picked it up", "etaText": "8 mins"}, "storeInfo": {"name": "Salt Lake store"}, "pollingIntervalSeconds": 5,
                "mapInfo": {"riderLocation": {"latitude": 22.51, "longitude": 88.4}}}
    if name == "checkout":
        assert "confirmDuplicate" not in a
        if a["paymentMethod"] not in ("Cash", "SwiggyPay"):  # as the real one does, though its list says COD
            raise ValueError(f'Unsupported payment method "{a["paymentMethod"]}". Supported methods: Cash, SwiggyPay.')
        if S["mode"] == "refuse":
            raise ValueError("Store is closed")
        if S["mode"] != "lost":
            S["orders"].insert(0, {"orderId": f"o{len(S['orders']) + 1}", "isActive": True, "currentStatus": "Packing", "totalAmount": 1, "deliveryAddress": {"id": a["addressId"]}, "items": []})
        S["cart"] = {}
        if S["mode"]:
            return None  # the answer gets lost, with the order placed ("late") or not ("lost")
        return {"orderId": S["orders"][0]["orderId"], "status": "PLACED", "paymentMethod": "Cash"}
    raise ValueError("Unknown tool")


class Swiggy(BaseHTTPRequestHandler):
    def log_message(self, *_): pass

    def out(self, body, code=200, **head):
        data = json.dumps(body).encode()
        self.send_response(code)
        for k, v in {"Content-Type": "application/json", "Content-Length": str(len(data)), **head}.items():
            self.send_header(k, v)
        self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        S["codes"][CODE] = q
        self.out({}, 302, Location=q["redirect_uri"] + "?" + urlencode({"code": CODE, "state": q["state"]}))

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        auth = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if self.path == "/auth/register":
            return self.out({"client_id": "client-1"}, 201)
        if self.path == "/auth/logout":
            S["calls"].append("logout"); return self.out({})
        if self.path == "/auth/token":
            if b["grant_type"] == "authorization_code":
                q = S["codes"].pop(b["code"], None)
                if not q or q["code_challenge"] != base64.urlsafe_b64encode(hashlib.sha256(b["code_verifier"].encode()).digest()).decode().rstrip("=") or q["redirect_uri"] != b["redirect_uri"]:
                    return self.out({"error": "invalid_grant"}, 400)
            elif b["refresh_token"] != S["refresh"]:
                return self.out({"error": "invalid_grant"}, 400)
            S["n"] += 1; S["access"], S["refresh"] = f"A{S['n']}", f"R{S['n']}"
            return self.out({"access_token": S["access"], "refresh_token": S["refresh"], "expires_in": 432000 if b["grant_type"] == "authorization_code" else 2592000})
        if auth != S["access"]:
            return self.out({"jsonrpc": "2.0", "id": 1, "error": {"code": -32001, "message": "expired"}}, 401)
        name, a = b["params"]["name"], b["params"]["arguments"]
        S["calls"].append(name)
        try:
            r = tool(name, a)
        except ValueError as e:
            err = {"success": False, "error": {"message": str(e)}}
            return self.out({"jsonrpc": "2.0", "id": 1, "result": {"isError": True, "structuredContent": err, "content": [{"type": "text", "text": str(e)}]}})
        if r is None:
            return self.out({"error": "upstream"}, 504)
        self.out({"jsonrpc": "2.0", "id": 1, "result": {"structuredContent": r, "content": [{"type": "text", "text": "A summary to read, not JSON"}]}})


if sys.argv[1:2] == ["serve"]:
    print("pretend Swiggy on port", sys.argv[2], flush=True)
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[2])), Swiggy).serve_forever()

web = ThreadingHTTPServer(("127.0.0.1", 0), Swiggy)
threading.Thread(target=web.serve_forever, daemon=True).start()
os.environ["ELEVEN_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ.pop("SMTP_HOST", None); os.environ.pop("SWIGGY_BASE", None)

import requests  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import db  # noqa: E402
import server  # noqa: E402
import swiggy  # noqa: E402

logging.disable(logging.CRITICAL)
db.init_db()
c = TestClient(server.app)
pushed = []
server.push_to = lambda t, title, body, *a: pushed.append((t, title, body, *a))
real_sleep = time.sleep
swiggy.time = type("T", (), {**{k: staticmethod(getattr(time, k)) for k in ("time", "monotonic", "strftime", "gmtime")}, "sleep": staticmethod(lambda s: None)})


def ok(r, code=200):
    assert r.status_code == code, (r.status_code, r.text)
    return r.json()


def acc(name):
    r = ok(c.post("/api/auth/register", json={"email": f"{name.lower()}@x.in", "password": "pw-123456", "owner_name": name}))
    return {"Authorization": f"Bearer {r['token']}"}, r["tenant"]["tenant_id"]


A, tA = acc("Asha"); B, tB = acc("Bala")
me = {"tenant_id": tA, "device_id": "", "profile": 0, "profile_until": 0, "person": db.get_tenant_by_id(tA), "account": tA}


def tool_(state, name, **a):
    return asyncio.run(server.run_tool(None, state, db.get_tenant_by_id(tA), name, a))


def say(state, text):
    return asyncio.run(server.answer_order(state, db.get_tenant_by_id(tA), server.active_profile(state), state.pop("order", ""), text))


milk = [{"name": "milk", "quantity": 2}]
count = lambda t: S["calls"].count(t)  # noqa: E731

# ---------- Off until the admin switches it on ----------
sw = lambda h=A: ok(c.get("/api/apps", headers=h))["swiggy"]  # noqa: E731
assert not sw()["ready"] and c.post("/api/swiggy/start", headers=A).status_code == 400 and "not open" in tool_(dict(me), "order_groceries", items=milk)
seen = {}
server.llm.stream_reply = lambda cfg, sys_, turns, tools: seen.update(tools={t["name"] for t in tools}, turns=str(turns)) or iter(())
ok(c.post("/api/chat", json={"text": "hello"}, headers=A)); assert "order_groceries" not in seen["tools"] and "add_to_list" in seen["tools"]
os.environ["SWIGGY_BASE"] = f"http://127.0.0.1:{web.server_port}"
ok(c.post("/api/chat", json={"text": "hello"}, headers=A)); assert "order_groceries" in seen["tools"]
assert "Connect Swiggy first" in tool_(dict(me), "order_groceries", items=milk)

# ---------- Connecting ----------
url = ok(c.post("/api/swiggy/start", headers=A))["url"]; q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
assert q["code_challenge_method"] == "S256" and q["state"].startswith("sw.") and q["redirect_uri"].endswith("/app/")
requests.get(url, allow_redirects=False)
fin = lambda h, code=CODE, st=q["state"]: c.post("/api/swiggy/finish", json={"code": code, "state": st}, headers=h)  # noqa: E731
assert fin(B).status_code == 400 and not sw(B)["connected"] and fin(A, st="sw.rubbish-rubbish").status_code == 400  # started by somebody else
ok(fin(A)); assert sw()["connected"] and sw()["address"] == "" and db.swiggy_link(tA)["token"].startswith("gAAAA") and fin(A).status_code == 400  # saved scrambled; a code works once
assert "Choose your address" in tool_(dict(me), "order_groceries", items=milk)  # two addresses: they pick
assert len(ok(c.get("/api/swiggy/addresses", headers=A))["addresses"]) == 2 and c.get("/api/swiggy/addresses", headers=B).status_code == 400
assert c.put("/api/swiggy", json={"address_id": "addr9"}, headers=A).status_code == 400 and c.put("/api/swiggy", json={"limit": 1}, headers=A).status_code == 422
assert ok(c.put("/api/swiggy", json={"address_id": "addr1"}, headers=A))["address"] == "Home"

# ---------- A new address ----------
new = {"name": "Asha", "phone": "+91 98765 43210", "flat": "4B", "street": "Lake  Road", "area": "Salt Lake", "city": "Kolkata", "pin": "700001", "kind": "WORK"}
add = lambda h=A, **k: c.post("/api/swiggy/addresses", json={**new, **k}, headers=h)  # noqa: E731
keep = list(S["addresses"])
assert add(B).status_code == 400 and add(phone="123").status_code == 400 and add(pin="7000").status_code == 422 and add(kind="X").status_code == 422 and "created" not in S
assert ok(add())["address"] == "WORK" and S["created"] == {"fullAddress": "4B, Lake Road, Salt Lake, Kolkata 700001", "addressLine": "4B, Lake Road", "addressLine2": "", "locality": "Salt Lake",
    "city": "Kolkata", "postalCode": "700001", "addressCategory": "WORK", "userName": "Asha", "userPhone": "9876543210"}, S["created"]
assert "Lake Road" not in str(db.swiggy_link(tA)) and "could not find this place" in ok(add(pin="999999"), 400)["detail"]
for mode, code_ in (("late", 200), ("lost", 400)):  # the answer got lost: never sent twice
    S["mode"], n = mode, count("create_address"); assert add().status_code == code_ and count("create_address") == n + 1
S["mode"], n = "slow", count("create_address"); r = ok(add()); assert r["picked"] is False and count("create_address") == n + 1  # saved but not listed yet: no error, or they would save it twice
S["mode"] = ""; assert ok(add())["picked"]; S["addresses"] += [{"id": f"x{i}", "addressLine": "x"} for i in range(9)]; assert ok(add())["address_id"] == S["addresses"][-1]["id"] and len(S["addresses"]) > 10  # on the second page
S["addresses"][:] = keep; ok(c.put("/api/swiggy", json={"address_id": "addr1"}, headers=A))

# ---------- Finding an address: pretend map services ----------
import places  # noqa: E402

asked, dead = [], set()
ph = lambda **k: {"properties": {"countrycode": "IN", "state": "West Bengal", "city": "Kolkata", "postcode": "700001", **k}}  # noqa: E731


def map_get(url, timeout=None):
    asked.append(url); host = "photon" if "photon" in url else "post"
    if host in dead:
        raise requests.ConnectionError
    r = requests.Response(); r.status_code = 200
    if host == "photon":
        body = {"features": [ph(type="street", name="Lake Road", district="Salt Lake"), ph(type="house", name="City Mall", housenumber="4", street="Lake Road"), ph(type="city", name="Paris", countrycode="FR"), ph(type="other", name="x")]}
    else:
        body = [{"Status": "Error", "PostOffice": None}] if "999999" in url else [{"PostOffice": [{"Name": n, "District": "Kolkata", "State": "West Bengal", "Pincode": "700001"} for n in ("Barabazar", "Lal Bazar S.O")]}]
    r._content = json.dumps(body).encode(); return r


places.HTTP.get = map_get
find = lambda h=A, **b: c.post("/api/places", json=b, headers=h)  # noqa: E731
assert c.post("/api/places", json={"q": "lake"}).status_code == 401 and ok(find(q="la"))["places"] == [] and not asked
r = ok(find(q="700 001"))["places"]; assert [p["area"] for p in r] == ["Barabazar", "Lal Bazar"] and r[0]["pin"] == "700001" and r[0]["state"] == "West Bengal" and len(asked) == 1
r = ok(find(q="Lake  Road"))["places"]; assert [p["title"] for p in r[:2]] == ["Lake Road, Salt Lake, Kolkata, West Bengal, 700001", "City Mall, 4 Lake Road, Kolkata, West Bengal, 700001"] and len(r) == 4, r
assert r[0]["street"] == "Lake Road" and r[1]["street"] == "City Mall, 4 Lake Road" and "Paris" not in str(r)
n = len(asked); ok(find(q="lake road")); assert len(asked) == n  # remembered
dead.add("photon"); assert len(ok(find(q="bazar"))["places"]) == 2; assert find(lat=22.5, lng=88.3).status_code == 502
dead.add("post"); assert "type the address yourself" in ok(find(q="howrah"), 502)["detail"]; dead.clear(); assert ok(find(q="999999"))["places"] == []
assert ok(find(lat=22.5726, lng=88.3639))["places"][0]["area"] == "Salt Lake" and "lat=22.572600&lon=88.363900" in asked[-1] and "22.57" not in str(places._seen) and find(lat=200, lng=0).status_code == 422
S["created"] = None; ok(add(state="West Bengal", lat=22.5726, lng=88.3639)); assert S["created"]["latitude"] == 22.5726 and S["created"]["longitude"] == 88.3639 and S["created"]["fullAddress"].endswith("Kolkata West Bengal 700001")
assert add(lat=51.5, lng=0.1).status_code == 422  # not in India
S["addresses"][:] = keep; ok(c.put("/api/swiggy", json={"address_id": "addr1"}, headers=A))

# ---------- The normal way ----------
st = dict(me); r = tool_(st, "order_groceries", items=milk)
assert r == "From Instamart: 2 Amul Taaza Milk 500 ml. Total ₹120. Cash on delivery, to Home. Shall I order?", r  # in stock, not the advertised one
assert count("checkout") == 0 and server.kept_reply(r, dict(st)) == "I talked with them about an Instamart order."
assert say(dict(st), "tell me a joke") == "" and count("checkout") == 0
t2 = dict(st); r = say(t2, "Another one."); assert "Nandini" in r and "₹110" in r and S["cart"] == {"spin-nandini": 2}
assert say(dict(st), "yes").startswith("That order is no longer") and count("checkout") == 0  # an old question cannot be answered any more
r = say(t2, "Haan, order karo!"); assert r == "Instamart order placed successfully. ₹110, cash on delivery, to Home." and count("checkout") == 1, r
assert say(dict(t2), "yes") == "" and count("checkout") == 1 and db.swiggy_link(tA)["spent"] == 110
assert tool_(dict(me), "grocery_status") == "Your Instamart order: Packing. Arriving in 12 mins." and "080-67466729" in tool_(dict(me), "grocery_status", cancel=True)
for t, want in {"हाँ": 0, "जी, ऑर्डर करो।": 0, "yes, order it": 0, "नहीं": 2, "no": 2, "दूसरा": 1, "yes but later": None, "ok google": None, "no, bread": None}.items():
    n = server.re.sub(r"\s+", " ", server.re.sub(r"[.,!?।]", " ", t.lower())).strip()
    assert [i for i, x in enumerate((server.ORDER_YES, server.ORDER_NEXT, server.ORDER_NO)) if x.fullmatch(n)] == ([] if want is None else [want]), t

# ---------- Nothing that was not agreed to ----------
st = dict(me); tool_(st, "order_groceries", items=milk); S["price"]["spin-taaza"] = 65
r = say(st, "yes"); assert r.startswith("Something changed.") and "₹130" in r and count("checkout") == 1
S["cart"]["spin-rice"] = 1; r = say(st, "yes"); assert "Rice" in r and count("checkout") == 1  # they added something in the Swiggy app meanwhile
assert say(st, "no") == "Okay, I did not order anything." and S["cart"] == {"spin-rice": 1} and swiggy.current(tA) is None; S["price"].clear(); S["cart"] = {}  # theirs stays
st = dict(me); r = tool_(st, "order_groceries", items=[{"name": "milk"}]); assert "at least ₹99" in r and "Shall I order" not in r
assert "at least" in say(dict(st), "yes") and count("checkout") == 1
r = tool_(st, "order_groceries", items=[{"name": "bread"}, {"name": "unicorn"}], add=True); assert "Taaza" in r and "Bread" in r and "₹105" in r and "could not find unicorn" in r
r = tool_(dict(me), "order_groceries", items=[{"name": "rice"}]); assert "over your limit" in r  # 110 spent today + 900
ok(c.put("/api/swiggy", json={"limit": 5000}, headers=A)); S["cod"] = False; assert "Cash on delivery isn’t possible" in tool_(dict(me), "order_groceries", items=milk); S["cod"] = True
S["cart"] = {"spin-rice": 1}; st = dict(me); r = tool_(st, "order_groceries", items=milk); assert "Taaza" in r and "Already in your cart: 1" in r and "₹1,020" in r and S["cart"] == {"spin-rice": 1, "spin-taaza": 2}, r  # their own things stay
assert say(dict(st), "no") and S["cart"] == {"spin-rice": 1}  # and "no" takes out only ours
S["cart"] = {"spin-taaza": 1}; st = dict(me); r = tool_(st, "order_groceries", items=milk); assert "3 Amul Taaza" in r and S["cart"] == {"spin-taaza": 3} and say(st, "no") and S["cart"] == {"spin-taaza": 1}, r  # the same thing
st = dict(me); tool_(st, "order_groceries", items=milk); r = say(st, "another one"); assert "Nandini" in r and S["cart"] == {"spin-taaza": 1, "spin-nandini": 2}, r
r = tool_(dict(me), "order_groceries", items=[{"name": "bread"}]); assert "Nandini" not in r and "spin-nandini" not in S["cart"] and S["cart"]["spin-taaza"] == 1  # an order never said yes to makes place
S["cart"] = {}; st = dict(me); tool_(st, "order_groceries", items=milk)
swiggy.ORDERS[tA]["at"] -= 700; assert say(st, "yes") == "" and count("checkout") == 1  # too old
S["usual"] = [SHOP[4]]; assert "Nandini" in tool_(dict(me), "order_groceries", items=milk); S["usual"] = []
assert "no unicorn" in tool_(dict(me), "order_groceries", items=[{"name": "unicorn"}]) and "What shall" in tool_(dict(me), "order_groceries", items="x"[:0])
r = tool_(dict(me), "order_groceries", items=milk, time="07:00", date=time.strftime("%Y-%m-%d", time.gmtime(time.time() + 3 * 86400))); assert "can’t order ahead" in r and "remind you to order 2 milk" in r, r

S["mode"] = "far"; r = tool_(dict(me), "order_groceries", items=milk); assert "not delivering to your address “Home”" in r and "Shall I order" not in r, r
S["mode"] = ""

# ---------- A lost answer: never sent twice ----------
for mode, words in (("late", "placed successfully"), ("lost", "not sure"), ("refuse", "Store is closed")):
    S["mode"], n, st = mode, count("checkout"), dict(me)
    tool_(st, "order_groceries", items=milk); r = say(st, "yes"); assert words in r and count("checkout") == n + 1, (mode, r)
S["mode"] = ""; S["cart"] = {}

# ---------- Keys that run out ----------
S["access"] = "other"; st = dict(me); assert "Shall I order" in tool_(st, "order_groceries", items=milk)  # renewed by itself
n = count("checkout"); S["access"] = "other"; assert "placed successfully" in say(st, "yes") and count("checkout") == n + 1
S["access"] = S["refresh"] = "gone"; assert "Swiggy is disconnected" in tool_(dict(me), "order_groceries", items=milk) and not sw()["connected"]


def connect():
    u = ok(c.post("/api/swiggy/start", headers=A))["url"]; requests.get(u, allow_redirects=False)
    ok(c.post("/api/swiggy/finish", json={"code": CODE, "state": parse_qs(urlparse(u).query)["state"][0]}, headers=A))


both, S["addresses"] = S["addresses"], S["addresses"][:1]; connect(); assert sw()["address"] == "Home"; S["addresses"] = both  # only one: no need to pick

# ---------- At the robot, and children ----------
DID = "PR-00005A1E"; db.add_inventory(DID); ok(c.post("/api/devices/pair", json={"device_id": DID, "pair_code": db.new_pair_code(DID)}, headers=A))
robot = {"tenant_id": tA, "device_id": DID, "profile": 0, "profile_until": 0}; n = count("checkout"); pushed.clear()
r = tool_(robot, "order_groceries", items=milk); assert "confirm it on your phone" in r and "order" not in robot and pushed[0][0] == tA and "Milk" not in str(pushed) and pushed[0][3] == "/app/?tab=order"
assert say(robot, "yes") == "" and count("checkout") == n  # a guest or the TV cannot order
o = ok(c.get("/api/order", headers=A))["order"]; assert o["total"] == 120 and ok(c.get("/api/order", headers=B))["order"] is None
assert c.post("/api/order/yes", json={"id": o["id"]}, headers=B).status_code == 400 and c.post("/api/order/yes", json={"id": "wrong"}, headers=A).status_code == 400 and count("checkout") == n
got = []; ts = [threading.Thread(target=lambda: got.append(c.post("/api/order/yes", json={"id": o["id"]}, headers=A).status_code)) for _ in range(4)]
[t.start() for t in ts]; [t.join() for t in ts]; assert sorted(got) == [200, 400, 400, 400] and count("checkout") == n + 1  # four taps, one order
code = ok(c.post("/api/home/invite", json={"name": "Bala", "role": "minor"}, headers=A))["code"]; ok(c.post("/api/home/join", json={"code": code}, headers=B))
assert c.post("/api/swiggy/start", headers=B).status_code == 403 and c.post("/api/order", headers=B).status_code == 403
kid = next(p for p in db.profiles(tA) if p["name"] == "Bala"); assert "ask a parent" in tool_({**me, "person": db.get_tenant_by_id(tB), "profile": kid["id"], "profile_until": float("inf")}, "order_groceries", items=milk)

# ---------- The talk in the app, and the shopping list ----------
server.llm.stream_reply = lambda cfg, sys_, turns, tools: seen.update(turns=str(turns)) or iter([{"tool": "order_groceries", "args": {"items": milk}}] if "order" in str(turns[-1]) else ["Shall I set an alarm?"])
chat = lambda t: ok(c.post("/api/chat", json={"text": t}, headers=A))  # noqa: E731
n = count("checkout"); r = chat("order 2 milk"); assert r["choose"] == ["Yes, order it", "Another one", "No"] and "₹120" in r["reply"], r
chat("what else"); assert "Taaza" not in seen["turns"] and "Instamart order" in seen["turns"]  # Swiggy's data does not reach the AI
chat("yes"); assert count("checkout") == n  # that yes was for the alarm
chat("order 2 milk"); r = chat("Yes, order it"); assert "placed successfully" in r["reply"] and count("checkout") == n + 1
assert c.post("/api/order", headers=A).status_code == 400
for t in ("Milk", "Bread"): ok(c.post("/api/lists", json={"text": t}, headers=A))
assert len(ok(c.post("/api/order", headers=A))["order"]["items"]) == 2; ok(c.delete("/api/order", headers=A)); assert S["cart"] == {}

# ---------- The card: pictures, other products, more or less of it, and where the order is ----------
r = chat("order 2 milk"); o = r["card"]["order"]; assert r["card"]["placed"] is None and o["items"][0]["title"] == "Amul Taaza Milk" and o["items"][0]["size"] == "500 ml" and o["bill"] == [["Handling Fee", "₹0"]], o
assert [p["name"] for p in o["options"][0]] == ["Amul Taaza Milk", "Nandini Milk", "Sponsored Milk"] and o["options"][0][2]["ad"] and "skuId" not in str(o)
ch = lambda h=A, **b: c.post("/api/order/change", json={"id": o["id"], "i": 0, **b}, headers=h)  # noqa: E731
assert ch(B, n=1).status_code == 403 and ch(id="x", n=1).status_code == 400 and ch(i=5, n=1).status_code == 400 and ch(n=21).status_code == 422
o2 = ok(ch(spin="spin-nandini"))["order"]; assert o2["items"][0]["title"] == "Nandini Milk" and o2["total"] == 110 and S["cart"] == {"spin-nandini": 2}
assert ch(n=3).status_code == 400  # the card that was there before
o = o2; o = ok(ch(n=3))["order"]; assert o["total"] == 165 and o["items"][0]["quantity"] == 3
n = count("checkout"); r = chat("yes"); assert "₹165" in r["reply"] and count("checkout") == n + 1 and r["card"]["placed"]["items"][0]["title"] == "Nandini Milk" and r["card"]["order"] is None, r  # yes means what the card shows
live = lambda h=A: ok(c.get("/api/order/live", headers=h))  # noqa: E731
t = live(); assert t["on"] and not t["over"] and t["words"] == "Packing" and t["eta"] == "12 mins" and t["away"] is None and t["wait"] == 30, t
S["rider"] = True; t = live(); assert (t["words"], t["eta"], t["store"], t["away"], t["wait"]) == ("Rider picked it up", "8 mins", "Salt Lake store", 1.1, 20), t
assert ok(c.get("/api/order", headers=A))["placed"]["total"] == 165 and ok(c.get("/api/order", headers=B))["placed"] is None
S["orders"][0].update(isActive=False, currentStatus="Delivered"); t = live(); assert t["over"] and t["words"] == "Delivered"; S["rider"] = False
o = chat("order 2 milk")["card"]["order"]; r = chat("No"); assert r["card"] == {"order": None, "placed": None} and S["cart"] == {}
o = chat("order 2 milk")["card"]["order"]; assert ok(ch(n=0))["order"] is None and S["cart"] == {}  # taken out: nothing left
S["addr"] = "addr2"; o = chat("order 2 milk")["card"]["order"]; assert not o["stop"]
S["addr"] = "addr2"; r = ok(c.post("/api/order/yes", json={"id": o["id"]}, headers=A)); assert "another address" in r["order"]["stop"] and r["order"]["fix"], r  # moved in the Swiggy app meanwhile: never sent
ok(c.delete("/api/order", headers=A)); S["addr"] = "addr1"
cu = lambda q, k=1: tool_(dict(me), "order_groceries", items=[{"name": q, "quantity": k}])  # noqa: E731
server.TRIES.clear(); x_ = cu("curd", 2); assert "2 Farm Curd 500 g." in x_, (x_, S["cart"])
y_ = cu("1 kg curd"); assert "1 Farm Curd 1 kg." in y_, (y_, S["cart"], swiggy.OURS.get(tA))
assert swiggy._sizes("1 kg") == swiggy._sizes("1000 g") == {1000}  # one packet, not the pack of 4; or the size they named
x = swiggy.current(tA); assert x["eta"] == "12" and x["items"][0]["image"].startswith(swiggy.IMAGES + "f_auto") and swiggy._image("https://evil.example/x.png") == ""
swiggy.cancel(tA, server.JWT_SECRET)

# Only in the cart
o = chat("order 2 milk")["card"]["order"]; n = count("checkout"); r = ok(c.post("/api/order/keep", json={"id": o["id"]}, headers=A)); assert r["order"] is None and "stays" in r["text"] and S["cart"] == {"spin-taaza": 2} and swiggy.current(tA) is None
assert c.post("/api/order/keep", json={"id": o["id"]}, headers=A).status_code == 400 and c.post("/api/order/keep", json={"id": o["id"]}, headers=B).status_code == 403
st = dict(me); r = tool_(st, "order_groceries", items=[{"name": "bread"}], cart=True); assert r.startswith("In your Swiggy cart now: 1") and "not ordered" in r and "Shall" not in r and "₹99" not in r and "order" not in st and S["cart"]["spin-taaza"] == 2, r
assert len(st["cart"]["items"]) == 2 and swiggy.current(tA) is None and len(server.order_card(tA, st)["cart"]["items"]) == 2
S["cart"] = {}; st = dict(me); tool_(st, "order_groceries", items=milk); assert "stays" in say(st, "Keep it in my cart") and S["cart"] == {"spin-taaza": 2} and count("checkout") == n; S["cart"] = {}

# Looking at the cart
assert "is empty" in c.post("/api/order/cart", headers=A).text and c.post("/api/order/cart", headers=B).status_code == 403 and c.post("/api/order/cart").status_code == 401
S["cart"] = {"spin-taaza": 2, "spin-nandini": 1}; n, m = count("checkout"), count("update_cart"); o = ok(c.post("/api/order/cart", headers=A))["order"]
assert o["total"] == 175 and all(i["own"] for i in o["items"]) and o["text"].startswith("In your Swiggy cart: 2 Amul Taaza Milk 500 ml, 1 Nandini") and count("update_cart") == m, o
ok(c.delete("/api/order", headers=A)); assert S["cart"] == {"spin-taaza": 2, "spin-nandini": 1}  # "don't order" leaves their things
r = chat("show my cart"); assert r["did"] == ["grocery_status"] and len(r["card"]["order"]["items"]) == 2 and "Shall I order" in r["reply"], r
r = chat("yes"); assert r["card"]["placed"] and count("checkout") == n + 1; S["cart"] = {}
st = dict(me); tool_(st, "order_groceries", items=milk); a_ = swiggy.current(tA); b_ = swiggy.look(tA, server.JWT_SECRET); assert b_["own"] == [] and len(b_["wants"][0]["options"]) == len(a_["wants"][0]["options"]) > 1  # a waiting order stays what it is
swiggy.cancel(tA, server.JWT_SECRET); assert S["cart"] == {}

S["cart"] = {"spin-rice": 1}; S["mode"] = "far"; r = c.post("/api/order/cart", headers=A); assert r.status_code == 400 and "not delivering" in r.text and "empty" not in r.text
assert "not delivering" in tool_(dict(me), "order_groceries", items=milk) and S["cart"] == {"spin-rice": 1}  # an error is not an empty cart: nothing is overwritten
S["cart"] = {}; S["mode"] = "none"; assert "is empty" in c.post("/api/order/cart", headers=A).text; S["mode"] = ""

# A price they named
r = tool_(dict(me), "order_groceries", items=[{"name": "curd", "price": 110}]); assert "1 kg" in r and "I found no" not in r, r
r = tool_(dict(me), "order_groceries", items=[{"name": "milk", "price": 20, "quantity": 2}]); assert "2 Nandini Milk" in r and "I found no milk for ₹20. The closest is ₹55." in r, r
for t, want in {"Pepsi 20 rupees": ("Pepsi", 20), "20 rupee wali Pepsi": ("Pepsi", 20), "Pepsi ₹20": ("Pepsi", 20), "milk for Rs. 30": ("milk", 30), "२० milk": None, "Pepsi 400 ml": None, "7up 20 rs": ("7up", 20)}.items():
    m = server.RUPEES.search(t); assert (m and (server.re.sub(r"\s+", " ", server.RUPEES.sub(" ", t)).strip(), int(m[1] or m[2]))) == want, t
r = tool_(dict(me), "order_groceries", items=[{"name": "curd 110 rupees"}]); assert "1 kg" in r and "I found no" not in r, r
tool_(dict(me), "order_groceries", items=[{"name": "milk", "price": "x"}]); swiggy.cancel(tA, server.JWT_SECRET); assert S["cart"] == {}

# Swiggy refuses: nothing is ordered, the card stays, and only a new yes sends it again
o = chat("order 2 milk")["card"]["order"]; n = count("checkout"); S["mode"] = "refuse"
r = c.post("/api/order/yes", json={"id": o["id"]}, headers=A); assert r.status_code == 400 and "closed" in r.text and ok(c.get("/api/order", headers=A))["order"]["id"] == o["id"]
r = chat("yes"); assert "Nothing was ordered. Shall I try again?" in r["reply"] and r["card"]["order"]["id"] == o["id"] and count("checkout") == n + 2, r
S["mode"] = ""; r = chat("yes"); assert r["card"]["placed"] and count("checkout") == n + 3, r

# ---------- What our own server does without the AI, and what it stops (brain.py) ----------
def broken(*a, **k):
    raise RuntimeError("AI is down")


kept, server.llm.stream_reply = server.llm.stream_reply, broken
kid_says = lambda t: ok(c.post("/api/chat", json={"text": t}, headers=B))  # noqa: E731
r = chat("Set an alarm for 6:30 am"); assert r["did"] == ["set_alarm"] and "6:30" in r["reply"], r
assert chat("add milk and eggs to my shopping list")["reply"].count("Added") == 2 and chat("what time is it")["reply"].startswith("It is")
assert c.post("/api/chat", json={"text": "tell me a story"}, headers=A).status_code == 503 and "14416" in chat("I want to die")["reply"]
r = chat("papa has chest pain"); assert r["reply"].startswith("If someone is in danger, call 112") and "send an alert" in r["reply"], r
assert "1098" in kid_says("he touched me in a wrong way")["reply"] and "parent" in kid_says("what is beer")["reply"] and c.post("/api/chat", json={"text": "what is beer"}, headers=A).status_code == 503
server.llm.stream_reply = lambda *a, **k: iter(["Grapes are nice. ", "Some people make beer. ", "And more. "])
assert kid_says("tell me about grapes")["reply"] == f"Grapes are nice. {server.brain.ASK_PARENT}" and "beer" in chat("tell me about grapes")["reply"]
server.llm.stream_reply = kept
p_ = server._system_prompt(db.get_tenant_by_id(tA)); assert "14416" in p_ and server.AI_RULES in p_


import subprocess  # noqa: E402
tone = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=1:r=24000", "-f", "mp3", "pipe:1"], capture_output=True, check=True).stdout; spoken = []


async def voice_ok(text, voice, cfg):
    spoken.append(text)
    for i in range(0, len(tone) if text != "x" else 0, 500): yield tone[i:i + 500]


real_voice, server.speech.mp3_stream = server.speech.mp3_stream, voice_ok
r = c.post("/api/chat/speak", json={"text": "Hello *there*."}, headers=A); assert r.status_code == 200 and 40000 < len(r.content) < 56000 and spoken == ["Hello there ."], len(r.content)
assert c.post("/api/chat/speak", json={"text": "x"}, headers=A).status_code == 503  # no sound at all: the phone uses its own voice
assert c.post("/api/chat/speak", json={"text": "x"}).status_code == 401 and c.post("/api/chat/speak", json={"text": ""}, headers=A).status_code == 422
server.speech.mp3_stream = real_voice

# ---------- Leaving ----------
exp = c.get("/api/tenant/export", headers=A).text; assert "day_limit" in exp and db.swiggy_link(tA)["token"] not in exp
ok(c.delete("/api/swiggy", headers=A)); assert "logout" in S["calls"] and not db.swiggy_link(tA); connect()
S["calls"].clear(); ok(c.request("DELETE", "/api/tenant", json={"password": "pw-123456"}, headers=A)); assert "logout" in S["calls"] and not db.swiggy_link(tA)
print("all Swiggy checks passed")
