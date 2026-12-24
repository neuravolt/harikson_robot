"""Cashfree Payment Gateway (orders API, prepaid plans).

Admin panel, Keys (or env): CASHFREE_APP_ID, CASHFREE_SECRET, CASHFREE_ENV (sandbox | production, default sandbox),
     CASHFREE_API_VERSION (default 2025-01-01).
Flow: create order -> portal opens Cashfree checkout -> payment confirmed ONLY by the server
(webhook with a valid signature, or GET order = PAID), never by the browser redirect alone.
"""

import base64
import hashlib
import hmac
import os

import requests

import settings

HTTP = requests.Session()


def configured() -> bool:
    return bool(settings.get("CASHFREE_APP_ID") and settings.get("CASHFREE_SECRET"))


def mode() -> str:
    return "production" if settings.get("CASHFREE_ENV") == "production" else "sandbox"


def _base() -> str:
    return "https://api.cashfree.com/pg" if mode() == "production" else "https://sandbox.cashfree.com/pg"


def _headers() -> dict:
    return {"x-client-id": settings.get("CASHFREE_APP_ID"),
            "x-client-secret": settings.get("CASHFREE_SECRET"),
            "x-api-version": os.environ.get("CASHFREE_API_VERSION", "2025-01-01"),
            "Content-Type": "application/json"}


def create_order(order_id: str, amount: float, customer_id: str, email: str, phone: str, name: str,
                 return_url: str, notify_url: str, note: str) -> dict:
    r = HTTP.post(f"{_base()}/orders", headers=_headers(), timeout=15, json={
        "order_id": order_id,
        "order_amount": round(amount, 2),
        "order_currency": "INR",
        "customer_details": {"customer_id": customer_id, "customer_email": email,
                             "customer_phone": phone, "customer_name": name[:100]},
        "order_meta": {"return_url": return_url, "notify_url": notify_url},
        "order_note": note[:200],
    })
    if r.status_code >= 400:
        raise RuntimeError(f"Cashfree {r.status_code}: {r.text[:300]}")
    return r.json()


def get_order(order_id: str) -> dict:
    r = HTTP.get(f"{_base()}/orders/{order_id}", headers=_headers(), timeout=15)
    r.raise_for_status()
    return r.json()


def refund(order_id: str, refund_id: str, amount: float, note: str) -> dict:
    r = HTTP.post(f"{_base()}/orders/{order_id}/refunds", headers=_headers(), timeout=15,
                  json={"refund_amount": round(amount, 2), "refund_id": refund_id, "refund_note": note[:100]})
    if r.status_code >= 400:
        raise RuntimeError(f"Cashfree {r.status_code}: {r.text[:300]}")
    return r.json()


def signature_ok(raw_body: bytes, timestamp: str, signature: str) -> bool:
    """base64(HMAC-SHA256(timestamp + raw body, client secret)), as in Cashfree's code samples."""
    secret = settings.get("CASHFREE_SECRET")
    if not secret or not timestamp or not signature:
        return False
    mac = hmac.new(secret.encode(), timestamp.encode() + raw_body, hashlib.sha256).digest()
    return hmac.compare_digest(base64.b64encode(mac).decode(), signature)


def gst_split(total_inr: float, rate: float = 18.0) -> dict:
    """Prices are GST-inclusive; split into taxable value and tax."""
    taxable = round(total_inr * 100 / (100 + rate), 2)
    return {"taxable": taxable, "gst": round(total_inr - taxable, 2), "rate": rate, "total": round(total_inr, 2)}


if __name__ == "__main__":
    os.environ["CASHFREE_SECRET"] = "s3cret"
    body, ts = b'{"a":1}', "1700000000"
    sig = base64.b64encode(hmac.new(b"s3cret", ts.encode() + body, hashlib.sha256).digest()).decode()
    assert signature_ok(body, ts, sig) and not signature_ok(body + b" ", ts, sig)
    assert gst_split(1180) == {"taxable": 1000.0, "gst": 180.0, "rate": 18.0, "total": 1180.0}
    print("billing ok")
