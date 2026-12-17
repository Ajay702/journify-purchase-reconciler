"""Comparison vectors for candidate pairs."""

from __future__ import annotations

from .canon import amount_level, canon_order_id, event_id_level, ident_level, order_level, time_level, to_gbp

FIELDS = ["event_id", "order_id", "amount", "time", "email", "phone", "fbp", "event_name"]


def prepare(events: list[dict]) -> list[dict]:
    """Add canonical fields the comparisons need. Input events are the public view only."""
    out = []
    for e in events:
        r = dict(e)
        r["ok"] = canon_order_id(e.get("order_id"))
        r["gbp"] = to_gbp(e.get("value"), e.get("currency"))
        out.append(r)
    return out


def compare(a: dict, b: dict) -> tuple[str, ...]:
    return (
        event_id_level(a["event_id"], b["event_id"]),
        order_level(a["ok"], b["ok"]),
        amount_level(a["gbp"], b["gbp"]),
        time_level(a["ts"], a["channel"], b["ts"], b["channel"]),
        ident_level(a["em"], b["em"]),
        ident_level(a["ph"], b["ph"]),
        ident_level(a["fbp"], b["fbp"]),
        "same" if a["event_name"] == b["event_name"] else "different",
    )


def conflicts(a: dict, b: dict) -> bool:
    """Hard evidence that two events are different things (used by the reload rule)."""
    for f in ("ok", "em", "ph", "fbp"):
        if a[f] and b[f] and a[f] != b[f]:
            return True
    return a["event_name"] != b["event_name"]


def is_repeat(a: dict, b: dict) -> bool:
    """Same-source copy: a thank-you page reload or a webhook retry.

    Same source, within 10 minutes (blocking guarantees that), identical amount, nothing
    contradicting, and either the same event_id or at least one shared identifier.
    """
    if a["source"] != b["source"] or conflicts(a, b):
        return False
    if a["gbp"] is None or b["gbp"] is None or abs(a["gbp"] - b["gbp"]) > 0.011:
        return False
    if a["event_id"] and a["event_id"] == b["event_id"]:
        return True
    if a["event_id"] and b["event_id"]:
        return False  # two different ids from the same source: two real events
    # A reload replays the same data layer: event_id and order id are present on both or on neither.
    if bool(a["event_id"]) != bool(b["event_id"]) or bool(a["ok"]) != bool(b["ok"]):
        return False
    return any(a[f] and a[f] == b[f] for f in ("ok", "em", "ph", "fbp"))
