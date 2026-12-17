"""Per-cluster output: canonical purchase, shared event_id and a suppression plan per destination.

Destination rules modelled (from the public docs linked in the README):
  Meta    merges browser and server events only on identical event_id + event_name (48 h);
          offline events are deduplicated against other offline events only.
  TikTok  merges pixel and Events API copies on identical event_id (48 h).
  Google  ignores a repeated transaction_id (order id) within a conversion action.

Which sources the brand sends to which destination (an assumption, configurable):
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict

DEST_SOURCES = {
    "meta": {"pixel", "server", "bnpl", "crm"},
    "tiktok": {"pixel", "server"},
    "google": {"pixel", "server", "crm"},
}
SEND_PREFERENCE = {"server": 0, "pixel": 1, "bnpl": 2, "crm": 3}


def shared_event_id(name: str, order_key: str | None, first: dict) -> str:
    if order_key:
        basis = f"{name}|order|{order_key}"
    else:
        basis = f"{name}|anon|{first['source']}|{first['event_id'] or ''}|{first['ts']}|{first['fbp'] or first['em'] or ''}"
    return "jr_" + hashlib.sha256(basis.encode()).hexdigest()[:16]


def canonical(members: list[dict]) -> dict:
    name = Counter(m["event_name"] for m in members).most_common(1)[0][0]
    by_src = {m["source"]: m for m in sorted(members, key=lambda m: m["ts"])}
    keys = Counter(m["ok"] for m in members if m["ok"])
    order_key = by_src["server"]["ok"] if "server" in by_src and by_src["server"]["ok"] else (
        keys.most_common(1)[0][0] if keys else None)
    value, value_from = None, None
    for src in ("server", "crm", "pixel"):
        if src in by_src and by_src[src]["gbp"] is not None:
            value, value_from = round(by_src[src]["gbp"], 2), src
            break
    if value is None and "bnpl" in by_src:
        value, value_from = round(by_src["bnpl"]["gbp"] * 4, 2), "bnpl x4 (estimated)"
    web = [m for m in members if m["channel"] == "web"]
    first = min(web or members, key=lambda m: m["ts"])
    ident = {f: next((m[f] for m in members if m[f]), None) for f in ("em", "ph", "fbp")}
    return {"event_name": name, "order_key": order_key, "value_gbp": value, "value_from": value_from,
            "ts": first["ts"], "sources": sorted({m["source"] for m in members}, key=SEND_PREFERENCE.get),
            "event_id": shared_event_id(name, order_key, first), **ident}


def destination_plan(members: list[dict], canon: dict) -> dict:
    plan = {}
    for dest, srcs in DEST_SOURCES.items():
        routed = sorted((m for m in members if m["source"] in srcs),
                        key=lambda m: (SEND_PREFERENCE[m["source"]], m["ts"]))
        if not routed:
            continue
        web = [m for m in routed if m["channel"] == "web"]
        offline = [m for m in routed if m["channel"] == "offline"]
        send = web[0] if web else offline[0]
        actions = []
        for m in routed:
            if m is send:
                actions.append({"uid": m["uid"], "action": "send", "reason":
                                f"one {'web' if m['channel'] == 'web' else 'offline'} event, event_id {canon['event_id']}"})
            elif m["source"] == send["source"]:
                actions.append({"uid": m["uid"], "action": "suppress", "reason": "same-source repeat (reload or retry)"})
            elif m["channel"] == "offline" and send["channel"] == "web":
                why = ("Meta never merges offline with web events" if dest == "meta"
                       else "already counted from the web copy")
                actions.append({"uid": m["uid"], "action": "suppress", "reason": why})
            else:
                actions.append({"uid": m["uid"], "action": "suppress", "reason": f"copy of {send['uid']}"})
        plan[dest] = actions
    return plan


def native_counts(recs: list[dict], is_purchase=lambda r: r["event_name"] == "Purchase") -> dict:
    """Purchases each destination would count if every event were forwarded as-is."""
    out = {}
    for dest, srcs in DEST_SOURCES.items():
        seen: set = set()
        n = 0
        for r in recs:
            if r["source"] not in srcs or not is_purchase(r):
                continue
            if dest == "google":
                key = ("tx", r["order_id"]) if r["order_id"] else ("uid", r["uid"])
            else:
                key = (r["channel"], r["event_id"], r["event_name"]) if r["event_id"] else ("uid", r["uid"])
            if key in seen:
                continue
            seen.add(key)
            n += 1
        out[dest] = n
    return out


def engine_counts(clusters: list[dict]) -> dict:
    out = defaultdict(int)
    for c in clusters:
        if c["canonical"]["event_name"] != "Purchase":
            continue
        for dest in c["plan"]:
            out[dest] += 1
    return {d: out.get(d, 0) for d in DEST_SOURCES}
