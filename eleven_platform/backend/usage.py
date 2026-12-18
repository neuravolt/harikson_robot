"""What the AI and speech services cost, per account. Counts are kept in ai_usage; prices are set by the super admin."""

import logging
from contextvars import ContextVar

import db

log = logging.getLogger("harikson")
TENANT: ContextVar[str] = ContextVar("tenant", default="")  # whose request is running; "" = the system

# US dollars. AI models: per million tokens [in, out]. stt: per minute [price]. tts: per million characters [price].
DEFAULT_RATES = {
    "usd_inr": 90,
    "prices": {
        "gemini-2.5-flash": [0.30, 2.50], "gpt-4o-mini": [0.15, 0.60],
        "claude-opus-5-5": [4, 20], "claude-sonnet-5-5": [2, 10], "claude-haiku-5-5": [0.10, 0.50],
        "stt:google": [0], "stt:deepgram": [0.0043], "stt:openai": [0.003], "tts:edge": [0], "tts:openai": [15],
    },
}


def record(model: str, units_in: float, units_out: float = 0, error: bool = False) -> None:
    try:
        db.add_usage(TENANT.get(), model, units_in, units_out, error)
    except Exception as exc:  # counting must never stop a reply
        log.error("usage not counted: %s", exc)


def rates() -> dict:
    saved = db.get_setting("ai_rates", {}) or {}
    return {"usd_inr": saved.get("usd_inr", DEFAULT_RATES["usd_inr"]), "prices": {**DEFAULT_RATES["prices"], **saved.get("prices", {})}}


def cost(row: dict, r: dict) -> float | None:
    """Rupees, or None when no price is set for this model."""
    p = r["prices"].get(row["model"])
    if not p:
        return None
    if row["model"].startswith("stt:"):
        usd = row["units_in"] / 60 * p[0]
    else:
        usd = (row["units_in"] * p[0] + row["units_out"] * (p[1] if len(p) > 1 else 0)) / 1e6
    return usd * r["usd_inr"]


def report(days: int) -> dict:
    r, users, models, unpriced = rates(), {}, {}, set()
    for row in db.ai_usage(days):
        c = cost(row, r)
        if c is None:
            unpriced.add(row["model"])
        m = models.setdefault(row["model"], {"model": row["model"], "calls": 0, "errors": 0, "units_in": 0, "units_out": 0, "inr": 0})
        for k in ("calls", "errors", "units_in", "units_out"):
            m[k] += row[k]
        m["inr"] += c or 0
        who = row["email"] or ("System" if not row["tenant_id"] else "deleted account")
        u = users.setdefault(row["tenant_id"], {"tenant_id": row["tenant_id"], "who": who, "calls": 0, "inr": 0})
        u["calls"] += row["calls"]
        u["inr"] += c or 0
    by_cost = lambda d: sorted(d.values(), key=lambda x: (-x["inr"], -x["calls"]))  # noqa: E731
    return {"days": days, "total_inr": sum(m["inr"] for m in models.values()), "users": by_cost(users)[:100], "models": by_cost(models),
            "unpriced": sorted(unpriced), "rates": r}


if __name__ == "__main__":
    r = {"usd_inr": 100, "prices": {"m": [1, 10], "stt:x": [0.06], "tts:x": [10]}}
    assert cost({"model": "m", "units_in": 1e6, "units_out": 1e5}, r) == 200
    assert round(cost({"model": "stt:x", "units_in": 30, "units_out": 0}, r), 6) == 3
    assert round(cost({"model": "tts:x", "units_in": 1000, "units_out": 0}, r), 6) == 1
    assert cost({"model": "?", "units_in": 1, "units_out": 0}, r) is None
    print("usage ok")
