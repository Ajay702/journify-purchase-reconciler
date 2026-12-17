"""Baseline dedup strategies. Each returns a cluster label per event."""

from __future__ import annotations

from .cluster import UnionFind
from .compare import prepare

DAY = 86400


def _labels(uf: UnionFind, n: int) -> list[int]:
    return [uf.find(i) for i in range(n)]


def exact_event_id(events: list[dict]) -> list[int]:
    """The platform rule (and exact-ID dedup as publicly described): identical event_id and
    event_name merge; web and offline events never merge with each other."""
    uf = UnionFind(len(events))
    first: dict[tuple, int] = {}
    for i, e in enumerate(events):
        if not e["event_id"]:
            continue
        k = (e["channel"], e["event_id"], e["event_name"])
        if k in first:
            uf.union(first[k], i)
        else:
            first[k] = i
    return _labels(uf, len(events))


def exact_order_id(events: list[dict]) -> list[int]:
    """Identical raw order id string and event name (Google's transaction_id behaviour)."""
    uf = UnionFind(len(events))
    first: dict[tuple, int] = {}
    for i, e in enumerate(events):
        if not e["order_id"]:
            continue
        k = (e["order_id"], e["event_name"])
        if k in first:
            uf.union(first[k], i)
        else:
            first[k] = i
    return _labels(uf, len(events))


def customer_amount_24h(events: list[dict], tol: float = 0.01) -> list[int]:
    """Naive rule: same hashed email, amount within 1%, within 24 h, same event name."""
    recs = prepare(events)
    uf = UnionFind(len(recs))
    by_em: dict[str, list[int]] = {}
    for i, r in enumerate(recs):
        if r["em"]:
            by_em.setdefault(r["em"], []).append(i)
    for idx in by_em.values():
        idx.sort(key=lambda i: recs[i]["ts"])
        for j in range(len(idx)):
            b = recs[idx[j]]
            for k in range(j - 1, -1, -1):
                a = recs[idx[k]]
                if b["ts"] - a["ts"] > DAY:
                    break
                if (a["event_name"] == b["event_name"] and a["gbp"] and b["gbp"]
                        and abs(a["gbp"] - b["gbp"]) <= tol * max(a["gbp"], b["gbp"])):
                    uf.union(idx[k], idx[j])
    return _labels(uf, len(recs))


BASELINES = {
    "exact_event_id": ("Exact event_id + name", exact_event_id),
    "exact_order_id": ("Exact raw order id", exact_order_id),
    "customer_amount_24h": ("Customer + amount + 24 h", customer_amount_24h),
}
