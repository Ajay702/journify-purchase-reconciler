"""Clustering metrics against generator truth, with a customer-level bootstrap.

Pairwise precision/recall/F1: over all pairs of events, is "same predicted cluster" the same
as "same true order"? B-cubed: per event, the overlap between its predicted and true cluster.
Purchase-count error: (predicted purchases - true purchases) / true purchases.
Hard-negative subset: events of orders that share their customer and calendar day with another
order (real repeat purchases in UCI). Merging across those is the costly mistake.

Uncertainty: customers are the independent unit (they own all their orders and events), so
95% intervals come from resampling customers with replacement (percentile bootstrap).
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict

DAY = 86400


def _c2(n: int) -> int:
    return n * (n - 1) // 2


def hard_negative_orders(events: list[dict], order_ts: dict[str, int]) -> set[str]:
    groups: dict[tuple, set[str]] = defaultdict(set)
    for e in events:
        if e["event_name"] == "Purchase":
            groups[(e["truth_customer"], order_ts[e["truth"]] // DAY)].add(e["truth"])
    return {o for g in groups.values() if len(g) > 1 for o in g}


def per_customer(events: list[dict], labels: list[int], is_purchase_cluster: dict[int, bool]) -> dict[str, list[float]]:
    """Additive per-customer counts: [tp, pred_pairs, true_pairs, pred_purchases, true_purchases]."""
    out: dict[str, list[float]] = defaultdict(lambda: [0, 0, 0, 0, 0])
    clusters: dict[int, list[int]] = defaultdict(list)
    for i, lab in enumerate(labels):
        clusters[lab].append(i)
    for lab, idx in clusters.items():
        owner = Counter(events[i]["truth_customer"] for i in idx).most_common(1)[0][0]
        out[owner][1] += _c2(len(idx))
        for _, n in Counter(events[i]["truth"] for i in idx).items():
            out[owner][0] += _c2(n)
        if is_purchase_cluster[lab]:
            out[owner][3] += 1
    truths: dict[str, list[int]] = defaultdict(list)
    for i, e in enumerate(events):
        truths[e["truth"]].append(i)
    for t, idx in truths.items():
        e = events[idx[0]]
        out[e["truth_customer"]][2] += _c2(len(idx))
        if e["event_name"] == "Purchase":
            out[e["truth_customer"]][4] += 1
    return dict(out)


def summarise(tp: float, pp: float, tpairs: float, pred: float, true: float) -> dict:
    p = tp / pp if pp else 1.0
    r = tp / tpairs if tpairs else 1.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": p, "recall": r, "f1": f1, "pred_purchases": pred, "true_purchases": true,
            "count_error": (pred - true) / true if true else 0.0}


def bcubed(events: list[dict], labels: list[int]) -> dict:
    pred: dict[int, list[int]] = defaultdict(list)
    for i, lab in enumerate(labels):
        pred[lab].append(i)
    truth_sizes = Counter(e["truth"] for e in events)
    p_sum = r_sum = 0.0
    for idx in pred.values():
        c = Counter(events[i]["truth"] for i in idx)
        for t, n in c.items():
            p_sum += n * n / len(idx)
            r_sum += n * n / truth_sizes[t]
    n = len(events)
    p, r = p_sum / n, r_sum / n
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r)}


def pairwise_subset(events: list[dict], labels: list[int], keep: set[str]) -> dict:
    idx = [i for i, e in enumerate(events) if e["truth"] in keep]
    pred: dict[int, list[int]] = defaultdict(list)
    for i in idx:
        pred[labels[i]].append(i)
    tp = pp = 0
    cross_sibling = 0
    for members in pred.values():
        pp += _c2(len(members))
        c = Counter(events[i]["truth"] for i in members)
        tp += sum(_c2(n) for n in c.values())
        if len(c) > 1:
            cross_sibling += 1
    tpairs = sum(_c2(n) for n in Counter(events[i]["truth"] for i in idx).values())
    p = tp / pp if pp else 1.0
    r = tp / tpairs if tpairs else 1.0
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0,
            "orders": len(keep), "clusters_mixing_orders": cross_sibling}


def evaluate(events: list[dict], labels: list[int], order_ts: dict[str, int], boot: int = 0,
             seed: int = 0) -> dict:
    clusters: dict[int, list[int]] = defaultdict(list)
    for i, lab in enumerate(labels):
        clusters[lab].append(i)
    is_purchase = {lab: Counter(events[i]["event_name"] for i in idx).most_common(1)[0][0] == "Purchase"
                   for lab, idx in clusters.items()}
    pc = per_customer(events, labels, is_purchase)
    totals = [sum(v[k] for v in pc.values()) for k in range(5)]
    res = summarise(*totals)
    res["bcubed"] = bcubed(events, labels)
    res["hard_negative"] = pairwise_subset(events, labels, hard_negative_orders(events, order_ts))
    if boot:
        rng = random.Random(seed)
        rows = list(pc.values())
        f1s, errs = [], []
        for _ in range(boot):
            s = [0.0] * 5
            for _ in range(len(rows)):
                v = rows[rng.randrange(len(rows))]
                for k in range(5):
                    s[k] += v[k]
            m = summarise(*s)
            f1s.append(m["f1"])
            errs.append(m["count_error"])
        res["ci"] = {"f1": _pct(f1s), "count_error": _pct(errs)}
    return res


def _pct(xs: list[float]) -> list[float]:
    xs = sorted(xs)
    return [xs[int(0.025 * (len(xs) - 1))], xs[int(0.975 * (len(xs) - 1))]]
