"""Web push to phones and browsers (RFC 8291 encryption, RFC 8292 VAPID). No account or API key needed.

The signing key is made on first use and kept in vapid.pem next to the database (or HARIKSON_VAPID_KEY).
Losing it only means people must turn notifications on again.
"""

import base64
import json
import os
import re
import time
from urllib.parse import urlsplit

import jwt
import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

KEY_FILE = os.environ.get("HARIKSON_VAPID_KEY") or os.path.join(
    os.path.dirname(os.environ.get("ELEVEN_DB_PATH") or os.path.abspath(__file__)), "vapid.pem")
# The browser gives us the address, so only the real push services are allowed (no calls into our own network)
HOSTS = re.compile(r"(fcm\.googleapis\.com|([a-z0-9-]+\.)*push\.services\.mozilla\.com|([a-z0-9-]+\.)*push\.apple\.com|([a-z0-9-]+\.)*notify\.windows\.com)")
_key = None


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _point(pub) -> bytes:
    return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def key():
    global _key
    if _key is None:
        if not os.path.exists(KEY_FILE):
            pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
            with os.fdopen(os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                f.write(pem)
        with open(KEY_FILE, "rb") as f:
            _key = serialization.load_pem_private_key(f.read(), None)
    return _key


def public_key() -> str:
    return b64(_point(key().public_key()))


def valid(endpoint: str, p256dh: str, auth: str) -> bool:
    try:
        u = urlsplit(endpoint)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(p256dh))
        return (u.scheme == "https" and u.port in (None, 443) and not u.username
                and bool(HOSTS.fullmatch(u.hostname or "")) and len(unb64(auth)) == 16)
    except Exception:
        return False


def encrypt(data: bytes, p256dh: str, auth: str, salt: bytes | None = None, sender=None) -> bytes:
    salt, sender = salt or os.urandom(16), sender or ec.generate_private_key(ec.SECP256R1())
    ua, me = unb64(p256dh), _point(sender.public_key())
    shared = sender.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua))
    hkdf = lambda n, s, info, ikm: HKDF(hashes.SHA256(), n, s, info).derive(ikm)  # noqa: E731
    ikm = hkdf(32, unb64(auth), b"WebPush: info\0" + ua + me, shared)
    cek, nonce = hkdf(16, salt, b"Content-Encoding: aes128gcm\0", ikm), hkdf(12, salt, b"Content-Encoding: nonce\0", ikm)
    return salt + (4096).to_bytes(4, "big") + bytes([len(me)]) + me + AESGCM(cek).encrypt(nonce, data + b"\x02", None)


def send(sub: dict, payload: dict, contact: str) -> int:
    """HTTP status from the push service; 404 or 410 = this browser is gone, forget it."""
    u = urlsplit(sub["endpoint"])
    token = jwt.encode({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": contact}, key(), algorithm="ES256")
    r = requests.post(sub["endpoint"], data=encrypt(json.dumps(payload).encode(), sub["p256dh"], sub["auth"]),
                      headers={"Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "86400",
                               "Urgency": "high" if payload.get("urgent") else "normal",
                               "Authorization": f"vapid t={token}, k={public_key()}"},
                      timeout=10, allow_redirects=False)
    return r.status_code


if __name__ == "__main__":  # the worked example from RFC 8291, section 5
    s = ec.derive_private_key(int.from_bytes(unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    out = b64(encrypt(b"When I grow up, I want to be a watermelon",
                      "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
                      "BTBZMqHH6r4Tts7J_aSIgg", unb64("DGv6ra1nlYgDCS1FRnbzlw"), s))
    assert out == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A"
                   "_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")
    print("push ok")
